import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G252 — the "Read by agents" section on GitHub's source page: what a line says, the wire shape, and Remove.
@MainActor
final class GitHubAgentAccessTests: XCTestCase {
    func testALineSaysWhoAndWhatNeverTheContent() {
        let read = GitHubAccessEntry(at: "2026-11-30T18:31:00+00:00", door: "mcp", harness: "claude-code",
                                     repo: "bob-example/alpha-project", op: "file", target: "src/main.py",
                                     outcome: "read")
        XCTAssertEqual(GitHubAccessLogic.who(read), "Claude Code")
        XCTAssertEqual(GitHubAccessLogic.what(read), "Read src/main.py in alpha-project")
        XCTAssertNotNil(GitHubAccessLogic.date(read))
        var refused = read
        refused.op = "issues"
        refused.outcome = "no_permission"
        XCTAssertEqual(GitHubAccessLogic.what(refused), "Listed issues of alpha-project · needs a permission")
        var unnamed = read
        unnamed.harness = ""
        unnamed.door = ""
        XCTAssertEqual(GitHubAccessLogic.who(unnamed), Copy.Reading.anAgent)
    }

    func testTheWireShapeDecodes() throws {
        let json = """
        {"entries":[{"at":"2026-11-30T18:31:00+00:00","door":"mcp","harness":"codex","session":"s","repo":"o/r",
        "op":"clone","target":"main","outcome":"read","bytes":12}],"keepDays":30,
        "clones":[{"repo":"o/r","ref":"main","commit":"abc","sizeBytes":2048,"used":1764527460.0}],"idleDays":14}
        """
        let log = try JSONDecoder().decode(GitHubAccessLog.self, from: Data(json.utf8))
        XCTAssertEqual(log.entries.first?.op, "clone")
        XCTAssertEqual(log.clones, [GitHubClone(repo: "o/r", sizeBytes: 2048, used: 1764527460.0)])
        XCTAssertEqual(GitHubAccessLogic.what(log.entries[0]), "Cloned r")
    }

    func testRemoveClonesReadsTheLogAgain() async {
        var fetched = 0
        var removed = 0
        let model = GitHubAccessModel(deps: .init(
            fetch: {
                fetched += 1
                return GitHubAccessLog(clones: removed == 0 ? [GitHubClone(repo: "o/r", sizeBytes: 10)] : [])
            },
            removeClones: { removed += 1; return GitHubClonesRemoved(removed: ["o/r"]) }))
        await model.load()
        XCTAssertEqual(model.log.clones.count, 1)
        await model.removeClones()
        XCTAssertEqual(removed, 1)
        XCTAssertEqual(fetched, 2)
        XCTAssertTrue(model.log.clones.isEmpty)
        XCTAssertFalse(model.busy)
    }
}
