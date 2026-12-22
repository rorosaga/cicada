import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G260 S6 — Sleep's suggested groups in the app: the answer's decoding, the card's kind, the sheet's draft (rename,
/// merge, remove, add), "Make these mine" in one call with his final list, Not now, and the copy naming no provider.
@MainActor
final class GroupSuggestionTests: XCTestCase {
    private let json = """
    {"suggestion": {"id": "gs-1", "made": "2026-12-05T20:00:00+00:00", "basis": "words+looks", "total": 900,
      "groups": [
        {"key": "recipes", "name": "Recipes", "description": "Food and cooking", "count": 300,
         "examples": [{"id": "a", "title": "Lentil soup"}, {"id": "b", "title": "Sourdough"}]},
        {"key": "design", "name": "Design", "description": "Posters", "count": 200,
         "examples": [{"id": "c", "title": "Riso poster"}]},
        {"key": "talks", "name": "Talks", "description": "", "count": 100, "examples": []}]},
     "asked": false}
    """

    func testTheAnswerDecodesAndAMissingSuggestionIsNil() throws {
        let answer = try JSONDecoder().decode(GroupSuggestionAnswer.self, from: Data(json.utf8))
        XCTAssertEqual(answer.suggestion?.id, "gs-1")
        XCTAssertEqual(answer.suggestion?.groups.map(\.name), ["Recipes", "Design", "Talks"])
        XCTAssertEqual(answer.suggestion?.groups.first?.examples.map(\.title), ["Lentil soup", "Sourdough"])
        let none = try JSONDecoder().decode(GroupSuggestionAnswer.self, from: Data(#"{"suggestion": null, "asked": true}"#.utf8))
        XCTAssertNil(none.suggestion)
        XCTAssertTrue(none.asked)
    }

    func testTheCardIsATopCardOfItsOwnKind() throws {
        XCTAssertEqual(InboxKind(rawValue: "group_suggestion"), .groupSuggestion)
        XCTAssertEqual(InboxKind.groupSuggestion.label, "Suggested groups")
        XCTAssertFalse(Copy.GroupSuggestion.lead.contains("Claude"))
        XCTAssertEqual(Copy.GroupSuggestion.found(7), "Sleep found 7 groups")
        XCTAssertEqual(Copy.GroupSuggestion.found(1), "Sleep found 1 group")
    }

    /// G260 S7: Sleep's one new-group question is an ordinary question row of its own kind, not a top card.
    func testTheNewGroupQuestionIsAQuestionRowOfItsOwnKind() throws {
        XCTAssertEqual(InboxKind(rawValue: "group_question"), .groupQuestion)
        let item = try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"groupq-gq-1","kind":"group_question","requiredInput":"choice","title":"A group for recipes?","status":"pending",
         "question":"You keep saving things about recipes: 40 so far. Want a group for them?",
         "options":[{"key":"make","label":"Make it a group"},{"key":"dismiss","label":"Not now"}],"allowOther":true}
        """#.utf8))
        XCTAssertEqual(item.kind, .groupQuestion)
        XCTAssertFalse(item.isTopCard)
        XCTAssertEqual(item.options.map(\.key), ["make", "dismiss"])
    }

    func testTheDraftStartsFromTheSuggestionAndHisEditsStayWhenHeClosesTheSheet() async {
        let model = GroupSuggestionModel(api: FakeSuggestion(json: json))
        await model.refresh()
        model.open()
        XCTAssertTrue(model.sheetOpen)
        XCTAssertEqual(model.drafts.map(\.name), ["Recipes", "Design", "Talks"])
        model.rename("recipes", to: "Kitchen")
        model.close()
        model.open()
        XCTAssertEqual(model.drafts.first?.name, "Kitchen", "closed mid-edit: his edits stay")
    }

    func testMergeRemoveAndAddChangeTheDraftOnly() async {
        let api = FakeSuggestion(json: json)
        let model = GroupSuggestionModel(api: api)
        await model.refresh()
        model.open()
        model.merge("talks", into: "design")
        XCTAssertEqual(model.drafts.map(\.name), ["Recipes", "Design"])
        XCTAssertEqual(model.drafts.last?.count, 300)
        model.remove("recipes")
        model.addBlank()
        model.rename(model.drafts[1].id, to: "Reading")
        XCTAssertEqual(model.drafts.map(\.name), ["Design", "Reading"])
        XCTAssertTrue(model.drafts[1].added)
        let accepted = await api.accepted
        XCTAssertTrue(accepted.isEmpty, "nothing leaves the Mac until Make these mine")
    }

    func testMakeThemMineSendsHisFinalListOnceAndHisGroupsReadAgain() async {
        let api = FakeSuggestion(json: json)
        let model = GroupSuggestionModel(api: api)
        let groups = SavedGroupsModel(api: NoGroups())
        await model.refresh()
        model.open()
        model.rename("recipes", to: "Kitchen")
        model.remove("talks")
        model.addBlank()   // an empty name is left out
        let before = groups.revision
        let done = await model.makeMine(into: groups)
        let undo = groups.undo   // read before the next await: the groups' own reload may answer by then
        XCTAssertTrue(done)
        let accepted = await api.accepted
        XCTAssertEqual(accepted.count, 1)
        XCTAssertEqual(accepted.first?.id, "gs-1")
        XCTAssertEqual(accepted.first?.names, ["Kitchen", "Design"])
        XCTAssertNil(model.suggestion)
        XCTAssertFalse(model.sheetOpen)
        XCTAssertEqual(groups.revision, before + 1)
        XCTAssertEqual(undo?.op, "op-1")
    }

    func testARefusalKeepsTheSheetAndSaysWhy() async {
        let api = FakeSuggestion(json: json, refuse: #"{"detail": {"message": "That suggestion is no longer there."}}"#)
        let model = GroupSuggestionModel(api: api)
        await model.refresh()
        model.open()
        let done = await model.makeMine(into: SavedGroupsModel(api: NoGroups()))
        XCTAssertFalse(done)
        XCTAssertTrue(model.sheetOpen)
        XCTAssertEqual(model.problem, "That suggestion is no longer there.")
        XCTAssertNotNil(model.suggestion)
    }

    func testNotNowClosesItAndAResetForgetsIt() async {
        let api = FakeSuggestion(json: json)
        let model = GroupSuggestionModel(api: api)
        await model.refresh()
        model.open()
        await model.notNow()
        let dismissed = await api.dismissed
        XCTAssertEqual(dismissed, ["gs-1"])
        XCTAssertNil(model.suggestion)
        XCTAssertFalse(model.sheetOpen)
        await model.ask()
        XCTAssertTrue(model.asked)
        model.reset()
        XCTAssertFalse(model.asked)
        XCTAssertFalse(model.loaded)
    }
}

private actor FakeSuggestion: GroupSuggestionAPI {
    let json: String
    let refuse: String?
    private(set) var accepted: [(id: String, names: [String])] = []
    private(set) var dismissed: [String] = []

    init(json: String, refuse: String? = nil) { self.json = json; self.refuse = refuse }

    func fetchGroupSuggestion() async throws -> GroupSuggestionAnswer {
        try JSONDecoder().decode(GroupSuggestionAnswer.self, from: Data(json.utf8))
    }
    func askGroupSuggestion() async throws {}
    func dismissGroupSuggestion(id: String) async throws { dismissed.append(id) }
    func acceptGroupSuggestion(id: String, groups: [(name: String, description: String)]) async throws -> GroupSuggestionMade {
        if let refuse { throw APIError.httpError(404, refuse) }
        accepted.append((id, groups.map(\.name)))
        return GroupSuggestionMade(groups: [], skipped: [], undo: SavedGroupsUndo(op: "op-1", action: "create"))
    }
}

private actor NoGroups: SavedGroupsAPI {
    func fetchSavedGroups() async throws -> SavedGroupsAnswer { SavedGroupsAnswer() }
    func createSavedGroup(name: String, technique: String?) async throws -> SavedGroupsWrite { SavedGroupsWrite() }
    func renameSavedGroup(_ id: String, name: String) async throws -> SavedGroupsWrite { SavedGroupsWrite() }
    func mergeSavedGroup(_ id: String, into: String) async throws -> SavedGroupsWrite { SavedGroupsWrite() }
    func deleteSavedGroup(_ id: String) async throws -> SavedGroupsWrite { SavedGroupsWrite() }
    func moveSaves(_ ids: [String], to group: String?) async throws -> SavedGroupsWrite { SavedGroupsWrite() }
    func undoSavedGroups(op: String?) async throws -> SavedGroupsWrite { SavedGroupsWrite() }
    func undoSleepSorting(op: String?) async throws -> SavedGroupsWrite { SavedGroupsWrite() }
}
