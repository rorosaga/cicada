import XCTest
@testable import CicadaApp

/// G260 S4 — Graph › Map and Grid read `GET /saved/map` under Sources › Saved's filter: its path, the areas by source,
/// the never-blank model, what the canvas is sent and which picture paths it may load.
@MainActor
final class SavedMapTests: XCTestCase {
    private static let answer = SavedMapAnswer(
        sources: [SavedSourceRow(id: "instagram", label: "Instagram", mark: "instagram-saved", channel: "instagram",
                                 count: 2, latest: "2026-11-28"),
                  SavedSourceRow(id: "x", label: "X", mark: "x-bookmarks", channel: "x", count: 1, latest: "2026-11-20")],
        all: 4, total: 4, within: 4, latest: "2026-11-28",
        items: [SavedMapRow(id: "ig-calm", title: "A calm dashboard", source: "instagram", day: "2026-11-28",
                            picture: "/entities/ig-calm/preview?v=1"),
                SavedMapRow(id: "x-thread", title: "A thread on type", source: "x", day: "2026-11-20", picture: nil),
                SavedMapRow(id: "ig-riso", title: "Riso poster", source: "instagram", day: "2026-11-27", picture: nil),
                SavedMapRow(id: "odd", title: "Unlisted", source: "gone", day: nil, picture: "https://example.com/a.jpg")])

    func testTheMapPathIsTheGridsFilterWithoutItsPage() {
        XCTAssertEqual(SavedFilter().mapPath, "/saved/map")
        var filter = SavedFilter(source: "instagram", folder: "Kitchen & co")
        filter.query = "riso"
        XCTAssertEqual(filter.mapPath, "/saved/map?source=instagram&folder=Kitchen%20%26%20co&q=riso")
    }

    func testAreasAreSourcesInTheirOrderThenOther() {
        let areas = SavedAreas.bySource(Self.answer)
        XCTAssertEqual(areas.map(\.id), ["instagram", "x", SavedAreas.otherId])
        XCTAssertEqual(areas[0].rows.map(\.id), ["ig-calm", "ig-riso"], "the answer's order inside an area")
        XCTAssertEqual(areas[2].label, "Other")
    }

    func testTheCanvasIsSentOnlyCicadasOwnPicturePaths() throws {
        let json = SavedMapPayload.json(SavedAreas.bySource(Self.answer), refit: true)
        XCTAssertFalse(json.contains("example.com"), "never a provider URL")
        XCTAssertTrue(json.contains("/entities/ig-calm/preview?v=1"))
        let body = try JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: Any]
        XCTAssertEqual((body?["areas"] as? [Any])?.count, 3)
        XCTAssertEqual(MapPictureScheme.servable("/sources/saved/media-v1/still"), "/sources/saved/media-v1/still")
        XCTAssertNil(MapPictureScheme.servable("/entities/../secrets"))
        XCTAssertNil(MapPictureScheme.servable("/sleep/run"))
    }

    func testTheModelIsNeverBlankAndRevalidates() async {
        let api = FakeMap(answers: [Self.answer])
        let model = SavedMapModel(api: api)
        let all = SavedFilter()
        await model.refresh(all)
        XCTAssertEqual(model.shown(for: all)?.items.count, 4)
        XCTAssertEqual(model.isSave("ig-calm"), true)
        XCTAssertEqual(model.isSave("bob-example"), false)
        // Another filter: the last answer stays on screen while it is read, then a failure keeps it.
        let ig = SavedFilter(source: "instagram")
        await api.failNext()
        XCTAssertTrue(model.isStale(for: ig))
        await model.refresh(ig)
        XCTAssertEqual(model.shown(for: ig)?.items.count, 4, "a failed read never blanks the page")
        // The same filter again asks with its ETag; a 304 keeps what is held.
        await model.refresh(all)
        let tags = await api.etagsAsked
        XCTAssertEqual(tags.last, "\"m1\"")
        XCTAssertEqual(model.phase(for: all), .loaded)
        // Another order is another answer ("By look" orders the saves inside each area); the last one stays meanwhile.
        var look = all
        look.order = .look
        XCTAssertTrue(model.isStale(for: look))
        XCTAssertNotNil(model.shown(for: look))
        XCTAssertEqual(look.mapPath, "/saved/map?order=look")
    }

    func testABankSwitchForgetsEverything() async {
        let model = SavedMapModel(api: FakeMap(answers: [Self.answer]))
        await model.refresh(SavedFilter())
        model.reset()
        XCTAssertNil(model.shown(for: SavedFilter()))
        XCTAssertNil(model.isSave("ig-calm"))
    }

    func testAGridTileSaysItsDay() {
        let today = ISODay("2026-11-28")!
        XCTAssertEqual(SavedMapTile.line(Self.answer.items[0], source: nil, today: today,
                                         locale: Locale(identifier: "en_US")), "Today")
        XCTAssertEqual(SavedMapTile.line(Self.answer.items[3], source: "X", today: today), "X")
    }
}

private actor FakeMap: SavedMapAPI {
    var answers: [SavedMapAnswer]
    var failing = false
    var etagsAsked: [String?] = []

    init(answers: [SavedMapAnswer]) { self.answers = answers }

    func failNext() { failing = true }

    func fetchSavedMap(_ filter: SavedFilter, etag: String?) async throws -> Conditional<SavedMapAnswer> {
        etagsAsked.append(etag)
        if failing { failing = false; throw URLError(.notConnectedToInternet) }
        if etag == "\"m1\"" { return Conditional(value: nil, etag: etag, notModified: true) }
        return Conditional(value: answers[0], etag: "\"m1\"", notModified: false)
    }
}
