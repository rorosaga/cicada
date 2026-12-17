import Foundation
import Observation
import CicadaUI

/// G154 (round 4 decision 12) — the Mac's address book, read by the APP through the Contacts framework and posted to
/// the backend, which enriches the person pages Cicada already has (never a new one, R-SR8).
///
/// Copies `CalendarReader`'s rules: never read before the person clicks Connect and macOS says yes; an empty read is
/// never posted; a refusal is said in the server's own words; Disconnect stops everything and deletes nothing.
/// **When it reads (R-SR10):** on Connect; on launch only when `currentHistoryToken` moved or the last post for this
/// bank is a day old (a person page Sleep created since may now match); on `CNContactStoreDidChange`, debounced; on a
/// bank switch; on Sync now. Each run reports into `SyncActivity`, so × stops it (R-SR11).
@MainActor
@Observable
final class ContactsReader {
    enum Status: Equatable { case off, denied, syncing, watching, empty, failed(String) }

    nonisolated static let enabledKey = "cicada.contacts.enabled"
    nonisolated static let channel = "contacts-local"

    private(set) var status: Status = .off
    private(set) var enabled: Bool
    /// Review of #602: the page's book is on its way, so an empty answer from the backend is "not yet", not "none".
    private(set) var bookPending = false
    /// Why the book could not be posted, once the retries ran out.
    private(set) var bookFailure: String?

    @ObservationIgnored private let store: ContactStore
    @ObservationIgnored private let api: any ContactsSyncAPI
    /// The last forget request (`forgetWaiting`), kept so a test can await it.
    @ObservationIgnored private(set) var forgetTask: Task<Void, Never>?
    /// Contacts stopped: what the app holds of the book in memory goes too (`CicadaApp` wires its cache here).
    @ObservationIgnored var onForget: (@MainActor () -> Void)?
    /// A book reached the backend: a page already showing the old one reads again (`CicadaApp` wires its cache here).
    /// Awaited before the book counts as arrived, so the page keeps its skeleton until that read answers.
    @ObservationIgnored var onBookPosted: (@MainActor () async -> Void)?
    @ObservationIgnored private var bookTask: Task<Void, Never>?
    /// Who owns the book's state now: a run that was replaced or stopped says nothing about it when it ends.
    @ObservationIgnored private var bookRun = 0
    @ObservationIgnored private var bookRetries = 0
    nonisolated static let maxBookRetries = 3
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let activity: SyncActivity?
    @ObservationIgnored private let now: () -> Date
    @ObservationIgnored private let debounce: Duration
    @ObservationIgnored private let staleAfter: TimeInterval
    @ObservationIgnored private let bank: @MainActor () -> String
    @ObservationIgnored private var watch: Task<Void, Never>?
    @ObservationIgnored private var pending: Task<Void, Never>?
    @ObservationIgnored private var running: Task<String, Error>?
    /// The memory `running` posts for: a run for another memory is stopped and replaced, never joined (G183(d)).
    @ObservationIgnored private var runningBank: String?
    @ObservationIgnored private let retryAfter: Duration
    /// How many refused (409) runs in a row have been retried — capped so a demo bank's refusal stops asking.
    @ObservationIgnored private var refusedRetries = 0
    nonisolated static let maxRefusedRetries = 10

    init(store: ContactStore = SystemContactStore(), api: any ContactsSyncAPI = APIClient.shared,
         defaults: UserDefaults = .standard, activity: SyncActivity? = nil, now: @escaping () -> Date = Date.init,
         debounce: Duration = .seconds(30), staleAfter: TimeInterval = 24 * 3600, retryAfter: Duration = .seconds(60),
         bank: @escaping @MainActor () -> String = { "default" }) {
        self.store = store; self.api = api; self.defaults = defaults; self.activity = activity; self.now = now
        self.debounce = debounce; self.staleAfter = staleAfter; self.retryAfter = retryAfter; self.bank = bank
        self.enabled = defaults.bool(forKey: Self.enabledKey)
    }

    private func tokenKey(_ bank: String) -> String { ServerConnection.current.scoped("cicada.contacts.\(bank).token") }
    /// Review of #393: the current connection's id — minted at Connect, sent with every sync and with the forget that
    /// ends it, so the backend drops a sync of an ended connection that was still in flight.
    private var connectionKey: String { ServerConnection.current.scoped("cicada.contacts.connection") }
    /// The history token of the last book the backend took: the book's own state, apart from the sync's token.
    private func bookTokenKey(_ bank: String) -> String {
        ServerConnection.current.scoped("cicada.contacts.\(bank).bookToken")
    }
    private func lastPostKey(_ bank: String) -> String {
        ServerConnection.current.scoped("cicada.contacts.\(bank).lastPost")  // per connection (G181 phase 3)
    }

    /// R-SR10, pure: post on launch when this bank never got one, the book moved, or a day passed.
    nonisolated static func shouldPostOnLaunch(token: Data?, stored: Data?, lastPost: Date?, now: Date,
                                               staleAfter: TimeInterval) -> Bool {
        guard let lastPost else { return true }
        guard let token, token == stored else { return true }
        return now.timeIntervalSince(lastPost) >= staleAfter
    }

    /// Review of #602, pure: post the book when the backend holds none, or when the last one it took is older than the
    /// address book. Independent of the sync's token, which says nothing about the book.
    nonisolated static func shouldPostBook(held: Int, posted: Data?, token: Data?) -> Bool {
        held == 0 || posted != token
    }

    func start() {
        guard enabled else { status = .off; return }
        guard store.access() == .granted else { denied(); return }
        arm()
        status = .watching
        let bank = self.bank()
        if Self.shouldPostOnLaunch(token: store.historyToken(), stored: defaults.data(forKey: tokenKey(bank)),
                                   lastPost: defaults.object(forKey: lastPostKey(bank)) as? Date, now: now(),
                                   staleAfter: staleAfter) {
            bookPending = true   // before any await; `perform` takes the run
            Task { await self.sync() }
        } else {
            ensureBook()
        }
    }

    /// Make sure the backend holds this address book's cards, asking the backend rather than remembering. A sync posts
    /// the book too, so this is for a launch with no sync due and for a post that failed.
    func ensureBook() {
        guard enabled else { return }
        let run = beginBook()
        let bank = self.bank()
        bookTask = Task { [weak self] in
            guard let self else { return }
            do {
                try await BankScope.bound(to: bank) { try await self.checkBook(bank: bank, run: run) }
            } catch {
                self.bookFailed(error, run: run)
            }
        }
    }

    /// This run owns the book's state from here, and whatever ran before it stops.
    private func beginBook() -> Int {
        bookTask?.cancel()
        bookRun &+= 1
        bookPending = true
        bookFailure = nil
        return bookRun
    }

    private func checkBook(bank: String, run: Int) async throws {
        let held = try await api.fetchContactsBook()
        try Task.checkCancellation()
        let token = store.historyToken()
        guard Self.shouldPostBook(held: held.total, posted: defaults.data(forKey: bookTokenKey(bank)), token: token) else {
            bookSettled(run: run)
            return
        }
        let records = await store.snapshot()
        try Task.checkCancellation()
        guard !records.isEmpty else { bookSettled(run: run); return }   // a truly empty address book: nothing to post
        try await postBook(records, token: token, bank: bank, run: run)
    }

    private func postBook(_ records: [ContactRecord], token: Data?, bank: String, run: Int) async throws {
        try await api.putContactsBook(ContactsBookPayload(records: records,
                                                          connection: defaults.string(forKey: connectionKey)))
        guard run == bookRun else { return }
        defaults.set(token, forKey: bookTokenKey(bank))
        await onBookPosted?()
        bookSettled(run: run)
    }

    private func bookSettled(run: Int) {
        guard run == bookRun else { return }
        bookRetries = 0
        bookFailure = nil
        bookPending = false
    }

    /// A run replaced by another says nothing: the new one owns the state. Otherwise a stop is nothing; a refusal (a demo
    /// bank, an ended connection) and a backend without the route are final; anything else is tried again a few times,
    /// then said in words. A later launch or change checks again either way.
    private func bookFailed(_ error: Error, run: Int) {
        guard run == bookRun else { return }
        if SyncCancellation.isCancellation(error) { bookPending = false; return }
        if case APIError.httpError(409, _) = error { bookSettled(run: run); return }
        let final: Bool = switch error {
        case APIError.httpError(404, _), APIError.httpError(405, _): true
        default: bookRetries >= Self.maxBookRetries
        }
        guard !final else {
            bookPending = false
            bookFailure = Self.failureMessage(error)
            return
        }
        bookRetries += 1
        bookPending = true
        bookTask?.cancel()
        bookTask = Task { [weak self, retryAfter] in
            try? await Task.sleep(for: retryAfter)
            guard !Task.isCancelled, let self else { return }
            self.ensureBook()
        }
    }

    func connect() async {
        guard await store.requestAccess(), store.access() == .granted else {
            defaults.set(false, forKey: Self.enabledKey)
            enabled = false
            denied()
            return
        }
        defaults.set(true, forKey: Self.enabledKey)
        defaults.set(UUID().uuidString, forKey: connectionKey)
        enabled = true
        arm()
        await sync()
    }

    func disconnect() {
        defaults.set(false, forKey: Self.enabledKey)
        enabled = false
        watch?.cancel(); pending?.cancel(); running?.cancel()
        watch = nil; pending = nil
        status = .off
        forgetWaiting()
    }

    /// Access was found taken away (System Settings, or never given): said as denied, and the cards kept for a first
    /// mention are forgotten — Cicada keeps nothing from an address book it may no longer read (review of #391).
    private func denied() {
        status = .denied
        forgetWaiting()
    }

    /// Owner ruling 2026-10-20 (review of #391): stopping Contacts deletes every bank's waiting cards, so no first
    /// mention and no tail rematch uses one again. Best effort: a backend that is down keeps them until the next stop.
    private func forgetWaiting() {
        let api = self.api
        let connection = defaults.string(forKey: connectionKey)
        defaults.removeObject(forKey: connectionKey)
        bookTask?.cancel()
        bookTask = nil
        bookRun &+= 1
        bookPending = false
        bookFailure = nil
        bookRetries = 0
        onForget?()
        forgetTask = Task {
            await SourcePictureStore.shared.forget(pathPrefix: SourcePictures.contactPhotoPrefix)
            try? await api.forgetContactsBook(connection: connection)
            try? await api.forgetWaitingContacts(connection: connection)
        }
    }

    func syncNow() async { await sync() }

    /// Sync now from a card: the one-line answer, or a sentence saying Connect comes first.
    func syncNowReporting() async throws -> String {
        guard enabled else { throw BrowserImportActions.ImportActionError.failed(Copy.contactsConnectFirst) }
        return try await sync().get()
    }

    func bankChanged() async { guard enabled else { return }; await sync() }

    func cancel() { running?.cancel() }

    @discardableResult
    func sync() async -> Result<String, Error> {
        let bank = self.bank()
        if let running {
            // One at a time per memory; a second caller shares the run. A run still posting for the memory the person
            // switched away from is stopped instead: its post is bound to that memory (refused there now), and the
            // memory on screen gets its own post at once rather than after the old run (G183(d)).
            if runningBank == bank { return await running.result }
            running.cancel()
            bookRun &+= 1   // its end says nothing about the book of the memory on screen
        }
        guard enabled else { return .failure(CancellationError()) }
        // Access can be taken away in System Settings while Cicada runs; a read without it comes back empty. Said as
        // the refusal it is — a `CancellationError` here read "Stopped" on a card's Sync now (`ChannelActions.sync`).
        guard store.access() == .granted else {
            denied()
            return .failure(BrowserImportActions.ImportActionError.failed(Copy.contactsDenied))
        }
        let task = Task { @MainActor [weak self] () throws -> String in
            guard let self else { throw CancellationError() }
            // G183(d): the post names the memory whose token and last-post time it records.
            return try await BankScope.bound(to: bank) { try await self.perform(bank: bank) }
        }
        running = task
        runningBank = bank
        activity?.began(Self.channel, detail: Copy.contactsReading, cancel: { [weak self] in self?.cancel() })
        status = .syncing
        let result = await task.result
        guard running == task else { return result }   // replaced by the memory on screen's own run: it owns the row
        running = nil
        runningBank = nil
        activity?.ended(Self.channel)
        switch result {
        case .success:
            refusedRetries = 0
            status = enabled ? .watching : .off
        case .failure(APIError.httpError(409, let body)):
            // Round-4 final review, finding 2: the server's Sleep refusal promises "Contacts will sync again in a
            // minute", and nothing else re-reads the book until it changes — so a launch or bank-switch sync that
            // lands during a Consolidate retries itself through the same `pending` slot. Capped: a demo bank's 409
            // is the same status and stops after `maxRefusedRetries`.
            status = enabled ? .failed(Self.failureMessage(APIError.httpError(409, body))) : .off
            scheduleRefusedRetry()
        case .failure(let error) where SyncCancellation.isCancellation(error):
            status = enabled ? .watching : .off
        case .failure(ContactsReadError.empty):
            status = .empty
        case .failure(let error):
            status = enabled ? .failed(Self.failureMessage(error)) : .off
        }
        return result
    }

    private func perform(bank: String) async throws -> String {
        let run = beginBook()   // this run posts the book itself, for the memory on screen
        let token = store.historyToken()
        let records = await store.snapshot(numberKey: await api.numberMatchKey())
        if Task.isCancelled { bookFailed(CancellationError(), run: run) }
        try Task.checkCancellation()
        guard !records.isEmpty else {
            bookSettled(run: run)
            throw ContactsReadError.empty
        }
        activity?.progressed(Self.channel, detail: Copy.contactsMatching(records.count))
        let connection = defaults.string(forKey: connectionKey)
        // The page's faces first: the sync can be refused while Sleep runs, and the grid need not wait. Its failure is
        // the book's own (`bookFailed` tries again) and never fails the sync.
        do {
            try await postBook(records, token: token, bank: bank, run: run)
        } catch {
            bookFailed(error, run: run)
        }
        try Task.checkCancellation()
        let result = try await api.syncLocalContacts(ContactsSyncPayload(contacts: records, connection: connection))
        try Task.checkCancellation()
        defaults.set(token, forKey: tokenKey(bank))
        defaults.set(now(), forKey: lastPostKey(bank))
        return Copy.contactsSyncedSummary(contacts: result.contacts, people: result.people)
    }

    private func arm() {
        guard watch == nil else { return }
        let stream = store.changes()
        watch = Task { [weak self] in
            for await _ in stream { self?.scheduleDebounced() }
        }
    }

    private func scheduleRefusedRetry() {
        guard enabled, refusedRetries < Self.maxRefusedRetries else { return }
        refusedRetries += 1
        pending?.cancel()
        pending = Task { [weak self, retryAfter] in
            try? await Task.sleep(for: retryAfter)
            guard !Task.isCancelled else { return }
            await self?.sync()
        }
    }

    private func scheduleDebounced() {
        guard enabled else { return }
        pending?.cancel()
        pending = Task { [weak self, debounce] in
            try? await Task.sleep(for: debounce)
            guard !Task.isCancelled else { return }
            await self?.sync()
        }
    }

    /// A 409's detail is written for the person (Sleep tidying, the demo refusal) — `ProjectWriteFailure.detail`.
    static func failureMessage(_ error: Error) -> String {
        if error is URLError { return Copy.sourceBackendDown }
        guard let api = error as? APIError else { return Copy.contactsSyncFailed }
        switch api {
        case .httpError(409, let body): return ProjectWriteFailure.detail(body) ?? Copy.contactsSyncFailed
        case .httpError(404, _), .httpError(405, _): return Copy.sourceNeedsUpdate
        case .serverUnreachable: return Copy.sourceBackendDown
        default: return Copy.contactsSyncFailed
        }
    }
}
