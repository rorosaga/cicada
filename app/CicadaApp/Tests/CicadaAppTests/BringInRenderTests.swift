import AppKit
import CicadaUI
import SwiftUI
import XCTest
@testable import CicadaApp

/// The bring-in's sheet, History row and the Edit sheet's entry, drawn from fixed made-up data for a look, light and
/// dark. Skipped unless `BRING_IN_RENDER_DIR` names a folder.
@MainActor
final class BringInRenderTests: XCTestCase {
    func testRenderTheBringInSurfaces() throws {
        guard let dir = ProcessInfo.processInfo.environment["BRING_IN_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set BRING_IN_RENDER_DIR to render the bring-in surfaces")
        }
        var pairs = (0..<11).map { i in
            BringInReview.Pair(b: "page-\(i)", a: "page-\(i)", ticked: i < 8, type: i % 3 == 0 ? "project" : "concept",
                               bName: "Example page \(i)", aName: i == 9 ? "Example page nine, longer" : "Example page \(i)")
        }
        pairs[10].bName = "Bob Example"; pairs[10].aName = "Bob E."; pairs[10].type = "person"
        let review = BringInReview(mergeId: "bi_20261210_0000abcd", name: "Example Laptop",
                                   conversations: .init(new: 342, already: 1204, otherVersions: 3), pairs: pairs,
                                   newPages: ["concept": 88, "person": 12, "project": 4, "tool": 9],
                                   carried: ["inbox": 14, "backlog": 22, "design": 41, "captures": 8, "reminders": 1, "pictures": 6], notCarried: ["sources": 3],
                                   deletes: .init(deletedHere: 2, deletedThereStillHere: 1))
        let reviewing = BringInModel(device: "bbbbbbbb", name: "Example Laptop")
        reviewing.phase = .review(review)
        reviewing.ticked = Set(pairs.filter(\.ticked).map(\.id))
        let planning = BringInModel(device: "bbbbbbbb", name: "Example Laptop")
        planning.phase = .planning(step: "bundle")
        let done = BringInModel(device: "bbbbbbbb", name: "Example Laptop")
        done.phase = .done(followed: true)
        let now = Date().timeIntervalSince1970
        let rows = [BringInHistoryRow(mergeId: "bi_20261210_0000abcd", name: "Example Laptop", state: "done", at: now,
                                      undoUntil: now + 30 * 86400, sourceRestored: nil),
                    BringInHistoryRow(mergeId: "bi_20261101_0000abcd", name: "Old Server", state: "undone", at: now,
                                      undoUntil: nil, sourceRestored: false)]
        for mode in [ColorScheme.light, .dark] {
            let tag = mode == .dark ? "dark" : "light"
            try write(BringInSheet(model: reviewing, onClose: {}), "sheet-review-\(tag)", mode, dir)
            try write(BringInSheet(model: planning, onClose: {}), "sheet-planning-\(tag)", mode, dir)
            try write(BringInSheet(model: done, onClose: {}), "sheet-done-\(tag)", mode, dir)
            try write(BringInHistoryRows(initial: rows).frame(width: 640), "history-\(tag)", mode, dir)
            let row = DeviceStatusRow(deviceId: "bbbbbbbb", name: "Example Laptop", kind: "full")
            try write(DeviceEditSheet(row: row, canRemove: true, onSave: { _, _ in }, onRemove: {}, onCancel: {},
                                      onBringIn: {}), "edit-\(tag)", mode, dir)
        }
    }

    /// Drawn in a window that is never shown, so checkboxes and scroll views draw as they do in the app.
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
