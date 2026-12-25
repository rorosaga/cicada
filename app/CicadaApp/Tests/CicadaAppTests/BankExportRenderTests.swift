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
                try write(MemoryFileSheet(model: model, onUse: { _ in }, onBringIn: { _, _ in }, onClose: {}), "\(name)-\(tail)", mode, dir)
            }
        }
    }

    /// Pages for someone else: which, what stays, the reading of it, and the words to tell (G279 stage 3).
    func testRenderTheSheetsForSomeoneElse() async throws {
        guard let dir = ProcessInfo.processInfo.environment["BANK_EXPORT_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set BANK_EXPORT_RENDER_DIR to render the sheets for someone else")
        }
        let bank = try JSONDecoder().decode(MemoryBank.self, from: Data(#"{"name": "demo", "active": true}"#.utf8))
        let pages = [("alpha-project", "Alpha Project", EntityType.project), ("gripper-part", "Gripper", .concept),
                     ("weight-sorter", "Weight Sorter", .tool)].map {
            ProjectAttachCandidate(id: $0.0, name: $0.1, type: $0.2, kind: .other, source: $0.2.rawValue.capitalized, mark: nil,
                                   aliases: [], lastReferenced: "2026-12-20")
        }
        func model(_ phase: ShareModel.Phase = .ready, to: String = "Sam") -> ShareModel {
            let m = ShareModel(pages: [], calls: ShareCalls(
                look: { _ in try await Task.sleep(for: .seconds(60)); throw CancellationError() },
                export: { _, _, _, _ in throw CancellationError() }, destination: { _ in nil }, confirm: { false }), phase: phase)
            if phase == .ready { m.show(ShareForSomeoneTests.look); m.to = to }
            return m
        }
        let before = CicadaTheme.mode
        defer { CicadaTheme.mode = before }
        for mode in [ColorScheme.light, .dark] {
            CicadaTheme.mode = mode == .dark ? .dark : .light
            let tail = mode == .dark ? "dark" : "light"
            try write(ExportSheet(bank: bank, onCancel: {}, onExport: { _ in }, candidates: pages), "s1-who-\(tail)", mode, dir)
            try write(SharePickSheet(candidates: pages, picked: [pages[0]], onBack: {}, onCancel: {}, onNext: { _ in }), "s2-pick-\(tail)", mode, dir)
            try write(ShareSheet(model: model(.reading), onBack: {}, onClose: {}), "s3-reading-\(tail)", mode, dir)
            try write(ShareSheet(model: model(), onBack: {}, onClose: {}), "s4-review-\(tail)", mode, dir)
            let open = model(to: "")
            open.hasPassword = false
            try write(ShareSheet(model: open, onClose: {}), "s5-no-password-\(tail)", mode, dir)
            try write(ShareSheet(model: model(), step: .read, onClose: {}), "s6-read-first-\(tail)", mode, dir)
            try write(ShareSheet(model: model(), step: .left, onClose: {}), "s7-left-out-\(tail)", mode, dir)
            let made = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            let target = made.appendingPathExtension("cicada")
            try Data().write(to: made)
            defer { try? FileManager.default.removeItem(at: target) }
            let saved = ShareModel(pages: [], calls: ShareCalls(look: { _ in ShareForSomeoneTests.look }, export: { _, _, _, _ in made },
                                                                destination: { _ in target }, confirm: { true }))
            await saved.read()
            saved.to = "Sam"
            await saved.export()
            try write(ShareSheet(model: saved, onClose: {}), "s8-saved-\(tail)", mode, dir)
        }
    }

    /// Somebody else's pages: who it is, reading them, and the review (G279 stage 4).
    func testRenderTheSheetsFromSomeoneElse() throws {
        guard let dir = ProcessInfo.processInfo.environment["BANK_EXPORT_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set BANK_EXPORT_RENDER_DIR to render the sheets from someone else")
        }
        func sheet(_ who: PagesSender?, reading: Bool = false) -> MemoryFileSheet {
            let model = MemoryFileModel(url: URL(fileURLWithPath: "/tmp/Alpha.cicada"), phase: .opened(MemoryFileTests.sent), calls: MemoryFileCalls(
                send: { _ in throw CancellationError() }, open: { _, _ in throw CancellationError() }, drop: { _ in }))
            return MemoryFileSheet(model: model, onUse: { _ in }, onBringIn: { _, _ in }, onClose: {}, who: who, isReading: reading)
        }
        func pair(_ id: String, _ name: String, _ type: String) -> BringInReview.Pair {
            .init(b: id, a: id, ticked: false, type: type, bName: name, aName: name, aSays: ["The arm ships on Friday"], bSays: ["The arm ships on Monday"])
        }
        let review = BringInReview(mergeId: "m", name: "Alpha Project", conversations: .init(new: 1),
                                   pairs: [pair("alpha-project", "Alpha Project", "project"), pair("rob-example", "Rob Example", "person")],
                                   newPages: ["concept": 1], received: .init(from: "Rob Example", earlier: .init(mergeId: "o", at: 1_797_500_000)))
        let before = CicadaTheme.mode
        defer { CicadaTheme.mode = before }
        for mode in [ColorScheme.light, .dark] {
            CicadaTheme.mode = mode == .dark ? .dark : .light
            let tail = mode == .dark ? "dark" : "light"
            try write(sheet(nil), "r1-who-\(tail)", mode, dir)
            try write(sheet(.page("rob-example")), "r2-picked-\(tail)", mode, dir)
            try write(sheet(.name("")), "r3-someone-new-\(tail)", mode, dir)
            try write(sheet(.page("rob-example"), reading: true), "r4-read-\(tail)", mode, dir)
            let model = BringInModel(file: "0", name: "Alpha Project", sender: .page("rob-example"))
            model.phase = .review(review)
            try write(BringInSheet(model: model, onClose: {}), "r5-review-\(tail)", mode, dir)
            try write(BringInReviewView(review: review, ticked: .constant([]), comparing: "alpha-project|alpha-project")
                .frame(width: 480).padding(), "r6-compare-\(tail)", mode, dir)
            let row = BringInHistoryRow(mergeId: "m", name: "Alpha Project, from Rob Example", state: "done", undoUntil: 1_800_000_000,
                                        file: true, received: true)
            try write(BringInHistoryRows(initial: [row]).frame(width: 520).padding(), "r7-history-\(tail)", mode, dir)
        }
    }

    /// Drawn in a window that is never shown, so the switches draw as they do in the app.
    private func write(_ view: some View, _ name: String, _ mode: ColorScheme, _ dir: String) throws {
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)))
        let host = NSHostingView(rootView: view.background(CicadaTheme.bgBase).environment(\.colorScheme, mode).environment(store))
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
