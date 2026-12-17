import AppKit
import SwiftUI

/// Reads where a SwiftUI view sits on screen, for the one AppKit animation that leaves the window (`MenuBarFlight`).
struct ScreenFrameAnchor: NSViewRepresentable {
    /// Holds the anchor's view weakly; asked once, at the click.
    final class Holder {
        weak var view: NSView?

        @MainActor
        func screenFrame() -> CGRect? {
            guard let view, let window = view.window else { return nil }
            let frame = window.convertToScreen(view.convert(view.bounds, to: nil))
            return frame.width > 0 && frame.height > 0 ? frame : nil
        }
    }

    let holder: Holder

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        holder.view = view
        return view
    }

    func updateNSView(_ nsView: NSView, context: Context) { holder.view = nsView }
}
