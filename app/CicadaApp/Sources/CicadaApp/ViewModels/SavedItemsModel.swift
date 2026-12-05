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
    var filter = SavedFilter()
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
    @ObservationIgnored private var pictureTask: Task<Void, Never>?
    @ObservationIgnored private var tags: [SavedFilter: (limit: Int, etag: String)] = [:]
    @ObservationIgnored private var epoch = 0

    init(api: any SavedItemsAPI = APIClient.shared, pictureAPI: any SavedPictureFindAPI = APIClient.shared) {
        self.api = api
        self.pictureAPI = pictureAPI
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
