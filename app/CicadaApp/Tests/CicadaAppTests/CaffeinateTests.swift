import SwiftUI
import XCTest
@testable import CicadaApp

/// G243, ROR-161 — Caffeinate's wire and the one model the mug button and its popover share.
@MainActor
final class CaffeinateTests: XCTestCase {
    func testDecodesTheStatusAndToleratesAnOlderOrNewerServer() throws {
        let json = #"{"on":true,"state":"waits_power","level":"warn","words":"Lid closed: needs power","until":null,"lines":[]}"#
        let status = try JSONDecoder().decode(CaffeinateStatus.self, from: Data(json.utf8))
        XCTAssertTrue(status.on && status.warns && status.applies)
        XCTAssertEqual(status.words, "Lid closed: needs power")
        // A state this build does not know still shows its words; missing fields read as off and quiet.
        let later = try JSONDecoder().decode(CaffeinateStatus.self, from: Data(#"{"on":true,"state":"something_new","words":"Hi"}"#.utf8))
        XCTAssertTrue(later.applies && !later.warns)
        XCTAssertEqual(try JSONDecoder().decode(CaffeinateStatus.self, from: Data("{}".utf8)), CaffeinateStatus())
        // A machine that never sleeps has nothing to switch: no button.
        XCTAssertFalse(CaffeinateStatus(state: "not_needed").applies)
    }

    func testTheSwitchWritesThenReadsTheStatusAgainAndAFailureChangesNothing() async {
        var served = CaffeinateStatus(on: false, state: "off", words: "Off")
        var writes: [Bool] = []
        var fail = false
        let model = CaffeinateModel(fetch: { served }, write: { on in
            if fail { throw URLError(.cannotConnectToHost) }
            writes.append(on)
            served = CaffeinateStatus(on: on, state: on ? "ready" : "off", words: on ? "Stays awake while Sleep reads" : "Off")
        })
        await model.load()
        XCTAssertEqual(model.status?.on, false)
        await model.set(true)
        XCTAssertEqual(writes, [true])
        XCTAssertEqual(model.status?.state, "ready")
        XCTAssertFalse(model.writeFailed)
        fail = true
        await model.set(false)
        XCTAssertEqual(model.status?.on, true, "a failed write keeps what the server still has")
        XCTAssertTrue(model.writeFailed)
    }

    func testTheLabelSaysTheStateInWords() {
        XCTAssertEqual(Copy.caffeinateLabel(on: false, words: "Off"), "Caffeinate, off.")
        XCTAssertEqual(Copy.caffeinateLabel(on: true, words: "Keeping awake for Sleep"), "Caffeinate, on. Keeping awake for Sleep.")
    }
}

/// G243 — a run's record says how long the Mac slept while it read.
final class CaffeinateRunLineTests: XCTestCase {
    func testARunThatSleptSaysSoAndWhy() throws {
        let json = #"{"id":"r1","sleptMs":22320000,"awake":{"held":false,"blocked":"waits_power"}}"#
        let ref = try JSONDecoder().decode(SleepRunRef.self, from: Data(json.utf8))
        XCTAssertEqual(ref.awake?.blocked, "waits_power")
        let line = try XCTUnwrap(RunPresentation.asleep(ref))
        XCTAssertTrue(line.hasPrefix("This Mac slept for ") && line.hasSuffix("Caffeinate needed power to keep it awake."), line)
        XCTAssertTrue(try XCTUnwrap(RunPresentation.asleep(SleepRunRef(id: "a", sleptMs: 600_000))).hasSuffix("Caffeinate was off."))
        XCTAssertNil(RunPresentation.asleep(SleepRunRef(id: "b", sleptMs: 30_000)), "a moment asleep explains nothing")
        XCTAssertNil(RunPresentation.asleep(try JSONDecoder().decode(SleepRunRef.self, from: Data(#"{"id":"old"}"#.utf8))))
    }
}

/// The popover lays out in both states. With `CAFFEINATE_SHOT_DIR` set it also writes each as a PNG for a PR.
@MainActor
final class CaffeinatePopoverRenderTests: XCTestCase {
    func testThePopoverRendersOnAndWarned() async throws {
        let states: [(String, CaffeinateStatus)] = [
            ("off", CaffeinateStatus(on: false, state: "off", words: "Off")),
            ("ready", CaffeinateStatus(on: true, state: "ready", words: "Stays awake from 02:50 until Sleep finishes")),
            ("warn", CaffeinateStatus(on: true, state: "waits_power", level: "warn", words: "Lid closed: needs power")),
            ("clamshell", CaffeinateStatus(on: true, state: "holding", words: "Keeping awake for Sleep",
                                           lines: ["Lid closed, external display: fully awake"])),
        ]
        for (name, status) in states {
            let model = CaffeinateModel(fetch: { status }, write: { _ in })
            await model.load()
            let renderer = ImageRenderer(content: CaffeinatePopover(model: model))
            renderer.scale = 2
            let image = try XCTUnwrap(renderer.nsImage, name)
            XCTAssertGreaterThan(image.size.height, 60, name)
            if let dir = ProcessInfo.processInfo.environment["CAFFEINATE_SHOT_DIR"],
               let tiff = image.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
               let png = rep.representation(using: .png, properties: [:]) {
                try png.write(to: URL(fileURLWithPath: dir).appendingPathComponent("caffeinate-\(name).png"))
            }
        }
    }
}

/// G243, Caffeinate in the menu bar (owner 2026-11-30): a mug on the worm while the Mac is held, and the menu's line.
final class CaffeinateMenuBarTests: XCTestCase {
    func testTheMugIsDrawnOnlyWhileHeldInTheEmptyCorner() {
        for state in [BookwormState.sleeping(stage: 3), .happy, .awake, .curious(count: 7)] {
            let plain = BookwormOverlays.grid(for: state)
            let held = BookwormOverlays.grid(for: state, keepingAwake: true)
            XCTAssertEqual(BookwormOverlays.grid(for: state, keepingAwake: false), plain)
            for r in 0..<BookwormOverlays.size {
                for (c, (a, b)) in zip(plain[r], held[r]).enumerated() where a != b {
                    XCTAssertTrue((11...15).contains(r) && (0...5).contains(c), "\(state) changed (\(r), \(c))")
                }
            }
            XCTAssertEqual(Array(held[11]).prefix(4).map(String.init).joined(), "aaaa", "\(state)")
        }
    }

    func testTheCountPillAndTheStageDotsStayWhole() {
        let pill = BookwormOverlays.badgeOverlay(150)
        let held = BookwormOverlays.grid(for: .curious(count: 150), keepingAwake: true)
        for r in 0..<BookwormOverlays.size {
            for (c, ch) in pill[r].enumerated() where ch != "." { XCTAssertEqual(Array(held[r])[c], ch, "(\(r), \(c))") }
        }
        XCTAssertEqual(BookwormOverlays.grid(for: .sleeping(stage: 2), keepingAwake: true)[17],
                       BookwormOverlays.stageDots(2)[17])
    }

    func testOnlyAHoldNowCountsNeverAPlannedOrRefusedOne() {
        func hold(_ on: Bool, _ state: String) -> (Bool, Bool) {
            let h = MenuBarManager.caffeinateHold(CaffeinateStatus(on: on, state: state))
            return (h.holding, h.onBattery)
        }
        XCTAssertTrue(hold(true, "holding") == (true, false))
        XCTAssertTrue(hold(true, "on_battery") == (true, true))
        for state in ["ready", "waits_power", "cooling", "not_needed", "unavailable", "off"] {
            XCTAssertTrue(hold(true, state) == (false, false), state)
        }
        XCTAssertTrue(hold(false, "holding") == (false, false))
        XCTAssertTrue(MenuBarManager.caffeinateHold(nil) == (false, false))
    }

    func testTheMenuLineAndTheHoverText() {
        XCTAssertEqual(Copy.MenuBar.caffeinateLine(onBattery: false), "Keeping this Mac awake for Sleep · until it finishes")
        XCTAssertTrue(Copy.MenuBar.caffeinateLine(onBattery: true).contains("plugging in is recommended"))
        XCTAssertEqual(MenuBarManager.withCaffeinate("Cicada — Asleep", false), "Cicada — Asleep")
        XCTAssertEqual(MenuBarManager.withCaffeinate("Cicada — Asleep", true),
                       "Cicada — Asleep · keeping this Mac awake for Sleep")
    }
}

/// G243, clamshell mode (owner 2026-11-30): the screen-off switch, on by default, written like the main one.
@MainActor
final class CaffeinateScreenOffTests: XCTestCase {
    func testDecodesOnWhenAnOlderServerSaysNothing() throws {
        let old = try JSONDecoder().decode(CaffeinateStatus.self, from: Data(#"{"on": true, "state": "ready"}"#.utf8))
        XCTAssertTrue(old.screenOff)
        let off = try JSONDecoder().decode(CaffeinateStatus.self, from: Data(#"{"on": true, "screenOff": false}"#.utf8))
        XCTAssertFalse(off.screenOff)
        XCTAssertEqual(SleepRunOptionsChange.keepAwakeScreenOff(false).body as? [String: Bool], ["keepAwakeScreenOff": false])
    }

    func testTheSwitchIsWrittenAndRolledBackOnFailure() async {
        var server = CaffeinateStatus(on: true, state: "holding", screenOff: true)
        var sent: [Bool] = []
        let model = CaffeinateModel(fetch: { server }, write: { _ in },
                                    writeScreenOff: { on in sent.append(on); server.screenOff = on })
        await model.load()
        await model.setScreenOff(false)
        XCTAssertEqual(sent, [false])
        XCTAssertEqual(model.status?.screenOff, false)
        let failing = CaffeinateModel(fetch: { server }, write: { _ in },
                                      writeScreenOff: { _ in throw URLError(.notConnectedToInternet) })
        await failing.load()
        await failing.setScreenOff(true)
        XCTAssertEqual(failing.status?.screenOff, false, "rolled back")
        XCTAssertTrue(failing.writeFailed)
    }
}

/// The manual keep-awake in the menu bar (owner 2026-11-30): its title, its submenu, and what a click asks.
@MainActor
final class KeepAwakeMenuTests: XCTestCase {
    private func defaults() -> UserDefaults {
        let d = UserDefaults(suiteName: "KeepAwakeMenuTests")!
        d.removePersistentDomain(forName: "KeepAwakeMenuTests")
        return d
    }

    func testTheTitleSaysTheTimeLeft() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let until = ISO8601DateFormatter().string(from: now.addingTimeInterval(3 * 3600 + 12 * 60 + 30))
        XCTAssertEqual(KeepAwakeMenu.title(CaffeinateManual(), now: now), "Keep this Mac awake")
        XCTAssertEqual(KeepAwakeMenu.title(CaffeinateManual(on: true, until: until), now: now),
                       "Keeping this Mac awake · 3 h 12 m left")
        XCTAssertEqual(KeepAwakeMenu.title(CaffeinateManual(on: true), now: now),
                       "Keeping this Mac awake · until you turn it off")
        let soon = ISO8601DateFormatter().string(from: now.addingTimeInterval(7 * 60 + 5))
        XCTAssertEqual(KeepAwakeMenu.title(CaffeinateManual(on: true, until: soon), now: now), "Keeping this Mac awake · 7 m left")
    }

    func testTheSubmenuOffAndOn() {
        let menu = KeepAwakeMenu(defaults: defaults())
        menu.model = CaffeinateModel(fetch: { CaffeinateStatus() })
        let off = menu.items()
        XCTAssertEqual(off.count, 1)
        let titles = off[0].submenu!.items.map(\.title)
        XCTAssertEqual(titles, ["Until I turn it off", "For 1 hour", "For 4 hours", "Until tomorrow morning", "",
                                "Keep the screen on", "Screen can turn off"])
        XCTAssertEqual(off[0].submenu!.items[5].state, .on, "the screen stays on by default, like caffeinate -dimsu")
        XCTAssertTrue(off[0].submenu!.items.allSatisfy { $0.isSeparatorItem || $0.target === menu })
    }

    func testOnBatteryItWarnsAndTurnOffShows() async {
        let menu = KeepAwakeMenu(defaults: defaults())
        let on = CaffeinateStatus(manual: CaffeinateManual(on: true, screenOn: false, words: "Kept awake by you", onBattery: true))
        menu.model = CaffeinateModel(fetch: { on })
        await menu.model.load()
        let items = menu.items()
        XCTAssertEqual(items.map(\.title), ["Keeping this Mac awake · until you turn it off", "On battery: plugging in is recommended"])
        XCTAssertFalse(items[1].isEnabled)
        let sub = items[0].submenu!.items
        XCTAssertEqual(sub.last?.title, "Turn off")
        XCTAssertEqual(sub.first { $0.title == "Screen can turn off" }?.state, .on, "the hold's own choice")
    }

    func testAClickAsksTheBackendAndTheAnswerIsTheStatus() async {
        var asked: [KeepAwakeAction] = []
        let model = CaffeinateModel(fetch: { CaffeinateStatus() }, keepAwakeCall: { action in
            asked.append(action)
            return CaffeinateStatus(manual: CaffeinateManual(on: action != .stop, until: nil, screenOn: true))
        })
        let started = await model.keepAwake(.start("4h", screenOn: true))
        XCTAssertTrue(started)
        XCTAssertEqual(model.status?.manual.on, true)
        let stopped = await model.keepAwake(.stop)
        XCTAssertTrue(stopped)
        XCTAssertEqual(model.status?.manual.on, false)
        XCTAssertEqual(asked, [.start("4h", screenOn: true), .stop])
        let failing = CaffeinateModel(fetch: { CaffeinateStatus() }, keepAwakeCall: { _ in throw URLError(.timedOut) })
        let failed = await failing.keepAwake(.stop)
        XCTAssertFalse(failed)
    }

    func testAnOlderServerHasNoManualHold() throws {
        let s = try JSONDecoder().decode(CaffeinateStatus.self, from: Data(#"{"on": true, "state": "holding"}"#.utf8))
        XCTAssertFalse(s.manual.on)
        XCTAssertEqual(MenuBarManager.withCaffeinate("Cicada — Happy", false, manual: true), "Cicada — Happy · keeping this Mac awake")
    }
}
