import AppKit
import WebKit
import XCTest
@testable import CicadaApp

/// D10 / R-IA24 — the graph canvas must not swallow a file drop meant for the router.
@MainActor
final class GraphDropTests: XCTestCase {
    func testTheGraphWebViewRegistersNoDragTypes() {
        let view = ClickableWebView(frame: NSRect(x: 0, y: 0, width: 100, height: 100),
                                    configuration: WKWebViewConfiguration())
        // In a window, so a registration WebKit defers to `viewDidMoveToWindow`
        // has happened too — without that the assertion could pass vacuously.
        let window = NSWindow(contentRect: view.frame, styleMask: [.titled], backing: .buffered, defer: true)
        window.contentView = view
        XCTAssertTrue(view.registeredDraggedTypes.isEmpty)
        window.contentView = nil
    }

    /// Real drag test 2026-12-05: AppKit picks a drag's destination with `_hitTest:dragTypes:`, which WebKit answers for
    /// itself whatever was registered, so the graph's web view (mounted under every page) took every drag over the
    /// window. Asked AppKit's own way, the drop must reach the target beside it; a plain WKWebView is the control.
    func testTheGraphWebViewLetsADragReachTheWindowsTarget() throws {
        func destination(above webView: WKWebView) -> NSView? {
            let frame = NSRect(x: 0, y: 0, width: 200, height: 200)
            let container = NSView(frame: frame)
            let target = NSView(frame: frame)
            target.registerForDraggedTypes([.fileURL])
            webView.frame = frame
            container.addSubview(target)
            container.addSubview(webView)  // above the target, as the graph sits over the window's drop host
            let window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: true)
            window.contentView = container
            defer { window.contentView = nil }
            typealias Lookup = @convention(c) (AnyObject, Selector, UnsafeMutablePointer<NSPoint>, NSSet) -> AnyObject?
            let selector = NSSelectorFromString("_hitTest:dragTypes:")
            guard let imp = class_getMethodImplementation(type(of: container), selector) else { return nil }
            var point = NSPoint(x: 100, y: 100)
            let found = unsafeBitCast(imp, to: Lookup.self)(container, selector, &point,
                                                            NSSet(array: [NSPasteboard.PasteboardType.fileURL.rawValue]))
            return found as? NSView
        }
        let plain = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        try XCTSkipIf(destination(above: plain) !== plain, "this macOS no longer lets WebKit claim drags; nothing to guard")
        let graph = ClickableWebView(frame: .zero, configuration: WKWebViewConfiguration())
        let found = destination(above: graph)
        XCTAssertFalse(found is WKWebView, "the graph's web view must not take a drag meant for the window")
        XCTAssertNotNil(found, "the window's target beside it takes the drag")
    }
}
