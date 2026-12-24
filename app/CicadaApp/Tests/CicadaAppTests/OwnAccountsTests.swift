import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G291 (ruling 123): several of the person's own accounts on one source. Made-up accounts.
@MainActor
final class OwnAccountsTests: XCTestCase {
    private let picture = "/sources/accounts/picture?site=x&handle=alice_example&v=0a1b2c3d4e5f"

    private func accounts(_ n: Int) -> [OwnAccount] {
        ["alice_example", "alpha_project", "bob_example", "studio_example", "lamp_example"].prefix(n).enumerated()
            .map { OwnAccount(handle: $1, count: 40 - $0 * 7) }
    }

    func testAnAccountIsReadLenientlyAndItsPictureOnlyFromCicadasOwnRoute() throws {
        let json = """
        {"sources": [{"id": "x", "label": "X", "streams": [], "accounts": [
          {"handle": "alice_example", "name": "@alice_example", "count": 12, "picture": "\(picture)"},
          {"name": "no handle"}, {"handle": "bob_example", "picture": "https://elsewhere.example/p.png"}]}]}
        """
        let source = try XCTUnwrap(JSONDecoder().decode(SourceStreamsResponse.self, from: Data(json.utf8)).sources.first)
        XCTAssertEqual(source.accounts.map(\.handle), ["alice_example", "bob_example"])
        XCTAssertEqual(source.accounts.map(\.picturePath), [picture, nil])
        XCTAssertEqual(source.accounts.last?.name, "@bob_example")
        for bad in ["/sources/accounts/picture?../../x", "//elsewhere.example", "/entities/a/photo", ""] {
            XCTAssertNil(OwnAccount(handle: "a", picture: bad).picturePath, bad)
        }
    }

    func testOneAccountIsNeverToldApart() {
        XCTAssertEqual(OwnAccount.several(accounts(1)), [])
        XCTAssertEqual(OwnAccount.several(accounts(2)).count, 2)
        XCTAssertEqual(OwnAccount.named(["@Alpha_Project"], in: accounts(2)).map(\.handle), ["alpha_project"])
        XCTAssertEqual(OwnAccount.named(nil, in: accounts(2)), [])
    }

    /// The orchestrator's look, 2026-12-22: one account's name stood twice on its source's page, and cut the line under it.
    func testAPageSaysTheAccountsNameOnce() {
        let known = StreamAccount(handle: "alice_example", profileUrl: nil)
        let own = [OwnAccount(handle: "alice_example", name: "u/alice_example", count: 7)]
        let read = BrowserRead(state: .read)
        XCTAssertNil(SourceHeadLine.account(known, own: own, browser: read), "its own row names it, with its picture")
        XCTAssertEqual(BrowserIdentity.handle(read, accounts: own), "u/alice_example")
        XCTAssertEqual(SourceHeadLine.account(known, own: own, browser: nil)?.handle, "u/alice_example", "no row: the line does")
        XCTAssertEqual(SourceHeadLine.account(known, own: [], browser: nil)?.handle, "alice_example")
        XCTAssertEqual(SourceHeadLine.account(known, own: [], browser: read)?.handle, "alice_example", "a row with no name")
        XCTAssertNil(SourceHeadLine.account(known, own: accounts(2), browser: nil), "the tabs name them")
    }

    func testAListKeyCarriesTheAccountBesideWhateverElseItNames() {
        for (stream, folder) in [(nil, nil), ("x.likes", nil), ("x.bookmarks", "Kitchen")] as [(String?, String?)] {
            let key = SourceListKey.make("x", stream: stream, folder: folder, account: "alice_example")
            XCTAssertEqual(SourceListKey.account(of: key), "alice_example")
            XCTAssertEqual(SourceListKey.channel(of: key), "x")
            XCTAssertEqual(SourceListKey.streamParts(key)?.stream, stream)
            XCTAssertEqual(SourceListKey.streamParts(key)?.folder, folder)
            XCTAssertTrue(APIClient.channelItemsPath(key, offset: 0, limit: 20).hasSuffix("&account=alice_example"))
            let filter = SavedFilter.from(listKey: key, source: "x")
            XCTAssertEqual(filter, SavedFilter(source: "x", stream: stream, folder: folder, account: "alice_example"))
        }
        XCTAssertEqual(SourceListKey.make("x", stream: nil, folder: nil, account: nil), "x")
        XCTAssertFalse(APIClient.channelItemsPath("x", offset: 0, limit: 20).contains("account"))
    }

    func testTheSavedFilterAsksForItAndAnotherSourceForgetsIt() {
        var filter = SavedFilter(source: "x")
        XCTAssertFalse(filter.isNarrow)
        filter.account = "alice_example"
        XCTAssertTrue(filter.isNarrow)
        XCTAssertTrue(filter.path(offset: 0, limit: 60).contains("&account=alice_example"))
        XCTAssertNil(filter.choosing(source: "reddit").account)
        XCTAssertEqual(SavedGrid.choosing(nil, in: filter).account, "alice_example", "a list is chosen within the account")
        var selection = SavedSelection()
        selection.pickEverything()
        XCTAssertEqual((selection.body(filter: filter, expect: 3)["filter"] as? [String: Any])?["account"] as? String, "alice_example")
    }

    func testTheSourcesCardShowsAccountsOnlyFromTwoUpAndSaysThem() throws {
        let chrome = try XCTUnwrap(BrowserInventory.catalog.first { $0.id == "chrome" })
        let channel = SourceChannel(id: "reddit", label: "Reddit", connected: true, count: 3, lastSync: nil, lastError: nil)
        let entries = SourceCatalog.entries(browsers: [chrome], wisprPresent: false, hexPresent: false, overview: [], channels: [channel])
        let rows = SourceCatalog.rows(entries: entries, channels: [channel], overview: [], readableSites: [], localReaders: [:],
                                      savedListsOn: [], localAgent: true, savedListsRead: nil, waitingOn: [:], suggested: [],
                                      browserReads: [:])
        for (n, shown) in [(0, 0), (1, 0), (2, 2), (5, 5)] {
            var streams = ResolvedStreams()
            streams.ownAccounts = ["reddit": accounts(n)]
            let card = try XCTUnwrap(SourcesRoot.cards(rows: rows, streams: streams).first { $0.id == "reddit" })
            XCTAssertEqual(card.accounts.count, shown)
            XCTAssertEqual(card.help, card.row.help + accounts(shown).map(\.name).joined(separator: "\n"), "every name, the hidden ones too")
        }
        XCTAssertEqual(Copy.Accounts.several(2), "2 accounts")
    }

    func testASavesOwnPageNamesTheAccountWhereThereAreSeveral() throws {
        let block = try JSONDecoder().decode(MediaBlock.self, from: Data(
            #"{"url": "https://x.com/i/web/status/1", "mediaType": "link", "savedFrom": ["@alice_example"]}"#.utf8))
        XCTAssertEqual(SaveFacts.rows(block).filter { $0.label == Copy.Accounts.savedFrom }.map(\.value), ["@alice_example"])
    }
}
