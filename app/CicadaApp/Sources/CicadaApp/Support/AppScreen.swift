import AppKit

/// The one door onto the live desktop for a window the app brings forward by itself. The app shows its windows; the
/// test suite never does.
///
/// Found 2026-12-02: the owner sent a screenshot of the notch's ask-why sheet holding "this is a long reason
/// thisthisthis…" over "A film · youtube.com", and said the notch "got stuck sometimes". Neither was his: it was
/// `SaveWhySuggestTests`' fixture. `swift test` runs in the person's own login session, so every test that drives the
/// real notch panel (as the notch tests must: focus and timers only behave on a real window) put it at the real notch
/// of the screen he was working on, and some left it there until the test process ended. Under XCTest this door still
/// orders the window in (key, focus, frames and events all behave as in the app), but invisible and click-through, so
/// nothing a test makes is ever seen or clicked on the desktop. `WindowLintTests` keeps every other file from ordering a
/// window front directly, and every test-made window off the screens.
enum AppScreen {
    /// Order `window` in front without activating the app (a panel over whatever the person is using).
    static func orderFront(_ window: NSWindow) {
        prepare(window)
        window.orderFrontRegardless()
    }

    /// Order `window` in front and make it the key window.
    static func makeKeyAndOrderFront(_ window: NSWindow) {
        prepare(window)
        window.makeKeyAndOrderFront(nil)
    }

    /// Under tests: in the window list, never visible, never in the way of a real click.
    static func prepare(_ window: NSWindow) {
        guard AppPasteboard.isRunningTests else { return }
        window.alphaValue = 0
        window.ignoresMouseEvents = true
    }
}
