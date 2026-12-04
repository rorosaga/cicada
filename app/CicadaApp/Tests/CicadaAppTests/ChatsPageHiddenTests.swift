import XCTest
@testable import CicadaApp

/// Owner 2026-12-03: the Chats page is hidden, its code kept behind `PageSwitches.chatsPage`.
final class ChatsPageHiddenTests: XCTestCase {
    func testChatsIsOffTheRailAndOutOfCommandKWhileHidden() {
        XCTAssertFalse(PageSwitches.chatsPage)
        XCTAssertFalse(AppTab.shown(tracesPage: true).contains(.chats))
        XCTAssertFalse(ShellMetrics.navGroups(AppTab.shown(tracesPage: true)).joined().contains(.chats))
    }

    func testEveryDoorIntoChatsLandsOnHome() {
        XCTAssertEqual(AppTab.chats.landing(tracesPage: true), .home)
        XCTAssertEqual(AppTab.restored(from: "Chats").landing(tracesPage: false), .home)
    }

    func testTurningItBackOnIsTheOneSwitch() {
        XCTAssertTrue(AppTab.shown(tracesPage: true, chatsPage: true).contains(.chats))
        XCTAssertEqual(AppTab.chats.landing(tracesPage: true, chatsPage: true), .chats)
    }

    /// No list fetch while hidden: the page (whose model asks `GET /chats`) is built only behind the switch.
    func testThePageIsBuiltOnlyBehindTheSwitch() throws {
        let content = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources/CicadaApp/ContentView.swift")
        let source = try String(contentsOf: content, encoding: .utf8)
        XCTAssertTrue(source.contains("if PageSwitches.chatsPage { ChatsPage() }"))
        let sources = content.deletingLastPathComponent()
        let files = FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil)!
            .compactMap { $0 as? URL }.filter { $0.pathExtension == "swift" }
        for file in files where !file.path.contains("/Views/Chats/") {
            let text = try String(contentsOf: file, encoding: .utf8)
            XCTAssertFalse(text.contains("ChatsModel()"), "\(file.lastPathComponent) builds the Chats list outside its page")
        }
    }
}
