import Foundation

/// G212 — one machine on `GET /devices/status`: this server first (by its own Computer Name, never "this Mac"), then
/// each device by the name the person gave it, with whether it is connected, how, and what of its waits for Sleep.
/// 2026-11-30 — what Cicada a machine runs (`build` on a `/devices/status` row); nil on an older backend and on a
/// release bundle's commit. `updatable`: whether a press can start that install's own updater.
struct MachineBuild: Codable, Equatable {
    var version: String?
    var commit: String?
    var committedAt: String?
    var updatable: Bool
    var updater: Updater?

    /// A dev install's auto-updater, read from its file times: a stuck one shows as a `checkedAt` that stops moving.
    struct Updater: Codable, Equatable {
        var updatedAt: String?
        var checkedAt: String?
    }

    init(version: String? = nil, commit: String? = nil, committedAt: String? = nil, updatable: Bool = false,
         updater: Updater? = nil) {
        self.version = version; self.commit = commit; self.committedAt = committedAt
        self.updatable = updatable; self.updater = updater
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        version = try? c.decodeIfPresent(String.self, forKey: .version)
        commit = try? c.decodeIfPresent(String.self, forKey: .commit)
        committedAt = try? c.decodeIfPresent(String.self, forKey: .committedAt)
        updatable = (try? c.decodeIfPresent(Bool.self, forKey: .updatable)) ?? false
        updater = try? c.decodeIfPresent(Updater.self, forKey: .updater)
    }
}

/// 2026-11-30 — Caffeinate's status on the main machine's row (`keep_awake.snapshot`): `level` is `warn` only when
/// Sleep cannot be kept awake as things stand. Read-only here; the mug is another view's.
struct MachineAwake: Codable, Equatable {
    var on: Bool
    var state: String?
    var level: String?
    var words: String?
    var until: String?

    init(on: Bool = false, state: String? = nil, level: String? = nil, words: String? = nil, until: String? = nil) {
        self.on = on; self.state = state; self.level = level; self.words = words; self.until = until
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        on = (try? c.decodeIfPresent(Bool.self, forKey: .on)) ?? false
        state = try? c.decodeIfPresent(String.self, forKey: .state)
        level = try? c.decodeIfPresent(String.self, forKey: .level)
        words = try? c.decodeIfPresent(String.self, forKey: .words)
        until = try? c.decodeIfPresent(String.self, forKey: .until)
    }

    var isWarning: Bool { level == "warn" }
}

struct MachineStatus: Codable, Equatable, Identifiable {
    /// nil for this server.
    var deviceId: String?
    var name: String
    var role: String
    var connected: Bool
    /// `local` | `tailscale` | `ssh` | `lan`, or nil before a device's first request.
    var how: String?
    var lastSeenAt: String?
    var queue: Int
    /// The machine whose token asked (this one).
    var current: Bool
    /// G229 — what that machine's app is catching up on after it was closed; nil when it is not.
    var catchUp: MachineAwaySync?
    /// 2026-11-24 (all additive; an older backend sends none of them and the defaults read as "nothing to say"):
    /// the machine that runs Sleep and writes this memory; whether it keeps a copy of it; how many changes its copy is
    /// behind and how many conversations it reported but has not sent (`unsent`; nil: that machine has not said — a
    /// backend without the machine-queue change (G132, 2026-11-24) never sends it, and the light then says nothing
    /// about it); a removed device whose conversations still wait keeps a row, `revoked`.
    var home: Bool
    var keepsCopy: Bool
    var behind: Int?
    var unsent: Int?
    var revoked: Bool
    /// 2026-11-30 (additive; an older backend sends none): `full` (a computer; the server row has no kind) or
    /// `capture` (a phone); what Cicada it runs and how it compares with the main machine's (`current|behind|ahead|
    /// unknown`; a phone is always unknown); the time a press of Update is still open; when a copy last caught up; and,
    /// on the main machine's row, Caffeinate's status.
    var kind: String?
    var build: MachineBuild?
    var update: String?
    var updateRequestedAt: String?
    var syncedAt: String?
    var awake: MachineAwake?

    var id: String { deviceId ?? "server" }

    enum CodingKeys: String, CodingKey {
        case deviceId = "id", name, role, connected, how, lastSeenAt, queue, current, catchUp
        case home, keepsCopy, behind, unsent, revoked
        case kind, build, update, updateRequestedAt, syncedAt, awake
    }

    init(deviceId: String?, name: String, role: String = "device", connected: Bool, how: String?,
         lastSeenAt: String? = nil, queue: Int, current: Bool = false, catchUp: MachineAwaySync? = nil,
         home: Bool = false, keepsCopy: Bool = false, behind: Int? = nil, unsent: Int? = nil, revoked: Bool = false,
         kind: String? = nil, build: MachineBuild? = nil, update: String? = nil, updateRequestedAt: String? = nil,
         syncedAt: String? = nil, awake: MachineAwake? = nil) {
        self.deviceId = deviceId; self.name = name; self.role = role; self.connected = connected; self.how = how
        self.lastSeenAt = lastSeenAt; self.queue = queue; self.current = current; self.catchUp = catchUp
        self.home = home; self.keepsCopy = keepsCopy; self.behind = behind; self.unsent = unsent; self.revoked = revoked
        self.kind = kind; self.build = build; self.update = update; self.updateRequestedAt = updateRequestedAt
        self.syncedAt = syncedAt; self.awake = awake
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        deviceId = try c.decodeIfPresent(String.self, forKey: .deviceId)
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? ""
        role = try c.decodeIfPresent(String.self, forKey: .role) ?? "device"
        connected = try c.decodeIfPresent(Bool.self, forKey: .connected) ?? false
        how = try c.decodeIfPresent(String.self, forKey: .how)
        lastSeenAt = try c.decodeIfPresent(String.self, forKey: .lastSeenAt)
        queue = try c.decodeIfPresent(Int.self, forKey: .queue) ?? 0
        current = try c.decodeIfPresent(Bool.self, forKey: .current) ?? false
        catchUp = try c.decodeIfPresent(MachineAwaySync.self, forKey: .catchUp)
        home = try c.decodeIfPresent(Bool.self, forKey: .home) ?? false
        keepsCopy = try c.decodeIfPresent(Bool.self, forKey: .keepsCopy) ?? false
        behind = try c.decodeIfPresent(Int.self, forKey: .behind)
        unsent = try c.decodeIfPresent(Int.self, forKey: .unsent)
        revoked = try c.decodeIfPresent(Bool.self, forKey: .revoked) ?? false
        // Lenient: a field in an unexpected shape reads as absent, never as a failed poll that blanks the row.
        kind = try? c.decodeIfPresent(String.self, forKey: .kind)
        build = try? c.decodeIfPresent(MachineBuild.self, forKey: .build)
        update = try? c.decodeIfPresent(String.self, forKey: .update)
        updateRequestedAt = try? c.decodeIfPresent(String.self, forKey: .updateRequestedAt)
        syncedAt = try? c.decodeIfPresent(String.self, forKey: .syncedAt)
        awake = try? c.decodeIfPresent(MachineAwake.self, forKey: .awake)
    }

    /// A phone: it speaks only when it sends, so it is never "offline" and never "behind".
    var isPhone: Bool { kind == "capture" }

    /// The comparison with the main machine's build; anything the backend did not say is `unknown`.
    var updateState: UpdateState { UpdateState(rawValue: update ?? "") ?? .unknown }

    enum UpdateState: String { case current, behind, ahead, unknown }

    /// How it connects, in one word.
    var howWord: String? {
        switch how {
        case "local": Copy.Machines.local
        case "tailscale": "Tailscale"
        case "ssh": "SSH"
        case "lan": Copy.Machines.lan
        default: nil
        }
    }

    /// Whether a waiting episode is this machine's (an episode with no device is this server's).
    func owns(_ episode: EpisodeQueueItem) -> Bool { episode.device == deviceId }
}

struct MachineStatusList: Codable, Equatable {
    var devices: [MachineStatus]
}

/// The strip's words and filter, pure (`MachinesStripTests`).
enum MachinesStrip {
    // MARK: The chips (the Sleep page's top row)

    /// The name a chip, a card's meta line and a sentence use: a removed device says so, once.
    static func displayName(_ machine: MachineStatus) -> String {
        guard machine.revoked, !machine.name.lowercased().contains("removed") else { return machine.name }
        return Copy.Machines.removedName(machine.name)
    }

    /// The light's three states. Never the accent, never alone (`help` says it in words).
    enum Light: Equatable { case ok, attention, quiet }

    /// Grey: not heard from, removed, or a phone that has not sent lately (a phone is never "offline": it speaks only
    /// when it sends). Amber: heard from and behind a version, syncing, copy behind, holding conversations it has not
    /// sent, or (the main machine) Caffeinate cannot keep it awake. Green: heard from and nothing to say.
    static func light(_ machine: MachineStatus) -> Light {
        guard machine.connected, !machine.revoked else { return .quiet }
        let syncing = machine.catchUp?.isReading == true
        let attention = syncing || (machine.behind ?? 0) > 0 || (machine.unsent ?? 0) > 0
            || (!machine.isPhone && machine.updateState == .behind) || machine.awake?.isWarning == true
        return attention ? .attention : .ok
    }

    /// The light in one phrase, lower case: what `.help`, VoiceOver and the detail lead with. The first reason only.
    static func statusWord(_ machine: MachineStatus, now: Date = Date()) -> String {
        switch light(machine) {
        case .quiet:
            if machine.revoked { return Copy.Machines.removedWord }
            if machine.isPhone {
                guard let seen = machine.lastSeenAt.flatMap({ InboxAge.date($0) }) else { return Copy.Machines.neverSent }
                return Copy.Machines.lastSent(SleepEyebrow.ago(seen, now: now))
            }
            return Copy.Machines.offline
        case .attention:
            if !machine.isPhone, machine.updateState == .behind { return Copy.Machines.updateNeeded }
            if machine.catchUp?.isReading == true { return Copy.Machines.syncing }
            if let behind = machine.behind, behind > 0 { return Copy.Machines.changesBehind(behind) }
            if let unsent = machine.unsent, unsent > 0 { return Copy.Machines.notSentYet(unsent) }
            if let words = machine.awake?.words, machine.awake?.isWarning == true { return words.lowercasedFirst }
            return Copy.Machines.online
        case .ok:
            return !machine.isPhone && machine.updateState == .current ? Copy.Machines.onlineCurrent : Copy.Machines.online
        }
    }

    /// Whether the machine is the main one (it runs consolidation): the backend names the home; an older one does not,
    /// and then the server is it. The chip says it in the word "main".
    static func isHome(_ machine: MachineStatus, in machines: [MachineStatus]) -> Bool {
        machines.contains(where: \.home) ? machine.home : machine.role == "server"
    }

    /// The waiting count the chip shows after the name: nothing at zero.
    static func chipCount(_ machine: MachineStatus) -> Int? { machine.queue > 0 ? machine.queue : nil }

    /// "saga-01 — online and up to date · keeps a copy over Tailscale · 2 waiting · heard from 5 min ago" — what the
    /// light and the "main" word mean, in words: `.help` and the VoiceOver label. The light's own phrase leads.
    static func help(_ machine: MachineStatus, in machines: [MachineStatus], now: Date = Date()) -> String {
        let status = statusWord(machine, now: now)
        var facts: [String] = [status]
        func add(_ fact: String) { if fact != status { facts.append(fact) } }
        let lead = isHome(machine, in: machines) ? Copy.Machines.runsSleep : machine.keepsCopy ? Copy.Machines.keepsCopy : nil
        let via = machine.role == "server" ? nil : machine.howWord.map(Copy.Machines.over)
        let first = [lead, via].compactMap { $0 }.joined(separator: " ")
        if !first.isEmpty { add(first) }
        if machine.catchUp?.isReading == true { add(Copy.Machines.syncing) }
        if let behind = machine.behind, behind > 0 { add(Copy.Machines.changesBehind(behind)) }
        if let unsent = machine.unsent, unsent > 0 { add(Copy.Machines.notSentYet(unsent)) }
        if machine.queue > 0 { add(Copy.Machines.waiting(machine.queue)) }
        if machine.revoked { add(Copy.Machines.removedFact) }
        else if machine.role != "server", !machine.isPhone {
            if let seen = machine.lastSeenAt.flatMap({ InboxAge.date($0) }) {
                add(machine.connected ? Copy.Machines.heardFrom(SleepEyebrow.ago(seen, now: now))
                                      : Copy.Machines.lastHeardFrom(SleepEyebrow.ago(seen, now: now)))
            } else if !machine.connected {
                add(Copy.Machines.neverHeard)
            }
        }
        return [displayName(machine), facts.joined(separator: " · ")].joined(separator: " — ")
    }

    // MARK: The detail a click opens

    /// Whether this app may ask another computer to update or pair a device: only on the main machine, which holds the
    /// master token (a copy's request is refused). Older backends send no `current`, and then nothing is offered.
    static func isMainHere(_ machines: [MachineStatus]) -> Bool {
        machines.first(where: \.current).map { isHome($0, in: machines) } ?? false
    }

    /// The one press: Update while a computer is behind (and this is the main machine), "Updating…" while a press is
    /// open, nothing otherwise. A phone is never asked; the main machine never asks itself.
    enum UpdateAction: Equatable { case none, available, updating }

    static func updateAction(_ machine: MachineStatus, in machines: [MachineStatus]) -> UpdateAction {
        guard !machine.isPhone, !machine.revoked, !isHome(machine, in: machines), isMainHere(machines),
              machine.updateState == .behind else { return .none }
        return machine.updateRequestedAt == nil ? .available : .updating
    }

    /// What the detail says, line by line; a nil line is not drawn.
    struct Detail: Equatable {
        var status: String
        var version: String?
        var compare: String?
        var synced: String?
        var updater: String?
        var awake: String?
    }

    static func detail(_ machine: MachineStatus, in machines: [MachineStatus], now: Date = Date()) -> Detail {
        let status = statusWord(machine, now: now)
        let build = machine.build
        let version = build?.version.map { Copy.Machines.version($0, commit: build?.commit) }
            ?? (machine.isPhone || machine.role == "server" ? nil : Copy.Machines.versionUnknown)
        let main = machines.first { isHome($0, in: machines) }
        var compare: String?
        var updater: String?
        if !machine.isPhone, !isHome(machine, in: machines) {
            switch machine.updateState {
            case .behind:
                compare = main?.build?.version.map { Copy.Machines.mainRuns($0, commit: main?.build?.commit) }
            case .current: compare = Copy.Machines.sameAsMain
            case .ahead: compare = Copy.Machines.newerThanMain
            case .unknown: break
            }
        } else if isHome(machine, in: machines) {
            // A computer newer than the main machine means the main machine's updater stalled: said here, never as an
            // error on the device.
            let ahead = machines.filter { !$0.isPhone && $0.updateState == .ahead }.count
            if ahead > 0 { compare = Copy.Machines.nobodyUpdates(ahead) }
            if let checked = build?.updater?.checkedAt.flatMap({ InboxAge.date($0) }) {
                updater = Copy.Machines.updaterChecked(SleepEyebrow.ago(checked, now: now))
            }
        }
        let synced = machine.syncedAt.flatMap { InboxAge.date($0) }.map { Copy.Machines.syncedAt(SleepEyebrow.ago($0, now: now)) }
        let awake = isHome(machine, in: machines) ? machine.awake?.words : nil
        return Detail(status: status.prefix(1).uppercased() + status.dropFirst(), version: version, compare: compare, synced: synced,
                      updater: updater, awake: awake)
    }

    /// The machine's name for an episode that came from it, or nil when the episode is this computer's (so a card
    /// says another machine's name and never this one's) or when there is one machine only.
    static func originName(of episode: EpisodeQueueItem, in machines: [MachineStatus]) -> String? {
        deviceName(episode.device, in: machines)
    }

    /// The same for a device id (a consolidated conversation's `device`; nil is this server's).
    static func deviceName(_ device: String?, in machines: [MachineStatus]) -> String? {
        guard machines.count > 1, let owner = machines.first(where: { $0.deviceId == device }), !owner.current else { return nil }
        return displayName(owner)
    }

    /// The Waiting list, narrowed to one machine's queue when one is open.
    static func episodes(_ all: [EpisodeQueueItem], machine: MachineStatus?) -> [EpisodeQueueItem] {
        guard let machine else { return all }
        return all.filter(machine.owns)
    }
}
