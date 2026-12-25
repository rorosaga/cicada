import Foundation

// Sleep page v5 (G163; TODO rulings 13, 15, 16): the wire mirrors of the run's own records —
// the paused run, the reading options, the per-conversation queue, a whole run's detail and the
// reserve line. Every field decodes leniently, the `SleepDrainSSE` pattern: an older backend, or
// one that adds a key, reads as no news and never fails the status it rides on. Ids, counts and
// enums only, plus the pause's plan or engine diagnosis.

/// The reserve line ("Leave room in my plan") and which plan windows it can hold. `enforced` is
/// `true` only for a window the engine reported, `false` for one it should have reported and did
/// not, `nil` before anything could tell — and the app says nothing rather than promise then.
struct SleepReserveWindow: Codable, Equatable, Hashable, Identifiable {
    var window: String
    var enforced: Bool?
    var reason: String?
    var id: String { window }

    init(window: String, enforced: Bool? = nil, reason: String? = nil) {
        self.window = window; self.enforced = enforced; self.reason = reason
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        window = (try? c.decode(String.self, forKey: .window)) ?? ""
        enforced = (try? c.decodeIfPresent(Bool.self, forKey: .enforced)) ?? nil
        reason = (try? c.decodeIfPresent(String.self, forKey: .reason)) ?? nil
    }
    enum CodingKeys: String, CodingKey { case window, enforced, reason }
}

/// The reserve on a run's `drain` block: the percentage the run snapshotted and its windows.
struct SleepReserveInfo: Codable, Equatable, Hashable {
    var pct: Int?
    var windows: [SleepReserveWindow]

    init(pct: Int? = nil, windows: [SleepReserveWindow] = []) { self.pct = pct; self.windows = windows }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        pct = (try? c.decodeIfPresent(Int.self, forKey: .pct)) ?? nil
        windows = ((try? c.decodeIfPresent([SleepReserveWindow].self, forKey: .windows)) ?? nil) ?? []
    }
    enum CodingKeys: String, CodingKey { case pct, windows }
}

/// `GET /sleep/engine`'s `reserve`: the line, its choices, whether it applies to the engine a run
/// you start would use (a plan), and which windows the last run could enforce.
struct SleepSpendStatus: Codable, Equatable, Hashable {
    var limitUsd: Double?
    var choices: [Int]
    var applies: Bool

    init(limitUsd: Double? = nil, choices: [Int] = [], applies: Bool = false) {
        self.limitUsd = limitUsd; self.choices = choices; self.applies = applies
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        limitUsd = (try? c.decodeIfPresent(Double.self, forKey: .limitUsd)) ?? nil
        choices = ((try? c.decodeIfPresent([Int].self, forKey: .choices)) ?? nil) ?? []
        applies = ((try? c.decodeIfPresent(Bool.self, forKey: .applies)) ?? nil) ?? false
    }
}

/// `GET /sleep/engine`'s `batchApi` (G237, the Labs switch *Half-price Sleep*): whether a run is charged on a Claude
/// API key (only then is the switch drawn), its state, and whether this computer's setup fixes it.
struct SleepBatchApiStatus: Codable, Equatable, Hashable {
    var available: Bool
    var on: Bool
    var locked: Bool

    init(available: Bool = false, on: Bool = false, locked: Bool = false) {
        self.available = available; self.on = on; self.locked = locked
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        available = ((try? c.decodeIfPresent(Bool.self, forKey: .available)) ?? nil) ?? false
        on = ((try? c.decodeIfPresent(Bool.self, forKey: .on)) ?? nil) ?? false
        locked = ((try? c.decodeIfPresent(Bool.self, forKey: .locked)) ?? nil) ?? false
    }
}

struct SleepReserveStatus: Codable, Equatable, Hashable {
    var pct: Int?
    var choices: [Int]
    var applies: Bool
    var windows: [SleepReserveWindow]

    init(pct: Int? = nil, choices: [Int] = [], applies: Bool = false, windows: [SleepReserveWindow] = []) {
        self.pct = pct; self.choices = choices; self.applies = applies; self.windows = windows
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        pct = (try? c.decodeIfPresent(Int.self, forKey: .pct)) ?? nil
        choices = ((try? c.decodeIfPresent([Int].self, forKey: .choices)) ?? nil) ?? []
        applies = ((try? c.decodeIfPresent(Bool.self, forKey: .applies)) ?? nil) ?? false
        windows = ((try? c.decodeIfPresent([SleepReserveWindow].self, forKey: .windows)) ?? nil) ?? []
    }
    enum CodingKeys: String, CodingKey { case pct, choices, applies, windows }
}

/// A run that stopped with conversations still waiting and can be continued. Paused is a fact
/// about a run, never a state of Sleep: `status` stays `idle`, nothing is held, and only the Sleep
/// page's Continue resumes it (every other door routes there). `reason`:
/// `user | plan_window | plan_weekly | reserve | overage | engine | restart | update`.
struct SleepPausedRun: Codable, Equatable {
    struct AutoContinue: Codable, Equatable {
        var armed: Bool
        var at: Int?
        var left: Int?
        var blocked: String?

        init(armed: Bool = false, at: Int? = nil, left: Int? = nil, blocked: String? = nil) {
            self.armed = armed; self.at = at; self.left = left; self.blocked = blocked
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            armed = ((try? c.decodeIfPresent(Bool.self, forKey: .armed)) ?? nil) ?? false
            at = (try? c.decodeIfPresent(Int.self, forKey: .at)) ?? nil
            left = (try? c.decodeIfPresent(Int.self, forKey: .left)) ?? nil
            blocked = (try? c.decodeIfPresent(String.self, forKey: .blocked)) ?? nil
        }
        enum CodingKeys: String, CodingKey { case armed, at, left, blocked }
    }

    /// Reason `update` only (G294): a run that stopped between two steps to let an update in. It goes on by itself, or
    /// `blocked` names why it could not (`sleep_update._why_not`).
    struct ForUpdate: Codable, Equatable {
        var goesOn: Bool
        var blocked: String?

        init(goesOn: Bool = false, blocked: String? = nil) { self.goesOn = goesOn; self.blocked = blocked }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            goesOn = ((try? c.decodeIfPresent(Bool.self, forKey: .goesOn)) ?? nil) ?? false
            blocked = (try? c.decodeIfPresent(String.self, forKey: .blocked)) ?? nil
        }
        enum CodingKeys: String, CodingKey { case goesOn, blocked }
    }

    var runId: String
    var startedBy: String
    var reason: String
    var update: ForUpdate? = nil
    /// `transient | needs_fix | offline`; older backends omit this and retain the fix guidance.
    var engineKind: String?
    /// For an `offline` pause, why (2026-11-03): `asleep | no_network | connection`.
    var offlineCause: String? = nil
    /// An offline pause (2026-11-30): whether the network is back now. `nil` from an older backend: then the page
    /// keeps saying "once it's online".
    var networkBack: Bool? = nil
    /// A scheduled run that goes on by itself within minutes (Caffeinate on, on power).
    var resumesByItself: Bool? = nil
    /// The pause's diagnosis: a plan's own sentence, or an engine interruption/fix.
    var sentence: String?
    /// The vendor's unix reset time — `nil` when none was given, never guessed.
    var resetsAt: Int?
    var limit: String?
    var filed: Int
    var frozen: Int
    var calls: Int
    var committedBatches: Int
    var pausedAt: String?
    var canContinue: Bool
    var engineLabel: String?
    var autoContinue: AutoContinue?

    /// The run is only making room for an update: nothing for the person to do.
    var goesOnAfterUpdate: Bool { reason == "update" && update?.goesOn == true }

    /// ROR-96 — the limit this run paused at has reset (ruling 15: a weekly limit still waits for the person's click,
    /// so the record outlives its limit). `false` without a vendor time: an absent reset is never guessed.
    func planIsBack(now: Date) -> Bool {
        guard ["plan_window", "plan_weekly", "overage", "reserve"].contains(reason), let resetsAt else { return false }
        return Date(timeIntervalSince1970: TimeInterval(resetsAt)) <= now
    }

    init(runId: String = "run", startedBy: String = "user", reason: String, sentence: String? = nil,
         resetsAt: Int? = nil, limit: String? = nil, filed: Int = 0, frozen: Int = 0, calls: Int = 0,
         committedBatches: Int = 0, pausedAt: String? = nil, canContinue: Bool = true,
         engineLabel: String? = nil, autoContinue: AutoContinue? = nil, engineKind: String? = nil) {
        self.runId = runId; self.startedBy = startedBy; self.reason = reason; self.sentence = sentence
        self.engineKind = engineKind
        self.resetsAt = resetsAt; self.limit = limit; self.filed = filed; self.frozen = frozen
        self.calls = calls; self.committedBatches = committedBatches; self.pausedAt = pausedAt
        self.canContinue = canContinue; self.engineLabel = engineLabel; self.autoContinue = autoContinue
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func int(_ key: CodingKeys) -> Int { ((try? c.decodeIfPresent(Int.self, forKey: key)) ?? nil) ?? 0 }
        func str(_ key: CodingKeys) -> String? { (try? c.decodeIfPresent(String.self, forKey: key)) ?? nil }
        runId = str(.runId) ?? ""
        startedBy = str(.startedBy) ?? "user"
        reason = str(.reason) ?? "user"
        engineKind = str(.engineKind)
        offlineCause = str(.offlineCause)
        networkBack = (try? c.decodeIfPresent(Bool.self, forKey: .networkBack)) ?? nil
        resumesByItself = (try? c.decodeIfPresent(Bool.self, forKey: .resumesByItself)) ?? nil
        update = (try? c.decodeIfPresent(ForUpdate.self, forKey: .update)) ?? nil
        sentence = str(.sentence)
        resetsAt = (try? c.decodeIfPresent(Int.self, forKey: .resetsAt)) ?? nil
        limit = str(.limit)
        filed = int(.filed); frozen = int(.frozen); calls = int(.calls); committedBatches = int(.committedBatches)
        pausedAt = str(.pausedAt)
        canContinue = ((try? c.decodeIfPresent(Bool.self, forKey: .canContinue)) ?? nil) ?? true
        engineLabel = str(.engineLabel)
        autoContinue = (try? c.decodeIfPresent(AutoContinue.self, forKey: .autoContinue)) ?? nil
    }

    enum CodingKeys: String, CodingKey {
        case runId, startedBy, reason, engineKind, sentence, resetsAt, limit, filed, frozen, calls, committedBatches
        case pausedAt, canContinue, engineLabel, autoContinue, offlineCause, networkBack, resumesByItself, update
    }
}

/// The compact paused block on the `sleep` SSE event: enough to know a pause appeared, was armed
/// or was cleared (the page then refetches `GET /sleep/status` for the whole record).
struct SleepPausedSSE: Codable, Equatable {
    var runId: String?
    var reason: String?
    var engineKind: String?
    var autoArmed: Bool
    var autoLeft: Int?

    init(runId: String? = nil, reason: String? = nil, autoArmed: Bool = false, autoLeft: Int? = nil,
         engineKind: String? = nil) {
        self.runId = runId; self.reason = reason; self.autoArmed = autoArmed; self.autoLeft = autoLeft
        self.engineKind = engineKind
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        runId = (try? c.decodeIfPresent(String.self, forKey: .runId)) ?? nil
        reason = (try? c.decodeIfPresent(String.self, forKey: .reason)) ?? nil
        engineKind = (try? c.decodeIfPresent(String.self, forKey: .engineKind)) ?? nil
        autoArmed = ((try? c.decodeIfPresent(Bool.self, forKey: .autoArmed)) ?? nil) ?? false
        autoLeft = (try? c.decodeIfPresent(Int.self, forKey: .autoLeft)) ?? nil
    }
    enum CodingKeys: String, CodingKey { case runId, reason, engineKind, autoArmed, autoLeft }
}

/// `GET/PUT /sleep/run-options` — how often progress is saved, the opt-in continue-after-reset
/// (TODO ruling 15, off) and the reserve (off). A run snapshots them when it starts. Not a Store
/// domain: no ETag, fetched when the page or the sheet needs it.
struct SleepRunOptions: Codable, Equatable {
    var batchSize: Int
    var batchSizeChoices: [Int]
    var continueAfterReset: Bool
    var reservePct: Int?
    var reserveChoices: [Int]
    /// TODO ruling 4b (owner, 2026-10-16; amended 2026-10-19): this machine lets scheduled runs use the person's plan.
    /// On by default; only the person's explicit off stops it.
    var scheduledUsePlan: Bool
    /// ROR-102: a run on a key stops at this figure; `nil` is the person's off.
    var spendLimitUsd: Double?
    /// G243: hold the Mac awake while Sleep reads, on power only. Off by default; an older server has no such field.
    var keepAwake: Bool

    init(batchSize: Int = 25, batchSizeChoices: [Int] = [10, 25, 50], continueAfterReset: Bool = false,
         reservePct: Int? = nil, reserveChoices: [Int] = [5, 10, 20, 30], scheduledUsePlan: Bool = true,
         spendLimitUsd: Double? = 5, keepAwake: Bool = false) {
        self.spendLimitUsd = spendLimitUsd
        self.keepAwake = keepAwake
        self.batchSize = batchSize; self.batchSizeChoices = batchSizeChoices
        self.continueAfterReset = continueAfterReset; self.reservePct = reservePct; self.reserveChoices = reserveChoices
        self.scheduledUsePlan = scheduledUsePlan
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        batchSize = ((try? c.decodeIfPresent(Int.self, forKey: .batchSize)) ?? nil) ?? 25
        batchSizeChoices = ((try? c.decodeIfPresent([Int].self, forKey: .batchSizeChoices)) ?? nil) ?? [10, 25, 50]
        continueAfterReset = ((try? c.decodeIfPresent(Bool.self, forKey: .continueAfterReset)) ?? nil) ?? false
        reservePct = (try? c.decodeIfPresent(Int.self, forKey: .reservePct)) ?? nil
        reserveChoices = ((try? c.decodeIfPresent([Int].self, forKey: .reserveChoices)) ?? nil) ?? []
        // An older server has no such switch: its scheduled runs never used a plan.
        scheduledUsePlan = ((try? c.decodeIfPresent(Bool.self, forKey: .scheduledUsePlan)) ?? nil) ?? false
        spendLimitUsd = (try? c.decodeIfPresent(Double.self, forKey: .spendLimitUsd)) ?? nil
        keepAwake = ((try? c.decodeIfPresent(Bool.self, forKey: .keepAwake)) ?? nil) ?? false
    }
    enum CodingKeys: String, CodingKey {
        case batchSize, batchSizeChoices, continueAfterReset, reservePct, reserveChoices, scheduledUsePlan, spendLimitUsd, keepAwake
    }
}

/// A `PUT /sleep/run-options` change: only the fields set are sent (`reservePct` as JSON `null`
/// clears it, so "off" is a value of its own here, not an omission).
enum SleepRunOptionsChange: Equatable {
    case batchSize(Int)
    case continueAfterReset(Bool)
    case reservePct(Int?)
    /// Ruling 4b: the machine's "Scheduled runs may use my plan" switch.
    case scheduledUsePlan(Bool)
    /// ROR-102: the spending limit; `nil` is off.
    case spendLimitUsd(Double?)
    /// G243: keep the Mac awake while Sleep reads (on power).
    case keepAwake(Bool)
    /// G243 (owner 2026-11-30): with the lid closed and an external display, let the display sleep while it holds.
    case keepAwakeScreenOff(Bool)
    /// G237: Sleep's calls on a Claude API key go through the Message Batches API (*Half-price Sleep*).
    case batchApi(Bool)

    var body: [String: Any] {
        switch self {
        case .batchSize(let n): ["batchSize": n]
        case .continueAfterReset(let on): ["continueAfterReset": on]
        case .reservePct(let pct): ["reservePct": pct.map { $0 as Any } ?? NSNull()]
        case .spendLimitUsd(let usd): ["spendLimitUsd": usd.map { $0 as Any } ?? NSNull()]
        case .scheduledUsePlan(let on): ["scheduledUsePlan": on]
        case .keepAwake(let on): ["keepAwake": on]
        case .keepAwakeScreenOff(let on): ["keepAwakeScreenOff": on]
        case .batchApi(let on): ["batchApi": on]
        }
    }
}

/// `GET /sleep/queue` — one row per conversation still waiting (or filed by the running run), with
/// where it stands. Frontmatter only, bounded; the page refetches it when the run's counts move.
struct SleepQueueItem: Codable, Equatable, Identifiable {
    var id: String
    var timestamp: String
    var origin: String
    var title: String?
    /// `waiting | reading | read | filed | could_not_be_read | parked`.
    var state: String
    /// `empty_answer | timed_out | unparseable | refused | other` for a failure.
    var reason: String?
    var attempts: Int
    var batch: Int?

    init(id: String, timestamp: String = "", origin: String = "unknown", title: String? = nil,
         state: String = "waiting", reason: String? = nil, attempts: Int = 0, batch: Int? = nil) {
        self.id = id; self.timestamp = timestamp; self.origin = origin; self.title = title
        self.state = state; self.reason = reason; self.attempts = attempts; self.batch = batch
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        timestamp = ((try? c.decodeIfPresent(String.self, forKey: .timestamp)) ?? nil) ?? ""
        origin = ((try? c.decodeIfPresent(String.self, forKey: .origin)) ?? nil) ?? "unknown"
        title = (try? c.decodeIfPresent(String.self, forKey: .title)) ?? nil
        state = ((try? c.decodeIfPresent(String.self, forKey: .state)) ?? nil) ?? "waiting"
        reason = (try? c.decodeIfPresent(String.self, forKey: .reason)) ?? nil
        attempts = ((try? c.decodeIfPresent(Int.self, forKey: .attempts)) ?? nil) ?? 0
        batch = (try? c.decodeIfPresent(Int.self, forKey: .batch)) ?? nil
    }
    enum CodingKeys: String, CodingKey { case id, timestamp, origin, title, state, reason, attempts, batch }
}

struct SleepQueueResponse: Codable, Equatable {
    var total: Int
    var offset: Int
    var items: [SleepQueueItem]
    /// Ruling 80 — the older saves Sleep has not read yet (the field keeps its name): it reads `keptPerNight` of them a
    /// night, newest first, and one first when the person talks about it. A save waiting for tonight is a row in `items`.
    var kept: Int
    /// How many Sleep reads from those a night (the backend's one number); nil from an older backend.
    var keptPerNight: Int?

    init(total: Int = 0, offset: Int = 0, items: [SleepQueueItem] = [], kept: Int = 0, keptPerNight: Int? = nil) {
        self.total = total; self.offset = offset; self.items = items; self.kept = kept; self.keptPerNight = keptPerNight
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        total = ((try? c.decodeIfPresent(Int.self, forKey: .total)) ?? nil) ?? 0
        offset = ((try? c.decodeIfPresent(Int.self, forKey: .offset)) ?? nil) ?? 0
        items = ((try? c.decodeIfPresent([SleepQueueItem].self, forKey: .items)) ?? nil) ?? []
        kept = ((try? c.decodeIfPresent(Int.self, forKey: .kept)) ?? nil) ?? 0
        keptPerNight = ((try? c.decodeIfPresent(Int.self, forKey: .keptPerNight)) ?? nil).flatMap { $0 > 0 ? $0 : nil }
    }
    enum CodingKeys: String, CodingKey { case total, offset, items, kept, keptPerNight }
}

/// The owner page's beliefs, sampled at a run's start and after its first batch. `nil` on the wire
/// when the bank has no owner page (the run never creates one).
struct SleepOwnerPageCount: Codable, Equatable {
    var beliefs: Int
    var atStart: Int?
    var afterFirstBatch: Int?

    init(beliefs: Int, atStart: Int? = nil, afterFirstBatch: Int? = nil) {
        self.beliefs = beliefs; self.atStart = atStart; self.afterFirstBatch = afterFirstBatch
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        beliefs = ((try? c.decodeIfPresent(Int.self, forKey: .beliefs)) ?? nil) ?? 0
        atStart = (try? c.decodeIfPresent(Int.self, forKey: .atStart)) ?? nil
        afterFirstBatch = (try? c.decodeIfPresent(Int.self, forKey: .afterFirstBatch)) ?? nil
    }
    enum CodingKeys: String, CodingKey { case beliefs, atStart, afterFirstBatch }
}

/// A history row's run (`SleepHistoryEntry.run`): the run's own numbers from its machine-local
/// summary — never summed from the visible page of history, which one long run can fill.
struct SleepRunRef: Codable, Equatable {
    var id: String
    var batches: Int
    var filed: Int
    var parked: Int
    var frozen: Int
    var pauses: Int
    var readMs: Int
    var pausedMs: Int
    var startedAt: String?
    var finishedAt: String?
    /// `running | paused | finished | failed | ended`.
    var state: String?
    var startedBy: String
    /// A scheduled run that stood in for a time the Mac slept or was off through: that time (owner 2026-10-19).
    var catchUpFor: String?
    /// Owner 2026-10-26 (the run card) — the whole run's figures, joined by the server from its batches and every call
    /// tagged with it; `nil` when not recorded (telemetry off, an older backend), never zero.
    var created: Int?
    var updated: Int?
    /// items-6 — the run's pages archived, removed, or only faded; `nil` from an older backend, never zero.
    var archived: Int? = nil
    var removed: Int? = nil
    var faded: Int? = nil
    var questionsRaised: Int?
    var usageSummary: CycleUsageSummary?
    var models: [String] = []
    /// G235 — how many conversations this run read holding something likely sensitive, and which kinds; `nil`: none.
    var sensitive: Sensitive? = nil
    /// G243 — how long the machine slept while this run read (0: it never did, or an older backend), and what
    /// Caffeinate's hold did; `nil` when the switch was off.
    var sleptMs: Int = 0
    var awake: Awake? = nil

    struct Awake: Codable, Equatable {
        var held: Bool = false
        /// Why it was last not held (`waits_power`, `cooling`), when it was not.
        var blocked: String? = nil
        var released: String? = nil
    }

    struct Sensitive: Codable, Equatable {
        var conversations: Int
        var kinds: [String]
    }

    init(id: String, batches: Int = 0, filed: Int = 0, parked: Int = 0, frozen: Int = 0, pauses: Int = 0,
         readMs: Int = 0, pausedMs: Int = 0, startedAt: String? = nil, finishedAt: String? = nil,
         state: String? = nil, startedBy: String = "user", catchUpFor: String? = nil, created: Int? = nil,
         updated: Int? = nil, questionsRaised: Int? = nil, usageSummary: CycleUsageSummary? = nil,
         models: [String] = [], archived: Int? = nil, removed: Int? = nil, faded: Int? = nil, sleptMs: Int = 0,
         awake: Awake? = nil) {
        self.sleptMs = sleptMs; self.awake = awake
        self.id = id; self.batches = batches; self.filed = filed; self.parked = parked; self.frozen = frozen
        self.pauses = pauses; self.readMs = readMs; self.pausedMs = pausedMs; self.startedAt = startedAt
        self.finishedAt = finishedAt; self.state = state; self.startedBy = startedBy; self.catchUpFor = catchUpFor
        self.created = created; self.updated = updated; self.questionsRaised = questionsRaised
        self.usageSummary = usageSummary; self.models = models
        self.archived = archived; self.removed = removed; self.faded = faded
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func int(_ key: CodingKeys) -> Int { ((try? c.decodeIfPresent(Int.self, forKey: key)) ?? nil) ?? 0 }
        id = try c.decode(String.self, forKey: .id)
        batches = int(.batches); filed = int(.filed); parked = int(.parked); frozen = int(.frozen)
        pauses = int(.pauses); readMs = int(.readMs); pausedMs = int(.pausedMs)
        startedAt = (try? c.decodeIfPresent(String.self, forKey: .startedAt)) ?? nil
        finishedAt = (try? c.decodeIfPresent(String.self, forKey: .finishedAt)) ?? nil
        state = (try? c.decodeIfPresent(String.self, forKey: .state)) ?? nil
        startedBy = ((try? c.decodeIfPresent(String.self, forKey: .startedBy)) ?? nil) ?? "user"
        catchUpFor = (try? c.decodeIfPresent(String.self, forKey: .catchUpFor)) ?? nil
        created = (try? c.decodeIfPresent(Int.self, forKey: .created)) ?? nil
        updated = (try? c.decodeIfPresent(Int.self, forKey: .updated)) ?? nil
        questionsRaised = (try? c.decodeIfPresent(Int.self, forKey: .questionsRaised)) ?? nil
        archived = (try? c.decodeIfPresent(Int.self, forKey: .archived)) ?? nil
        removed = (try? c.decodeIfPresent(Int.self, forKey: .removed)) ?? nil
        faded = (try? c.decodeIfPresent(Int.self, forKey: .faded)) ?? nil
        usageSummary = (try? c.decodeIfPresent(CycleUsageSummary.self, forKey: .usageSummary)) ?? nil
        models = ((try? c.decodeIfPresent([String].self, forKey: .models)) ?? nil) ?? []
        sensitive = (try? c.decodeIfPresent(Sensitive.self, forKey: .sensitive)) ?? nil
        sleptMs = int(.sleptMs)
        awake = (try? c.decodeIfPresent(Awake.self, forKey: .awake)) ?? nil
    }
    enum CodingKeys: String, CodingKey {
        case sensitive, sleptMs, awake
        case id, batches, filed, parked, frozen, pauses, readMs, pausedMs, startedAt, finishedAt, state, startedBy
        case catchUpFor, created, updated, archived, removed, faded, questionsRaised, usageSummary, models
    }
}

/// `GET /sleep/runs/{id}` — one whole run, engine-free: ids, counts and enums, never a title or a
/// line of text. Unknown is `nil`, never zero. Not a Store domain: the app keeps it in memory
/// (`SleepViewModel.runDetails`) and a bank switch starts a new view model.
struct SleepRunDetail: Codable, Equatable {
    struct Pause: Codable, Equatable {
        var startedAt: String
        var endedAt: String?
        var reason: String
        var resetsAt: Int?

        init(startedAt: String, endedAt: String? = nil, reason: String, resetsAt: Int? = nil) {
            self.startedAt = startedAt; self.endedAt = endedAt; self.reason = reason; self.resetsAt = resetsAt
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            startedAt = ((try? c.decodeIfPresent(String.self, forKey: .startedAt)) ?? nil) ?? ""
            endedAt = (try? c.decodeIfPresent(String.self, forKey: .endedAt)) ?? nil
            reason = ((try? c.decodeIfPresent(String.self, forKey: .reason)) ?? nil) ?? "user"
            resetsAt = (try? c.decodeIfPresent(Int.self, forKey: .resetsAt)) ?? nil
        }
        enum CodingKeys: String, CodingKey { case startedAt, endedAt, reason, resetsAt }
    }

    struct Batch: Codable, Equatable, Identifiable {
        var index: Int
        var commit: String?
        var ts: String?
        var filed: Int
        /// Read but not filed, or never started: failed, or stopped by the reserve line.
        var notFiled: Int
        var tookMs: Int?
        var calls: Int
        var windows: [CycleUsagePlanWindow]
        var id: Int { index }

        init(index: Int, commit: String? = nil, ts: String? = nil, filed: Int = 0, notFiled: Int = 0,
             tookMs: Int? = nil, calls: Int = 0, windows: [CycleUsagePlanWindow] = []) {
            self.index = index; self.commit = commit; self.ts = ts; self.filed = filed; self.notFiled = notFiled
            self.tookMs = tookMs; self.calls = calls; self.windows = windows
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            index = ((try? c.decodeIfPresent(Int.self, forKey: .index)) ?? nil) ?? 0
            commit = (try? c.decodeIfPresent(String.self, forKey: .commit)) ?? nil
            ts = (try? c.decodeIfPresent(String.self, forKey: .ts)) ?? nil
            filed = ((try? c.decodeIfPresent(Int.self, forKey: .filed)) ?? nil) ?? 0
            notFiled = ((try? c.decodeIfPresent(Int.self, forKey: .notFiled)) ?? nil) ?? 0
            tookMs = (try? c.decodeIfPresent(Int.self, forKey: .tookMs)) ?? nil
            calls = ((try? c.decodeIfPresent(Int.self, forKey: .calls)) ?? nil) ?? 0
            windows = ((try? c.decodeIfPresent([CycleUsagePlanWindow].self, forKey: .windows)) ?? nil) ?? []
        }
        enum CodingKeys: String, CodingKey { case index, commit, ts, filed, notFiled, tookMs, calls, windows }
    }

    struct Pages: Codable, Equatable {
        var created: Int
        var ownerTouched: Bool?
        var first: [String]

        init(created: Int = 0, ownerTouched: Bool? = nil, first: [String] = []) {
            self.created = created; self.ownerTouched = ownerTouched; self.first = first
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            created = ((try? c.decodeIfPresent(Int.self, forKey: .created)) ?? nil) ?? 0
            ownerTouched = (try? c.decodeIfPresent(Bool.self, forKey: .ownerTouched)) ?? nil
            first = ((try? c.decodeIfPresent([String].self, forKey: .first)) ?? nil) ?? []
        }
        enum CodingKeys: String, CodingKey { case created, ownerTouched, first }
    }

    /// Ruling 85a — how the run's pages were written (`GET /sleep/runs/{id}`'s `writer`): `light` kept from the engine's
    /// lighter model, `main` by the main model from the start, `redone` tried on the lighter model and written again by
    /// the main one (`redoneWhy`: `invalid`, `check`, `error`). `nil` on a run that wrote no page with the tier on.
    struct Writer: Codable, Equatable {
        var light: Int
        var main: Int
        var redone: Int
        var redoneWhy: [String: Int]

        init(light: Int = 0, main: Int = 0, redone: Int = 0, redoneWhy: [String: Int] = [:]) {
            self.light = light; self.main = main; self.redone = redone; self.redoneWhy = redoneWhy
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            func int(_ key: CodingKeys) -> Int { ((try? c.decodeIfPresent(Int.self, forKey: key)) ?? nil) ?? 0 }
            light = int(.light); main = int(.main); redone = int(.redone)
            redoneWhy = ((try? c.decodeIfPresent([String: Int].self, forKey: .redoneWhy)) ?? nil) ?? [:]
        }
        enum CodingKeys: String, CodingKey { case light, main, redone, redoneWhy }
    }

    /// G104 slice 3 (T4) — what the run's corrections reached (`GET /sleep/runs/{id}`'s `corrections`): ids, counts and
    /// enums only. `nil` on a run that revised no conversation — never a record of zeros.
    struct Corrections: Codable, Equatable {
        struct ArchivedPage: Codable, Equatable, Identifiable {
            var page: String
            var episode: String
            /// Still archived by a correction right now (the restore route applies); false once restored.
            var restorable: Bool
            var id: String { page }

            init(page: String, episode: String = "", restorable: Bool = false) {
                self.page = page; self.episode = episode; self.restorable = restorable
            }

            init(from decoder: Decoder) throws {
                let c = try decoder.container(keyedBy: CodingKeys.self)
                page = ((try? c.decodeIfPresent(String.self, forKey: .page)) ?? nil) ?? ""
                episode = ((try? c.decodeIfPresent(String.self, forKey: .episode)) ?? nil) ?? ""
                restorable = ((try? c.decodeIfPresent(Bool.self, forKey: .restorable)) ?? nil) ?? false
            }
            enum CodingKeys: String, CodingKey { case page, episode, restorable }
        }

        struct KeptPage: Codable, Equatable, Identifiable {
            var page: String
            var episode: String
            /// Why it stayed: the server's `revision_cascade.SUPPORTS` enum.
            var support: String
            var id: String { "\(page)#\(episode)" }

            init(page: String, episode: String = "", support: String = "") {
                self.page = page; self.episode = episode; self.support = support
            }

            init(from decoder: Decoder) throws {
                let c = try decoder.container(keyedBy: CodingKeys.self)
                page = ((try? c.decodeIfPresent(String.self, forKey: .page)) ?? nil) ?? ""
                episode = ((try? c.decodeIfPresent(String.self, forKey: .episode)) ?? nil) ?? ""
                support = ((try? c.decodeIfPresent(String.self, forKey: .support)) ?? nil) ?? ""
            }
            enum CodingKeys: String, CodingKey { case page, episode, support }
        }

        /// One conversation the run revised. The server lists an id, or an id with `by` — the harness that edited the
        /// source file directly (G244, ruling 76); either shape decodes, and `by` is `nil` when nobody is named.
        struct Revised: Codable, Equatable, Identifiable {
            var episode: String
            var by: String?
            var id: String { episode }

            init(episode: String, by: String? = nil) { self.episode = episode; self.by = by }

            init(from decoder: Decoder) throws {
                if let single = try? decoder.singleValueContainer(), let id = try? single.decode(String.self) {
                    episode = id
                    by = nil
                    return
                }
                let c = try decoder.container(keyedBy: CodingKeys.self)
                let id = ((try? c.decodeIfPresent(String.self, forKey: .episode)) ?? nil)
                    ?? ((try? c.decodeIfPresent(String.self, forKey: .id)) ?? nil) ?? ""
                episode = id
                let who = ((try? c.decodeIfPresent(String.self, forKey: .by)) ?? nil)?.trimmingCharacters(in: .whitespaces)
                by = (who?.isEmpty == false) ? who : nil
            }

            func encode(to encoder: Encoder) throws {
                var c = encoder.container(keyedBy: CodingKeys.self)
                try c.encode(episode, forKey: .episode)
                try c.encodeIfPresent(by, forKey: .by)
            }

            enum CodingKeys: String, CodingKey { case episode, id, by }
        }

        var conversationsRevised: Int
        /// The revised conversations, each with who edited its source when the server said (G244).
        var revised: [Revised]
        var claimsWithdrawn: Int
        var claimsSuperseded: Int
        var passagesRewritten: Int
        var pagesArchived: [ArchivedPage]
        var pagesKept: [KeptPage]
        var aliasesDropped: Int
        var heldDropped: Int
        var questionsWithdrawn: Int

        init(conversationsRevised: Int = 0, revised: [Revised] = [], claimsWithdrawn: Int = 0, claimsSuperseded: Int = 0,
             passagesRewritten: Int = 0, pagesArchived: [ArchivedPage] = [], pagesKept: [KeptPage] = [],
             aliasesDropped: Int = 0, heldDropped: Int = 0, questionsWithdrawn: Int = 0) {
            self.conversationsRevised = conversationsRevised; self.revised = revised
            self.claimsWithdrawn = claimsWithdrawn
            self.claimsSuperseded = claimsSuperseded; self.passagesRewritten = passagesRewritten
            self.pagesArchived = pagesArchived; self.pagesKept = pagesKept; self.aliasesDropped = aliasesDropped
            self.heldDropped = heldDropped; self.questionsWithdrawn = questionsWithdrawn
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            func int(_ key: CodingKeys) -> Int { ((try? c.decodeIfPresent(Int.self, forKey: key)) ?? nil) ?? 0 }
            conversationsRevised = int(.conversationsRevised)
            revised = ((try? c.decodeIfPresent([Revised].self, forKey: .revised)) ?? nil) ?? []
            // G244: the server names editors as `by: {episode id: harness}` beside the id list.
            let named = try? decoder.container(keyedBy: EditorKeys.self)
            let editors = ((try? named?.decodeIfPresent([String: String].self, forKey: .by)) ?? nil) ?? [:]
            revised = revised.map { r in
                guard r.by == nil, let who = editors[r.episode]?.trimmingCharacters(in: .whitespaces), !who.isEmpty else { return r }
                return Revised(episode: r.episode, by: who)
            }
            claimsWithdrawn = int(.claimsWithdrawn); claimsSuperseded = int(.claimsSuperseded)
            passagesRewritten = int(.passagesRewritten)
            pagesArchived = ((try? c.decodeIfPresent([ArchivedPage].self, forKey: .pagesArchived)) ?? nil) ?? []
            pagesKept = ((try? c.decodeIfPresent([KeptPage].self, forKey: .pagesKept)) ?? nil) ?? []
            aliasesDropped = int(.aliasesDropped); heldDropped = int(.heldDropped)
            questionsWithdrawn = int(.questionsWithdrawn)
        }

        /// Read only: `by` is folded into `revised` on decode, so encoding writes it there.
        private enum EditorKeys: String, CodingKey { case by }

        enum CodingKeys: String, CodingKey {
            case conversationsRevised, revised, claimsWithdrawn, claimsSuperseded, passagesRewritten, pagesArchived, pagesKept
            case aliasesDropped, heldDropped, questionsWithdrawn
        }
    }

    var id: String
    var startedBy: String
    var startedAt: String?
    var finishedAt: String?
    var state: String?
    var filed: Int
    var frozen: Int
    var parked: Int
    var skipped: Int
    var calls: Int?
    var readMs: Int?
    var pausedMs: Int?
    var pauses: [Pause]
    var questionsRaised: Int?
    /// G235 — conversations in this run holding something replaced before it was stored; `nil`: not recorded.
    var replaced: Int?
    var owner: SleepOwnerPageCount?
    var batches: [Batch]
    var models: [CycleUsageModel]
    var usage: CycleUsage?
    var pages: Pages?
    var writer: Writer?
    var corrections: Corrections?

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func int(_ key: CodingKeys) -> Int { ((try? c.decodeIfPresent(Int.self, forKey: key)) ?? nil) ?? 0 }
        func opt(_ key: CodingKeys) -> Int? { (try? c.decodeIfPresent(Int.self, forKey: key)) ?? nil }
        id = try c.decode(String.self, forKey: .id)
        startedBy = ((try? c.decodeIfPresent(String.self, forKey: .startedBy)) ?? nil) ?? "user"
        startedAt = (try? c.decodeIfPresent(String.self, forKey: .startedAt)) ?? nil
        finishedAt = (try? c.decodeIfPresent(String.self, forKey: .finishedAt)) ?? nil
        state = (try? c.decodeIfPresent(String.self, forKey: .state)) ?? nil
        filed = int(.filed); frozen = int(.frozen); parked = int(.parked); skipped = int(.skipped)
        calls = opt(.calls); readMs = opt(.readMs); pausedMs = opt(.pausedMs)
        pauses = ((try? c.decodeIfPresent([Pause].self, forKey: .pauses)) ?? nil) ?? []
        questionsRaised = opt(.questionsRaised)
        replaced = opt(.replaced)
        owner = (try? c.decodeIfPresent(SleepOwnerPageCount.self, forKey: .owner)) ?? nil
        batches = ((try? c.decodeIfPresent([Batch].self, forKey: .batches)) ?? nil) ?? []
        models = ((try? c.decodeIfPresent([CycleUsageModel].self, forKey: .models)) ?? nil) ?? []
        usage = (try? c.decodeIfPresent(CycleUsage.self, forKey: .usage)) ?? nil
        pages = (try? c.decodeIfPresent(Pages.self, forKey: .pages)) ?? nil
        writer = (try? c.decodeIfPresent(Writer.self, forKey: .writer)) ?? nil
        corrections = (try? c.decodeIfPresent(Corrections.self, forKey: .corrections)) ?? nil
    }

    enum CodingKeys: String, CodingKey {
        case id, startedBy, startedAt, finishedAt, state, filed, frozen, parked, skipped, calls, readMs, pausedMs
        case pauses, questionsRaised, replaced, owner, batches, models, usage, pages, writer, corrections
    }
}
