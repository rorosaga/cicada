import Foundation
import CicadaUI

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

/// 2026-11-30 — one thing set up (or not) on a machine (`setup.items` on a `/devices/status` row): a plan sign-in
/// (`engine`), an agent and its hooks (`agent`), GitHub (`integration`). Never an account, an email, a key or a path.
struct MachineSetupItem: Codable, Equatable, Identifiable {
    var id: String
    var kind: String
    var label: String
    /// `ok` | `not_connected` | `missing` | `needs_fix` | `through_main`; anything else reads as `needs_fix`.
    var state: String
    var fix: Fix?

    /// `command` (a line to run on that computer; the app never runs it), `open` (a Settings pane on the main machine;
    /// today `settings.github`) or `check_again`.
    struct Fix: Codable, Equatable {
        var kind: String
        var command: String?
        var target: String?
        init(kind: String, command: String? = nil, target: String? = nil) {
            self.kind = kind; self.command = command; self.target = target
        }
        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            kind = (try? c.decodeIfPresent(String.self, forKey: .kind)) ?? ""
            command = try? c.decodeIfPresent(String.self, forKey: .command)
            target = try? c.decodeIfPresent(String.self, forKey: .target)
        }
    }

    init(id: String, kind: String, label: String, state: String, fix: Fix? = nil) {
        self.id = id; self.kind = kind; self.label = label; self.state = state; self.fix = fix
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        kind = (try? c.decodeIfPresent(String.self, forKey: .kind)) ?? "integration"
        label = (try? c.decodeIfPresent(String.self, forKey: .label)) ?? id
        state = (try? c.decodeIfPresent(String.self, forKey: .state)) ?? "needs_fix"
        fix = try? c.decodeIfPresent(Fix.self, forKey: .fix)
    }
}

/// 2026-11-30 — what is set up on a machine; nil on a phone, on a computer that has not said it yet, and on an older
/// backend. `checkRequestedAt` is set while a press of Check again is open on a computer.
struct MachineSetup: Codable, Equatable {
    var items: [MachineSetupItem]
    var checkedAt: String?
    var checkRequestedAt: String?

    init(items: [MachineSetupItem] = [], checkedAt: String? = nil, checkRequestedAt: String? = nil) {
        self.items = items; self.checkedAt = checkedAt; self.checkRequestedAt = checkRequestedAt
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        // One item in a shape nobody expects is dropped, never the whole panel.
        items = (try? c.decodeIfPresent([MachineLossy<MachineSetupItem>].self, forKey: .items))?.compactMap(\.value) ?? []
        checkedAt = try? c.decodeIfPresent(String.self, forKey: .checkedAt)
        checkRequestedAt = try? c.decodeIfPresent(String.self, forKey: .checkRequestedAt)
    }
}

/// 2026-11-30 — one API-key provider on a machine's `keys.items`: never a key, a hint (the last four) and whether it is
/// the main machine's own key (a salted fingerprint compared on the server). `waiting` is `set` or `remove` while a
/// change is on its way to that computer.
struct MachineKeyItem: Codable, Equatable, Identifiable {
    var provider: String
    var label: String
    var hint: String?
    var sameAsMain: Bool?
    var verifiedAt: String?
    var waiting: String?

    var id: String { provider }

    init(provider: String, label: String, hint: String? = nil, sameAsMain: Bool? = nil, verifiedAt: String? = nil,
         waiting: String? = nil) {
        self.provider = provider; self.label = label; self.hint = hint; self.sameAsMain = sameAsMain
        self.verifiedAt = verifiedAt; self.waiting = waiting
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        provider = try c.decode(String.self, forKey: .provider)
        label = (try? c.decodeIfPresent(String.self, forKey: .label)) ?? provider
        hint = try? c.decodeIfPresent(String.self, forKey: .hint)
        sameAsMain = try? c.decodeIfPresent(Bool.self, forKey: .sameAsMain)
        verifiedAt = try? c.decodeIfPresent(String.self, forKey: .verifiedAt)
        waiting = try? c.decodeIfPresent(String.self, forKey: .waiting)
    }
}

/// 2026-11-30 — a machine's API keys as it said them; nil on a phone, before a computer has said, and on an older
/// backend. `managed`: nil on the server's own row, false when that computer manages its own keys; `refused`: the
/// providers whose key that computer's own provider check refused (nothing was saved).
struct MachineKeys: Codable, Equatable {
    var managed: Bool?
    var items: [MachineKeyItem]
    var refused: [String]

    init(managed: Bool? = nil, items: [MachineKeyItem] = [], refused: [String] = []) {
        self.managed = managed; self.items = items; self.refused = refused
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        managed = try? c.decodeIfPresent(Bool.self, forKey: .managed)
        items = (try? c.decodeIfPresent([MachineLossy<MachineKeyItem>].self, forKey: .items))?.compactMap(\.value) ?? []
        refused = (try? c.decodeIfPresent([String].self, forKey: .refused)) ?? []
    }
}

/// One API-key provider the picker offers (the `byok-<provider>` cards of Plans & keys).
struct MachineKeyProvider: Equatable, Identifiable {
    let id: String
    let label: String
}

/// An element that decodes or is nil, so one bad row never fails its list.
struct MachineLossy<T: Decodable>: Decodable {
    let value: T?
    init(from decoder: Decoder) throws { value = try? T(from: decoder) }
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
    /// 2026-11-30 (additive; an older backend sends none): the live link (`connected` | `reconnecting` | `offline` |
    /// `idle`), on the server's row whether its relay link runs (`connected` | `reconnecting`; nil when none), what is
    /// set up on the machine, and its API keys.
    var linkState: String?
    var relay: String?
    var setup: MachineSetup?
    var keys: MachineKeys?

    var id: String { deviceId ?? "server" }

    enum CodingKeys: String, CodingKey {
        case deviceId = "id", name, role, connected, how, lastSeenAt, queue, current, catchUp
        case home, keepsCopy, behind, unsent, revoked
        case kind, build, update, updateRequestedAt, syncedAt, awake, linkState, relay, setup, keys
    }

    init(deviceId: String?, name: String, role: String = "device", connected: Bool, how: String?,
         lastSeenAt: String? = nil, queue: Int, current: Bool = false, catchUp: MachineAwaySync? = nil,
         home: Bool = false, keepsCopy: Bool = false, behind: Int? = nil, unsent: Int? = nil, revoked: Bool = false,
         kind: String? = nil, build: MachineBuild? = nil, update: String? = nil, updateRequestedAt: String? = nil,
         syncedAt: String? = nil, awake: MachineAwake? = nil, linkState: String? = nil, relay: String? = nil,
         setup: MachineSetup? = nil, keys: MachineKeys? = nil) {
        self.deviceId = deviceId; self.name = name; self.role = role; self.connected = connected; self.how = how
        self.lastSeenAt = lastSeenAt; self.queue = queue; self.current = current; self.catchUp = catchUp
        self.home = home; self.keepsCopy = keepsCopy; self.behind = behind; self.unsent = unsent; self.revoked = revoked
        self.kind = kind; self.build = build; self.update = update; self.updateRequestedAt = updateRequestedAt
        self.syncedAt = syncedAt; self.awake = awake
        self.linkState = linkState; self.relay = relay; self.setup = setup; self.keys = keys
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
        linkState = try? c.decodeIfPresent(String.self, forKey: .linkState)
        relay = try? c.decodeIfPresent(String.self, forKey: .relay)
        setup = try? c.decodeIfPresent(MachineSetup.self, forKey: .setup)
        keys = try? c.decodeIfPresent(MachineKeys.self, forKey: .keys)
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
    enum Light: Equatable { case ok, attention, quiet, reconnecting }

    /// The live link in four words (`linkState`); an older backend sends none and `connected` stands for it (a phone
    /// that is not connected is `idle`, never offline).
    enum Link: Equatable { case connected, reconnecting, offline, idle }

    static func link(_ machine: MachineStatus) -> Link {
        switch machine.linkState {
        case "connected": return .connected
        case "reconnecting": return .reconnecting
        case "offline": return .offline
        case "idle": return .idle
        default: return machine.connected ? .connected : (machine.isPhone ? .idle : .offline)
        }
    }

    /// Grey: not heard from, removed, or a phone that has not sent lately (a phone is never "offline": it speaks only
    /// when it sends). Amber: heard from and behind a version, syncing, copy behind, holding conversations it has not
    /// sent, or (the main machine) Caffeinate cannot keep it awake. Green: heard from and nothing to say.
    static func light(_ machine: MachineStatus) -> Light {
        guard !machine.revoked else { return .quiet }
        switch link(machine) {
        case .reconnecting: return .reconnecting
        case .offline, .idle: return .quiet
        case .connected: break
        }
        // An older backend's `connected: false` still reads as grey; `linkState` wins whenever it is sent.
        guard machine.linkState != nil || machine.connected else { return .quiet }
        let syncing = machine.catchUp?.isReading == true
        let attention = syncing || (machine.behind ?? 0) > 0 || (machine.unsent ?? 0) > 0 || relayReconnecting(machine)
            || (!machine.isPhone && machine.updateState == .behind) || machine.awake?.isWarning == true
        return attention ? .attention : .ok
    }

    /// The light in one phrase, lower case: what `.help`, VoiceOver and the detail lead with. The first reason only.
    static func statusWord(_ machine: MachineStatus, now: Date = Date()) -> String {
        switch light(machine) {
        case .reconnecting:
            return Copy.Machines.reconnecting
        case .quiet:
            if machine.revoked { return Copy.Machines.removedWord }
            if machine.isPhone {
                guard let seen = machine.lastSeenAt.flatMap({ InboxAge.date($0) }) else { return Copy.Machines.neverSent }
                return Copy.Machines.lastSent(SleepEyebrow.ago(seen, now: now))
            }
            if machine.linkState == "offline", let seen = machine.lastSeenAt.flatMap({ InboxAge.date($0) }) {
                return Copy.Machines.offlineSeen(SleepEyebrow.ago(seen, now: now))
            }
            return Copy.Machines.offline
        case .attention:
            if !machine.isPhone, machine.updateState == .behind { return Copy.Machines.updateNeeded }
            if machine.catchUp?.isReading == true { return Copy.Machines.syncing }
            if let behind = machine.behind, behind > 0 { return Copy.Machines.changesBehind(behind) }
            if let unsent = machine.unsent, unsent > 0 { return Copy.Machines.notSentYet(unsent) }
            if let words = machine.awake?.words, machine.awake?.isWarning == true { return words.lowercasedFirst }
            if relayReconnecting(machine) { return Copy.Machines.relayReconnecting }
            return Copy.Machines.online
        case .ok:
            return !machine.isPhone && machine.updateState == .current ? Copy.Machines.onlineCurrent : Copy.Machines.online
        }
    }

    /// The main machine's own link to the relay is down for a moment (`relay` on the server's row).
    static func relayReconnecting(_ machine: MachineStatus) -> Bool { machine.role == "server" && machine.relay == "reconnecting" }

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
        if relayReconnecting(machine) { add(Copy.Machines.relayReconnecting) }
        if machine.revoked { add(Copy.Machines.removedFact) }
        else if machine.role != "server", !machine.isPhone {
            if let seen = machine.lastSeenAt.flatMap({ InboxAge.date($0) }) {
                // An offline light already says "last seen …": the time is not said twice.
                if !(machine.linkState == "offline" && light(machine) == .quiet) {
                    add(machine.connected ? Copy.Machines.heardFrom(SleepEyebrow.ago(seen, now: now))
                                          : Copy.Machines.lastHeardFrom(SleepEyebrow.ago(seen, now: now)))
                }
            } else if !machine.connected {
                add(Copy.Machines.neverHeard)
            }
        }
        return [displayName(machine), facts.joined(separator: " · ")].joined(separator: ": ")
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

    // MARK: Setup per machine (2026-11-30)

    /// A setup item's state, any word the backend sends outside the five reading as `needs_fix`.
    enum SetupState: String { case ok, notConnected = "not_connected", missing, needsFix = "needs_fix", throughMain = "through_main" }

    static func setupState(_ item: MachineSetupItem) -> SetupState { SetupState(rawValue: item.state) ?? .needsFix }

    /// "Connected", "Not connected", "Not installed", "Needs a fix", "Through <main>". The machine's name is the Details
    /// sheet's title, so a row never repeats it (2026-12-01).
    static func setupWords(_ item: MachineSetupItem, machine: MachineStatus, in machines: [MachineStatus]) -> String {
        switch setupState(item) {
        case .ok: return Copy.Machines.setupOK
        case .notConnected: return Copy.Machines.setupNotConnectedHere
        case .missing: return Copy.Machines.setupMissingHere
        case .needsFix: return Copy.Machines.setupNeedsFix
        case .throughMain:
            return Copy.Machines.setupThrough(machines.first { isHome($0, in: machines) }.map(displayName) ?? Copy.Machines.mainFallback)
        }
    }

    /// The panel's three groups, in order, empty ones left out: Plans (engine), Agents and GitHub (integration).
    static func setupGroups(_ setup: MachineSetup) -> [(title: String, items: [MachineSetupItem])] {
        [(Copy.Machines.setupPlans, setup.items.filter { $0.kind == "engine" }),
         (Copy.Machines.setupAgents, setup.items.filter { $0.kind == "agent" }),
         (Copy.Machines.setupGitHub, setup.items.filter { $0.kind != "engine" && $0.kind != "agent" })].filter { !$0.items.isEmpty }
    }

    static func checkedLine(_ setup: MachineSetup, now: Date = Date()) -> String? {
        setup.checkedAt.flatMap { InboxAge.date($0) }.map { Copy.Machines.setupChecked(SleepEyebrow.ago($0, now: now)) }
    }

    /// The panel's one button: only on the main machine (it holds the master token), never for a phone or a removed one.
    static func canCheckSetup(_ machine: MachineStatus, in machines: [MachineStatus]) -> Bool {
        isMainHere(machines) && !machine.isPhone && !machine.revoked
    }

    // MARK: Keys per machine (2026-11-30)

    /// "····ab12" from a hint the backend sends as the last four (or already dotted).
    static func hintText(_ hint: String?) -> String? {
        guard let hint, !hint.isEmpty else { return nil }
        let tail = hint.trimmingCharacters(in: CharacterSet(charactersIn: "·…. "))
        return "····" + tail
    }

    /// One line per provider: "<label> · Same key as <main>", "<label> · Own key ····ab12", or the change on its way.
    static func keyLine(_ item: MachineKeyItem, machine: MachineStatus, in machines: [MachineStatus]) -> String {
        let main = machines.first { isHome($0, in: machines) }.map(displayName) ?? Copy.Machines.mainFallback
        if machine.role == "server" { return Copy.Machines.keyLineMain(item.label, hint: hintText(item.hint)) }
        switch item.waiting {
        case "set": return Copy.Machines.keyLineWaiting(item.label, Copy.Machines.keySending)
        case "remove": return Copy.Machines.keyLineWaiting(item.label, Copy.Machines.keyRemoving)
        default: break
        }
        if item.sameAsMain == true { return Copy.Machines.keyLineSame(item.label, main: main) }
        return Copy.Machines.keyLineOwn(item.label, hint: hintText(item.hint))
    }

    /// "Gemini API key" → "Gemini": a key card's label without its suffix.
    static func brand(ofKeyCard label: String) -> String {
        label.hasSuffix(" API key") ? String(label.dropLast(" API key".count)) : label
    }

    /// "<label> refused this key. Nothing was saved." for each provider in `keys.refused`; `labels` maps a provider id.
    static func refusedLines(_ keys: MachineKeys, labels: [String: String]) -> [String] {
        keys.refused.map { p in Copy.Machines.keyRefused(labels[p] ?? keys.items.first { i in i.provider == p }?.label ?? p) }
    }

    /// Whether the main machine may change this computer's keys from here: master token only, a computer, that said its
    /// keys and does not manage them itself.
    static func keyActions(_ machine: MachineStatus, in machines: [MachineStatus]) -> KeyActions {
        guard isMainHere(machines), !machine.isPhone, !machine.revoked, !isHome(machine, in: machines),
              let keys = machine.keys else { return .hidden }
        return keys.managed == false ? .selfManaged : .available
    }

    enum KeyActions: Equatable { case hidden, selfManaged, available }

    /// Whether any press is still on its way (a key change, a setup check): the page asks again sooner meanwhile.
    static func hasOpenPress(_ machines: [MachineStatus]) -> Bool {
        machines.contains { $0.setup?.checkRequestedAt != nil || ($0.keys?.items.contains { $0.waiting != nil } ?? false) }
    }
}
