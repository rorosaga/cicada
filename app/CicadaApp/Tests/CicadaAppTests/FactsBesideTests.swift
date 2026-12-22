import XCTest
import CicadaUI
@testable import CicadaApp

/// G290: the facts a very long page keeps beside it are read a part at a time, when the person asks.
@MainActor
final class FactsBesideTests: XCTestCase {
    private struct Down: Error {}

    func testPartsAreReadInOrderUntilEveryFactIsShown() async {
        let held = FactsBeside()
        XCTAssertEqual(held.title(count: 1_200), "\(1_200.formatted()) older facts")
        var asked: [Int] = []
        func read(_ id: String, _ offset: Int) -> OlderFacts {
            asked.append(offset)
            return OlderFacts(total: 3, facts: offset == 0 ? ["Uses [[Beta]]", "Weighs 3 g"] : ["Is teal"])
        }
        await held.more("alpha-project", read: read)
        XCTAssertEqual(held.title(count: 3), "1 more")
        await held.more("alpha-project", read: read)
        XCTAssertEqual(asked, [0, 2])
        XCTAssertEqual(held.markdown, "- Uses [[Beta]]\n- Weighs 3 g\n- Is teal")
        XCTAssertNil(held.title(count: 3))
    }

    func testAFailedReadKeepsWhatIsShownAndCanBeAskedAgain() async {
        let held = FactsBeside()
        await held.more("alpha-project") { _, _ in throw Down() }
        XCTAssertTrue(held.failed)
        XCTAssertEqual(held.title(count: 2), "2 older facts")
        await held.more("alpha-project") { _, _ in OlderFacts(total: 1, facts: ["Is teal"]) }
        XCTAssertFalse(held.failed)
        XCTAssertNil(held.title(count: 1))
    }

    func testAnOlderBackendSendsNoCount() throws {
        let json = #"{"id":"a","name":"A","type":"project","status":"active","confidence":0.5,"created":"","lastReferenced":"","decayRate":0.1"#
        XCTAssertEqual(try JSONDecoder().decode(Entity.self, from: Data((json + "}").utf8)).olderFacts, 0)
        XCTAssertEqual(try JSONDecoder().decode(Entity.self, from: Data((json + #","olderFacts":7}"#).utf8)).olderFacts, 7)
    }
}
