import AppKit
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-04 (after Rex's Edit Host sheet and menu): each machine's picture and name, and the menu bar menu's
/// standard items. Placeholder names only.
@MainActor
final class DeviceEditTests: XCTestCase {
    /// Rex's host picker, in its order and words, then the phone and the tablet; every one a real SF Symbol, and the
    /// wire names the backend accepts (`device_tokens.ICONS`).
    func testThePickerIsRexsHostPictures() {
        XCTAssertEqual(DeviceIcon.allCases.prefix(7).map(\.label),
                       ["Globe", "Server", "Cloud", "MacBook", "Mac mini", "Mac Studio", "Desktop"])
        XCTAssertEqual(DeviceIcon.allCases.map(\.rawValue),
                       ["globe", "server.rack", "cloud", "macbook", "macmini", "macstudio", "desktopcomputer",
                        "iphone", "ipad"])
        for icon in DeviceIcon.allCases {
            XCTAssertNotNil(NSImage(systemSymbolName: icon.symbol, accessibilityDescription: nil), icon.symbol)
        }
    }

    func testARowShowsItsChosenPictureElseAGuess() {
        XCTAssertEqual(DeviceIcon.of(DeviceStatusRow(deviceId: "d1", name: "laptop-example", icon: "macmini")), .macMini)
        XCTAssertEqual(DeviceIcon.of(DeviceStatusRow(deviceId: nil, name: "computer-example", role: "server")), .desktop)
        XCTAssertEqual(DeviceIcon.of(DeviceStatusRow(deviceId: "d2", name: "phone-example", kind: "capture")), .iPhone)
        XCTAssertEqual(DeviceIcon.of(DeviceStatusRow(deviceId: "d3", name: "ipad-example", kind: "capture")), .iPad)
        XCTAssertEqual(DeviceIcon.of(DeviceStatusRow(deviceId: "d4", name: "laptop-example", icon: "car.fill")), .macBook)
    }

    func testTheStatusRowDecodesItsIcon() throws {
        let json = #"{"devices": [{"id": null, "name": "computer-example", "role": "server", "icon": "macstudio"}]}"#
        let rows = try JSONDecoder().decode(DeviceStatusResponse.self, from: Data(json.utf8)).devices
        XCTAssertEqual(rows.first?.icon, "macstudio")
        XCTAssertEqual(DevicesSettingsView.symbol(rows[0]), "macstudio")
    }

    /// Save changes the one row at once, and only it.
    func testSaveRelabelsOnlyThatRow() {
        let rows = [DeviceStatusRow(deviceId: nil, name: "computer-example", role: "server"),
                    DeviceStatusRow(deviceId: "d1", name: "laptop-example")]
        let after = DevicesSettingsView.relabeled(rows, id: "d1", name: "Desk", icon: .macStudio)
        XCTAssertEqual(after[0], rows[0])
        XCTAssertEqual(after[1].name, "Desk")
        XCTAssertEqual(after[1].icon, "macstudio")
        XCTAssertEqual(DevicesSettingsView.relabeled(rows, id: "server", name: "Studio", icon: .desktop)[0].name, "Studio")
    }

    func testTheNameIsSavedAsTheBackendWouldKeepIt() {
        XCTAssertEqual(DeviceEditSheet.cleaned("  Desk \n"), "Desk")
        XCTAssertEqual(DeviceEditSheet.cleaned(String(repeating: "a", count: 60)).count, 40)
        XCTAssertEqual(DeviceEditSheet.cleaned("   "), "")
    }

    /// Rex's version row: what it shows and what it copies (the version and macOS, nothing personal).
    func testTheVersionRowAndWhatItCopies() {
        let version = AppVersion(short: "1.2.3", build: "45")
        XCTAssertEqual(MenuBarManager.versionWords(version), "1.2.3 (45)")
        XCTAssertEqual(MenuBarManager.versionWords(AppVersion(short: nil, build: nil)), "development build")
        XCTAssertEqual(MenuBarManager.versionInfo(version, os: "Version 26.2"), "Cicada 1.2.3 (45)\nmacOS Version 26.2")
    }

    /// The menu ends as every Mac menu bar app's does: About, Check for Updates… (a release build), Settings… ⌘,, Quit.
    func testTheMenuEndsWithTheStandardItems() throws {
        let text = try String(contentsOf: sourceURL("MenuBarManager.swift"), encoding: .utf8)
        let about = try XCTUnwrap(text.range(of: "Copy.MenuBarMore.about"))
        let updates = try XCTUnwrap(text.range(of: "Copy.Updates.menuItem"))
        let settings = try XCTUnwrap(text.range(of: #"Copy.settingsMenuItem, #selector(openSettingsAction), key: ",""#))
        let quit = try XCTUnwrap(text.range(of: "Copy.MenuBar.quitCicada"))
        XCTAssertTrue(about.lowerBound < updates.lowerBound && updates.lowerBound < settings.lowerBound
                      && settings.lowerBound < quit.lowerBound)
        let app = try String(contentsOf: sourceURL("CicadaApp.swift"), encoding: .utf8)
        XCTAssertTrue(app.contains("menuBarManager.onOpenSettings"))
        XCTAssertTrue(app.contains("guard updates.isActive else { return nil }"), "a developer build never checks")
    }

    private func sourceURL(_ name: String) throws -> URL {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources/CicadaApp")
        let found = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)?
            .compactMap { $0 as? URL }.first { $0.lastPathComponent == name }
        return try XCTUnwrap(found, name)
    }
}
