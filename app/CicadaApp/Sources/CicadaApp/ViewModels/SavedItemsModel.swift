import Foundation
import Observation
import CicadaUI

/// G260 S2 — `GET /saved/items`. Not a Store domain: read on demand into `SavedItemsModel` and revalidated with the ETag
/// the server sends, with no `VersionVector` mapping (the items route's precedent, `ChannelItemsAPI`). On a protocol so
/// the model's tests fake it.
protocol SavedItemsAPI: Sendable {
    func fetchSavedItems(_ filter: SavedFilter, offset: Int, limit: Int, etag: String?) async throws
        -> Conditional<SavedItemsPage>
}

extension APIClient: SavedItemsAPI {
    func fetchSavedItems(_ filter: SavedFilter, offset: Int, limit: Int, etag: String?) async throws
        -> Conditional<SavedItemsPage> {
        try await getConditional(filter.path(offset: offset, limit: limit), etag: etag)
    }
}

/// `POST /sources/saves/remove`'s answer: how many the request names now, whether nothing was written because the number has
/// to be confirmed, and the saves that went (for Undo).
struct SavesRemoval: Decodable, Equatable, Sendable {
    let count: Int
    let needsConfirm: Bool
    let removed: [String]
}

/// G245: many saves removed from Cicada in one step, and put back.
protocol SavesRemovalAPI: Sendable {
    func removeSaves(_ selection: SavedSelection, filter: SavedFilter, expect: Int?) async throws -> SavesRemoval
    func restoreSaves(_ ids: [String]) async throws
}

/// The saves grid's state and what it has read, in memory (one per app; forgotten on a bank switch). It holds the
/// filter, so Sources › Saved comes back as the person left it, and a source page's "All N" sets it before the tab opens.
///
/// **Never blank** (DR-43): each filter's answer is kept beside the others; while a new filter is read the last answer
/// shown stays on screen, and a failed or refused read keeps what is held.
@MainActor
@Observable
final class SavedItemsModel {
    enum Phase: Equatable { case idle, loading, loaded, gone, failed(String) }

    /// What the grid shows. Setting it does not read: the view's task does, keyed on it.
    var filter = SavedFilter() {
        didSet {
            // A selection is of the saves in front of him: other saves, none picked (another order keeps it).
            if !filter.sameSaves(as: oldValue) { selecting?.clear(); asking = nil }
        }
    }
    /// G245: the saves picked for one act; nil while the grid only opens saves.
    private(set) var selecting: SavedSelection?
    /// The number the person is asked about before anything is removed.
    private(set) var asking: Int?
    /// The saves the last removal took, for its Undo.
    private(set) var removed: [String] = []
    /// A removal or its undo is being written.
    private(set) var isRemoving = false
    /// Why the last one was not, in words.
    private(set) var removeProblem: String?
    /// The save whose card is open beside the grid.
    var selected: String?
    /// A source page's "All N" asked for the Saved tab: the Sources page opens it and clears this.
    var wantsTab = false

    private(set) var pages: [SavedFilter: SavedItemsPage] = [:]
    private(set) var phases: [SavedFilter: Phase] = [:]
    private(set) var loadingMore: Set<SavedFilter> = []
    /// The last answer drawn, for any filter: what stays on screen while another is read.
    private(set) var lastShown: SavedItemsPage?

    /// G260 S8: what a picture dropped or pasted into the find found. Never kept past this session's view of it.
    private(set) var pictureFind: PictureFind = .none

    @ObservationIgnored private let api: any SavedItemsAPI
    @ObservationIgnored private let pictureAPI: any SavedPictureFindAPI
    @ObservationIgnored private let removalAPI: any SavesRemovalAPI
    @ObservationIgnored private var pictureTask: Task<Void, Never>?
    @ObservationIgnored private var tags: [SavedFilter: (limit: Int, etag: String)] = [:]
    @ObservationIgnored private var epoch = 0

    init(api: any SavedItemsAPI = APIClient.shared, pictureAPI: any SavedPictureFindAPI = APIClient.shared,
         removalAPI: any SavesRemovalAPI = APIClient.shared) {
        self.removalAPI = removalAPI
        self.api = api
        self.pictureAPI = pictureAPI
    }

    // MARK: Act on many (G245)

    func startSelecting(_ id: String? = nil) {
        selected = nil
        removeProblem = nil
        var picked = SavedSelection()
        if let id { picked.toggle(id) }
        selecting = picked
    }

    func stopSelecting() {
        selecting = nil
        asking = nil
    }

    func toggle(_ id: String) { selecting?.toggle(id) }

    /// "Select all": every save the filter keeps, the ones not on screen too.
    func selectEverything() {
        guard filter.isNarrow else { return }
        selecting?.pickEverything()
    }

    func clearSelection() { selecting?.clear() }
    func cancelRemoval() { asking = nil }
    func dismissRemoval() {
        removed = []
        removeProblem = nil
    }

    /// Remove, first press: ask the server how many that is, then the person.
    func askToRemove() async { await remove(expect: nil) }

    /// The person's one confirm: the number they saw goes with it, and a number that moved since is asked again.
    func confirmRemoval(_ count: Int) async {
        asking = nil
        await remove(expect: count)
    }

    private func remove(expect: Int?) async {
        guard let selection = selecting, !isRemoving else { return }
        let started = epoch, want = filter
        isRemoving = true
        removeProblem = nil
        defer { if started == epoch { isRemoving = false } }
        do {
            let answer = try await removalAPI.removeSaves(selection, filter: want, expect: expect)
            guard started == epoch, want.sameSaves(as: filter) else { return }
            if answer.needsConfirm {
                asking = answer.count
            } else {
                removed = answer.removed
                selecting = nil
                await readAgain()
            }
        } catch {
            guard started == epoch else { return }
            removeProblem = BookmarkWriteFailure.message(error, fallback: Copy.Saved.removeFailed)
        }
    }

    /// Undo: the saves the last removal took come back.
    func undoRemoval() async {
        guard !removed.isEmpty, !isRemoving else { return }
        let started = epoch, ids = removed
        isRemoving = true
        removeProblem = nil
        defer { if started == epoch { isRemoving = false } }
        do {
            try await removalAPI.restoreSaves(ids)
            guard started == epoch else { return }
            removed = []
            await readAgain()
        } catch {
            guard started == epoch else { return }
            removeProblem = BookmarkWriteFailure.message(error, fallback: Copy.Saved.undoFailed)
        }
    }

    /// Every held answer is older than the write; the last one stays on screen until the new one is read (DR-43).
    private func readAgain() async {
        pages = [:]
        tags = [:]
        await refresh()
    }

    /// G260 S8: find the saves that look like a picture (PNG bytes). A newer picture replaces an older read.
    func find(picture data: Data) {
        pictureTask?.cancel()
        selected = nil
        pictureFind = .searching
        let started = epoch
        pictureTask = Task { [pictureAPI] in
            let result: PictureFind
            do {
                let got = try await pictureAPI.findSaved(picture: data)
                switch got.unavailable {
                case "picture_model": result = .needsModel
                case .some: result = .failed
                case .none: result = .found(got.items)
                }
            } catch {
                guard !SyncCancellation.isCancellation(error) else { return }
                result = .failed
            }
            guard !Task.isCancelled, started == self.epoch else { return }
            self.pictureFind = result
        }
    }

    /// Back to the words' list.
    func clearPictureFind() {
        pictureTask?.cancel()
        pictureTask = nil
        pictureFind = .none
    }

    /// The answer for the current filter, else the last one shown (never blank while a new filter is read).
    var shown: SavedItemsPage? { pages[filter] ?? lastShown }
    /// Whether `shown` is an older filter's answer, drawn while this one is read.
    var isStale: Bool { pages[filter] == nil && lastShown != nil }
    var phase: Phase { phases[filter] ?? .idle }
    var isLoadingMore: Bool { loadingMore.contains(filter) }

    /// A source page's "All N": the same list, here, and the Saved tab asked for.
    func open(_ next: SavedFilter) {
        filter = next
        selected = nil
        wantsTab = true
    }

    /// Forget everything: a bank switch.
    func reset() {
        epoch &+= 1
        pages = [:]
        phases = [:]
        loadingMore = []
        tags = [:]
        lastShown = nil
        selected = nil
        stopSelecting()
        removed = []
        removeProblem = nil
        isRemoving = false
        filter = SavedFilter()
        clearPictureFind()
    }

    /// Read (or revalidate) the current filter's first page — as many rows as are held, so a revalidation never drops
    /// the pages "Show more" read. A 304 keeps what is held; a 404 (an unknown source: it holds nothing any more) with
    /// nothing held is gone; a failure with nothing held says so.
    func refresh() async {
        let want = filter
        let started = epoch
        let held = pages[want]
        let limit = max(SavedGrid.pageSize, held?.items.count ?? 0)
        if held == nil { phases[want] = .loading }
        do {
            let tag = tags[want].flatMap { $0.limit == limit && held != nil ? $0.etag : nil }
            let answer = try await api.fetchSavedItems(want, offset: 0, limit: limit, etag: tag)
            guard started == epoch else { return }
            if let page = answer.value {
                pages[want] = page
                tags[want] = answer.etag.map { (limit, $0) }
                phases[want] = .loaded
            } else if pages[want] == nil {
                phases[want] = .gone
            } else {
                phases[want] = .loaded
            }
            if let page = pages[want] { lastShown = page }
        } catch {
            guard started == epoch, !SyncCancellation.isCancellation(error) else { return }
            if pages[want] == nil { phases[want] = .failed(Copy.Saved.couldntRead) }
        }
    }

    /// "Show more": the next page, appended.
    func loadMore() async {
        let want = filter
        guard let held = pages[want], held.items.count < held.total, !loadingMore.contains(want) else { return }
        let started = epoch
        loadingMore.insert(want)
        defer { if started == epoch { loadingMore.remove(want) } }
        do {
            let answer = try await api.fetchSavedItems(want, offset: held.items.count, limit: SavedGrid.pageSize, etag: nil)
            guard started == epoch, let next = answer.value, var current = pages[want] else { return }
            let have = Set(current.items.map(\.id))
            current.items += next.items.filter { !have.contains($0.id) }
            current.total = next.total
            pages[want] = current
            lastShown = current
            tags[want] = nil   // the first page's tag no longer covers every row held
        } catch {
            // The grid keeps what it holds; the button stays to try again.
        }
    }
}
