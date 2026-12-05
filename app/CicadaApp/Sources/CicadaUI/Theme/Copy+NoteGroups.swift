import Foundation

extension Copy {
    /// G245 (plan 5) — the words of a notes page laid out the way Notes lays its own (`NoteGroups`): its date groups, the
    /// folder tree's lines, and the one quiet line when pins could not be read.
    public enum NoteGroups {
        public static let today = "Today"
        public static let yesterday = "Yesterday"
        public static let previous7 = "Previous 7 Days"
        public static let previous30 = "Previous 30 Days"
        public static let earlier = "Earlier"

        /// A folder's count: how many notes it holds with everything under it.
        public static func folderCount(_ n: Int) -> String { n == 1 ? "1" : UsageFormat.count(n) }
        public static func folderHelp(_ name: String, notes: Int) -> String {
            "Open \(name), \(notes) \(notes == 1 ? "note" : "notes")"
        }
        /// Pins are kept where Cicada can only see them with Full Disk Access; one line says so, with the button that
        /// opens the setting (never a prompt).
        public static let pinsUnread = "Pins are not shown: Notes keeps them where Cicada needs Full Disk Access to see."
        public static let openSetting = "Open the setting"
        public static let pinsHelp = "Notes does not share which notes are pinned. Cicada can read that only with Full Disk Access, which it never asks for on its own."
        public static let emptyFolder = "Nothing in this folder yet."
        /// A Notion workspace's tree.
        public static let unfiled = "Unfiled"
        public static let notionPages = "Pages"
    }
}
