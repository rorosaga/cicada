import XCTest
@testable import CicadaApp

/// G260 S5 — his groups of saves in the app: the group filter's path, the answers' `groups` and each row's `group`,
/// areas by group, and the model's writes (a refusal in his words, the revision that makes the views read again).
@MainActor
final class SavedGroupsTests: XCTestCase {
    func testTheGroupRidesTheFilterOnBothRoutes() {
        var filter = SavedFilter(source: "instagram")
        filter.group = "g-food-a1b2c3"
        XCTAssertEqual(filter.path(offset: 0, limit: 60), "/saved/items?offset=0&limit=60&source=instagram&group=g-food-a1b2c3")
        XCTAssertEqual(filter.mapPath, "/saved/map?source=instagram&group=g-food-a1b2c3")
        XCTAssertEqual(filter.choosing(source: nil).group, "g-food-a1b2c3", "a source change keeps the group")
    }

    func testAnswersCarryGroupsAndEachRowsGroup() throws {
        let json = """
        {"all": 3, "total": 3, "groups": [{"id": "g-food-1", "name": "Food", "technique": null, "count": 1},
          {"id": "other", "name": "Other", "technique": null, "count": 1}, {"id": "none", "name": null, "count": 1}],
         "items": [{"id": "a", "title": "A", "source": "x", "group": "g-food-1"},
                   {"id": "b", "title": "B", "source": "x", "group": "other"}, {"id": "c", "title": "C", "source": "x"}]}
        """
        let answer = try JSONDecoder().decode(SavedMapAnswer.self, from: Data(json.utf8))
        XCTAssertEqual(answer.groups.map(\.id), ["g-food-1", "other", "none"])
        XCTAssertEqual(answer.items.map(\.group), ["g-food-1", "other", nil])
        let areas = SavedAreas.byGroup(answer, groups: [SavedGroup(id: "g-food-1", name: "Food", technique: nil),
                                                         SavedGroup(id: "g-empty", name: "Empty", technique: nil)])
        XCTAssertEqual(areas.map(\.id), ["g-food-1", "other", "none"], "an empty group draws no area")
        XCTAssertEqual(areas.map(\.label), ["Food", "Other", "Not in a group"])
        XCTAssertTrue(areas.allSatisfy { $0.mark == nil })
    }

    func testAnUnreadGroupStillDrawsUnderTheAnswersName() {
        let answer = SavedMapAnswer(groups: [SavedGroupCount(id: "g-new", name: "New one", count: 1)],
                                    items: [SavedMapRow(id: "a", title: "A", source: "x", day: nil, picture: nil, group: "g-new")])
        XCTAssertEqual(SavedAreas.byGroup(answer, groups: []).map(\.label), ["New one"])
    }

    func testWritesMoveTheRevisionAndARefusalSaysWhy() async {
        let api = FakeGroups()
        let model = SavedGroupsModel(api: api)
        await model.refresh()
        XCTAssertTrue(model.loaded)
        let before = model.revision
        let made = await model.create("Food")
        XCTAssertEqual(made?.name, "Food")
        XCTAssertEqual(model.revision, before + 1)
        XCTAssertEqual(model.groups.map(\.name), ["Food"])
        XCTAssertEqual(model.undo?.action, "create")
        XCTAssertEqual(model.name(of: "other"), "Other")

        await api.refuseNext(#"{"detail": {"message": "You already have a group called Food.", "existing": "g-1"}}"#)
        let again = await model.create("food")
        XCTAssertNil(again)
        XCTAssertEqual(model.problem, "You already have a group called Food.")
        XCTAssertEqual(model.revision, before + 1, "a refusal reads nothing again")

        await model.move(["a", "b"], to: nil)
        let moved = await api.moved
        XCTAssertEqual(moved.first?.0, ["a", "b"])
        XCTAssertNil(moved.first?.1)
        XCTAssertNil(model.problem)

        await model.takeBack()
        let undone = await api.undone
        XCTAssertEqual(undone, ["op-2"])
    }

    func testAResetForgetsTheBanksGroups() async {
        let model = SavedGroupsModel(api: FakeGroups())
        _ = await model.create("Food")
        model.reset()
        XCTAssertTrue(model.groups.isEmpty)
        XCTAssertFalse(model.loaded)
        XCTAssertNil(model.undo)
    }
}

private actor FakeGroups: SavedGroupsAPI {
    private var groups: [SavedGroup] = []
    private var ops = 0
    private var last: SavedGroupsUndo?
    private var refusal: String?
    private(set) var moved: [([String], String?)] = []
    private(set) var undone: [String] = []

    func refuseNext(_ body: String) { refusal = body }

    private func check() throws {
        if let body = refusal {
            refusal = nil
            throw APIError.httpError(409, body)
        }
    }

    private func op(_ action: String) -> SavedGroupsUndo {
        ops += 1
        last = SavedGroupsUndo(op: "op-\(ops)", action: action)
        return last!
    }

    func fetchSavedGroups() async throws -> SavedGroupsAnswer {
        SavedGroupsAnswer(groups: groups, undo: last)
    }

    func createSavedGroup(name: String, technique: String?) async throws -> SavedGroupsWrite {
        try check()
        let group = SavedGroup(id: "g-\(groups.count + 1)", name: name, technique: technique)
        groups.append(group)
        return SavedGroupsWrite(group: group, undo: op("create"))
    }

    func renameSavedGroup(_ id: String, name: String) async throws -> SavedGroupsWrite {
        try check()
        return SavedGroupsWrite(undo: op("rename"))
    }

    func mergeSavedGroup(_ id: String, into: String) async throws -> SavedGroupsWrite {
        try check()
        return SavedGroupsWrite(undo: op("merge"))
    }

    func deleteSavedGroup(_ id: String) async throws -> SavedGroupsWrite {
        try check()
        return SavedGroupsWrite(undo: op("delete"))
    }

    func moveSaves(_ ids: [String], to group: String?) async throws -> SavedGroupsWrite {
        try check()
        moved.append((ids, group))
        return SavedGroupsWrite(undo: op("move"))
    }

    func undoSavedGroups(op: String?) async throws -> SavedGroupsWrite {
        try check()
        undone.append(op ?? "")
        last = nil
        return SavedGroupsWrite(undo: nil)
    }
}
