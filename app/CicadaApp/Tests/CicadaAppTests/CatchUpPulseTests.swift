import CoreServices
import XCTest
@testable import CicadaApp

/// sync_watch (9 Dec, #1318) — the beat every file watcher catches up on when FSEvents says nothing, and the rescan
/// events a browser's stream used to drop. The watchers' own catch-up tests sit beside each watcher's tests.
@MainActor
final class CatchUpPulseTests: XCTestCase {
    func testEveryRescanFlagIsARescanAndAFileEventIsNot() {
        for flag in [kFSEventStreamEventFlagMustScanSubDirs, kFSEventStreamEventFlagUserDropped,
                     kFSEventStreamEventFlagKernelDropped, kFSEventStreamEventFlagRootChanged,
                     kFSEventStreamEventFlagHistoryDone] {
            XCTAssertTrue(FSEventsRescan.isRescan(FSEventStreamEventFlags(flag)), "flag \(flag)")
        }
        let modified = FSEventStreamEventFlags(kFSEventStreamEventFlagItemModified | kFSEventStreamEventFlagItemIsFile)
        XCTAssertFalse(FSEventsRescan.isRescan(modified))
        XCTAssertTrue(FSEventsRescan.anyRescan([modified, FSEventStreamEventFlags(kFSEventStreamEventFlagMustScanSubDirs)]))
    }

    func testABrowserStreamTakesARescanOnTheFolderAndStillDropsATempFile() {
        let root = "/private/var/folders/x/Safari"
        let names: Set<String> = ["Bookmarks.plist"]
        let modified = FSEventStreamEventFlags(kFSEventStreamEventFlagItemModified | kFSEventStreamEventFlagItemIsFile)
        let rescan = FSEventStreamEventFlags(kFSEventStreamEventFlagMustScanSubDirs)

        XCTAssertEqual(BrowserFileEvents.match(["\(root)/Bookmarks.plist"], flags: [modified], names: names), .file)
        XCTAssertNil(BrowserFileEvents.match(["\(root)/.Bookmarks.plist.tmp"], flags: [modified], names: names),
                     "a temp file beside it is still not this watch's")
        // MustScanSubDirs names the folder (the root path), not the file: before #1318's fix the name filter dropped it.
        XCTAssertEqual(BrowserFileEvents.match([root], flags: [rescan], names: names), .rescan)
        XCTAssertTrue(BrowserFileEvents.matches([root + "/"], flags: [rescan], names: names))
        // The folder's own plain event is not: every rename into it names it, beside the file's own live event.
        XCTAssertNil(BrowserFileEvents.match([root + "/"], flags: [modified], names: names))
        // A batch that names the file AND carries a rescan is still the file's live save.
        XCTAssertEqual(BrowserFileEvents.match([root, "\(root)/Bookmarks.plist"], flags: [rescan, modified],
                                               names: names), .file)
        // A dropped batch names nothing useful; its flag alone says rescan.
        XCTAssertEqual(BrowserFileEvents.match(["/"], flags: [FSEventStreamEventFlags(kFSEventStreamEventFlagUserDropped)],
                                               names: names), .rescan)
    }

    func testAPulseReachesEachOwnerOnceAndForgetsOneReleasedOrGone() {
        let pulse = CatchUpPulse()
        var heard: [String] = []
        var first: NSObject? = NSObject()
        let second = NSObject()
        pulse.subscribe(first!) { heard.append("first:\($0)") }
        pulse.subscribe(first!) { heard.append("first again:\($0)") }   // replaces, never doubles
        pulse.subscribe(second) { heard.append("second:\($0)") }
        pulse.fire(.timer)
        XCTAssertEqual(heard.sorted(), ["first again:timer", "second:timer"])
        heard = []
        first = nil
        pulse.fire(.wake)
        XCTAssertEqual(heard, ["second:wake"], "a released owner is not called")
        pulse.unsubscribe(second)
        pulse.fire(.timer)
        XCTAssertEqual(heard, ["second:wake"])
        XCTAssertEqual(pulse.listenerCount, 0)
    }

    func testAStatSignatureMovesWithTheWalNotWithNothing() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("CatchUpSig-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let db = dir.appendingPathComponent("chat.db")
        try Data("main".utf8).write(to: db)
        let before = FileStatSignature.sqlite(db)
        XCTAssertEqual(before.suffix(2), [-1, -1], "no WAL yet")
        XCTAssertEqual(FileStatSignature.sqlite(db), before, "nothing moved: the same signature")
        try Data("appended".utf8).write(to: URL(fileURLWithPath: db.path + "-wal"))
        XCTAssertNotEqual(FileStatSignature.sqlite(db), before, "an append to the WAL alone moves it")

        let listed = FileStatSignature.directory(dir)
        XCTAssertEqual(listed.count, 2)
        try FileManager.default.moveItem(at: db, to: dir.appendingPathComponent("chat2.db"))
        XCTAssertNotEqual(FileStatSignature.directory(dir), listed, "a rename moves a folder's signature")
        XCTAssertEqual(FileStatSignature.directory(dir.appendingPathComponent("missing")), [])
    }
}
