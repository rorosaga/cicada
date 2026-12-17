import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G253 — an agent's decision for the person: the kind decodes with its record, is drawn as a top card (never a question
/// row), and the card says who asked and how long it waits. Invented values only.
final class DecisionCardTests: XCTestCase {
    static let json = """
    {"id": "inbox-31", "kind": "decision", "requiredInput": "choice", "status": "pending", "entityId": "",
     "entityName": "", "title": "Expose Cicada on 443?", "question": "Expose Cicada on 443?", "createdDate": "2026-12-01",
     "options": [{"key": "a", "label": "Tailscale Funnel", "recommended": true}, {"key": "b", "label": "Desktop only"}],
     "decision": {"why": "Free and stable.", "expiresAt": "2026-12-04T11:00:00Z", "hoursLeft": 71, "state": "open",
                  "askedBy": {"author": "claude-code", "harness": "claude-code", "title": "alpha-agent"}}}
    """

    func testTheDecisionDecodesAsATopCard() throws {
        let item = try JSONDecoder().decode(InboxItem.self, from: Data(Self.json.utf8))
        XCTAssertEqual(item.kind, .decision)
        XCTAssertTrue(item.isTopCard)
        XCTAssertEqual(item.decision?.askerName, "Claude Code · alpha-agent")   // ruling 106: the agent by name
        XCTAssertEqual(item.decision?.askerOrigin, "claude-code")
        XCTAssertEqual(item.options.first(where: \.recommended)?.key, "a")
        let again = try JSONDecoder().decode(InboxItem.self, from: JSONEncoder().encode(item))
        XCTAssertEqual(again.decision, item.decision)
    }

    /// Ruling 106: the asker is the agent by name; a record that names none says "An unknown agent".
    func testTheAskerIsNamedOrUnknown() {
        typealias Asker = DecisionInfo.Asker
        XCTAssertEqual(DecisionInfo(askedBy: Asker(harness: "codex")).askerName, "Codex")
        XCTAssertEqual(DecisionInfo(askedBy: Asker(author: "mcp", title: "alpha-agent")).askerName, "alpha-agent")
        XCTAssertEqual(DecisionInfo(askedBy: Asker(author: "unknown")).askerName, "An unknown agent")
        XCTAssertEqual(DecisionInfo(askedBy: nil).askerName, "An unknown agent")
    }

    func testTheEyebrowSaysWhoAndHowLong() {
        XCTAssertEqual(Copy.Decisions.eyebrow(asker: "alpha-agent", hoursLeft: 71), "alpha-agent · 3 days left")
        XCTAssertEqual(Copy.Decisions.eyebrow(asker: "An unknown agent", hoursLeft: 5), "An unknown agent · 5 hours left")
        XCTAssertEqual(Copy.Decisions.eyebrow(asker: "alpha-agent", hoursLeft: 0), "alpha-agent · ends within the hour")
    }
}
