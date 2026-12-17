import Foundation

extension Copy {
}

extension Copy {
    /// Ruling 96 (G255): an AI chat app's window, read by Accessibility.
    public enum ChatWindow {
        public static let needsAccessibility = "Needs Accessibility"
        public static let allow = "Allow"
        /// A chat site: the browser's Automation grant, which tells the reader a window is not private.
        public static func needsAutomation(_ browser: String) -> String { "Needs Automation for \(browser)" }
    }
}
