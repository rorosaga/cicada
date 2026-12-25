import Foundation
import Observation
import CicadaUI

/// Backs the Sleep dashboard. `status` is still `SleepStatusResponse` (richer
/// than `Store.status`'s `StatusSnapshot.Sleep` — it carries the per-cycle
/// counters `/sleep/status` returns that `/status` doesn't), so this VM keeps
/// fetching it via `APIClient` rather than projecting it wholesale. What it
/// *does* take from the Store: an immediate, synchronous read of
/// `store.status.value?.sleep.status` to know whether a cycle is already
/// running without waiting on its own network round-trip, and as an extra
/// signal (alongside its own poll) for noticing the running → idle edge.
/// `episodes`/`schedule` have no Store domain (§brief) — those stay plain
/// `APIClient` fetches (`episodes` revalidated with its ETag, held in memory).
@Observable
@MainActor
final class SleepViewModel {
    private let store: Store

    var status: SleepStatusResponse?
    /// The episodes still waiting for Sleep (`GET /sleep/episodes?processed=false`), oldest first. Read ones are never
    /// fetched here: the page shows only what waits (2026-10-19 — every episode was 4.5 MB per load on a large bank).
    var episodes: [EpisodeQueueItem] = []
    /// The ETag `episodes` arrived under; `load()` sends it back and a 304 keeps the rows. Cleared on a bank switch.
    private var episodesETag: String?
    var schedule: ScheduleConfig = ScheduleConfig(mode: "manual", hour: 3, minute: 0)
    /// R-IB20 — `schedule` starts as a placeholder `manual`; this turns true
    /// only once the real one arrived (`load()`) or was written
    /// (`updateSchedule`). Getting started's schedule question waits for it:
    /// asked on the placeholder, an answer would overwrite a real `interval`.
    private(set) var scheduleLoaded = false
    var errorMessage: String?

    /// G125 R4 — the consolidation history the Sleep page's history card
    /// lists, newest first. Loaded alongside everything else in `load()`, on
    /// its own by `loadHistory()` (Home's Last read asks for it on arrival and
    /// whenever the status's last read moves), and again on a bank switch.
    /// Not a Store domain: it is never disk-cached, only held here in memory.
    var history: [SleepHistoryEntry] = []
    /// Whether `history` has been fetched at least once (Task 8 review r1).
    /// An empty `history` is ambiguous — a bank with no cycle yet, or a page
    /// opened mid-run whose first `load()` set `status` before its history
    /// fetch landed — and the completion edge must not take a baseline from
    /// the second kind: every older sleep commit would then read as "what
    /// this cycle changed".
    private(set) var historyLoaded = false
    /// Whether the newest history fetch of the current generation failed (cleared by the next one that lands). Home's
    /// Last read says so in words, or falls back to the status's date, instead of waiting on "Loading…" forever.
    private(set) var historyFailed = false
    /// G125 R12 — a history row's expanded detail, cached by commit hash so
    /// a second click on an already-open row is a dictionary hit rather than
    /// a second fetch. Emptied on a bank switch (`bankChanged()`): the VM is
    /// app-level and lives across banks.
    var details: [String: SleepCycleDetail] = [:]
    /// Which history row's detail is disclosed, if any (Task 7's
    /// `ConsolidationHistoryCard`). `nil` means every row is collapsed.
    var expanded: String?

    /// G125 v3 R-A7 — what the NEXT cycle would run on, both trigger sources,
    /// from `GET /sleep/engine`. The engine menu beside Consolidate names
    /// `preview.manual` (R-HS8) so the standing ruling (a scheduled
    /// cycle never spends plan quota) is visible at the moment of choice —
    /// this copy is the page's fallback source when `SleepEngineViewModel` has
    /// no response yet (R-HS12);
    /// Task 6's queue footer names `preview.scheduled` only when the two
    /// differ. `nil` means "not loaded" and renders as NOTHING — a guessed
    /// engine would be worse than silence.
    var enginePreview: SleepEnginePreviews?

    /// Hook fired exactly once when a cycle transitions ``running`` -> ``idle``
    /// without an exception. The app wires this to ``GraphViewModel.loadGraph``
    /// so Topics/Graph reflect post-Sleep state without an app restart.
    /// Errors and warnings still trigger the close-out, but the closure is
    /// only invoked when ``error == nil``; warnings (e.g. partial vector index
    /// rebuild failures) do not block the refresh because the markdown
    /// graph itself was committed successfully.
    var onCycleCompleted: (@MainActor () async -> Void)?

    /// Fired on every poll tick during a running cycle (after ``status`` is
    /// updated) so the menu-bar bookworm advances its 1..5 stage dots within
    /// ~1s instead of waiting for the App's coarse 30s status poll.
    var onStatusChanged: (@MainActor (SleepStatusResponse) -> Void)?

    private var pollTask: Task<Void, Never>?

    /// PR #19 review: `SleepView` fires an untracked `load()` for every live
    /// `store.status.episodes.unprocessed` change (reconciling the queue rows
    /// against a count that can move faster than one round-trip). Overlapping
    /// calls have no cancellation or identity guard, so a slower, older
    /// response can land after a newer one and repaint the queue with stale
    /// rows. Bumped at the top of every `load()`; mirrors
    /// `UsageViewModel.rangeToken` — a response whose token no longer matches
    /// current lost the race and is dropped.
    private var loadToken = 0

    /// Bumped by every `startPolling()`. A finishing loop clears `pollTask`
    /// only if this still matches the generation it was started with, so a
    /// newer poll (started while the old one was closing out) is never nilled
    /// out from under itself. A counter rather than `Task` identity because a
    /// `@Sendable` task closure can't capture the mutable local it is being
    /// assigned to.
    private var pollGeneration = 0

    /// Set the first time the poll loop's *own* fetch (never the Store's)
    /// observes `status == "running"`. `onCycleCompleted` fires exactly once,
    /// when this is `true` and a later self-fetched tick reports `"idle"` —
    /// this is what makes the loop immune to a Store snapshot that is still
    /// reporting the previous cycle's "idle" the instant a new one starts.
    private var hasSeenRunning = false

    /// Consecutive non-running ticks seen since the poll started without ever
    /// observing `"running"`. A cycle can finish in under a second (an empty
    /// episode queue does), in which case the loop never catches a running
    /// frame — but the graph was still mutated. After `idleTickBound` such
    /// ticks we close out exactly like a normally-observed cycle instead of
    /// polling for nothing.
    private var idleTicksSinceStart = 0
    private static let idleTickBound = 5

    /// Injectable so tests can feed a deterministic running/running/idle
    /// sequence without a live backend. Defaults to the real network call.
    private let fetchSleepStatus: () async throws -> SleepStatusResponse

    /// Injectable, same reasoning as `fetchSleepStatus`. Defaults to the
    /// real `POST /sleep/cancel` call.
    private let requestCancel: () async throws -> SleepCancelResponse

    /// Injectable, same reasoning as `fetchSleepStatus`. Defaults to the
    /// real `GET /sleep/history` call.
    private let fetchHistory: () async throws -> [SleepHistoryEntry]

    /// Injectable, same reasoning as `fetchSleepStatus`. Defaults to the
    /// real `GET /sleep/history/{commit}` call.
    private let fetchDetail: (String) async throws -> SleepCycleDetail

    /// Injectable, same reasoning as `fetchSleepStatus`. Defaults to the
    /// real `GET /sleep/engine` call (R-A7).
    private let fetchEngine: () async throws -> SleepEngineResponse

    /// Injectable, same reasoning as `fetchSleepStatus` (Track Z Z-P18) — the
    /// lamp's toggle needs the write's outcome tested without a network.
    /// Defaults to the real `PUT /sleep/schedule` call.
    private let putSchedule: (ScheduleConfig) async throws -> ScheduleConfig

    /// Injectable, same reasoning as `fetchSleepStatus`: `load()` (which the poll loop's close-out awaits before
    /// `onCycleCompleted`) was the last path in this view model that always reached the live backend, so a unit
    /// test's timing depended on how long the running bank took to list its episodes. Defaults to the real
    /// `GET /sleep/episodes?processed=false` (with the held ETag) and `GET /sleep/schedule` calls.
    private let fetchEpisodes: (String?) async throws -> Conditional<[EpisodeQueueItem]>
    private let fetchSchedule: () async throws -> ScheduleConfig

    /// True from the moment `cancel()` is called until the poll loop
    /// observes the cycle has actually stopped (whether because of the
    /// cancel or otherwise) — cooperative cancellation means the backend
    /// doesn't flip to idle the instant the request lands, so this is what
    /// drives the button's "Cancelling…" state in between.
    var cancelRequested = false

    // MARK: Sleep page v5 (G163; rulings 13, 15, 16)

    /// Reading options (`GET /sleep/run-options`); `nil` until loaded — the page then says the status's batch size.
    var runOptions: SleepRunOptions?
    /// Whether the last options write failed (the sheet says so in words, and snaps back).
    var runOptionsWriteFailed = false
    /// What's waiting, one row per conversation with where it stands (`GET /sleep/queue`). Refetched when the run's
    /// counts move (`queueKey`), never per tick (M3).
    var queue: SleepQueueResponse?
    /// A run's whole detail by run id (`GET /sleep/runs/{id}`) — in memory only, emptied on a bank switch
    /// (`bankChanged()`). Each entry remembers the freshness key it was fetched under (`runDetailKeys`): a run that
    /// was still reading or paused is refetched once its counts, its pause or its end move.
    var runDetails: [String: SleepRunDetail] = [:]
    private var runDetailKeys: [String: String] = [:]
    /// Which Past nights run group is open, if any.
    var expandedRun: String?
    /// Every door that is not the Sleep page routes here while a run is paused (the app sets it: switch to the
    /// Sleep tab and bring the window forward). Only the Sleep page's Continue resumes a paused run.
    var onPausedDoor: (@MainActor () -> Void)?

    private let requestEnd: () async throws -> SleepEndRunResponse
    private let requestRetry: ([String]?) async throws -> SleepTriggerResponse
    private let fetchRunOptions: () async throws -> SleepRunOptions
    private let putRunOptions: (SleepRunOptionsChange) async throws -> SleepRunOptions
    private let fetchQueue: () async throws -> SleepQueueResponse
    private let fetchRun: (String) async throws -> SleepRunDetail
    private let putCorrectionRestore: (String) async throws -> Void
    /// G104 slice 3 (T4): pages whose Restore is in flight, and the ones whose last try failed (the Corrections section
    /// says so in words; a page already restored elsewhere is no failure — the refetch shows it restored).
    private(set) var restoringPages: Set<String> = []
    private(set) var restoreFailedPages: Set<String> = []

    /// The run card's dropdown (owner 2026-10-26): what each consolidation read and wrote, by key, with the ETag it was
    /// read under — in memory only, revalidated on each open (a 304 keeps it), emptied on a bank switch.
    /// Past sleeps' year and its opened days (owner 2026-12-22).
    let year = SleepYearModel()
    private(set) var consolidated: [SleepConsolidatedKey: SleepConsolidated] = [:]
    private(set) var consolidatedFailed: Set<SleepConsolidatedKey> = []
    private var consolidatedETags: [SleepConsolidatedKey: String] = [:]
    /// What each opened page chip loaded (`pageChange`), with the items tag the card held then: a finished run's
    /// commits never change, but a live or paused run's do, and so does its tag.
    private struct PageChangeKey: Hashable { let key: SleepConsolidatedKey; let page: String }
    private var pageChanges: [PageChangeKey: (etag: String?, change: SleepPageChange)] = [:]
    private let fetchPageChange: (SleepConsolidatedKey, String) async throws -> SleepPageChange
    private let fetchConsolidated: (SleepConsolidatedKey, String?) async throws -> Conditional<SleepConsolidated>

    /// G212 — the machines under the room (`GET /devices/status`), polled while the Sleep page shows. Machine-global
    /// (the devices are this server's, not a bank's), so a bank switch keeps them; not a Store domain, in memory only.
    /// Fetched here so no file under Views/Sleep reaches `APIClient` itself (R-Z10, `RoomFeedTests`).
    private(set) var machines: [MachineStatus] = []
    private let fetchMachines: () async throws -> MachineStatusList
    private let postUpdate: (String) async throws -> Void
    /// The sentence of the last refused or failed press of Update, by device id, shown in that machine's detail until
    /// its next press.
    private(set) var updateProblems: [String: String] = [:]
    /// Devices a press was just sent for, until a poll shows the press open (so the button reads "Updating…" at once).
    private(set) var updatePressed: Set<String> = []
    /// 2026-11-30 — the detail's setup panel and keys, per machine. Every call goes through these closures so no file
    /// under Views/Sleep reaches `APIClient`; a key is sent once and never kept here.
    struct MachineOps {
        var checkSetup: (String?) async throws -> MachineSetup?
        var putKey: (String, String, Bool, String?) async throws -> Void
        var deleteKey: (String, String) async throws -> Void
        var keyProviders: () async throws -> [MachineKeyProvider]
        var keysManaged: () async throws -> Bool
        var setKeysManaged: (Bool) async throws -> Bool

        static let live = MachineOps(
            checkSetup: { try await APIClient.shared.requestSetupCheck(device: $0) },
            putKey: { try await APIClient.shared.putDeviceKey(id: $0, provider: $1, from: $2, key: $3) },
            deleteKey: { try await APIClient.shared.deleteDeviceKey(id: $0, provider: $1) },
            keyProviders: { try await APIClient.shared.fetchKeyProviders() },
            keysManaged: { try await APIClient.shared.fetchKeysManaged() },
            setKeysManaged: { try await APIClient.shared.setKeysManaged($0) })
    }
    private let ops: MachineOps
    /// Machines (by id; "server" for this server's row) with a Check again press in flight.
    private(set) var setupChecking: Set<String> = []
    /// A refusal's sentence, as it came, by machine id (setup check) or "id|provider" (a key change).
    private(set) var setupProblems: [String: String] = [:]
    private(set) var keyProblems: [String: String] = [:]
    /// "id|provider" with a key request in flight.
    private(set) var keysBusy: Set<String> = []
    /// The providers Plans & keys lists (for the picker), loaded once the first time a detail asks.
    private(set) var keyProviders: [MachineKeyProvider] = []
    /// This computer's "main may manage my keys" (nil until read); the switch is on a copy's own detail only.
    private(set) var keysManaged: Bool?
    private(set) var keysManagedProblem: String?
    /// G132 phase 2 — the memory's home: who runs consolidation, and moving it (`HomeStripModel`).
    let homeStrip: HomeStripModel

    init(
        store: Store,
        fetchSleepStatus: @escaping () async throws -> SleepStatusResponse = {
            try await APIClient.shared.fetchSleepStatus()
        },
        requestCancel: @escaping () async throws -> SleepCancelResponse = {
            try await APIClient.shared.cancelSleep()
        },
        fetchHistory: @escaping () async throws -> [SleepHistoryEntry] = {
            try await APIClient.shared.fetchSleepHistory(limit: 15)
        },
        fetchDetail: @escaping (String) async throws -> SleepCycleDetail = {
            try await APIClient.shared.fetchSleepCycleDetail($0)
        },
        fetchEngine: @escaping () async throws -> SleepEngineResponse = {
            try await APIClient.shared.fetchSleepEngine()
        },
        putSchedule: @escaping (ScheduleConfig) async throws -> ScheduleConfig = {
            try await APIClient.shared.updateSchedule($0)
        },
        requestEnd: @escaping () async throws -> SleepEndRunResponse = {
            try await APIClient.shared.endSleepRun()
        },
        requestRetry: @escaping ([String]?) async throws -> SleepTriggerResponse = {
            try await APIClient.shared.retryParked(ids: $0)
        },
        fetchRunOptions: @escaping () async throws -> SleepRunOptions = {
            try await APIClient.shared.fetchRunOptions()
        },
        putRunOptions: @escaping (SleepRunOptionsChange) async throws -> SleepRunOptions = {
            try await APIClient.shared.updateRunOptions($0)
        },
        fetchQueue: @escaping () async throws -> SleepQueueResponse = {
            try await APIClient.shared.fetchSleepQueue(limit: 200)
        },
        fetchRun: @escaping (String) async throws -> SleepRunDetail = {
            try await APIClient.shared.fetchSleepRun($0)
        },
        restoreCorrection: @escaping (String) async throws -> Void = {
            try await APIClient.shared.restoreCorrectedPage($0)
        },
        fetchEpisodes: @escaping (String?) async throws -> Conditional<[EpisodeQueueItem]> = {
            try await APIClient.shared.fetchEpisodeQueue(etag: $0)
        },
        fetchSchedule: @escaping () async throws -> ScheduleConfig = {
            try await APIClient.shared.fetchSchedule()
        },
        fetchMachines: @escaping () async throws -> MachineStatusList = {
            try await APIClient.shared.fetchMachineStatus()
        },
        fetchConsolidated: @escaping (SleepConsolidatedKey, String?) async throws -> Conditional<SleepConsolidated> = {
            try await APIClient.shared.fetchSleepConsolidated($0, etag: $1)
        },
        fetchPageChange: @escaping (SleepConsolidatedKey, String) async throws -> SleepPageChange = {
            try await APIClient.shared.fetchSleepPageChange($0, page: $1)
        },
        homeStrip: HomeStripModel? = nil,
        postUpdate: @escaping (String) async throws -> Void = { try await APIClient.shared.requestDeviceUpdate(id: $0) },
        machineOps: MachineOps = .live
    ) {
        self.ops = machineOps
        self.postUpdate = postUpdate
        self.homeStrip = homeStrip ?? HomeStripModel()
        self.fetchConsolidated = fetchConsolidated
        self.fetchPageChange = fetchPageChange
        self.fetchMachines = fetchMachines
        self.fetchEpisodes = fetchEpisodes
        self.fetchSchedule = fetchSchedule
        self.requestEnd = requestEnd
        self.requestRetry = requestRetry
        self.fetchRunOptions = fetchRunOptions
        self.putRunOptions = putRunOptions
        self.fetchQueue = fetchQueue
        self.fetchRun = fetchRun
        self.putCorrectionRestore = restoreCorrection
        self.store = store
        self.fetchSleepStatus = fetchSleepStatus
        self.requestCancel = requestCancel
        self.fetchHistory = fetchHistory
        self.fetchDetail = fetchDetail
        self.fetchEngine = fetchEngine
        self.putSchedule = putSchedule
    }

    /// `/sleep/status` isn't a Store domain, so this mirrors the Store's
    /// `.status` loading state as the closest available signal (both come
    /// from the same "how healthy is my view of Sleep" question).
    var isLoading: Bool { store.status.isEmpty && store.status.isRefreshing }

    var isRunning: Bool { status?.status == "running" }

    /// Review fix L2: `cancelRequested` (above) is this CLIENT's own tap —
    /// instant feedback with no network round-trip, but blind to a cancel
    /// requested by another client, or one already in flight before this
    /// app instance started or reconnected. `status?.cancelRequested` is
    /// the server's own authoritative flag. ORing them means whichever one
    /// knows first wins — never stuck disagreeing with the server the way
    /// reading only the local flag could.
    var isCancelling: Bool { cancelRequested || (status?.cancelRequested ?? false) }

    var progressFraction: Double {
        guard let s = status, s.totalStages > 0 else { return 0 }
        return min(1.0, Double(s.stage) / Double(s.totalStages))
    }

    var lastError: String? { status?.error }

    /// The waiting rows. Still filtered: an older backend ignores `processed=false` and sends every episode.
    var queuedEpisodes: [EpisodeQueueItem] {
        episodes.filter { !$0.processed }
    }

    /// Load everything the Sleep dashboard needs: current status, the
    /// episodes still waiting, and the persisted schedule.
    ///
    /// If the Store's own `/status` snapshot already shows a cycle running
    /// (pushed over SSE, or hydrated from disk), start polling immediately
    /// rather than waiting on this function's own `/sleep/status` round-trip
    /// — a scheduled run that started while the app was closed becomes live
    /// the instant this view appears, not one network round-trip later.
    /// Ruling 97 (owner 2026-12-03, "also in sleep queue"): the person's Delete of conversations in Sleep's lists,
    /// after the shared confirm. The rows leave at once; their words leave the memory and a waiting one is never read. A
    /// refusal puts the rows back and rethrows, so the sheet can say why. Ruling 98: `forget` is the second choice,
    /// and the deletion is one entry in Recently Deleted.
    func deleteEpisodes(_ ids: [String], forget: Bool) async throws {
        guard !ids.isEmpty else { return }
        let before = episodes
        episodes.removeAll { ids.contains($0.id) }
        do {
            try await APIClient.shared.deleteConversations(episodes: ids, forget: forget)
            await load()
        } catch {
            episodes = before
            await load()
            throw error
        }
    }

    func load() async {
        loadToken &+= 1
        let token = loadToken

        errorMessage = nil
        // Never re-arm the poll loop while one is already alive: `hasSeenRunning`
        // and the running→idle edge live only inside that loop's own task, and
        // starting a second one here would race it (and could re-fire
        // `onCycleCompleted` off a fresh, reset `hasSeenRunning`).
        followRunIfRunning()

        async let statusTask = fetchSleepStatus()
        async let episodesTask = fetchEpisodes(episodesETag)
        async let scheduleTask = fetchSchedule()
        // `loadHistory()` does its own guarding against `loadToken` (reading,
        // never bumping, it — only `load()` mints a new generation) rather
        // than being raced through a fourth do/catch here, so it can also be
        // called on its own later (a history-only refresh) with the exact
        // same staleness protection.
        async let historyTask: Void = loadHistory()
        // The fifth fetch (R-A7). Raced alongside the others and guarded by
        // the same `loadToken`, but its failure is SILENT: an absent engine
        // preview costs the page's fallback engine source (R-HS12), not the page its
        // function, and `errorMessage` drives a visible error banner reserved
        // for failures the reader can act on.
        async let engineTask = fetchEngine()
        // Sleep page v5 — silent like the engine: the page falls back to the status's batch size.
        async let optionsTask = fetchRunOptions()

        // Each result is guarded individually rather than once at the end —
        // the fetches race independently, and a newer `load()` call can
        // start (and even finish) while any one of them is still in flight.
        // Without the per-assignment check, a call that lost the race on
        // `status` could still win on `episodes` (or vice versa), stitching
        // together a queue view that never existed on the server at any one
        // moment.
        do {
            let s = try await statusTask
            if token == loadToken { status = s }
        } catch {
            if token == loadToken { errorMessage = "Status: \(error.localizedDescription)" }
        }
        do {
            let e = try await episodesTask
            if token == loadToken, let rows = e.value {
                episodes = rows
                episodesETag = e.etag
            }
        } catch {
            if token == loadToken { errorMessage = "Episodes: \(error.localizedDescription)" }
        }
        do {
            let sc = try await scheduleTask
            if token == loadToken { schedule = sc; scheduleLoaded = true }
        } catch {
            if token == loadToken { errorMessage = "Schedule: \(error.localizedDescription)" }
        }
        await historyTask
        if let engine = try? await engineTask, token == loadToken {
            enginePreview = engine.preview
        }
        if let options = try? await optionsTask, token == loadToken {
            runOptions = options
        }

        // A superseded call must not make poll-loop decisions either — the
        // newer call (or one still in flight) owns that now.
        guard token == loadToken else { return }

        // If a cycle is already running (e.g. started by the daily cron
        // before the user opened the page), attach to it — but only if
        // nothing is polling yet (see the guard above).
        if pollTask == nil, isRunning {
            startPolling()
        }
    }

    /// Reload the consolidation history list (G125 R4) — called from
    /// `load()`'s fourth `async let`, and safe to call again on its own (a
    /// history-only refresh). Reads, never bumps, `loadToken`: only `load()`
    /// mints a new generation, so a call here rides whatever generation is
    /// already current and drops its own result if a newer `load()` lands
    /// first — same protection the three original fetches get, applied
    /// without a fifth counter.
    func loadHistory() async {
        let token = loadToken
        do {
            let h = try await fetchHistory()
            if token == loadToken { history = h; historyLoaded = true; historyFailed = false }
        } catch {
            // A fetch cancelled with its task (Home's `.task(id:)` restarting, a view leaving) is not a failure:
            // whatever cancelled it starts the next one.
            if error is CancellationError || (error as? URLError)?.code == .cancelled { return }
            if token == loadToken {
                historyFailed = true
                errorMessage = "History: \(error.localizedDescription)"
            }
        }
    }

    /// Home's arrival (and its last read moving): the whole load while the status or the schedule has not landed —
    /// Getting started's schedule question waits on the real schedule (R-IB20) — else the history alone. Home's Last
    /// read reads `history` without the Sleep page ever being opened.
    func refreshForHome() async {
        if status == nil || !scheduleLoaded { await load() } else { await loadHistory() }
    }

    /// Fetch one cycle's detail and cache it by commit hash (G125 R12) — a
    /// second click on an already-expanded history row is a dictionary hit,
    /// never a second network round trip. Guarded the same way as
    /// `loadHistory()`: a bank switch that starts a fresh `load()` while
    /// this fetch is still in flight must not paint another bank's cycle
    /// into the detail the user is now looking at.
    func loadDetail(_ commit: String) async {
        if details[commit] != nil { return }
        let token = loadToken
        do {
            let d = try await fetchDetail(commit)
            if token == loadToken { details[commit] = d }
        } catch {
            if token == loadToken { errorMessage = "History: \(error.localizedDescription)" }
        }
    }

    /// Start a cycle. `TriggerSleep` (§5.4) flips the Store's sleep status to
    /// `running` before the POST goes out, so the dashboard and the menu-bar
    /// bookworm react on the click; a failure restores the previous status and
    /// the Store's toast explains why.
    func triggerManually() async {
        errorMessage = nil
        // Sleep page v5 — the one choke point every door goes through (M8): while a run is paused, no door starts a
        // fresh one (which would clear the pause). It routes to the Sleep page, where Continue lives.
        if isPaused {
            onPausedDoor?()
            return
        }
        if await store.perform(TriggerSleep()) {
            startPolling()
        } else {
            errorMessage = store.toast
        }
    }

    /// Request cooperative cancellation of the running cycle. Does not touch
    /// `status` locally — the cycle keeps running until it reaches its next
    /// safe point, and the already-armed poll loop (a cycle must be running
    /// for `isRunning` to gate this call) is what observes and reports the
    /// eventual running -> idle edge, exactly like a normal completion.
    func cancel() async {
        // `isCancelling`, not the bare local flag: a cancel already known to
        // the server (another client, or one already in flight before this
        // instance connected) must also short-circuit a redundant POST —
        // the request is idempotent server-side, but there is nothing to gain
        // from sending it again.
        // A run that only makes room for an update takes a Pause too (G294): it then stays paused, at once.
        let waitsForUpdate = !isRunning && pausedRun?.goesOnAfterUpdate == true
        guard isRunning || waitsForUpdate, !isCancelling else { return }
        cancelRequested = true
        do {
            _ = try await requestCancel()
            if waitsForUpdate {
                cancelRequested = false
                if let next = try? await fetchSleepStatus() { status = next }
            }
        } catch {
            // The request itself failed (network blip) — nothing was
            // actually cancelled, so un-arm the button rather than leaving
            // it stuck on "Cancelling…" for a request that never landed.
            cancelRequested = false
            errorMessage = "Cancel: \(error.localizedDescription)"
        }
    }

    // MARK: Sleep page v5 — Pause, Continue, End this run, Retry, Reading options

    /// Whether a run is paused: the live SSE block when the backend sends one (a `nil` there means none), else the
    /// last `GET /sleep/status`. A paused run is `idle` and holds nothing.
    var isPaused: Bool {
        if let event = store.sleepEvent, event.pausedKnown { return event.paused != nil }
        return status?.paused != nil
    }

    /// The paused run's whole record, from `GET /sleep/status` — `nil` whenever `isPaused` is false.
    var pausedRun: SleepPausedRun? { isPaused ? status?.paused : nil }

    /// What a Consolidate would read now (M7): the live count, else the status's, else the Store's queue.
    var readableCount: Int? {
        store.sleepEvent?.readableCount ?? status?.debt.readableCount
            ?? status.map { $0.debt.readable } ?? store.status.value?.episodes.unprocessed
    }

    /// How often a run saves: the reading options, else the status's configured batch size.
    var batchSize: Int {
        if let size = runOptions?.batchSize, size > 0 { return size }
        if let size = status?.batchSize, size > 0 { return size }
        return 25
    }

    /// The batch size only when something measured it — the doors say no number rather than the page's fallback.
    var knownBatchSize: Int? {
        if let size = runOptions?.batchSize, size > 0 { return size }
        if let size = status?.batchSize, size > 0 { return size }
        return nil
    }

    /// What every door but the Sleep page needs to say (the menu bar's item and header, the intake caption). A pause
    /// whose record has not loaded yet is still a pause, with no counts (never "0 of 0").
    var door: SleepDoor {
        let counts = pausedRun.map { (filed: $0.filed, frozen: $0.frozen) }
        return SleepDoor(paused: counts, readable: readableCount, batchSize: knownBatchSize, running: isRunning,
                         pausedCountsUnknown: isPaused && counts == nil)
    }

    /// The Sleep page's Pause: the cooperative cancel, which the server now records as a paused run (reason `user`).
    func pause() async { await cancel() }

    /// The Sleep page's Continue — the ONLY caller of `TriggerSleep(continueRun: true)` (`SleepV5DoorsTests`).
    func continueRun() async {
        errorMessage = nil
        if await store.perform(TriggerSleep(continueRun: true)) {
            startPolling()
        } else {
            errorMessage = store.toast
        }
    }

    /// End this run: forget the pause. Nothing waiting changes; Consolidate now starts a new run.
    func endRun() async {
        errorMessage = nil
        do {
            _ = try await requestEnd()
            await refreshStatus()
        } catch {
            errorMessage = Copy.SleepV5.endRunFailed
        }
    }

    /// Retry parked conversations (all when `ids` is `nil`) in a run of their own.
    func retryParked(ids: [String]? = nil) async {
        errorMessage = nil
        do {
            let answer = try await requestRetry(ids)
            if answer.status == "started" { startPolling() } else { await refreshStatus() }
        } catch {
            errorMessage = Copy.SleepV5.retryFailed
        }
    }

    /// A run this app did not start (the schedule, an agent, the CLI) is followed like one it did: when the Store says
    /// a cycle is running and no poll loop is alive, start one. The page calls it whenever the Store's Sleep status
    /// changes, so a page that was already open shows the run's progress as it moves, not only at each batch's
    /// commit. Never a second loop (the guard `load()` always had).
    func followRunIfRunning() {
        if pollTask == nil, store.status.value?.sleep.status == "running" { startPolling() }
    }

    /// One `GET /sleep/status`, off the poll loop — a pause appeared, was armed or was cleared with no status change.
    func refreshStatus() async {
        if let next = try? await fetchSleepStatus() { status = next }
    }

    func loadRunOptions() async {
        if let options = try? await fetchRunOptions() { runOptions = options }
    }

    /// Writes one reading option and says whether it landed; a failure keeps what the server still has.
    @discardableResult
    func updateRunOptions(_ change: SleepRunOptionsChange) async -> Bool {
        runOptionsWriteFailed = false
        let origin = BankScope.origin ?? store.bank   // G183(d): the reading options are per bank
        do {
            runOptions = try await BankScope.bound(to: origin) { try await putRunOptions(change) }
            return true
        } catch {
            runOptionsWriteFailed = true
            return false
        }
    }

    func loadQueue() async {
        if let next = try? await fetchQueue() { queue = next }
    }

    /// One poll of the machines strip; a failed poll keeps the last answer (never blank).
    /// `clearingProblem: false` on G229's 5 s poll while a machine syncs: a refused move's sentence stays its usual
    /// half-minute, never gone in five seconds.
    func loadMachines(clearingProblem: Bool = true) async {
        if let list = try? await fetchMachines() {
            machines = list.devices
            // A press the poll now shows open (or whose machine is no longer behind) is the backend's to say.
            updatePressed = updatePressed.filter { id in
                guard let row = machines.first(where: { $0.id == id }) else { return false }
                return row.updateRequestedAt == nil && row.updateState == .behind
            }
        }
        await homeStrip.load(clearingProblem: clearingProblem)   // the slow poll: a refusal's sentence goes once it answers
    }

    /// One press of Update on a computer that is behind: the backend keeps the press and the computer starts its own
    /// updater at its next check-in. A refusal's sentence (`detail`) is shown as it came.
    func requestUpdate(_ machine: MachineStatus) async {
        guard let id = machine.deviceId, !updatePressed.contains(id) else { return }
        updateProblems[id] = nil
        do {
            try await postUpdate(id)
            updatePressed.insert(id)
        } catch {
            if case APIError.httpError(_, let raw) = error, let detail = MemoryCopyModel.detail(raw) {
                updateProblems[id] = detail
            } else {
                updateProblems[id] = Copy.Machines.updateFailed
            }
        }
        await loadMachines(clearingProblem: false)
    }

    private static func sentence(_ error: Error, fallback: String) -> String {
        if case APIError.httpError(_, let raw) = error, let detail = MemoryCopyModel.detail(raw) { return detail }
        return fallback
    }

    /// One press of Check again. The server's own row (`nil` device) answers its list at once and replaces it; a
    /// computer's press is kept by the backend as a time (its row's `setup.checkRequestedAt`) and the poll shows it.
    func checkSetup(_ machine: MachineStatus) async {
        let key = machine.id
        guard !setupChecking.contains(key) else { return }
        setupProblems[key] = nil
        setupChecking.insert(key)
        defer { setupChecking.remove(key) }
        do {
            if let setup = try await ops.checkSetup(machine.deviceId),
               let at = machines.firstIndex(where: { $0.id == key }) {
                machines[at].setup = setup
            }
        } catch {
            setupProblems[key] = Self.sentence(error, fallback: Copy.Machines.checkFailed)
        }
        if machine.deviceId != nil { await loadMachines(clearingProblem: false) }
    }

    /// Give a computer a key: the main machine's own (`useMain`) or another one pasted (`key`, sent once, never stored
    /// or logged here). A refusal's sentence is shown as it came; the row's own `waiting` says the rest.
    func setKey(_ machine: MachineStatus, provider: String, useMain: Bool, key: String? = nil) async {
        guard let id = machine.deviceId else { return }
        let slot = "\(id)|\(provider)"
        guard !keysBusy.contains(slot) else { return }
        keyProblems[slot] = nil
        keysBusy.insert(slot)
        defer { keysBusy.remove(slot) }
        do { try await ops.putKey(id, provider, useMain, key) }
        catch { keyProblems[slot] = Self.sentence(error, fallback: Copy.Machines.keyChangeFailed) }
        await loadMachines(clearingProblem: false)
    }

    func removeKey(_ machine: MachineStatus, provider: String) async {
        guard let id = machine.deviceId else { return }
        let slot = "\(id)|\(provider)"
        guard !keysBusy.contains(slot) else { return }
        keyProblems[slot] = nil
        keysBusy.insert(slot)
        defer { keysBusy.remove(slot) }
        do { try await ops.deleteKey(id, provider) }
        catch { keyProblems[slot] = Self.sentence(error, fallback: Copy.Machines.keyChangeFailed) }
        await loadMachines(clearingProblem: false)
    }

    /// The picker's providers, read once.
    func loadKeyProviders() async {
        guard keyProviders.isEmpty, let list = try? await ops.keyProviders() else { return }
        keyProviders = list
    }

    func loadKeysManaged() async {
        if let on = try? await ops.keysManaged() { keysManaged = on }
    }

    func setKeysManaged(_ on: Bool) async {
        keysManagedProblem = nil
        do { keysManaged = try await ops.setKeysManaged(on) }
        catch { keysManagedProblem = Self.sentence(error, fallback: Copy.Machines.keysManagedFailed) }
        await loadMachines(clearingProblem: false)
    }

    /// A run's detail, cached by id and freshness key: a second open under the same key is a dictionary hit; a
    /// run whose `filed`, batches, pause or end moved since (`freshness` differs) is fetched again. A finished run
    /// never moves again, so Past nights passes no key and keeps whatever a finished fetch stored.
    func loadRunDetail(_ id: String, freshness: String? = nil) async {
        if let cached = runDetails[id] {
            if let freshness {
                if runDetailKeys[id] == freshness { return }
            } else if cached.state == "finished" || runDetailKeys[id] == nil {
                return
            }
        }
        let token = loadToken
        if let detail = try? await fetchRun(id), token == loadToken {
            runDetails[id] = detail
            runDetailKeys[id] = freshness
        }
    }

    /// Put back a page a correction archived (`POST /entities/{id}/restore-correction`), then read the run again so its
    /// Corrections section shows the page restored. A refusal (already restored, or archived by decay) is not an error
    /// worth a sentence: the refetch is the truth. Only a failure to reach the server is remembered.
    func restoreCorrectedPage(_ page: String, inRun runId: String) async {
        guard !restoringPages.contains(page) else { return }
        restoringPages.insert(page)
        restoreFailedPages.remove(page)
        defer { restoringPages.remove(page) }
        let token = loadToken
        do {
            try await putCorrectionRestore(page)
        } catch APIError.httpError(let code, _) where code == 404 || code == 409 {
            // Already put back, or never archived by a correction: nothing to do but show the truth.
        } catch {
            if token == loadToken { restoreFailedPages.insert(page) }
            return
        }
        guard token == loadToken else { return }
        if let detail = try? await fetchRun(runId), token == loadToken { runDetails[runId] = detail }
    }

    /// A card's items, revalidated with the ETag held for that key: a 304 keeps the copy, a failure keeps it too and
    /// is remembered only while there is no copy to show (the dropdown then says so in words).
    func loadConsolidated(_ key: SleepConsolidatedKey) async {
        let token = loadToken
        do {
            let answer = try await fetchConsolidated(key, consolidatedETags[key])
            guard token == loadToken else { return }
            if let value = answer.value { consolidated[key] = value }
            if let etag = answer.etag { consolidatedETags[key] = etag }
            consolidatedFailed.remove(key)
        } catch {
            guard token == loadToken else { return }
            if consolidated[key] == nil { consolidatedFailed.insert(key) }
        }
    }

    /// What a consolidation changed on one page (a click on its chip on a Past sleeps card), ready to draw: why, its
    /// facts, its text in blocks. A commit is immutable, so a finished run's answer is kept for the session and a
    /// reopened chip never asks again — but a run still reading or paused gains commits, and its items tag moves with
    /// each one: an answer is kept only while the card's own tag is the one it was read under, so a chip never shows
    /// a batch the card above has moved past. A bank switch drops them with the rest.
    func pageChange(_ key: SleepConsolidatedKey, page: String) async throws -> SleepPageChange {
        let held = PageChangeKey(key: key, page: page)
        let tag = consolidatedETags[key]
        if let kept = pageChanges[held], kept.etag == tag { return kept.change }
        let token = loadToken
        let change = try await fetchPageChange(key, page)
        if token == loadToken { pageChanges[held] = (tag, change) }
        return change
    }

    /// The freshness key a live or paused run's detail is fetched under (`loadRunDetail`): whatever moves when the
    /// run's numbers do. Pure, so `SleepV5DetailsTests` holds it.
    nonisolated static func runDetailFreshness(drain: SleepDrainInfo?, paused: SleepPausedRun?) -> String {
        let d = drain.map { "\($0.id)|\($0.filed)|\($0.committedBatches ?? $0.batches)|\($0.active)|\($0.finished)" } ?? "-"
        let p = paused.map { "\($0.runId)|\($0.reason)|\($0.filed)|\($0.pausedAt ?? "")" } ?? "-"
        return d + "#" + p
    }

    /// A bank switch: every per-bank thing this app-level VM holds belongs to the old bank (a queue holds its
    /// conversation titles, a run's detail its pages), so it is emptied, then the new bank's status and reading
    /// options are read. Bumping `loadToken` drops any fetch still in flight for the old bank.
    func bankChanged() async {
        loadToken &+= 1
        // The waiting rows (and their tag) belong to the bank they were read in.
        episodes = []
        episodesETag = nil
        runDetails = [:]
        runDetailKeys = [:]
        year.reset()
        consolidated = [:]
        consolidatedETags = [:]
        consolidatedFailed = []
        pageChanges = [:]
        queue = nil
        expandedRun = nil
        details = [:]
        expanded = nil
        runOptions = nil
        status = nil
        // The history belongs to the bank it was read in, and the bump above drops any fetch still in flight — so
        // read the new bank's here, or Home's Last read would wait on a fetch that will never land (or show the old
        // bank's read) until the Sleep page is opened.
        history = []
        historyLoaded = false
        historyFailed = false
        await refreshStatus()
        await loadHistory()
        await loadRunOptions()
    }

    /// Writes the schedule and says whether it landed (Track Z Z-P18): the Sleep
    /// lamp's toggle snaps back with a caption on `false`. Settings and
    /// onboarding ignore the result, as before. A failure leaves `schedule`
    /// at what the backend still has.
    /// `Store.bankTask` for a view that holds this view model but not the Store.
    @discardableResult
    func bankTask(_ work: @escaping @MainActor () async -> Void) -> Task<Void, Never> { store.bankTask(work) }

    /// The lamp's two doors (the room's popover and the switch beside the schedule line) share this one state and this
    /// one write, so they cannot disagree: the value in flight (`nil` when none), a failed write's caption, and the click.
    var lampWriting: Bool?
    var lampWriteFailed = false
    @ObservationIgnored var lampSound = LampSound()

    /// The lamp is on as the page shows it: the value in flight if a write is out, else the schedule the backend has.
    var lampSwitchOn: Bool { lampWriting ?? ScheduleToggle.isOn(schedule) }

    /// Light or darken the lamp: the ONE rule (`ScheduleToggle`) through `updateSchedule`. On a failed write the
    /// schedule is still the backend's and the caption shows; the click plays only when the lamp really changed.
    @discardableResult
    func setLamp(_ on: Bool) -> Task<Void, Never>? {
        guard lampWriting == nil else { return nil }
        let was = ScheduleToggle.isOn(schedule)
        lampWriting = on
        lampWriteFailed = false
        return bankTask { [self] in
            let landed = await updateSchedule(ScheduleToggle.toggled(on: on, current: schedule))
            lampWriteFailed = !landed
            lampWriting = nil
            if landed, ScheduleToggle.isOn(schedule) != was {
                lampSound.click(on: ScheduleToggle.isOn(schedule), inDemo: DemoMode.isActive(store.banks.value))
            }
        }
    }

    @discardableResult
    func updateSchedule(_ new: ScheduleConfig) async -> Bool {
        // G183(d): the schedule is per bank — the write names the bank it was asked for in: an enclosing binding
        // (`Store.bankTask`, captured at the person's action) wins over the bank on screen when this runs.
        let origin = BankScope.origin ?? store.bank
        do {
            schedule = try await BankScope.bound(to: origin) { try await putSchedule(new) }
            scheduleLoaded = true
            return true
        } catch {
            errorMessage = error.localizedDescription
            return false
        }
    }

    /// Single source of truth for sleep polling. Old TopBarControls had its
    /// own while-loop + local @State; that's gone. Anywhere that wants to
    /// know "is a cycle running?" reads this view model.
    private func startPolling() {
        pollTask?.cancel()
        hasSeenRunning = false
        idleTicksSinceStart = 0
        // A brand-new cycle never carries over a stale "Cancelling…" from
        // whatever the button was showing for the previous one.
        cancelRequested = false
        pollGeneration += 1
        let generation = pollGeneration
        pollTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))
                guard let self else { return }
                do {
                    let next = try await self.fetchSleepStatus()
                    self.status = next
                    // Feed live sleep progress to the menu-bar bookworm so its
                    // stage dots advance at the 1s poll cadence.
                    self.onStatusChanged?(next)
                    // The running→idle edge is decided ONLY from this loop's
                    // own fetch — never from `store.status`/`store.sleepEvent`.
                    // Right after `triggerManually()`, the Store can still be
                    // reporting the *previous* cycle's "idle" for up to one
                    // SSE round-trip; trusting it here would fire
                    // `onCycleCompleted` after a single "running" tick. The
                    // Store may only ever *start* a poll early (see `load()`),
                    // never stop one.
                    if next.status == "running" {
                        self.hasSeenRunning = true
                    } else if !self.hasSeenRunning {
                        self.idleTicksSinceStart += 1
                    }
                    // Sub-1s cycle: never seen running, but `idleTickBound`
                    // idle ticks have gone by since the trigger. Treat it as
                    // finished — the cycle did run and did change the graph.
                    let boundReached = !self.hasSeenRunning
                        && self.idleTicksSinceStart >= Self.idleTickBound
                    if (self.hasSeenRunning && next.status == "idle") || boundReached {
                        // The cycle actually stopped (cancelled or not) —
                        // clear the button's "Cancelling…" state now rather
                        // than waiting for the next `startPolling()`.
                        self.cancelRequested = false
                        // Refresh the queue once the cycle finishes so the
                        // UI shows the post-cycle state. `pollTask` is nilled
                        // *after* that call, not before: `load()` re-arms the
                        // poll when it sees no poll in flight, which would
                        // restart this loop (and, on the `boundReached` path,
                        // re-fire the hook every 5 ticks forever).
                        await self.load()
                        if self.pollGeneration == generation { self.pollTask = nil }
                        // Fire the post-cycle hook exactly once. We do not
                        // refresh the graph if the cycle ended in error
                        // (Sleep crashed mid-pipeline → markdown graph could
                        // be in a half-written state and we'd rather show
                        // the pre-cycle snapshot than a partial one). A
                        // warning-only completion still committed entities,
                        // so it counts as success for refresh purposes.
                        if (next.error ?? "").isEmpty {
                            await self.onCycleCompleted?()
                        }
                        return
                    }
                } catch {
                    // Transient poll errors are expected when the API is
                    // momentarily unreachable. Keep polling.
                    continue
                }
            }
        }
    }

}
