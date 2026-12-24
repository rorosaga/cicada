import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 119 (5): what is part of a project, in groups, why each is there, and Take out that can be taken back. Made-up
/// data only.
@MainActor
final class ProjectMemoriesTests: XCTestCase {
    private let today = ProjectFixtures.today
    private let us = Locale(identifier: "en_US")

    private func page(_ object: [String: Any]) throws -> ProjectPageRow {
        try JSONDecoder().decode(ProjectPageRow.self, from: JSONSerialization.data(withJSONObject: object))
    }

    private func why(_ object: [String: Any]) throws -> String? {
        ProjectMemories.why(try page(object), full: true, today: today, locale: us)
    }

    /// Said only when it says something: a page the person added is the plain case.
    func testWhyEachIsThere() throws {
        XCTAssertNil(try why(["id": "a", "name": "A", "tie": "user", "by": "user"]))
        XCTAssertEqual(try why(["id": "a", "name": "A", "tie": "user", "group": "saves", "origin": "youtube"]), "From YouTube")
        XCTAssertEqual(try why(["id": "a", "name": "A", "tie": "agent", "by": "claude-code", "reason": "It holds the parts.", "group": "saves",
                                "origin": "youtube"]), "From YouTube. Claude Code added it: “It holds the parts.”")
        XCTAssertNil(try why(["id": "a", "name": "A", "tie": "user", "group": "saves", "origin": "url"]), "a pasted link came from no app")
        XCTAssertEqual(try why(["id": "a", "name": "A", "tie": "said", "lastSeen": "2026-09-22"]), "Last Sep 22nd")
        XCTAssertEqual(try why(["id": "a", "name": "A", "tie": "said", "fact": "example.com", "lastSeen": "2026-09-22"]), "example.com, last Sep 22nd")
        XCTAssertEqual(try why(["id": "a", "name": "A", "type": "person", "tie": "agent", "by": "claude-code"]), "Claude Code added them")
        XCTAssertEqual(try why(["id": "ep_1", "name": "tray.md", "group": "files", "folder": "Bench notes", "episodeId": "ep_1",
                                "lastSeen": "2026-09-22"]), "In Bench notes, changed yesterday")
        XCTAssertEqual(try why(["id": "ep_1", "name": "tray.md", "group": "files", "folder": "Bench notes", "episodeId": "ep_1",
                                "lastSeen": "2026-09-22", "by": "claude-code"]), "Claude Code wrote it yesterday")
    }

    /// A server before g141-13 sends no group: people are people, the rest are pages.
    func testAnOlderServersRowsStillHaveAGroup() throws {
        XCTAssertEqual(try page(["id": "a", "name": "A", "type": "person"]).group, .people)
        XCTAssertEqual(try page(["id": "a", "name": "A", "type": "media"]).group, .pages)
        XCTAssertEqual(try page(["id": "a", "name": "A", "group": "something-new"]).group, .pages)
    }

    func testAMemoryTakenOutHoldsItsPlace() throws {
        let pages = try ["a", "b", "c"].map { try page(["id": $0, "name": $0]) }
        let out = ProjectMemories.Taken(page: pages[1], at: 1)
        for read in [pages, [pages[0], pages[2]]] {
            let lines = ProjectMemories.lines(read, taken: [out])
            XCTAssertEqual(lines.map(\.id), ["a", "b", "c"], "whether or not the server has answered")
            XCTAssertEqual(lines.map(\.taken), [false, true, false])
        }
        var back = out
        back.undone = true
        XCTAssertEqual(ProjectMemories.lines([pages[0], pages[2]], taken: [back]).map(\.taken), [false, false, false])
        XCTAssertEqual(ProjectMemories.lines([], taken: [out]).map(\.id), ["b"], "the last one of a group too")
    }

    func testAGroupShowsFiveAndNeverHidesOne() throws {
        func lines(_ n: Int) throws -> [ProjectMemories.Line] {
            ProjectMemories.lines(try (0..<n).map { try page(["id": "p\($0)", "name": "P"]) }, taken: [])
        }
        XCTAssertEqual(ProjectMemories.shown(try lines(6), whole: false).count, 6)
        XCTAssertEqual(ProjectMemories.shown(try lines(7), whole: false).count, 5)
        XCTAssertEqual(ProjectMemories.shown(try lines(70), whole: true).count, 70)
    }

    /// Undo is its own request, so an agent's tie comes back as the agent's; a file goes through its conversation.
    func testGivingBack() throws {
        let tool = try page(["id": "tray-example", "name": "Tray Example"])
        let file = try page(["id": "ep_1", "name": "tray.md", "group": "files", "episodeId": "ep_1", "folder": "Bench notes"])
        let one = ProjectChange.giveBack(id: "p", page: tool).route, two = ProjectChange.giveBack(id: "p", page: file).route
        XCTAssertEqual(one.path, "/projects/p/pages")
        XCTAssertEqual(one.body["undo"] as? Bool, true)
        XCTAssertNil(one.body["remove"])
        XCTAssertEqual(two.path, "/projects/p/conversations")
        XCTAssertEqual(two.body["episode"] as? String, "ep_1")

        var t = try ProjectFixtures.timeline("rover-arm-project")
        t.pages.append(file)
        t.pagesTotal += 1
        let painted = ProjectPaint.apply([ProjectPaint(id: UUID(), change: .tie(id: t.project.id, episode: "ep_1", remove: true))], to: t)
        XCTAssertFalse(painted.pages.contains { $0.id == "ep_1" })
        XCTAssertEqual(painted.pagesTotal, t.pagesTotal - 1)
        XCTAssertEqual(painted.conversationCount, t.conversationCount, "a file is no conversation")
    }
}
