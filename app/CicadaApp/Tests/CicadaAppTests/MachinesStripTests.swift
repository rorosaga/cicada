import XCTest
@testable import CicadaApp

/// G212 — the Sleep page's machines: each by its own name; a machine's queue. 2026-11-24: drawn as chips in the title
/// row (a light, the name, a house for the home, what waits) and narrowing the Queue and Past sleeps.
final class MachinesStripTests: XCTestCase {
    private let wire = """
    {"devices": [
      {"id": null, "name": "Studio-Mac", "role": "server", "current": true, "connected": true, "how": "local",
       "lastSeenAt": "2026-10-22T10:00:00Z", "queue": 23},
      {"id": "dev_a", "name": "server-a", "role": "device", "current": false, "connected": true, "how": "tailscale",
       "lastSeenAt": "2026-10-22T09:59:00Z", "queue": 160},
      {"id": "dev_b", "name": "laptop-b", "role": "device", "connected": false, "how": null, "queue": 0}],
     "connectedWithinSeconds": 600}
    """

    func testTheWireDecodes() throws {
        let list = try JSONDecoder().decode(MachineStatusList.self, from: Data(wire.utf8))
        XCTAssertEqual(list.devices.map(\.id), ["server", "dev_a", "dev_b"])
        XCTAssertEqual(list.devices.map(\.name), ["Studio-Mac", "server-a", "laptop-b"])
        XCTAssertEqual(list.devices.map(\.queue), [23, 160, 0])
        // An older backend sends none of the 2026-11-24 keys: every one defaults to "nothing to say".
        XCTAssertEqual(list.devices.map(\.home), [false, false, false])
        XCTAssertEqual(list.devices.map(\.keepsCopy), [false, false, false])
        XCTAssertEqual(list.devices.map(\.revoked), [false, false, false])
        XCTAssertNil(list.devices[1].behind)
        XCTAssertNil(list.devices[1].unsent)
    }

    func testTheNewKeysDecodeAndTheMemberwiseInitDefaultsThem() throws {
        let row = try JSONDecoder().decode(MachineStatus.self, from: Data("""
        {"id": "dev_c", "name": "device-c", "role": "device", "connected": true, "how": "tailscale", "queue": 2,
         "home": true, "keepsCopy": true, "behind": 3, "unsent": 1, "revoked": false}
        """.utf8))
        XCTAssertTrue(row.home); XCTAssertTrue(row.keepsCopy)
        XCTAssertEqual(row.behind, 3); XCTAssertEqual(row.unsent, 1); XCTAssertFalse(row.revoked)
        let old = MachineStatus(deviceId: "x", name: "device-x", connected: true, how: nil, queue: 0)
        XCTAssertFalse(old.home); XCTAssertNil(old.behind); XCTAssertFalse(old.revoked)
    }

    // MARK: the chips

    private func machine(_ id: String?, _ name: String = "device-a", role: String = "device", connected: Bool = true,
                         how: String? = nil, queue: Int = 0, current: Bool = false, home: Bool = false,
                         keepsCopy: Bool = false, behind: Int? = nil, unsent: Int? = nil, revoked: Bool = false,
                         catchUp: MachineAwaySync? = nil, lastSeenAt: String? = nil, kind: String? = nil,
                         build: MachineBuild? = nil, update: String? = nil, updateRequestedAt: String? = nil,
                         syncedAt: String? = nil, awake: MachineAwake? = nil) -> MachineStatus {
        MachineStatus(deviceId: id, name: name, role: role, connected: connected, how: how, lastSeenAt: lastSeenAt,
                      queue: queue, current: current, catchUp: catchUp, home: home, keepsCopy: keepsCopy,
                      behind: behind, unsent: unsent, revoked: revoked, kind: kind, build: build, update: update,
                      updateRequestedAt: updateRequestedAt, syncedAt: syncedAt, awake: awake)
    }

    /// The light: green = heard from; amber = heard from and syncing, behind, or holding conversations it has not
    /// sent; grey = not heard from or removed, whatever it last reported. Never the accent.
    func testTheLightIsGreenAmberOrGrey() {
        XCTAssertEqual(MachinesStrip.light(machine("a")), .ok)
        XCTAssertEqual(MachinesStrip.light(machine("a", behind: 0)), .ok, "caught up is green")
        XCTAssertEqual(MachinesStrip.light(machine("a", behind: 3)), .attention)
        XCTAssertEqual(MachinesStrip.light(machine("a", unsent: 2)), .attention)
        XCTAssertEqual(MachinesStrip.light(machine("a", catchUp: MachineAwaySync(state: "reading"))), .attention)
        XCTAssertEqual(MachinesStrip.light(machine("a", catchUp: MachineAwaySync(state: "done"))), .ok)
        XCTAssertEqual(MachinesStrip.light(machine("a", connected: false)), .quiet)
        XCTAssertEqual(MachinesStrip.light(machine("a", connected: false, behind: 9, unsent: 4)), .quiet,
                       "a machine not heard from is grey; what it last reported is stale")
        XCTAssertEqual(MachinesStrip.light(machine("a", connected: true, revoked: true)), .quiet)
    }

    func testTheHouseIsTheBackendsHomeAndTheServerOnAnOlderBackend() {
        let server = machine(nil, "device-s", role: "server", home: false)
        let other = machine("b", "device-b")
        XCTAssertTrue(MachinesStrip.isHome(server, in: [server, other]), "an older backend names no home: the server is it")
        XCTAssertFalse(MachinesStrip.isHome(other, in: [server, other]))
        let moved = machine("b", "device-b", home: true)
        XCTAssertFalse(MachinesStrip.isHome(server, in: [server, moved]), "once the backend names one, only it wears the house")
        XCTAssertTrue(MachinesStrip.isHome(moved, in: [server, moved]))
    }

    func testTheCountIsShownOnlyAboveZeroAndARemovedDeviceSaysSo() {
        XCTAssertNil(MachinesStrip.chipCount(machine("a", queue: 0)))
        XCTAssertEqual(MachinesStrip.chipCount(machine("a", queue: 3)), 3)
        XCTAssertEqual(MachinesStrip.displayName(machine("a", "device-a")), "device-a")
        XCTAssertEqual(MachinesStrip.displayName(machine("a", "device-a", revoked: true)), "device-a (removed)")
        XCTAssertEqual(MachinesStrip.displayName(machine("a", "Removed device", revoked: true)), "Removed device",
                       "the backend's own placeholder is not said twice")
    }

    /// The light is never alone: the help (and the VoiceOver label) says it in words.
    func testTheHelpSaysWhatTheLightAndTheHouseMean() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let fiveMin = ISO8601DateFormatter().string(from: now.addingTimeInterval(-5 * 60))
        let server = machine(nil, "device-s", role: "server", home: true, keepsCopy: true)
        let behind = machine("b", "device-b", how: "tailscale", queue: 2, keepsCopy: true, behind: 3, lastSeenAt: fiveMin)
        let all = [server, behind]
        XCTAssertEqual(MachinesStrip.help(server, in: all, now: now), "device-s — online · the main machine, runs Sleep")
        XCTAssertEqual(MachinesStrip.help(behind, in: all, now: now),
                       "device-b — 3 changes behind · keeps a copy over Tailscale · 2 waiting · heard from 5 min ago")
        let gone = machine("c", "device-c", connected: false, lastSeenAt: fiveMin)
        XCTAssertEqual(MachinesStrip.help(gone, in: all + [gone], now: now), "device-c — offline · last heard from 5 min ago")
        let never = machine("d", "device-d", connected: false)
        XCTAssertEqual(MachinesStrip.help(never, in: all + [never], now: now), "device-d — offline · not heard from yet")
        let removed = machine("e", "device-e", queue: 1, revoked: true)
        XCTAssertEqual(MachinesStrip.help(removed, in: all + [removed], now: now),
                       "device-e (removed) — removed · 1 waiting · removed, its conversations still wait")
        let unsent = machine("f", "device-f", unsent: 1)
        XCTAssertTrue(MachinesStrip.help(unsent, in: all + [unsent], now: now).contains("1 conversation not sent yet"))
    }

    /// A card says the machine it came from only when it is another one, and only with two machines or more.
    func testACardNamesAnotherMachineNeverThisOneOrTheOnlyOne() throws {
        let server = machine(nil, "device-s", role: "server", current: true)
        let other = machine("dev_a", "device-a")
        let episodes = try JSONDecoder().decode([EpisodeQueueItem].self, from: Data("""
        [{"id": "e1", "timestamp": "2026-10-22T08:00:00Z", "source": "mcp", "preview": "", "processed": false},
         {"id": "e2", "timestamp": "2026-10-22T08:00:00Z", "source": "mcp", "preview": "", "processed": false,
          "device": "dev_a"}]
        """.utf8))
        XCTAssertNil(MachinesStrip.originName(of: episodes[0], in: [server, other]), "this computer's own: no name")
        XCTAssertEqual(MachinesStrip.originName(of: episodes[1], in: [server, other]), "device-a")
        XCTAssertNil(MachinesStrip.originName(of: episodes[1], in: [server]), "one machine has nothing to tell apart")
        // On a client, the server is the other machine.
        let client = machine("dev_a", "device-a", current: true)
        let home = machine(nil, "device-s", role: "server")
        XCTAssertEqual(MachinesStrip.originName(of: episodes[0], in: [home, client]), "device-s")
        XCTAssertNil(MachinesStrip.originName(of: episodes[1], in: [home, client]))
        let item = episodes[1]
        XCTAssertTrue(EpisodeRowText.footer(item, target: nil, machine: "device-a").contains("device-a"))
        XCTAssertFalse(EpisodeRowText.footer(item, target: nil).contains("device-a"))
    }

    func testAMachinesQueueIsItsOwnEpisodesAndTheServersHaveNoDevice() throws {
        let list = try JSONDecoder().decode(MachineStatusList.self, from: Data(wire.utf8))
        let episodes = try JSONDecoder().decode([EpisodeQueueItem].self, from: Data("""
        [{"id": "e1", "timestamp": "2026-10-22T08:00:00Z", "source": "mcp", "preview": "", "processed": false},
         {"id": "e2", "timestamp": "2026-10-22T08:00:00Z", "source": "mcp", "preview": "", "processed": false,
          "device": "dev_a"}]
        """.utf8))
        XCTAssertEqual(MachinesStrip.episodes(episodes, machine: list.devices[0]).map(\.id), ["e1"])
        XCTAssertEqual(MachinesStrip.episodes(episodes, machine: list.devices[1]).map(\.id), ["e2"])
        XCTAssertEqual(MachinesStrip.episodes(episodes, machine: nil).count, 2)
    }

    /// The strip's poll lives on the view model (no Sleep view reaches `APIClient`, R-Z10); a failed poll keeps the
    /// last answer rather than blanking the strip.
    @MainActor
    func testThePollKeepsTheLastAnswerWhenOneFails() async throws {
        let list = try JSONDecoder().decode(MachineStatusList.self, from: Data(wire.utf8))
        var replies: [Result<MachineStatusList, Error>] = [.success(list), .failure(URLError(.notConnectedToInternet))]
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let vm = SleepViewModel(store: store, fetchMachines: { try replies.removeFirst().get() })
        XCTAssertTrue(vm.machines.isEmpty)
        await vm.loadMachines()
        XCTAssertEqual(vm.machines.map(\.id), ["server", "dev_a", "dev_b"])
        await vm.loadMachines()
        XCTAssertEqual(vm.machines.map(\.id), ["server", "dev_a", "dev_b"], "a failed poll never blanks the strip")
    }

    // MARK: 2026-11-30 — the Devices row: builds, phones, the main tag, the update press

    private let newer = MachineBuild(version: "0.9.2", commit: "aaaaaaaaaaaa", updatable: true)
    private let older = MachineBuild(version: "0.9.1", commit: "bbbbbbbbbbbb", updatable: true)

    /// An older backend sends none of the new keys; so does a body whose new keys are in a shape nobody expects.
    func testTheNewKeysDecodeAndAnOlderBackendsBodyReadsAsNothingToSay() throws {
        let row = try JSONDecoder().decode(MachineStatus.self, from: Data("""
        {"id": "dev_c", "name": "device-c", "role": "device", "connected": true, "queue": 0, "kind": "full",
         "build": {"version": "0.9.1", "commit": "bbbbbbbbbbbb", "committedAt": "2026-11-29T10:00:00Z",
                   "updatable": true, "updater": {"updatedAt": "2026-11-29T11:00:00Z", "checkedAt": "2026-11-30T09:00:00Z"}},
         "update": "behind", "updateRequestedAt": "2026-11-30T10:00:00Z", "syncedAt": "2026-11-30T09:59:00Z",
         "awake": {"on": true, "state": "holding", "level": "warn", "words": "Can't keep this machine awake",
                   "until": null, "lines": []}}
        """.utf8))
        XCTAssertFalse(row.isPhone)
        XCTAssertEqual(row.build?.version, "0.9.1"); XCTAssertEqual(row.build?.updatable, true)
        XCTAssertEqual(row.build?.updater?.checkedAt, "2026-11-30T09:00:00Z")
        XCTAssertEqual(row.updateState, .behind)
        XCTAssertEqual(row.updateRequestedAt, "2026-11-30T10:00:00Z"); XCTAssertEqual(row.syncedAt, "2026-11-30T09:59:00Z")
        XCTAssertEqual(row.awake?.isWarning, true)

        let old = try JSONDecoder().decode(MachineStatus.self, from: Data("""
        {"id": "dev_d", "name": "device-d", "role": "device", "connected": true, "queue": 0}
        """.utf8))
        XCTAssertNil(old.kind); XCTAssertNil(old.build); XCTAssertNil(old.awake); XCTAssertNil(old.syncedAt)
        XCTAssertEqual(old.updateState, .unknown, "no claim about versions")

        let odd = try JSONDecoder().decode(MachineStatus.self, from: Data("""
        {"id": "dev_e", "name": "device-e", "connected": true, "queue": 1, "build": "none", "update": 7, "awake": []}
        """.utf8))
        XCTAssertNil(odd.build); XCTAssertNil(odd.awake); XCTAssertEqual(odd.updateState, .unknown)
        XCTAssertEqual(odd.queue, 1, "a bad new key never costs the row")
    }

    func testAComputerBehindIsAmberAndSaysUpdateNeeded() {
        let behind = machine("b", update: "behind")
        XCTAssertEqual(MachinesStrip.light(behind), .attention)
        XCTAssertEqual(MachinesStrip.statusWord(behind), "update needed")
        XCTAssertEqual(MachinesStrip.light(machine("b", update: "current")), .ok)
        XCTAssertEqual(MachinesStrip.statusWord(machine("b", update: "current")), "online and up to date")
        XCTAssertEqual(MachinesStrip.statusWord(machine("b", update: "unknown")), "online", "no claim about versions")
        XCTAssertEqual(MachinesStrip.statusWord(machine("b")), "online")
        // A device that is ahead is not an error on the device.
        XCTAssertEqual(MachinesStrip.light(machine("b", update: "ahead")), .ok)
        // Offline wins over everything it last said.
        XCTAssertEqual(MachinesStrip.light(machine("b", connected: false, update: "behind")), .quiet)
        XCTAssertEqual(MachinesStrip.statusWord(machine("b", connected: false, update: "behind")), "offline")
    }

    func testAPhoneIsNeverOfflineNorBehind() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let fiveMin = ISO8601DateFormatter().string(from: now.addingTimeInterval(-5 * 60))
        let phone = machine("p", "Example Phone", connected: false, lastSeenAt: fiveMin, kind: "capture", update: "behind")
        XCTAssertEqual(MachinesStrip.light(phone), .quiet)
        XCTAssertEqual(MachinesStrip.statusWord(phone, now: now), "last sent 5 min ago")
        XCTAssertFalse(MachinesStrip.help(phone, in: [phone], now: now).contains("offline"))
        XCTAssertEqual(MachinesStrip.help(phone, in: [phone], now: now), "Example Phone — last sent 5 min ago")
        XCTAssertEqual(MachinesStrip.statusWord(machine("p", connected: false, kind: "capture"), now: now), "nothing sent yet")
        // Connected, a phone is green even if a body says "behind": its app is its own version line.
        let live = machine("p", lastSeenAt: fiveMin, kind: "capture", update: "behind")
        XCTAssertEqual(MachinesStrip.light(live), .ok)
        XCTAssertEqual(MachinesStrip.statusWord(live, now: now), "online")
        XCTAssertEqual(MachineChip.glyph(live), "iphone")
        XCTAssertEqual(MachineChip.glyph(machine("c", kind: "full")), "laptopcomputer")
        XCTAssertEqual(MachineChip.glyph(machine(nil, role: "server")), "laptopcomputer")
    }

    func testTheMainMachineIsAmberWhenCaffeinateCannotKeepItAwake() {
        let warn = MachineAwake(on: true, state: "on_battery", level: "warn", words: "On battery: Sleep may be missed")
        let main = machine(nil, "studio-example", role: "server", home: true, awake: warn)
        XCTAssertEqual(MachinesStrip.light(main), .attention)
        XCTAssertEqual(MachinesStrip.statusWord(main), "on battery: Sleep may be missed")
        let fine = machine(nil, "studio-example", role: "server", home: true, awake: MachineAwake(on: true, level: "ok", words: "Off"))
        XCTAssertEqual(MachinesStrip.light(fine), .ok)
    }

    func testTheMainTagFollowsTheHomeAndCopyLivesInCopy() {
        XCTAssertEqual(Copy.Machines.mainTag, "main")
        let server = machine(nil, "studio-example", role: "server", home: true)
        let copy = machine("c", "server-example", home: false)
        XCTAssertTrue(MachinesStrip.isHome(server, in: [server, copy]))
        XCTAssertFalse(MachinesStrip.isHome(copy, in: [server, copy]))
        XCTAssertTrue(MachinesStrip.help(server, in: [server, copy]).contains("main machine"))
    }

    func testTheUpdatePressIsOfferedOnlyOnTheMainMachineAndOnlyForAComputerBehind() {
        let main = machine(nil, "studio-example", role: "server", current: true, home: true, build: newer)
        let behind = machine("c", "server-example", build: older, update: "behind")
        let current = machine("d", "laptop-example", update: "current")
        let phone = machine("p", "Example Phone", kind: "capture", update: "unknown")
        let all = [main, behind, current, phone]
        XCTAssertTrue(MachinesStrip.isMainHere(all))
        XCTAssertEqual(MachinesStrip.updateAction(behind, in: all), .available)
        XCTAssertEqual(MachinesStrip.updateAction(current, in: all), .none)
        XCTAssertEqual(MachinesStrip.updateAction(phone, in: all), .none)
        XCTAssertEqual(MachinesStrip.updateAction(main, in: all), .none, "the main machine never asks itself")
        let open = machine("c", "server-example", build: older, update: "behind", updateRequestedAt: "2026-11-30T10:00:00Z")
        XCTAssertEqual(MachinesStrip.updateAction(open, in: [main, open]), .updating)
        // On a copy (the current row is not the home) the route is refused, so no button.
        let here = machine("c", "server-example", current: true, build: older, update: "behind")
        let home = machine(nil, "studio-example", role: "server", home: true, build: newer)
        XCTAssertFalse(MachinesStrip.isMainHere([home, here]))
        XCTAssertEqual(MachinesStrip.updateAction(here, in: [home, here]), .none)
        // An older backend names no `current`: nothing is offered.
        XCTAssertEqual(MachinesStrip.updateAction(behind, in: [machine(nil, role: "server"), behind]), .none)
    }

    func testTheDetailComparesTheVersionAndSaysAnAheadComputerMeansTheMainOneIsBehind() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let fiveMin = ISO8601DateFormatter().string(from: now.addingTimeInterval(-5 * 60))
        let main = machine(nil, "studio-example", role: "server", current: true, home: true, build: older,
                           awake: MachineAwake(on: true, level: "ok", words: "Keeping awake for Sleep"))
        let ahead = machine("a", "laptop-example", build: newer, update: "ahead", syncedAt: fiveMin)
        let behind = machine("b", "server-example", build: MachineBuild(version: "0.9.0"), update: "behind")
        let all = [main, ahead, behind]
        let behindDetail = MachinesStrip.detail(behind, in: all, now: now)
        XCTAssertEqual(behindDetail.status, "Update needed")
        XCTAssertEqual(behindDetail.version, "Version 0.9.0")
        XCTAssertEqual(behindDetail.compare, "The main machine runs 0.9.1 · bbbbbbbbbbbb")
        let aheadDetail = MachinesStrip.detail(ahead, in: all, now: now)
        XCTAssertEqual(aheadDetail.compare, "Newer than the main machine", "never an error on the device")
        XCTAssertTrue(aheadDetail.synced?.hasPrefix("Synced 5 min") == true, "\(aheadDetail.synced ?? "")")
        XCTAssertEqual(MachinesStrip.statusWord(ahead), "online")
        let mainDetail = MachinesStrip.detail(main, in: all, now: now)
        XCTAssertEqual(mainDetail.compare, Copy.Machines.nobodyUpdates(1))
        XCTAssertEqual(mainDetail.awake, "Keeping awake for Sleep")
        XCTAssertNil(MachinesStrip.detail(behind, in: all, now: now).awake)
        let phone = machine("p", "Example Phone", kind: "capture", build: MachineBuild(version: "1.2"), update: "unknown")
        XCTAssertNil(MachinesStrip.detail(phone, in: all + [phone], now: now).compare)
        XCTAssertEqual(MachinesStrip.detail(phone, in: all + [phone], now: now).version, "Version 1.2")
    }

    @MainActor
    func testAPressSendsOnceAndARefusalKeepsTheBackendsSentence() async throws {
        var list = try JSONDecoder().decode(MachineStatusList.self, from: Data(wire.utf8))
        list.devices[1].update = "behind"; list.devices[2].update = "behind"
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        var sent: [String] = []
        var refuse = false
        let vm = SleepViewModel(store: store, fetchMachines: { list }, postUpdate: { id in
            sent.append(id)
            if refuse { throw APIError.httpError(409, #"{"code":"update_not_possible","detail":"This computer updates itself."}"#) }
        })
        await vm.loadMachines()
        let target = vm.machines[1]
        await vm.requestUpdate(target)
        XCTAssertEqual(sent, ["dev_a"]); XCTAssertTrue(vm.updatePressed.contains("dev_a"))
        XCTAssertNil(vm.updateProblems["dev_a"])
        refuse = true
        await vm.requestUpdate(vm.machines[2])
        XCTAssertEqual(vm.updateProblems["dev_b"], "This computer updates itself.", "shown as it came")
    }
}
