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

/// A `SavesRemovalAPI` that answers from a queue and records each request's body.
@MainActor
final class FakeRemovalAPI: SavesRemovalAPI {
    var replies: [Result<SavesRemoval, any Error>] = []
    private(set) var bodies: [NSDictionary] = []
    private(set) var restored: [[String]] = []

    func removeSaves(_ selection: SavedSelection, filter: SavedFilter, expect: Int?) async throws -> SavesRemoval {
        bodies.append(selection.body(filter: filter, expect: expect) as NSDictionary)
        guard !replies.isEmpty else { throw APIError.serverUnreachable }
        return try replies.removeFirst().get()
    }

    func restoreSaves(_ ids: [String]) async throws { restored.append(ids) }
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
        let stream = SavedChip(value: "instagram.saved", label: "Saved", count: 3)
        let inFolder = SavedGrid.opening(folder: "Kitchen", in: moved)
        XCTAssertFalse(SavedGrid.isOn(stream, in: inFolder))
        let chosen = SavedGrid.choosing(stream, in: inFolder)
        XCTAssertTrue(SavedGrid.isOn(stream, in: chosen))
        XCTAssertNil(chosen.folder)
        XCTAssertEqual(SavedGrid.choosing(nil, in: inFolder), moved)
    }

    func testFoldersAreCardsUntilOneIsOpenOrTheListIsNarrowed() {
        let page = SavedItemsPage(folders: [.init(name: "Kitchen", count: 5, covers: ["/a", "/b", "/c", "/d", "/e"]),
                                            .init(name: "Studio", count: 2, covers: ["/a", "/b"]), .init(name: "Type", count: 1)])
        let source = SavedFilter(source: "instagram", stream: "instagram.saved")
        XCTAssertEqual(SavedGrid.folderCards(page, filter: source).map(\.name), ["Kitchen", "Studio", "Type"])
        let open = SavedGrid.opening(folder: "Kitchen", in: source)
        XCTAssertEqual(open.folder, "Kitchen")
        for narrowed in [open, SavedFilter(), SavedFilter(source: "instagram", query: "chair"),
                         SavedFilter(source: "instagram", group: "g"), SavedFilter(source: "instagram", author: "a")] {
            XCTAssertEqual(SavedGrid.folderCards(page, filter: narrowed), [])
        }
        XCTAssertEqual(SavedGrid.opening(folder: nil, in: open), source)   // the way back keeps the stream
        XCTAssertEqual(page.folders.map(SavedGrid.covers), [["/a", "/b", "/c", "/d"], ["/a"], []])
        XCTAssertEqual(SavedFolderCards.perRow(600, min: 140, spacing: 12), 4)
        XCTAssertEqual(SavedFolderCards.perRow(20, min: 140, spacing: 12), 1)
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
        XCTAssertEqual(page.chips(sourceCount: 3).map(\.label), ["Bookmarks"])
        XCTAssertEqual(page.folders, [.init(name: "Type", count: 1)])   // an older body names no covers
        XCTAssertEqual(page.chips(sourceCount: 2).map(\.label), [])   // the only stream, holding all: All again
        XCTAssertEqual(try JSONDecoder().decode(SavedItemsPage.self, from: Data("{}".utf8)), SavedItemsPage())
    }

    func testATileNamesItsSourceOnlyOnTheGridOfEverySource() {
        let today = ISODay(year: 2026, month: 11, day: 30)
        let row = SavedSourceRow(id: "x", label: "X", mark: "x-bookmarks", channel: "x", count: 1, latest: nil)
        let s = save(1, source: "x")
        XCTAssertTrue(SavedGrid.tileLine(s, source: row, today: today).hasPrefix("X · "))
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

    // MARK: Who, where and when on a card (G245, 2026-12-21)

    private func posted(_ day: String? = nil, posted: String? = nil, folders: [String]? = nil,
                        author: String? = nil) -> SavedItem {
        var item = ChannelItem(kind: .media, id: "save-1", title: "Riso poster", day: day)
        item.posted = posted
        item.folders = folders
        item.author = author
        return SavedItem(item: item, source: "instagram")
    }

    func testACardSaysTheSavedDayElseThePostedDayElseNoDay() {
        let today = ISODay(year: 2026, month: 11, day: 30)
        let en = Locale(identifier: "en_US")
        let line = { SavedGrid.tileLine($0, source: nil, today: today, locale: en) }
        let day = RelativeDay.phrase(ISODay(year: 2026, month: 11, day: 20), today: today, locale: en)
        XCTAssertEqual(line(posted("2026-11-20", posted: "2026-01-02")), day)
        XCTAssertEqual(line(posted(posted: "2026-11-20")).lowercased(), Copy.Streams.posted(day).lowercased())
        XCTAssertTrue(line(posted(posted: "2026-11-20")).hasPrefix("P"))   // said, never a bare day that isn't the save's
        XCTAssertEqual(line(posted()), "")
    }

    func testACardNamesItsAccountAndFolderAndNotWhatTheFilterSays() {
        let s = posted(folders: ["Kitchen", "Studio", "Type"], author: "@studio-example")
        XCTAssertEqual(SavedGrid.who(s, filter: SavedFilter()).line, "@studio-example · Kitchen +2")
        XCTAssertEqual(SavedGrid.who(s, filter: SavedFilter(source: "instagram", folder: "kitchen")).line,
                       "@studio-example · Studio +1")
        XCTAssertEqual(SavedGrid.who(s, filter: SavedFilter(source: "instagram", author: "@studio-example")).line, "Kitchen +2")
        XCTAssertEqual(SavedGrid.who(posted(), filter: SavedFilter()).line, "")
    }

    func testAPageSaysWhoWhereAndOneDay() {
        let today = ISODay(year: 2026, month: 11, day: 30)
        var media = MediaBlock(url: "https://www.instagram.com/p/abc/", mediaType: "instagram", channel: "@studio-example")
        media.folders = ["Kitchen"]
        media.posted = "2026-11-20"
        XCTAssertEqual(SaveFacts.rows(media, today: today).map(\.label),
                       [Copy.Saved.postedBy, Copy.Saved.inFolders(1), Copy.Saved.postedOn])
        media.savedDay = "2026-11-21"
        XCTAssertEqual(SaveFacts.rows(media, today: today).last?.label, Copy.Saved.savedOn)
        XCTAssertEqual(SaveFacts.rows(MediaBlock(url: "https://example.com", mediaType: "url")), [])
    }

    func testAFeedRowNeverShowsTheDayAListWasRead() throws {
        func item(_ more: String) throws -> MediaFeedItem {
            try JSONDecoder().decode(MediaFeedItem.self, from: Data("""
            {"mediaEntityId": "a", "url": "https://example.com/a", "title": "A", "mediaType": "url",
             "savedAt": "2026-12-08T10:00:00Z"\(more)}
            """.utf8))
        }
        XCTAssertNotNil(try item("").savedDate)                                  // an older backend: as before
        XCTAssertNil(try item(", \"savedSort\": 5.5, \"posted\": \"2026-01-02\"").savedDate)
        XCTAssertEqual(try item(", \"savedSort\": 5.5").recencyDate, Date(timeIntervalSince1970: 5.5))
        let own = try XCTUnwrap(try item(", \"savedSort\": 5.5, \"day\": \"2026-11-20\"").savedDate)
        XCTAssertEqual(Calendar.current.dateComponents([.year, .month, .day], from: own),
                       DateComponents(year: 2026, month: 11, day: 20))           // that day here, whatever the time zone
    }

    // MARK: Act on many (G245)

    func testTheAccountRidesTheQueryAndLeavesWithItsSource() {
        let f = SavedFilter(source: "instagram", author: "@studio & co")
        XCTAssertTrue(f.path(offset: 0, limit: 60).hasSuffix("&source=instagram&author=%40studio%20%26%20co"))
        XCTAssertNil(f.choosing(source: "x").author)
        XCTAssertTrue(f.isNarrow)
        XCTAssertFalse(SavedFilter(source: "instagram").isNarrow)   // a whole source is never one step's worth
    }

    func testASelectionIsSomeSavesOrEverythingLessAFew() {
        var pick = SavedSelection()
        pick.toggle("b"); pick.toggle("a"); pick.toggle("b")
        XCTAssertEqual(pick.count(total: 230), 1)
        XCTAssertEqual(pick.body(filter: SavedFilter(), expect: nil) as NSDictionary, ["ids": ["a"]])
        pick.pickEverything()
        pick.toggle("c")
        XCTAssertEqual(pick.count(total: 230), 229)
        XCTAssertFalse(pick.has("c"))
        XCTAssertTrue(pick.has("not-on-screen"))
        let filter = SavedFilter(source: "instagram", folder: "Kitchen", query: " lamp ", author: "@a")
        XCTAssertEqual(pick.body(filter: filter, expect: 229) as NSDictionary,
                       ["filter": ["source": "instagram", "folder": "Kitchen", "author": "@a", "q": "lamp"],
                        "except": ["c"], "expect": 229])
    }

    func testRemovingAsksWithTheServersNumberAndAsksAgainWhenItMoved() async {
        let api = FakeRemovalAPI()
        api.replies = [.success(SavesRemoval(count: 230, needsConfirm: true, removed: [])),
                       .success(SavesRemoval(count: 231, needsConfirm: true, removed: [])),
                       .success(SavesRemoval(count: 231, needsConfirm: false, removed: ["a", "b"]))]
        let model = SavedItemsModel(api: FakeSavedItemsAPI(), removalAPI: api)
        model.filter = SavedFilter(source: "instagram", folder: "Kitchen")
        model.startSelecting()
        model.selectEverything()
        await model.askToRemove()
        XCTAssertEqual(model.asking, 230)
        XCTAssertEqual(model.removed, [])
        await model.confirmRemoval(230)
        XCTAssertEqual(model.asking, 231)          // the number moved: he is asked about the new one
        await model.confirmRemoval(231)
        XCTAssertNil(model.asking)
        XCTAssertNil(model.selecting)
        XCTAssertEqual(model.removed, ["a", "b"])
        XCTAssertEqual(api.bodies.map { $0["expect"] as? Int }, [nil, 230, 231])
        await model.undoRemoval()
        XCTAssertEqual(api.restored, [["a", "b"]])
        XCTAssertEqual(model.removed, [])
    }

    func testARefusedRemovalKeepsThePicksAndSaysWhy() async {
        let model = SavedItemsModel(api: FakeSavedItemsAPI(), removalAPI: FakeRemovalAPI())
        model.startSelecting("a")
        await model.askToRemove()
        XCTAssertNotNil(model.removeProblem)
        XCTAssertEqual(model.selecting?.has("a"), true)
        XCTAssertFalse(model.isRemoving)
    }

    func testAnotherFilterDropsThePicksAndAnotherOrderKeepsThem() {
        let model = SavedItemsModel(api: FakeSavedItemsAPI(), removalAPI: FakeRemovalAPI())
        model.filter = SavedFilter(source: "instagram", folder: "Kitchen")
        model.startSelecting("a")
        model.filter.order = .oldest
        XCTAssertEqual(model.selecting?.has("a"), true)
        model.filter.folder = "Studio"
        XCTAssertEqual(model.selecting, SavedSelection())
        model.filter.folder = nil
        model.selectEverything()                    // a whole source: refused
        XCTAssertEqual(model.selecting?.everything, false)
    }
}
