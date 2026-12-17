import XCTest
@testable import CicadaApp

/// G253 — the Chats page's list: the wire decodes, the person's chats group by day with pinned ones first, and agents'
/// chats stay apart. Invented values only.
@MainActor
final class ChatsPageTests: XCTestCase {
    static let json = """
    {"chats": [
      {"id": "a", "provider": "claude-code", "title": "Plan the alpha launch", "firstAt": "2026-12-01T09:00:00Z",
       "lastAt": "2026-12-01T11:00:00Z", "role": "person", "roleBy": "marks", "pinned": false, "archived": false,
       "preview": "Here is the plan.", "open": {"kind": "session", "value": "11111111-1111-4111-8111-111111111111"}},
      {"id": "b", "provider": "claude-code", "title": "You are alpha-worker.", "lastAt": "2026-12-01T10:00:00Z",
       "role": "agent", "roleBy": "marks", "pinned": false, "archived": false, "preview": null, "open": null},
      {"id": "c", "provider": "chatgpt", "title": "Old notes", "lastAt": "2026-11-20T10:00:00Z", "role": "person",
       "pinned": true, "archived": false, "preview": "Sure.", "open": {"kind": "web", "value": "https://chatgpt.com/c/x"}}
    ], "counts": {"person": 2, "agent": 1, "archived": 0}}
    """

    func testTheListDecodesAndGroupsByDayPinnedFirst() throws {
        let answer = try JSONDecoder().decode(ChatsResponse.self, from: Data(Self.json.utf8))
        let now = ISO8601DateFormatter().date(from: "2026-12-01T12:00:00Z")!
        let mine = answer.chats.filter { !$0.isAgents }
        let groups = ChatsModel.grouped(mine, now: now)
        XCTAssertEqual(groups.map(\.0), [.pinned, .today])
        XCTAssertEqual(groups.map { $0.1.map(\.id) }, [["c"], ["a"]])
        XCTAssertEqual(answer.chats.filter(\.isAgents).map(\.id), ["b"])
        XCTAssertEqual(answer.counts.agent, 1)
    }

    func testOrderIsPinnedThenNewest() throws {
        let answer = try JSONDecoder().decode(ChatsResponse.self, from: Data(Self.json.utf8))
        XCTAssertEqual(ChatsModel.ordered(answer.chats).map(\.id), ["c", "a", "b"])
    }
}
