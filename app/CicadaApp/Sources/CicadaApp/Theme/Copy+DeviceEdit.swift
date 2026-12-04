import Foundation

extension Copy {
    /// Settings > Devices' Edit sheet (owner 2026-12-04, after Rex's Edit Host).
    enum DeviceEdit {
        static let title = "Edit Device"
        /// Rex says "Changes are saved locally on this Mac."; ours live on the machine that keeps the memory.
        static let savedEverywhere = "Every device of yours shows these."
        static let details = "Device Details"
        static let name = "Name"
        static let icon = "Icon"
        static let remove = "Remove Device…"
        static let cancel = "Cancel"
        static let save = "Save"
        /// The row's (i): what it opens, for VoiceOver and the tooltip.
        static func edit(_ name: String) -> String { "Edit \(name)" }
        static func couldNotSave(_ name: String) -> String { "Couldn't save \(name). It is as it was." }
    }

    enum MenuBarMore {
        static func version(_ app: String) -> String { "Cicada \(app)" }
        static let copyVersion = "Copy Version Info"
        static let copiedVersion = "Copied Version Info"
        static let about = "About Cicada"
        static let developmentBuild = "development build"
        static func versionInfo(_ words: String, os: String) -> String { "Cicada \(words)\nmacOS \(os)" }
    }
}
