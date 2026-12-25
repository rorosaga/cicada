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

    /// Who it is for, everything for the other Mac, and a memory's file in each state of being opened (G279).
    func testRenderTheMemoryFileSheets() throws {
        guard let dir = ProcessInfo.processInfo.environment["BANK_EXPORT_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set BANK_EXPORT_RENDER_DIR to render the memory file's sheets")
        }
        let bank = try JSONDecoder().decode(MemoryBank.self, from: Data(#"{"name": "demo", "active": true}"#.utf8))
        let look = MemoryFileLook(id: "0", kind: "memory", sealed: true, made: "2026-12-24")
        func opened(_ can: MemoryFileOpened.Can, _ why: String? = nil) -> MemoryFileOpened {
            MemoryFileOpened(id: "0", name: "demo", made: "2026-12-24", pages: 214, conversations: 1024, numbers: 3,
                             recentlyDeleted: 2, unknown: [], can: can, why: why)
        }
        let files: [(String, MemoryFileModel.Phase)] = [
            ("m3-reading", .reading), ("m4-locked", .locked(look, problem: nil)),
            ("m5-wrong", .locked(look, problem: "That password doesn't open this file.")), ("m6-open", .opened(opened(.open))),
            ("m7-bring-in", .opened(opened(.bringIn))),
            ("m8-beside", .opened(opened(.beside, "This memory is already in the one you have open."))),
            ("m9-failed", .failed("A newer Cicada made this file. Update Cicada first, then open it again.")),
        ]
        let before = CicadaTheme.mode
        defer { CicadaTheme.mode = before }
        for mode in [ColorScheme.light, .dark] {
            CicadaTheme.mode = mode == .dark ? .dark : .light
            let tail = mode == .dark ? "dark" : "light"
            try write(ExportSheet(bank: bank, onCancel: {}, onExport: { _ in }), "m1-who-\(tail)", mode, dir)
            try write(ExportSheet(bank: bank, step: .myOtherMac, onCancel: {}, onExport: { _ in }), "m2-mac-\(tail)", mode, dir)
            for (name, phase) in files {
                let model = MemoryFileModel(url: URL(fileURLWithPath: "/tmp/cicada-demo.cicada"), phase: phase, calls: MemoryFileCalls(
                    send: { _ in try await Task.sleep(for: .seconds(60)); throw CancellationError() },
                    open: { _, _ in throw CancellationError() }, drop: { _ in }))
                try write(MemoryFileSheet(model: model, onUse: { _ in }, onBringIn: { _ in }, onClose: {}), "\(name)-\(tail)", mode, dir)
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
