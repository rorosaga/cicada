import AppKit
import CicadaUI
import SwiftUI
import XCTest
@testable import CicadaApp

/// The export's sheet in each state, drawn from made-up counts for a look, light and dark. Skipped unless
/// `BANK_EXPORT_RENDER_DIR` names a folder.
@MainActor
final class BankExportRenderTests: XCTestCase {
    func testRenderTheExportSheet() throws {
        guard let dir = ProcessInfo.processInfo.environment["BANK_EXPORT_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set BANK_EXPORT_RENDER_DIR to render the export sheet")
        }
        let bank = try JSONDecoder().decode(MemoryBank.self, from: Data(#"{"name": "demo", "active": true}"#.utf8))
        let some = BankExportContents(pages: 214, conversations: 1024, masked: ["password": 3, "card": 1, "id": 1], lockedNotes: 1)
        let none = BankExportContents(pages: 12, conversations: 40, masked: [:], lockedNotes: 0)
        let states: [(String, BankExportSheet.Seen, Bool)] = [
            ("1-checking", .checking, false), ("2-masked", .counted(some), false), ("3-history", .counted(some), true),
            ("4-none", .counted(none), false),
            ("5-failed", .failed("This memory couldn't be checked for passwords, so nothing was exported."), false),
        ]
        let before = CicadaTheme.mode
        defer { CicadaTheme.mode = before }
        for mode in [ColorScheme.light, .dark] {
            CicadaTheme.mode = mode == .dark ? .dark : .light
            for (name, seen, history) in states {
                let sheet = BankExportSheet(bank: bank, seen: seen, history: history,
                                            look: { _ in try await Task.sleep(for: .seconds(60)); throw CancellationError() },
                                            onCancel: {}, onExport: { _, _ in })
                try write(sheet, "\(name)-\(mode == .dark ? "dark" : "light")", mode, dir)
            }
        }
    }

    /// Drawn in a window that is never shown, so the switches draw as they do in the app.
    private func write(_ view: some View, _ name: String, _ mode: ColorScheme, _ dir: String) throws {
        let host = NSHostingView(rootView: view.background(CicadaTheme.bgBase).environment(\.colorScheme, mode))
        host.frame = NSRect(origin: .zero, size: host.fittingSize)
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = NSAppearance(named: mode == .dark ? .darkAqua : .aqua)
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: rep)
        try rep.representation(using: .png, properties: [:])?
            .write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(name).png"))
    }
}
