import XCTest
@testable import CicadaApp

/// G253, ruling 92 amended (owner 2026-12-05): Home no longer draws an agent's decisions, so the Home icon's badge
/// counts only Sleep's questions. `pendingCount` (the whole list) is left as it was for the readers that use it.
@MainActor
final class HomeBadgeCountTests: XCTestCase {
    private static let items = """
    [\(DecisionCardTests.json),
     {"id":"inbox-001","kind":"conflict","requiredInput":"choice","title":"What does alpha-project use now?",
      "question":"What does alpha-project use now?",
      "options":[{"key":"a","label":"Tool Example A"},{"key":"b","label":"Tool Example B"}]}]
    """

    private func makeViewModel(_ json: String) throws -> InboxViewModel {
        let api = FakeSyncAPI()
        let store = Store(cache: SnapshotCache(
            root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)), api: api)
        api.replies[.inbox] = .notModified
        store.inbox.value = try JSONDecoder().decode([InboxItem].self, from: Data(json.utf8))
        return InboxViewModel(store: store)
    }

    func testOneDecisionAndOneSleepQuestionBadgeOne() throws {
        let vm = try makeViewModel(Self.items)
        XCTAssertEqual(vm.decisions.count, 1)
        XCTAssertEqual(vm.badgeCount, 1, "the decision is listed in the Inbox, never counted on Home's badge")
        XCTAssertEqual(vm.pendingCount, 2, "the whole list keeps its count")
    }

    func testAloneADecisionBadgesNothing() throws {
        let vm = try makeViewModel("[\(DecisionCardTests.json)]")
        XCTAssertEqual(vm.badgeCount, 0)
    }
}
