import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// A `SavedItemsAPI` that answers from a queue and records what each call asked for.
@MainActor
final class FakeSavedItemsAPI: SavedItemsAPI {
    struct Call: Equatable { let filter: SavedFilter; let offset: Int; let limit: Int; let etag: String? }

    var replies: [Result<Conditional<SavedItemsPage>, any Error>] = []
    private(set) var calls: [Call] = []

    func fetchSavedItems(_ filter: SavedFilter, offset: Int, limit: Int, etag: String?) async throws
        -> Conditional<SavedItemsPage> {
        calls.append(Call(filter: filter, offset: offset, limit: limit, etag: etag))
        guard !replies.isEmpty else { throw APIError.serverUnreachable }
        return try replies.removeFirst().get()
    }
}

/// G260 S2 — Sources › Saved: the filter, the wire, the pure rules and the in-memory model.
@MainActor
final class SavedItemsTests: XCTestCase {
    private func save(_ n: Int, source: String = "instagram") -> SavedItem {
        SavedItem(item: ChannelItem(kind: .media, id: "save-\(n)", title: "Save \(n)", day: "2026-11-\(String(format: "%02d", n % 28 + 1))"),
                  source: source, preview: "/entities/save-\(n)/preview?v=abc")
    }

    private func page(_ range: Range<Int>, total: Int) -> SavedItemsPage {
        SavedItemsPage(sources: [SavedSourceRow(id: "instagram", label: "Instagram", mark: "instagram-saved",
                                                channel: "instagram", count: total, latest: "2026-11-28")],
                       all: total, total: total, within: total, items: range.map { save($0) })
    }

    // MARK: The filter

    func testTheFilterRidesTheQueryEncoded() {
        XCTAssertEqual(SavedFilter().path(offset: 0, limit: 60), "/saved/items?offset=0&limit=60")
        let f = SavedFilter(source: "instagram", stream: "instagram.saved", folder: "Kitchen & bath", order: .oldest,
                            query: "  riso #2 ")
        XCTAssertEqual(f.path(offset: 60, limit: 60),
                       "/saved/items?offset=60&limit=60&source=instagram&stream=instagram.saved"
                       + "&folder=Kitchen%20%26%20bath&order=oldest&q=riso%20%232")
    }

    func testASourcePagesAllNIsTheSameListHere() {
        let key = SourceListKey.make("x", stream: "x.bookmarks", folder: "Type")
        XCTAssertEqual(SavedFilter.from(listKey: key, source: "x"),
                       SavedFilter(source: "x", stream: "x.bookmarks", folder: "Type"))
        XCTAssertEqual(SavedFilter.from(listKey: "x", source: "x"), SavedFilter(source: "x"))
    }

    func testChoosingASourceStartsItsChipsAgainAndOneChipIsOn() {
        let f = SavedFilter(source: "x", stream: "x.bookmarks", folder: "Type", query: "chair")
        let moved = f.choosing(source: "instagram")
        XCTAssertEqual(moved, SavedFilter(source: "instagram", query: "chair"))
        let folder = SavedChip(kind: .folder, value: "Kitchen", label: "Kitchen", count: 2)
        let stream = SavedChip(kind: .stream, value: "instagram.saved", label: "Saved", count: 3)
        let inFolder = SavedGrid.choosing(folder, in: moved)
        XCTAssertTrue(SavedGrid.isOn(folder, in: inFolder))
        XCTAssertFalse(SavedGrid.isOn(stream, in: inFolder))
        XCTAssertEqual(SavedGrid.choosing(stream, in: inFolder).folder, nil)
        XCTAssertEqual(SavedGrid.choosing(nil, in: inFolder), moved)
        XCTAssertTrue(SavedGrid.isOn(folder, in: SavedFilter(folder: "kitchen")))   // a folder's case never matters
    }

    // MARK: The wire

    func testThePageDecodesLenientlyWithEachSavesSourceAndPicture() throws {
        let json = """
        {"sources": [{"id": "x", "label": "X", "mark": "x-bookmarks", "channel": "x", "count": 2, "latest": null}],
         "all": 2, "streams": [{"id": "x.bookmarks", "label": "Bookmarks", "count": 2}],
         "folders": [{"name": "Type", "count": 1}], "total": 2, "latest": "2026-11-20", "offset": 0,
         "items": [{"kind": "media", "id": "x-thread", "title": "A thread", "day": "2026-11-20", "source": "x",
                    "preview": "/entities/x-thread/preview?v=1", "a_field_from_the_future": true}],
         "another_field": 1}
        """
        let page = try JSONDecoder().decode(SavedItemsPage.self, from: Data(json.utf8))
        XCTAssertEqual(page.items.first?.source, "x")
        XCTAssertEqual(page.items.first?.item.title, "A thread")
        XCTAssertEqual(SavedGrid.picture(page.items[0]), "/entities/x-thread/preview?v=1")
        XCTAssertEqual(page.within, 2)   // an older body with no `within` reads as its total
        XCTAssertEqual(page.chips(sourceCount: 3).map(\.label), ["Bookmarks", "Type"])
        XCTAssertEqual(page.chips(sourceCount: 2).map(\.label), ["Type"])   // the only stream, holding all: All again
        XCTAssertEqual(try JSONDecoder().decode(SavedItemsPage.self, from: Data("{}".utf8)), SavedItemsPage())
    }

    func testATileNamesItsSourceOnlyOnTheGridOfEverySource() {
        let today = ISODay(year: 2026, month: 11, day: 30)
        let row = SavedSourceRow(id: "x", label: "X", mark: "x-bookmarks", channel: "x", count: 1, latest: nil)
        let s = save(1, source: "x")
        XCTAssertTrue(SavedGrid.tileLine(s, source: row, today: today).hasSuffix(" · X"), "the day leads: a narrow tile cuts the end")
        XCTAssertFalse(SavedGrid.tileLine(s, source: nil, today: today).contains("X"))
        XCTAssertEqual(SavedGrid.title(source: nil), Copy.Saved.everySource)
        XCTAssertEqual(SavedGrid.title(source: row), "What you saved on X")
    }

    // MARK: The model

    func testTheFirstReadThenARevalidationWithItsETag() async {
        let api = FakeSavedItemsAPI()
        api.replies = [.success(Conditional(value: page(0..<3, total: 3), etag: "\"a\"", notModified: false)),
                       .success(Conditional(value: nil, etag: "\"a\"", notModified: true))]
        let model = SavedItemsModel(api: api)
        await model.refresh()
        XCTAssertEqual(model.shown?.items.count, 3)
        await model.refresh()
        XCTAssertEqual(api.calls.map(\.etag), [nil, "\"a\""])
        XCTAssertEqual(model.phase, .loaded)
        XCTAssertEqual(model.shown?.items.count, 3)
    }

    func testANewFilterKeepsTheLastAnswerOnScreenUntilItsOwnArrives() async {
        let api = FakeSavedItemsAPI()
        api.replies = [.success(Conditional(value: page(0..<3, total: 3), etag: "\"a\"", notModified: false))]
        let model = SavedItemsModel(api: api)
        await model.refresh()
        model.filter = model.filter.choosing(source: "x")
        XCTAssertTrue(model.isStale)                         // never blank (DR-43)
        XCTAssertEqual(model.shown?.items.count, 3)
        await model.refresh()                               // the read fails: what is held stays
        XCTAssertEqual(model.phase, .failed(Copy.Saved.couldntRead))
        XCTAssertEqual(model.shown?.items.count, 3)
    }

    func testARefusedFilterWithNothingHeldIsGone() async {
        let api = FakeSavedItemsAPI()
        api.replies = [.success(.unavailable(etag: nil))]
        let model = SavedItemsModel(api: api)
        model.filter = SavedFilter(source: "gone")
        await model.refresh()
        XCTAssertEqual(model.phase, .gone)
    }

    func testShowMoreAppendsOnceAndTheNextRefreshAsksForEveryRowHeld() async {
        let api = FakeSavedItemsAPI()
        let size = SavedGrid.pageSize
        api.replies = [.success(Conditional(value: page(0..<size, total: size + 5), etag: "\"a\"", notModified: false)),
                       .success(Conditional(value: page(size..<(size + 5), total: size + 5), etag: nil, notModified: false)),
                       .success(Conditional(value: page(0..<(size + 5), total: size + 5), etag: "\"b\"", notModified: false))]
        let model = SavedItemsModel(api: api)
        await model.refresh()
        await model.loadMore()
        XCTAssertEqual(model.shown?.items.count, size + 5)
        await model.loadMore()                              // nothing more to read: no call
        await model.refresh()
        XCTAssertEqual(api.calls.map(\.offset), [0, size, 0])
        XCTAssertEqual(api.calls.last?.limit, size + 5)
        XCTAssertNil(api.calls.last?.etag)                  // the first page's tag no longer covers every row
    }

    func testAllNAsksForTheTabAndABankSwitchForgetsEverything() async {
        let model = SavedItemsModel(api: FakeSavedItemsAPI())
        model.selected = "save-1"
        model.open(SavedFilter(source: "x", stream: "x.bookmarks"))
        XCTAssertTrue(model.wantsTab)
        XCTAssertNil(model.selected)
        XCTAssertEqual(model.filter.source, "x")
        model.reset()
        XCTAssertEqual(model.filter, SavedFilter())
        XCTAssertNil(model.shown)
    }
}
