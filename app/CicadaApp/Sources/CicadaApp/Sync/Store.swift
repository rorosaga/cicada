import Foundation
import Observation
import os
import CicadaUI

/// Single source of truth for every screen (§5.1).
///
/// Holds one `Snapshot<T>` per sync domain. The contract every view can rely on:
/// a snapshot's `value` is only ever *replaced by something better* — a 304, a
/// network error or a decode failure never blanks it. Views therefore render
/// from disk-hydrated data on the very first frame and never flash empty.
@Observable
@MainActor
final class Store {
    /// The bank roster (`GET /banks`) is global — it lists every bank — so it
    /// is cached under a fixed pseudo-bank rather than inside whichever bank
    /// happened to be active. `hydrate()` reads it first to learn which bank's
    /// snapshots to load.
    static let rosterBank = "_roster"

    static let logger = Logger(subsystem: "com.cicada.app", category: "sync")

    // MARK: Snapshots

    var bank: String = "default" {
        didSet {
            if publishesBankScope { BankScope.onScreen = bank }
            inboxRevision &+= 1   // `currentHeld` is per bank
            if oldValue != bank { onBankChanged?() }
        }
    }
    /// The app's own Store (the one talking to `APIClient`) is the fallback bank every unbound write names
    /// (`BankScope.onScreen`, G183(d)); a test's Store never touches that process-wide value.
    @ObservationIgnored private let publishesBankScope: Bool
    var graph = Snapshot<GraphResponse>()
    var inbox = Snapshot<[InboxItem]>() { didSet { inboxRevision &+= 1 } }
    var banks = Snapshot<BanksResponse>()
    var sources = Snapshot<[MediaFeedItem]>()
    var channels = Snapshot<[SourceChannel]>()
    var feeds = Snapshot<[FeedSubscription]>()
    var calendars = Snapshot<[CalendarSubscription]>()
    var contributors = Snapshot<[Contributor]>()
    var origins = Snapshot<[OriginStat]>()
    /// G124 — the Sources page's card grid. Per-bank like `origins`.
    var sourcesOverview = Snapshot<[SourceOverview]>()
    var connections = Snapshot<[ConnectionStatus]>()
    var status = Snapshot<StatusSnapshot>()
    /// Usage dashboard (G51) default view. Machine-global, cached under
    /// `Self.rosterBank` like `banks` — see `hydrate()`/`refreshOne`.
    var consumption = Snapshot<ConsumptionBundle>()

    /// Full entity bodies, memoised. Bounded to `entityCacheLimit` in LRU order.
    var entities: [String: Entity] = [:]
    private var entityLRU: [String] = []
    private let entityCacheLimit = 200
    /// Audit A03 — bumped by every bank load and full invalidation; `entityInvalidations` counts per-id
    /// invalidations. `entity(_:)` compares both across its fetch, so a late answer never repopulates the memo.
    @ObservationIgnored private var entityGeneration = 0
    @ObservationIgnored private var entityInvalidations: [String: Int] = [:]
    /// Speed 2026-12-04: the body a page had when it was last read, kept through an invalidation (a Sleep or graph push
    /// re-hashed it) so a reopen draws it at once while `entity(_:)` reads the fresh one; dropped with the bank. Never
    /// returned by `entity(_:)`, only by `peekEntity(_:)`, whose callers always read after it.
    @ObservationIgnored private var lastSeenEntities: [String: Entity] = [:]

    /// Inbox item ids hidden by an optimistic `InboxResolve` (§5.4). An id is
    /// dropped only once a refreshed snapshot no longer contains it — if a 304
    /// races the server-side delete, the item is still in `inbox.value` and
    /// un-hiding it here would flash the card back for one refresh cycle.
    var hiddenInboxIds: Set<String> = [] { didSet { inboxRevision &+= 1 } }

    /// G183(d) — the one bank switch in flight (`Store.activateBank`), reserved before its first await and released
    /// only by the switch that owns it (`generation`). While it is set every bank-scoped write is held back
    /// (`refusesWriteWhileSwitching`), and a second switch is refused.
    var bankSwitch: BankSwitch?
    /// The bank a switch is waiting on — the switcher's quiet in-progress state.
    var switchingBank: String? { bankSwitch?.target }
    @ObservationIgnored var bankSwitchGeneration = 0
    /// The last bank `refresh`'s own fan-out moved to while a switch was in flight (an SSE `version` that saw the
    /// server move): a different one means the server has moved past this switch, and its roster decides.
    @ObservationIgnored var bankSeenDuringSwitch: String?

    /// R-DL5 — `entityNames`' memo (`Models/EntityNames.swift`). Ignored by observation: it is a cache, and the
    /// getter already reads `graph`, which is what views must track.
    @ObservationIgnored var entityNamesMemo: (stamp: Date?, count: Int, names: EntityNames)?
    /// `linkIndex`'s memo (`Models/PageLinkIndex.swift`), keyed like `entityNamesMemo`.
    @ObservationIgnored var linkIndexMemo: (stamp: Date?, count: Int, index: PageLinkIndex)?

    /// C11 (G146 plan R-PE10) — picture writes painted before the graph snapshot carries them, keyed `bank/id`, and the
    /// snapshot's pictures by id, memoised like `entityNamesMemo` (`Sync/PictureOverrides.swift`).
    var pictureOverrides: [String: PictureOverride] = [:]
    @ObservationIgnored var pictureIndexMemo: (stamp: Date?, count: Int, index: [String: EntityPictureRef?])?

    /// DR-42 (R-DI2) — the one answer inside its Undo window, and the ids whose held answer is on
    /// the wire. Both leave `visibleInbox`, so the rail badge, Home and the palette drop a question
    /// the moment it is tapped — not five seconds later, and not only on the Inbox.
    var heldResolve: ResolveGrace? { didSet { inboxRevision &+= 1 } }
    var sendingInboxIds: Set<String> = [] { didSet { inboxRevision &+= 1 } }
    @ObservationIgnored var graceTask: Task<Void, Never>?
    @ObservationIgnored var graceToken = 0
    /// How the window waits; tests replace it (it is the only seam `ResolveGraceTests` needs).
    @ObservationIgnored var graceWait: @MainActor (Duration) async -> Void = { try? await Task.sleep(for: $0) }
    /// Wired by `InboxViewModel` to the menu-bar badge's refresh, the hook `resolve` used to call.
    @ObservationIgnored var onHeldResolveSent: (() async -> Void)?

    /// The inbox as the UI should see it: the snapshot minus anything hidden by an in-flight or
    /// already-confirmed resolve, and minus an answer inside its Undo window (DR-42).
    ///
    /// Inbox freeze (2026-10-29): Home, the rail badge, the Inbox's every derived list and ⌘K each read this several
    /// times per draw, and each read filtered the whole snapshot. It is kept per `inboxRevision`; the inputs are still
    /// read on every call, so a view that asks is told when any of them changes.
    var visibleInbox: [InboxItem] {
        let snapshot = inbox.value ?? []
        let hidden = hiddenInboxIds
        let grace = graceHiddenIds
        if let memo = visibleInboxMemo, memo.revision == inboxRevision { return memo.items }
        let items = snapshot.filter { !hidden.contains($0.id) && !grace.contains($0.id) }
        visibleInboxMemo = (inboxRevision, items)
        return items
    }

    /// Moves on every change to what `visibleInbox` and the Inbox's derived lists read: the snapshot (its value, tag
    /// or refresh flag), the hidden and sending ids, the held answer, the bank. A spurious move only costs a rebuild;
    /// a missed one would serve a stale list, so every one of those properties bumps it in its `didSet`.
    @ObservationIgnored private(set) var inboxRevision = 0
    @ObservationIgnored private var visibleInboxMemo: (revision: Int, items: [InboxItem])?

    /// Transient one-line error surfaced by the UI. Set only when a refresh
    /// fails *and* we had nothing to show — a failed background refresh over
    /// good data stays silent. Every set restarts its timer (`toastSerial`), and a plain set keeps the
    /// standard dwell; `flash` is the brief one a copy confirmation uses.
    var toast: String? {
        didSet {
            toastDwell = pendingToastDwell ?? CicadaTiming.toastDwell
            pendingToastDwell = nil
            toastSerial &+= 1
        }
    }
    /// How long the current toast stays before `ContentView` clears it.
    private(set) var toastDwell: TimeInterval = CicadaTiming.toastDwell
    /// Bumps on every toast, so the same words twice in a row still restart the timer.
    private(set) var toastSerial = 0
    @ObservationIgnored private var pendingToastDwell: TimeInterval?

    /// A brief confirmation ("Link copied") — the copied-confirmation dwell, not an error's.
    func flash(_ message: String) {
        pendingToastDwell = CicadaTiming.copiedConfirmation
        toast = message
    }

    /// Persistent (non-auto-clearing), per-domain failure reason — latched
    /// by `refreshOne` the same moment it sets `toast`, cleared the moment
    /// that domain's next fetch actually lands. `toast` is a single shared
    /// slot `ContentView` auto-clears ~4s after it's set for the transient
    /// banner; a VM that samples it lazily (not synchronously after its own
    /// `load()`, e.g. `ContributorsViewModel`, whose domain is refreshed by
    /// the Store on its own) would otherwise show a *different* domain's
    /// failure, or find the toast already cleared and report no error even
    /// though its own domain never loaded. Keyed per domain, this can't be
    /// stolen by another domain's failure and never expires on its own.
    var domainErrors: [SyncDomain: String] = [:]

    /// Last version vector seen from `/sync/version` or an SSE `version` event.
    var version: VersionVector?
    /// True while the SSE stream is connected.
    var isConnected: Bool = false
    /// What `BackendWatch` found while the stream was closed. A page that has nothing to show asks `couldNotRead`
    /// before it says the memory is empty (`Sync/Store+Reach.swift`).
    var reach: BackendReach = .up
    /// Latest `event: sleep` payload; SleepViewModel observes this.
    var sleepEvent: SleepEventPayload?
    /// 2026-11-30 — counts `event: devices` pushes (a machine's link changed). The Sleep page reads `/devices/status`
    /// again whenever it moves; the poll stays as the fallback.
    private(set) var devicesTick = 0

    /// G125 R2 / Track I T5 — true while the `IntakeRouter` has a sniff, an
    /// import or a background job in flight (its request counter owns this
    /// flag; no view writes it — R-IA20). The Sleep page's mood reads it to
    /// force `.reading` ahead of happy/hungry — the worm should look like it's
    /// taking in what just arrived, not idle, even before Stage 1 of the next
    /// cycle has anything to report. Never persisted: an app relaunch
    /// mid-import just loses the animation, not any data.
    var intakeInFlight = false

    /// Pushed on every status change, carrying the running→idle edge timestamp
    /// so the menu-bar bookworm can show `digesting`. Wired in `CicadaApp`.
    @ObservationIgnored var onStatus: ((StatusSnapshot, Date?) -> Void)?
    /// Sleep page v5 — fired when a live sleep event says a paused run appeared, changed or was cleared, so the
    /// app-level `SleepViewModel` refetches the whole record even while the Sleep page is not open (the doors, the
    /// menu bar's header). Wired in `CicadaApp`.
    @ObservationIgnored var onSleepPausedChanged: (() -> Void)?
    /// Fired when the active bank changes (a switch, or its rollback), so app-level holders of per-bank
    /// in-memory caches empty them. Wired in `CicadaApp`.
    @ObservationIgnored var onBankChanged: (() -> Void)?
    @ObservationIgnored private var wasSleepRunning = false
    @ObservationIgnored private var justFinishedAt: Date?

    /// Domains that still owe us a successful reconcile. A domain enters on
    /// every refresh request and only leaves on a 200 or a 304, so a refresh
    /// that failed is retried by the next version event or poll tick instead
    /// of being stranded behind an already-committed version vector.
    @ObservationIgnored private var pendingDomains: Set<SyncDomain> = []
    /// Audit 2026-10-05 P2-7 — heartbeat retries spent since the last version event (`retryPending`).
    @ObservationIgnored private var pendingRetries = 0
    /// True while `retryPending` runs: a failure it meets was already said once, so it raises no new toast.
    @ObservationIgnored private var heartbeatRetry = false
    /// How many heartbeats may retry what a failed refresh left pending before the Store waits for the next version
    /// event. The server pings every 15 s (`routers/sync.py`), so eight cover two minutes.
    static let maxPendingRetries = 8
    /// Domains whose refresh was coalesced into an in-flight one and must
    /// re-run once it finishes.
    @ObservationIgnored private var wantsRefresh: Set<SyncDomain> = []
    /// Bumped by `resetInFlight()`. A `refreshOne`/`refreshStatus` loop that
    /// started in an older epoch has been abandoned: when it finally returns
    /// it must not clear an `isRefreshing` flag or consume a `wantsRefresh`
    /// marker that now belong to a newer attempt.
    @ObservationIgnored private var refreshEpoch = 0

    // MARK: Collaborators

    @ObservationIgnored let cache: SnapshotCache
    @ObservationIgnored let api: any SyncAPI
    @ObservationIgnored let engine: SyncEngine

    init(cache: SnapshotCache = SnapshotCache(), api: any SyncAPI = APIClient.shared) {
        self.cache = cache
        self.api = api
        self.publishesBankScope = api is APIClient
        self.engine = SyncEngine(api: api)
        self.engine.attach(store: self)
        if publishesBankScope { BankScope.onScreen = bank }
    }

    // MARK: - Hydration

    @ObservationIgnored private var didBootstrap = false

    /// Launch sequence: disk first (instant frame), network second, then live.
    /// Idempotent — SwiftUI can fire `.onAppear` more than once for the same
    /// window and we must not double-hydrate or open two SSE streams.
    func bootstrap() async {
        if !didBootstrap {
            didBootstrap = true
            await hydrate()
            // The engine starts only AFTER the first full reconcile: an SSE
            // `version` event arriving mid-`refreshAll` would otherwise race
            // the same conditional GETs against themselves.
            await refreshAll()
        }
        // Cheap to call again: a window that reappears after `stop()` gets a
        // live stream back without re-running the whole launch sequence.
        if !engine.isRunning { engine.start() }
    }

    /// Load every domain from disk. Called before the first frame: no network,
    /// no awaiting the backend, so the window opens on real data.
    ///
    /// Pass `bank:` when the caller already knows which bank to load (the
    /// bank-switch path does). Without it we read the cached roster to find
    /// the active bank — and must `flush()` first, because the roster we just
    /// fetched is still sitting in the cache's 500 ms debounce and reading
    /// past it would flip `bank` straight back to the previous one.
    func hydrate(bank explicitBank: String? = nil) async {
        // Optimistic inbox hides are per-bank: ids are only unique *within* a
        // bank (`inbox-001` exists in every one), so a hide carried across a
        // switch would blank an unrelated item in the new bank.
        hiddenInboxIds.removeAll()
        // Entity bodies are memoised by *id*, and ids are only unique within a
        // bank (`capstone` exists in more than one), so a body cached before a
        // switch would render under the new bank's node of the same name.
        entities.removeAll()
        entityLRU.removeAll()
        lastSeenEntities.removeAll()
        entityGeneration += 1   // audit A03: an entity read still in flight belongs to the bank it started in
        // A latched failure belongs to the bank it happened in — carrying it
        // into a freshly-hydrated bank that hasn't even attempted a fetch yet
        // would show a stale error before anything really failed here.
        domainErrors.removeAll()
        if let explicitBank {
            bank = explicitBank
        } else {
            await cache.flush()
            if let roster = await cache.load(.banks, bank: Self.rosterBank, as: BanksResponse.self) {
                banks.value = roster.value
                banks.etag = roster.etag
                banks.loadedAt = Date()
                // A disk read is not a backend confirmation (Snapshot.refreshedAt).
                banks.refreshedAt = nil
                if let active = roster.value.active, !active.isEmpty { bank = active }
            }
        }
        // R-DI3 — a held answer belongs to the bank it was made in. `Store.activateBank` sends it before
        // the switch (and refuses a new one while it waits); a switch that arrives from elsewhere (another client moved the roster) drops
        // it with a word rather than post it into the wrong bank.
        if let held = heldResolve, held.bank != bank {
            graceTask?.cancel()
            graceTask = nil
            heldResolve = nil
            toast = Copy.Inbox.answerNotSaved
        }
        var loaded: [String] = banks.value == nil ? [] : ["banks"]
        /// Load one domain for `bank`. On a MISS the snapshot is **reset**, not
        /// left alone: after a bank switch the in-memory value belongs to the
        /// previous bank, and keeping it would render A's graph under B's label
        /// (and send A's etag to B, earning a 304 that hides the real data)
        /// for the whole window until the sequential reconcile catches up.
        /// An empty snapshot makes views show their own empty/loading state.
        @discardableResult
        func take<T: Codable>(_ domain: SyncDomain, _ kp: ReferenceWritableKeyPath<Store, Snapshot<T>>) async -> Bool {
            guard let hit = await cache.load(domain, bank: bank, as: T.self) else {
                self[keyPath: kp] = Snapshot<T>()
                return false
            }
            self[keyPath: kp].value = hit.value
            self[keyPath: kp].etag = hit.etag
            self[keyPath: kp].loadedAt = Date()
            // Cleared, never stamped: this value came off the disk cache, so
            // the backend has confirmed nothing (`Snapshot.refreshedAt`). The
            // snapshot being mutated may also be the PREVIOUS bank's — a
            // carried-over confirmation time would date bank B's page by a
            // fetch that happened in bank A.
            self[keyPath: kp].refreshedAt = nil
            self[keyPath: kp].isRefreshing = false
            loaded.append(domain.rawValue)
            return true
        }
        await take(.graph, \.graph)
        await take(.inbox, \.inbox)
        await take(.sources, \.sources)
        await take(.channels, \.channels)
        await take(.feeds, \.feeds)
        await take(.calendars, \.calendars)
        await take(.contributors, \.contributors)
        await take(.origins, \.origins)
        await take(.sourcesOverview, \.sourcesOverview)
        await take(.connections, \.connections)
        // Machine-global like the banks roster above (see the `consumption`
        // property comment) — read from `rosterBank`, not the per-bank `take()`.
        if let hit = await cache.load(.consumption, bank: Self.rosterBank, as: ConsumptionBundle.self) {
            consumption.value = hit.value
            consumption.etag = hit.etag
            consumption.loadedAt = Date()
            consumption.refreshedAt = nil  // disk, not the backend — see `take`
            consumption.isRefreshing = false
            loaded.append(SyncDomain.consumption.rawValue)
        } else {
            consumption = Snapshot<ConsumptionBundle>()
        }
        // Only feed the menu bar when this bank actually had a cached status —
        // otherwise the bookworm would render the previous bank's mood.
        let hasStatus = await take(.status, \.status)
        if hasStatus, let s = status.value { pushStatus(s) }
        prefetchPictures()   // ROR snappy: what is already on disk is in memory before the first page draws
        let summary = "hydrate bank=\(bank) loaded=[\(loaded.joined(separator: ","))]"
        Self.logger.notice("\(summary, privacy: .public)")
    }

    // MARK: - Refresh

    func refreshAll() async {
        await refresh(Set(SyncDomain.allCases))
    }

    /// Conditionally refresh the given domains. `.banks` is handled first: if
    /// the active bank moved, we re-hydrate that bank from disk (instant swap)
    /// and then reconcile every domain against the network.
    func refresh(_ domains: Set<SyncDomain>) async {
        pendingDomains.formUnion(domains)
        var remaining = domains
        if remaining.remove(.banks) != nil {
            let previous = bank
            await refreshOne(.banks, \.banks) { [api] etag in try await api.fetchBanks(etag: etag) }
            if let active = banks.value?.active, !active.isEmpty, active != previous {
                Self.logger.notice("bank switched \(previous, privacy: .public) → \(active, privacy: .public)")
                if bankSwitch != nil { bankSeenDuringSwitch = active }
                // Hydrate the target bank explicitly — re-reading the roster
                // here would race the debounced write we just queued.
                await hydrate(bank: active)
                remaining = Set(SyncDomain.allCases).subtracting([.banks])
                pendingDomains.formUnion(remaining)
            }
        }
        // Deterministic order keeps test assertions and log lines readable.
        for domain in SyncDomain.allCases where remaining.contains(domain) {
            switch domain {
            case .banks: continue
            case .graph:
                await refreshOne(domain, \.graph) { [api] e in try await api.fetchGraph(etag: e) }
                prefetchPictures()
            case .inbox: await refreshOne(domain, \.inbox) { [api] e in try await api.fetchInbox(etag: e) }
            case .sources: await refreshOne(domain, \.sources) { [api] e in try await api.fetchSources(etag: e) }
            case .channels: await refreshOne(domain, \.channels) { [api] e in try await api.fetchChannels(etag: e) }
            case .feeds: await refreshOne(domain, \.feeds) { [api] e in try await api.fetchFeeds(etag: e) }
            case .calendars: await refreshOne(domain, \.calendars) { [api] e in try await api.fetchCalendars(etag: e) }
            case .contributors: await refreshOne(domain, \.contributors) { [api] e in try await api.fetchContributors(etag: e) }
            case .origins: await refreshOne(domain, \.origins) { [api] e in try await api.fetchOrigins(etag: e) }
            case .sourcesOverview: await refreshOne(domain, \.sourcesOverview) { [api] e in try await api.fetchSourcesOverview(etag: e) }
            case .connections: await refreshOne(domain, \.connections) { [api] e in try await api.fetchConnections(etag: e) }
            case .consumption: await refreshOne(domain, \.consumption) { [api, self] e in
                try await api.fetchConsumption(etag: e, current: self.consumption.value)
            }
            case .status: await refreshStatus()
            // Ask (G52) history has no server endpoint to reconcile against —
            // `AskViewModel` owns its own read/write through `store.cache`
            // directly. Nothing to do here; just don't let it fall through
            // to a case that doesn't exist.
            case .askHistory, .quickRecents:
                pendingDomains.remove(domain)
                continue
            }
        }
    }

    /// One domain: conditional GET → assign → persist. Never blanks a value.
    ///
    /// Coalescing: a request for a domain already in flight does not issue a
    /// second GET — it records `wantsRefresh` and the in-flight call re-runs
    /// itself once, so the newest state is still picked up exactly once.
    ///
    /// `fetch` is `@escaping` and the re-run is a loop rather than recursion:
    /// suspending inside a *non-escaping* async closure parameter and resuming
    /// it from another task tripped Swift's task allocator ("freed pointer was
    /// not the last allocation") intermittently.
    private func refreshOne<T: Codable>(
        _ domain: SyncDomain,
        _ kp: ReferenceWritableKeyPath<Store, Snapshot<T>>,
        fetch: @escaping (String?) async throws -> Conditional<T>
    ) async {
        guard !self[keyPath: kp].isRefreshing else {
            wantsRefresh.insert(domain)
            return
        }
        self[keyPath: kp].isRefreshing = true
        let startEpoch = refreshEpoch
        repeat {
            // The bank this request belongs to. A GET issued for bank A can
            // land after the user switched to B; writing A's payload (and A's
            // etag) into B's slot is the same cross-bank bleed `hydrate`
            // guards against, just arriving from the network instead of disk.
            let epoch = bank
            do {
                let result = try await fetch(self[keyPath: kp].etag)
                // Abandoned by `resetInFlight()` while we were suspended: a
                // newer attempt owns this domain's flag now, so drop the
                // response rather than write bookkeeping out from under it.
                // The domain stays in `pendingDomains`, so it is refetched.
                guard refreshEpoch == startEpoch else { return }
                // `.banks` and `.consumption` are global (cached under
                // `rosterBank`) — their responses are valid whichever bank is
                // active, and discarding one would strand the switch that
                // this very response reports (`.banks`) or blank the
                // dashboard on every bank change (`.consumption`).
                if domain != .banks, domain != .consumption, bank != epoch {
                    Self.logger.debug("discarding stale \(domain.rawValue, privacy: .public) response from bank \(epoch, privacy: .public)")
                    self[keyPath: kp].isRefreshing = false
                    wantsRefresh.remove(domain)
                    return  // still pending: the post-switch reconcile refetches it
                }
                if !result.notModified, let value = result.value {
                    self[keyPath: kp].value = value
                    self[keyPath: kp].etag = result.etag
                    self[keyPath: kp].loadedAt = Date()
                    if domain == .inbox { pruneHiddenInboxIds() }
                    await cache.save(value, etag: result.etag,
                                     domain: domain, bank: (domain == .banks || domain == .consumption) ? Self.rosterBank : bank)
                }
                // 200 and 304 both mean "we are in sync with the server" —
                // any previously-latched failure for this domain no longer
                // applies, and both are equally a confirmation that what we
                // hold is what the backend has right now, so `refreshedAt`
                // moves on either (`Snapshot.refreshedAt`). Stamping only the
                // 200 would understate freshness for any domain that rarely
                // changes — the Sleep page's chip would date a page the
                // backend confirmed a second ago by the last body change.
                self[keyPath: kp].refreshedAt = Date()
                pendingDomains.remove(domain)
                domainErrors[domain] = nil
            } catch {
                guard refreshEpoch == startEpoch else { return }
                if self[keyPath: kp].isEmpty {
                    let message = Copy.Reach.readFailed(domain)
                    if !heartbeatRetry { toast = message }   // said once, not on every heartbeat (P2-7)
                    domainErrors[domain] = message
                }
                Self.logger.notice("refresh \(domain.rawValue, privacy: .public) failed: \(String(describing: error), privacy: .public)")
            }
            // `isRefreshing` stays true across the re-run so requests arriving
            // mid-loop keep coalescing instead of starting a parallel fetch.
        } while wantsRefresh.remove(domain) != nil
        self[keyPath: kp].isRefreshing = false
    }

    /// `/status` is small and volatile — plain GET, no etag.
    private func refreshStatus() async {
        guard !status.isRefreshing else {
            wantsRefresh.insert(.status)
            return
        }
        status.isRefreshing = true
        let startEpoch = refreshEpoch
        repeat {
            let epoch = bank
            do {
                let snapshot = try await api.fetchStatus()
                guard refreshEpoch == startEpoch else { return }
                // Same epoch guard as `refreshOne`: a status fetched for the
                // previous bank must not feed the menu-bar bookworm the wrong
                // bank's mood after a switch.
                if bank != epoch {
                    status.isRefreshing = false
                    wantsRefresh.remove(.status)
                    return
                }
                status.value = snapshot
                status.loadedAt = Date()
                // The backend just answered — see `refreshOne`'s stamp and
                // `Snapshot.refreshedAt`. `/status` has no etag, so every
                // landed response is a 200 and there is no 304 case here.
                status.refreshedAt = Date()
                await cache.save(snapshot, etag: nil, domain: .status, bank: bank)
                pendingDomains.remove(.status)
                // Mirrors `refreshOne`: a landed response means any previously
                // latched failure for this domain no longer applies.
                domainErrors[.status] = nil
                pushStatus(snapshot)
            } catch {
                guard refreshEpoch == startEpoch else { return }
                if status.isEmpty {
                    let message = Copy.Reach.readFailed(.status)
                    if !heartbeatRetry { toast = message }
                    // `refreshOne` latches this for every other domain;
                    // `refreshStatus` has its own loop and must latch it too,
                    // or `SleepQueueCard.loadState` (which reads
                    // `domainErrors[.status]`) never learns the first request
                    // failed and spins on `.loading` forever.
                    domainErrors[.status] = message
                }
                Self.logger.notice("refresh status failed: \(String(describing: error), privacy: .public)")
            }
        } while wantsRefresh.remove(.status) != nil
        status.isRefreshing = false
    }

    /// Tracks the sleep running→idle edge (so the bookworm can `digest`) and
    /// forwards the snapshot to whoever is listening (the menu bar).
    private func pushStatus(_ snapshot: StatusSnapshot) {
        let nowRunning = snapshot.sleep.status == "running"
        if wasSleepRunning, !nowRunning { justFinishedAt = Date() }
        wasSleepRunning = nowRunning
        onStatus?(snapshot, justFinishedAt)
    }

    /// Merge a live `event: sleep` payload into the status snapshot without
    /// waiting for the next `/status` fetch.
    func applyDevicesEvent() { devicesTick &+= 1 }

    func applySleepEvent(_ event: SleepEventPayload) {
        let previous = sleepEvent
        sleepEvent = event
        if event.pausedKnown, event.paused != previous?.paused || previous?.pausedKnown != true {
            if event.paused != nil || previous?.paused != nil { onSleepPausedChanged?() }
        }
        // Push on EVERY sleep event, even before the first `/status` landed —
        // otherwise a cycle that starts and ends between two status refreshes
        // never shows its running→idle edge and the worm never digests.
        var snapshot = status.value ?? Self.blankStatus
        snapshot.sleep = StatusSnapshot.Sleep(
            status: event.status,
            stage: event.stage,
            totalStages: event.totalStages,
            cycleId: event.cycleId,
            error: event.error,
            writing: event.writing
        )
        status.value = snapshot
        pushStatus(snapshot)
    }

    /// Neutral snapshot used when a sleep event arrives before `/status` has
    /// ever resolved. Mirrors `MenuBarManager`'s own unknown snapshot.
    private static let blankStatus = StatusSnapshot(
        sleep: .init(status: "idle", stage: 0, totalStages: 5, cycleId: nil, error: nil),
        inbox: .init(total: 0, byKind: [:]),
        episodes: .init(unprocessed: 0, lastIngestedAt: nil),
        lastSleepAt: nil,
        nextSleepAt: nil
    )

    // MARK: - Mutations (§5.4)

    /// Apply a mutation optimistically, then send it. On failure the change is
    /// rolled back and a toast explains why; on success the mutation's own
    /// domains are reconciled so the server's authoritative version replaces
    /// the locally-painted one.
    ///
    /// Returns whether the request landed, so callers can reset per-row UI
    /// state (a spinner, a dimmed card) instead of leaving it stuck.
    ///
    /// G183(d) — while a bank switch is in flight nothing is sent (`refusesWriteWhileSwitching`): the server may
    /// already be on the new bank while the Store still shows the old one, so a write would land in the wrong bank.
    /// `duringSwitch` is the switch's own drain of the old bank's answers (R-DI3), sent before it posts.
    @discardableResult
    func perform(_ mutation: any Mutation, duringSwitch: Bool = false) async -> Bool {
        if !duringSwitch, refusesWriteWhileSwitching() { return false }
        // G183(d) — bound at admission: the request names the bank this mutation started in (an enclosing binding —
        // a held answer's own bank — wins), so one that outlives a switch is refused by the server, not misfiled.
        return await BankScope.bound(to: BankScope.origin ?? bank) { await admitted(mutation) }
    }

    private func admitted(_ mutation: any Mutation) async -> Bool {
        await mutation.optimistic(self)
        do {
            try await mutation.request(api)
            let domains = mutation.refreshDomains
            if !domains.isEmpty { await refresh(domains) }
            return true
        } catch {
            await mutation.rollback(self)
            // R-SR11 — the person stopped it: no toast. The reconcile below shares the cancelled task, so its
            // requests end at once; the next SSE `version` event is what brings the domains back in line.
            if !(SyncCancellation.isCancellation(error) || Task.isCancelled) {
                toast = BankScope.isMismatch(error) ? Copy.memorySwitched : mutation.failureMessage
            }
            Self.logger.debug("mutation failed: \(String(describing: error))")
            // The rollback restores what this mutation changed, but it cannot
            // know what else moved while the request was in flight (an SSE
            // refresh, another mutation). Reconcile the same domains so the
            // server's view wins within one round-trip either way.
            let domains = mutation.refreshDomains
            if !domains.isEmpty { await refresh(domains) }
            return false
        }
    }

    /// Drop hidden inbox ids the server has actually removed. Ids still
    /// present in the fresh snapshot stay hidden — a 304 or a snapshot taken
    /// just before the delete would otherwise flash a resolved card back.
    private func pruneHiddenInboxIds() {
        guard !hiddenInboxIds.isEmpty, let items = inbox.value else { return }
        hiddenInboxIds.formIntersection(Set(items.map(\.id)))
    }

    /// Abandon every in-flight refresh and re-arm the domains they covered.
    ///
    /// Called by `SyncEngine` on each SSE (re)connect. A request that hangs
    /// holds its domain's `isRefreshing` flag, and `refreshOne` coalesces —
    /// so one parked request makes the app deaf to every later version event
    /// for that domain until the request finally gives up. Losing the stream
    /// is exactly the signal that in-flight requests may be parked against a
    /// backend that is no longer there, so a reconnect clears the decks: no
    /// stale flag can outlive the connection that produced it.
    ///
    /// Nothing is cancelled — the abandoned tasks are left to unwind on their
    /// own (they are bounded by `timeoutIntervalForRequest`); the epoch bump
    /// is what makes them harmless.
    func resetInFlight() {
        refreshEpoch &+= 1
        graph.isRefreshing = false
        inbox.isRefreshing = false
        banks.isRefreshing = false
        sources.isRefreshing = false
        channels.isRefreshing = false
        feeds.isRefreshing = false
        calendars.isRefreshing = false
        contributors.isRefreshing = false
        origins.isRefreshing = false
        sourcesOverview.isRefreshing = false
        connections.isRefreshing = false
        consumption.isRefreshing = false
        status.isRefreshing = false
        // Anything queued behind an abandoned request still owes us a
        // reconcile, and so does anything already pending. Fold the queue into
        // `pendingDomains` so the next `apply(version:)` re-requests it even
        // if the version vector itself did not move.
        pendingDomains.formUnion(wantsRefresh)
        wantsRefresh.removeAll()
        if !pendingDomains.isEmpty {
            let list = pendingDomains.map(\.rawValue).sorted().joined(separator: ",")
            Self.logger.notice("resetInFlight re-armed [\(list, privacy: .public)]")
        }
    }

    // MARK: - Version diffing

    /// Apply a new version vector: refresh only the domains whose components
    /// moved. A `bank` component change fans out to everything (see
    /// `VersionVector.changedDomains`).
    func apply(version newVersion: VersionVector) async {
        pendingDomains.formUnion(newVersion.changedDomains(since: version))
        version = newVersion
        pendingRetries = 0
        // Domains left over from a failed earlier refresh ride along: the
        // version is already committed, so this is their only retry path.
        guard !pendingDomains.isEmpty else { return }
        await refresh(pendingDomains)
    }

    /// A heartbeat on a healthy stream (`SyncEngine`, `event: ping`). The server sends a `version` event only when
    /// the vector moves, so a refresh that failed while nothing else changed had no retry path at all — the page
    /// stayed stale on a connection that was fine (audit 2026-10-05 P2-7). Bounded: after `maxPendingRetries`
    /// heartbeats a domain that keeps failing waits for the next version event, which re-arms the count.
    func retryPending() async {
        // A domain is pending from the moment its refresh starts; one still in flight has not failed yet.
        let owed = pendingDomains.filter { !isInFlight($0) }
        guard !owed.isEmpty else {
            if pendingDomains.isEmpty { pendingRetries = 0 }
            return
        }
        guard pendingRetries < Self.maxPendingRetries else { return }
        pendingRetries += 1
        heartbeatRetry = true
        defer { heartbeatRetry = false }
        await refresh(owed)
    }

    private func isInFlight(_ domain: SyncDomain) -> Bool {
        switch domain {
        case .graph: graph.isRefreshing
        case .inbox: inbox.isRefreshing
        case .banks: banks.isRefreshing
        case .sources: sources.isRefreshing
        case .channels: channels.isRefreshing
        case .feeds: feeds.isRefreshing
        case .calendars: calendars.isRefreshing
        case .contributors: contributors.isRefreshing
        case .origins: origins.isRefreshing
        case .connections: connections.isRefreshing
        case .status: status.isRefreshing
        case .consumption: consumption.isRefreshing
        case .sourcesOverview: sourcesOverview.isRefreshing
        case .askHistory, .quickRecents: false
        }
    }

    // MARK: - Entities

    /// Full entity body, memoised (LRU, 200 entries).
    ///
    /// Audit A03: the fetch suspends, and while it is out the bank can change (`hydrate`) or the body can be
    /// invalidated by a mutation. The answer is checked against both after the await: one from another bank is
    /// dropped (nil, nothing cached — a caller under the new bank asks again), and one that started before an
    /// invalidation is fetched again, so a pre-mutation body never repopulates the memo.
    ///
    /// Ruling 48 (a card open is one request): two readers of the same page at once — the Clusters column and the card
    /// it hosts both ask as the column opens — share one read in flight instead of each fetching it.
    func entity(_ id: String) async -> Entity? {
        if let cached = entities[id] {
            touchEntity(id)
            return cached
        }
        if let running = entityReads[id] { return await running.value }
        let read = Task { @MainActor in await self.readEntity(id) }
        entityReads[id] = read
        let value = await read.value
        entityReads[id] = nil
        return value
    }

    /// The pages being read now, by id (`entity(_:)`'s one read in flight per page). Not observed: bookkeeping only.
    @ObservationIgnored private var entityReads: [String: Task<Entity?, Never>] = [:]

    private func readEntity(_ id: String) async -> Entity? {
        for _ in 0..<3 {
            let startBank = bank
            let startGeneration = entityGeneration
            let startInvalidations = entityInvalidations[id, default: 0]
            let entity: Entity
            do {
                entity = try await api.fetchEntity(id: id)
            } catch {
                return nil
            }
            guard bank == startBank else { return nil }
            guard entityGeneration == startGeneration, entityInvalidations[id, default: 0] == startInvalidations else {
                continue
            }
            entities[id] = entity
            lastSeenEntities[id] = nil
            touchEntity(id)
            return entity
        }
        return nil
    }

    /// What to draw now for a page, with no wait: its memoised body, else the body it had when last read (possibly
    /// behind a change; the caller reads `entity(_:)` next and swaps the answer in). Nil: this page was never read here.
    func peekEntity(_ id: String) -> Entity? {
        entities[id] ?? lastSeenEntities[id]
    }

    /// Start reading a page the person is about to open (a row under the pointer), so the open draws it at once.
    func prefetchEntity(_ id: String) {
        guard entities[id] == nil, entityReads[id] == nil else { return }
        Task { _ = await entity(id) }
    }

    /// Drop a cached entity so the next read refetches (post-mutation).
    func invalidateEntity(_ id: String) {
        if let held = entities[id] { lastSeenEntities[id] = held }
        trimLastSeen()
        entities[id] = nil
        entityLRU.removeAll { $0 == id }
        entityInvalidations[id, default: 0] += 1
    }

    /// Drop every cached body — used when the whole graph snapshot is replaced
    /// (a full push), where per-id invalidation can't tell what changed.
    func invalidateAllEntities() {
        lastSeenEntities.merge(entities) { _, newer in newer }
        trimLastSeen()
        entities.removeAll()
        entityLRU.removeAll()
        entityGeneration += 1
    }

    /// The last-seen copies stay as few as the memo's: past its limit any of them go (a page without one opens on its
    /// graph stub, as before).
    private func trimLastSeen() {
        guard lastSeenEntities.count > entityCacheLimit else { return }
        for key in lastSeenEntities.keys.prefix(lastSeenEntities.count - entityCacheLimit) {
            lastSeenEntities[key] = nil
        }
    }

    private func touchEntity(_ id: String) {
        entityLRU.removeAll { $0 == id }
        entityLRU.append(id)
        while entityLRU.count > entityCacheLimit {
            let evicted = entityLRU.removeFirst()
            entities[evicted] = nil
            lastSeenEntities[evicted] = nil
        }
    }
}
