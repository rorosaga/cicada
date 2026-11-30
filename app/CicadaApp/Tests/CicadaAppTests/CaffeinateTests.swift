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
