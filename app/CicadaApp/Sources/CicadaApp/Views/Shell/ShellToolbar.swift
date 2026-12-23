import SwiftUI
import CicadaUI

/// The titlebar is a command bar (DR-23), built as a real SwiftUI toolbar so AppKit keeps the
/// drag area, the traffic lights and double-click-to-zoom in every gap (R-DS16): the sidebar
/// toggle after the traffic lights, the command bar centred, the page's `?` at the right.
struct ShellToolbar: ToolbarContent {
    let labelled: Bool
    let toggleSidebar: () -> Void
    /// Which popover the page's `?` opens (R-DS18) — `HelpContent.page(selectedTab)`.
    let help: HelpContent
    let chrome: ShellChrome
    /// ROR-118 round 2 — Home alone: the bar is the bank selector only (`CommandBar.quiet`).
    var quietSearch = false

    var body: some ToolbarContent {
        ChromeToolbarItem(placement: .navigation) {
            IconButton(systemName: "sidebar.left",
                       help: (labelled ? Copy.showIconRail : Copy.showLabelledSidebar) + " (⌃⌘S)",
                       accessibilityLabel: labelled ? Copy.showIconRail : Copy.showLabelledSidebar,
                       size: .titlebar, action: toggleSidebar)
                .shellChrome(chrome)
        }
        ChromeToolbarItem(placement: .principal) {
            CommandBar(quiet: quietSearch).shellChrome(chrome)
        }
        ChromeToolbarItem(placement: .primaryAction) {
            TitlebarHelpButton(content: help).shellChrome(chrome)
        }
    }
}
