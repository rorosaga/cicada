import AppKit

// Ruling 96 (owner 2026-12-03, G255; widens G221): the one list of what the chat window reader may read. Nothing else
// in the app names a chat app's bundle id or host for reading (`ChatWindowAllowlistLintTests`).

/// One AI chat app whose window the person may let Cicada read.
struct ChatWindowApp: Equatable, Sendable {
    /// The backend's key for the app (`window_capture.APPS`).
    let key: String
    let bundleId: String
    /// The harness its turns are captured under (`turn_capture.HARNESSES`).
    let harness: String
    /// The source row's name.
    let name: String

    /// The Sources catalogue's id for the app's row (and its key in the readers that are on here).
    var channel: String { "chat-window-" + key }
}

enum ChatWindowApps {
    /// Read today. The ChatGPT app (`com.openai.codex`) and the websites join once each is proved readable.
    static let reading: [ChatWindowApp] = [
        ChatWindowApp(key: "claude", bundleId: "com.anthropic.claudefordesktop", harness: "claude-desktop",
                      name: "Claude app"),
    ]

    /// Everything ruling 96 allows, read or not yet: the lint holds every bundle id and host in this folder to these.
    static let allowedBundleIds: Set<String> = ["com.anthropic.claudefordesktop", "com.openai.codex"]
    static let allowedHosts: Set<String> = ["claude.ai", "chatgpt.com", "gemini.google.com"]

    static func app(channel: String) -> ChatWindowApp? { reading.first { $0.channel == channel } }

    /// The catalogue ids of the apps not on this Mac: their rows read Off with nothing to connect.
    @MainActor static var missing: Set<String> {
        Set(reading.filter { NSWorkspace.shared.urlForApplication(withBundleIdentifier: $0.bundleId) == nil }
            .map(\.channel))
    }

    static func app(bundleId: String?) -> ChatWindowApp? {
        guard let bundleId else { return nil }
        return reading.first { $0.bundleId == bundleId }
    }

    static func app(key: String) -> ChatWindowApp? {
        reading.first { $0.key == key }
    }
}
