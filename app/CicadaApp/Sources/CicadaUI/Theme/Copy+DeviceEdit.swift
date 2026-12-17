import Foundation

extension Copy {
    /// Settings > Devices' Edit sheet (owner 2026-12-04, after Rex's Edit Host).
    public enum DeviceEdit {
        public static let title = "Edit Device"
        /// Rex says "Changes are saved locally on this Mac."; ours live on the machine that keeps the memory.
        public static let savedEverywhere = "Every device of yours shows these."
        public static let details = "Device Details"
        public static let name = "Name"
        public static let icon = "Icon"
        public static let remove = "Remove Device…"
        public static let cancel = "Cancel"
        public static let save = "Save"
        /// The row's (i): what it opens, for VoiceOver and the tooltip.
        public static func edit(_ name: String) -> String { "Edit \(name)" }
        public static func couldNotSave(_ name: String) -> String { "Couldn't save \(name). It is as it was." }
    }

    public enum MenuBarMore {
        public static func version(_ app: String) -> String { "Cicada \(app)" }
        public static let copyVersion = "Copy Version Info"
        public static let copiedVersion = "Copied Version Info"
        public static let about = "About Cicada"
        public static let developmentBuild = "development build"
        public static func versionInfo(_ words: String, os: String) -> String { "Cicada \(words)\nmacOS \(os)" }
    }
}
