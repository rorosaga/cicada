import SwiftUI
import CicadaUI

/// Ruling 116 (3) — whether the sidebar shows words or icons right now, the one answer the shell, its button, ⌃⌘S and
/// every page's columns read.
///
/// The person's choice is stored (`ShellMetrics.labelledKey`) and only their own toggle in a window with room writes it.
/// In a window too narrow for words and a page (`ShellMetrics.foldBelow`) the sidebar folds to the icons by itself and
/// comes back when there is room. The button still opens it there: for as long as the window stays narrow, and without
/// touching the stored choice.
@Observable
@MainActor
final class SidebarFold {
    static let shared = SidebarFold(defaults: .standard)

    /// What the person chose: words unless they folded it.
    private(set) var chosen: Bool
    /// The window has no room for words beside a page.
    private(set) var narrow = false
    /// Opened by hand while narrow.
    private(set) var openedNarrow = false
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private(set) var width: CGFloat = 0

    init(defaults: UserDefaults) {
        self.defaults = defaults
        chosen = defaults.object(forKey: ShellMetrics.labelledKey) as? Bool ?? ShellMetrics.labelledDefault
    }

    /// Words (`true`) or icons.
    var labelled: Bool { narrow ? openedNarrow : chosen }

    func toggle() {
        if narrow { openedNarrow.toggle(); return }
        chosen.toggle()
        defaults.set(chosen, forKey: ShellMetrics.labelledKey)
    }

    /// The window's width, on every resize and text-size step. Writes only on a crossing: every page reads this.
    func measured(_ width: CGFloat) {
        guard width > 0 else { return }
        self.width = width
        let now = width < CicadaTheme.scaled(ShellMetrics.foldBelow)
        guard now != narrow else { return }
        narrow = now
        if openedNarrow { openedNarrow = false }
    }
}
