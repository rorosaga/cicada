import AppKit
import XCTest
@testable import CicadaApp

/// G260 S8 — the Saved find by a picture: the route's body, the model's states, and the picture sent.
@MainActor
final class SavedPictureFindTests: XCTestCase {
    private struct FakeFind: SavedPictureFindAPI {
        var answer: SavedFound?
        var fails = false
        func findSaved(picture: Data) async throws -> SavedFound {
            if fails { throw APIError.serverUnreachable }
            return answer ?? SavedFound(by: "picture", items: [], unavailable: nil)
        }
    }

    private let body = """
    {"by": "picture", "items": [
      {"id": "media-a", "title": "Sensor panel", "url": "https://video.example/1", "site": "video.example",
       "picture": "/entities/media-a/preview?v=1", "score": 0.24, "via": ["picture"]}]}
    """

    func testTheBodyDecodesWithAndWithoutAReason() throws {
        let found = try JSONDecoder().decode(SavedFound.self, from: Data(body.utf8))
        XCTAssertEqual(found.by, "picture")
        XCTAssertEqual(found.items.map(\.id), ["media-a"])
        XCTAssertNil(found.unavailable)
        let none = try JSONDecoder().decode(SavedFound.self, from: Data(#"{"by": "picture", "items": [], "unavailable": "picture_model"}"#.utf8))
        XCTAssertEqual(none.unavailable, "picture_model")
    }

    private func settle(_ model: SavedItemsModel, until done: (PictureFind) -> Bool) async {
        for _ in 0..<200 where !done(model.pictureFind) { try? await Task.sleep(for: .milliseconds(10)) }
    }

    func testAPictureFindsSavesAndClearsBack() async throws {
        let found = try JSONDecoder().decode(SavedFound.self, from: Data(body.utf8))
        let model = SavedItemsModel(api: FakeSavedItemsAPI(), pictureAPI: FakeFind(answer: found))
        model.selected = "media-z"
        model.find(picture: Data([1, 2, 3]))
        XCTAssertEqual(model.pictureFind, .searching)
        XCTAssertNil(model.selected, "a new find closes the open card")
        await settle(model) { $0 != .searching }
        XCTAssertEqual(model.pictureFind, .found(found.items))
        model.clearPictureFind()
        XCTAssertEqual(model.pictureFind, .none)
    }

    func testNoModelAndAFailedReadSayWhy() async {
        let needs = SavedItemsModel(api: FakeSavedItemsAPI(),
                                    pictureAPI: FakeFind(answer: SavedFound(by: "picture", items: [], unavailable: "picture_model")))
        needs.find(picture: Data([1]))
        await settle(needs) { $0 != .searching }
        XCTAssertEqual(needs.pictureFind, .needsModel)
        let unreadable = SavedItemsModel(api: FakeSavedItemsAPI(),
                                         pictureAPI: FakeFind(answer: SavedFound(by: "picture", items: [], unavailable: "unreadable")))
        unreadable.find(picture: Data([1]))
        await settle(unreadable) { $0 != .searching }
        XCTAssertEqual(unreadable.pictureFind, .failed)
        let down = SavedItemsModel(api: FakeSavedItemsAPI(), pictureAPI: FakeFind(fails: true))
        down.find(picture: Data([1]))
        await settle(down) { $0 != .searching }
        XCTAssertEqual(down.pictureFind, .failed)
    }

    func testABankSwitchForgetsTheFind() async {
        let model = SavedItemsModel(api: FakeSavedItemsAPI(), pictureAPI: FakeFind())
        model.find(picture: Data([1]))
        model.reset()
        XCTAssertEqual(model.pictureFind, .none)
        try? await Task.sleep(for: .milliseconds(50))
        XCTAssertEqual(model.pictureFind, .none, "a read that finishes after the switch is dropped")
    }

    func testThePictureSentIsAPNGNoLongerThanTheLimit() throws {
        let big = NSImage(size: NSSize(width: 3000, height: 1500), flipped: false) { rect in
            NSColor.systemTeal.setFill(); rect.fill(); return true
        }
        let data = try XCTUnwrap(PictureQuery.png(from: big))
        let rep = try XCTUnwrap(NSBitmapImageRep(data: data))
        XCTAssertEqual(max(rep.pixelsWide, rep.pixelsHigh), Int(PictureQuery.longestSide))
        XCTAssertEqual(Array(data.prefix(4)), [0x89, 0x50, 0x4E, 0x47])
        XCTAssertNil(PictureQuery.png(from: NSImage()))
    }
}
