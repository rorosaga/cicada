import AppKit
import WebKit
import XCTest
@testable import CicadaApp

/// G260 S4 — Graph › Map's canvas in a real WKWebView, offscreen (never in front): the page the app ships, the
/// coordinator the app uses. Pointer events are dispatched inside the page, so the tap's whole path is proven — map.js
/// hit-tests the tile, posts `select`, and the coordinator hands the id to Swift. A tap from a real pointer is not
/// covered here (an agent's posted click reaches nothing in a background window).
@MainActor
final class SavedMapCanvasTests: XCTestCase {
    private var window: NSWindow?

    override func tearDown() {
        window?.close()
        window = nil
        super.tearDown()
    }

    private static let areas = [
        SavedAreas.Area(id: "instagram", label: "Instagram", mark: "instagram-saved", rows: (0..<40).map {
            SavedMapRow(id: "ig-\($0)", title: "Made-up save \($0)", source: "instagram", day: "2026-11-28", picture: nil)
        }),
        SavedAreas.Area(id: "x", label: "X", mark: "x-bookmarks", rows: (0..<12).map {
            SavedMapRow(id: "x-\($0)", title: "Made-up bookmark \($0)", source: "x", day: "2026-11-20", picture: nil)
        }),
    ]

    private func page() async throws -> (WKWebView, SavedMapCanvas.Coordinator, Recorder) {
        let coordinator = SavedMapCanvas.Coordinator()
        let recorder = Recorder()
        coordinator.onSelect = { recorder.selected.append($0) }
        coordinator.onBackground = { recorder.backgrounds += 1 }
        coordinator.onEscape = { recorder.escapes += 1 }
        let ready = expectation(description: "the map page reports ready")
        coordinator.onReady = { ready.fulfill() }
        let webView = SavedMapCanvas.makeWebView(coordinator: coordinator)
        // An offscreen, never-shown window gives the page a size; nothing is ordered front.
        let window = NSWindow(contentRect: NSRect(x: -4000, y: -4000, width: 900, height: 600), styleMask: [.borderless],
                              backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = webView
        self.window = window
        await fulfillment(of: [ready], timeout: 20)
        _ = try await webView.evaluateJavaScript(
            "setData(\(SavedMapPayload.json(Self.areas, refit: true))); dirty = true; pending = false; frame(); rows.length")
        return (webView, coordinator, recorder)
    }

    /// Presses and releases at a point inside the page, as a pointer would.
    private func tap(_ webView: WKWebView, at point: String) async throws {
        _ = try await webView.evaluateJavaScript("""
            (() => { const p = \(point);
              for (const type of ["pointerdown", "pointerup"]) {
                canvas.dispatchEvent(new PointerEvent(type, { clientX: p.x, clientY: p.y, button: 0, pointerId: 1,
                                                              bubbles: true }));
              }
              return true; })()
            """)
    }

    private func settle(_ until: () -> Bool) async {
        for _ in 0..<100 where !until() { try? await Task.sleep(for: .milliseconds(20)) }
    }

    private func centreOf(_ id: String) -> String {
        "(() => { const p = tilePos(indexOf.get(\(GraphJS.literal(id)))); "
            + "return { x: p.x * cam.k + cam.x + p.s / 2 * cam.k, y: p.y * cam.k + cam.y + p.s / 2 * cam.k }; })()"
    }

    func testATapOnATilePicksThatSaveInSwift() async throws {
        let (webView, _, recorder) = try await page()
        try await tap(webView, at: centreOf("ig-7"))
        await settle { !recorder.selected.isEmpty }
        XCTAssertEqual(recorder.selected, ["ig-7"])
        try await tap(webView, at: centreOf("x-3"))
        await settle { recorder.selected.count == 2 }
        XCTAssertEqual(recorder.selected.last, "x-3")
    }

    func testATapOnEmptyCanvasAndEscAreTheirOwnEvents() async throws {
        let (webView, _, recorder) = try await page()
        try await tap(webView, at: "({ x: 3, y: 3 })")
        await settle { recorder.backgrounds > 0 }
        XCTAssertEqual(recorder.backgrounds, 1)
        XCTAssertTrue(recorder.selected.isEmpty)
        _ = try await webView.evaluateJavaScript(
            "window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); true")
        await settle { recorder.escapes > 0 }
        XCTAssertEqual(recorder.escapes, 1)
    }

    func testLookAlikesGatherAroundThePickedSaveAndATapOnOnePicksIt() async throws {
        let (webView, _, recorder) = try await page()
        let gathered = try await webView.evaluateJavaScript("""
            setReduceMotion(true); setSelected("ig-2"); setRings(["x-5", "ig-30", "nope"]);
            dirty = true; pending = false; frame(); gathered().length
            """) as? Int
        XCTAssertEqual(gathered, 2, "an id the map does not hold is skipped")
        try await tap(webView, at: "(() => { const q = gathered()[0]; return { x: q.x + q.s / 2, y: q.y + q.s / 2 }; })()")
        await settle { !recorder.selected.isEmpty }
        XCTAssertEqual(recorder.selected, ["x-5"], "a gathered look-alike is tapped where it is drawn")
    }

    func testADragPansAndPicksNothing() async throws {
        let (webView, _, recorder) = try await page()
        let moved = try await webView.evaluateJavaScript("""
            (() => { const x0 = cam.x;
              canvas.dispatchEvent(new PointerEvent("pointerdown", { clientX: 200, clientY: 200, button: 0, pointerId: 1 }));
              canvas.dispatchEvent(new PointerEvent("pointermove", { clientX: 260, clientY: 210, pointerId: 1 }));
              canvas.dispatchEvent(new PointerEvent("pointerup", { clientX: 260, clientY: 210, button: 0, pointerId: 1 }));
              return cam.x - x0; })()
            """) as? Double
        XCTAssertEqual(moved ?? 0, 60, accuracy: 0.5)
        try? await Task.sleep(for: .milliseconds(150))
        XCTAssertTrue(recorder.selected.isEmpty)
        XCTAssertEqual(recorder.backgrounds, 0)
    }
}

@MainActor
private final class Recorder {
    var selected: [String] = []
    var backgrounds = 0
    var escapes = 0
}
