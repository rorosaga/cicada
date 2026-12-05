import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G252 — this computer's own "Agents may run tests on this computer": the wire shape, the switch, its words.
@MainActor
final class TestsAllowedSwitchTests: XCTestCase {
    func testTheWireShapeAndTheLine() throws {
        let json = """
        {"kinds":{"test":{"on":true,"label":"run tests","jobsToday":2,"minutesToday":7.4,"maxJobs":12,
        "maxMinutes":60,"jobMinutes":10,"running":0}}}
        """
        let all = try JSONDecoder().decode(JobsAllowed.self, from: Data(json.utf8))
        let test = try XCTUnwrap(all.kinds["test"])
        XCTAssertTrue(test.on)
        XCTAssertEqual(Copy.Machines.testsAllowedLine(test), "2 of 12 runs and 7 of 60 minutes in the last 24 hours")
        var busy = test
        busy.running = 1
        XCTAssertTrue(Copy.Machines.testsAllowedLine(busy).hasPrefix("Running one now · 2 of 12"))
    }

    func testTheSwitchSendsAndKeepsTheAnswer() async {
        var sent: [Bool] = []
        let model = TestsAllowedModel(deps: .init(
            fetch: { JobsAllowed(kinds: ["test": JobsKind(on: false)]) },
            set: { on in sent.append(on); return JobsAllowed(kinds: ["test": JobsKind(on: on)]) }))
        await model.load()
        XCTAssertEqual(model.test?.on, false)
        await model.set(true)
        XCTAssertEqual(sent, [true])
        XCTAssertEqual(model.test?.on, true)
        XCTAssertNil(model.problem)
    }
}
