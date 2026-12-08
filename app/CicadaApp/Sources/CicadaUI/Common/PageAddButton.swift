import SwiftUI

/// DR-75 (consistency pass, round 2, 2026-10-20) — a page's one way to add a thing: a compact `NeutralButton` (DR-40)
/// at the trailing end of the eyebrow row (DR-25), the `plus` glyph and a verb-and-noun label ("Add a source",
/// "Add a look"), with a `.help` only when it says more than the label (2026-12-01). Sources drew a labelled button and Looks a bare `+`; a bare glyph hides
/// what it adds, so the labelled one is kept. The one exception is the Sleep page's tab-row `+` (R-DL14: ⌘N's only
/// home, drawn in whichever row is on screen); Skills adds from its own field (the owner's header).
public struct PageAddButton: View {
    public init(title: String, help: String? = nil, shortcut: KeyboardShortcut? = nil, action: @escaping () -> Void) {
        self.title = title
        self.help = help
        self.shortcut = shortcut
        self.action = action
    }

    public let title: String
    public var help: String? = nil
    public var shortcut: KeyboardShortcut? = nil
    public let action: () -> Void

    public var body: some View {
        NeutralButton(title: title, systemImage: "plus", size: .compact, shortcut: shortcut, help: help,
                      action: action)
            .pillButtons()   // DR-85: a page's one add is a standalone button.
            .fixedSize(horizontal: true, vertical: false)   // A narrow window shortens the eyebrow, never this verb.
            .accessibilityLabel(title)
    }
}
