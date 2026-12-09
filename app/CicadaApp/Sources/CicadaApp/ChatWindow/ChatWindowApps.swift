import AppKit

// Ruling 96 (owner 2026-12-03, G255; widens G221): the one list of what the chat window reader may read. Nothing else
// in the app names a chat app's bundle id or host for reading (`ChatWindowAllowlistLintTests`).

/// How a target's page lays out a conversation: the rule `ChatTranscriptParser` reads it with.
enum ChatLayout: Sendable {
    /// The Claude app and claude.ai (one page, measured 2026-12-03 in the app and 2026-12-06 on the site).
    case claude
    /// chatgpt.com (measured 2026-12-06 on Chrome's tree).
    case chatgpt
    /// gemini.google.com (G255, 2026-12-09): told apart by the page's own class names, never measured on a live window.
    /// Its page leaves a turn that is off screen out of the tree, so every read of it is partial (`isPartial`).
    case gemini

    /// The page leaves turns that are not on screen out of its tree: a read shows only what is on screen, never the
    /// whole chat, and the ledger treats it so (`ChatCaptureLedger.plan`).
    var isPartial: Bool { self == .gemini }
}

/// One AI chat app, or one chat site in a browser, whose window the person may let Cicada read.
struct ChatWindowApp: Equatable, Sendable {
    /// The backend's key for it (`window_capture.APPS`).
    let key: String
    /// The app's bundle id; for a site, the browser it is read in.
    let bundleId: String
    /// The harness its turns are captured under (`turn_capture.HARNESSES`).
    let harness: String
    /// The source row's name.
    let name: String
    /// A site: the one host it is read on, only in the browser's front window and never in a private one. Nil for an
    /// app.
    var host: String? = nil
    var layout: ChatLayout = .claude

    /// The Sources catalogue's id for its row (and its key in the readers that are on here).
    var channel: String { "chat-window-" + key }
    var isSite: Bool { host != nil }
}

enum ChatWindowApps {
    /// Read today. Measured 2026-12-06 (read-only, counts and structure only; `capture-and-sleep.md`):
    /// - The ChatGPT app (`com.openai.codex`) is not readable: even shown and in front its window's tree stops at an
    ///   empty content view, and it refuses the flags that ask a Chromium app to build its page tree.
    /// - gemini.google.com draws its turns with `content-visibility: auto`, so a turn that is not on screen is left out
    ///   of the tree altogether. Read since 2026-12-09 behind its own switch, each read taken as partial: only the turns
    ///   on screen, never passed off as the whole chat (`ChatLayout.isPartial`). Its structure is the page's own class
    ///   names, not yet measured on a live window: a page that does not match reads nothing.
    /// - Sites are read in Chrome only, the one browser measured (the same page tree in its own background tab).
    static let reading: [ChatWindowApp] = [
        ChatWindowApp(key: "claude", bundleId: "com.anthropic.claudefordesktop", harness: "claude-desktop",
                      name: "Claude app"),
        ChatWindowApp(key: "claude-web", bundleId: chrome, harness: "claude-web", name: "claude.ai",
                      host: "claude.ai"),
        ChatWindowApp(key: "chatgpt-web", bundleId: chrome, harness: "chatgpt", name: "chatgpt.com",
                      host: "chatgpt.com", layout: .chatgpt),
        // The harness the Gemini connector already stamps (`api/remote/catalog.py`), so one app keeps one name.
        ChatWindowApp(key: "gemini-web", bundleId: chrome, harness: "gemini-web", name: "gemini.google.com",
                      host: "gemini.google.com", layout: .gemini),
    ]

    static let chrome = "com.google.Chrome"

    /// Everything ruling 96 allows, read or not yet: the lint holds every bundle id and host in this folder to these.
    /// A browser is here only to read the allowed hosts in it.
    static let allowedBundleIds: Set<String> = ["com.anthropic.claudefordesktop", "com.openai.codex", chrome]
    static let allowedHosts: Set<String> = ["claude.ai", "chatgpt.com", "gemini.google.com"]

    static func app(channel: String) -> ChatWindowApp? { reading.first { $0.channel == channel } }

    /// The catalogue ids of the apps not on this Mac (for a site, its browser): their rows read Off with nothing to
    /// connect.
    @MainActor static var missing: Set<String> {
        Set(reading.filter { NSWorkspace.shared.urlForApplication(withBundleIdentifier: $0.bundleId) == nil }
            .map(\.channel))
    }

    /// Every target read in the process with this bundle id: an app's one, or a browser's sites.
    static func targets(bundleId: String?) -> [ChatWindowApp] {
        guard let bundleId else { return [] }
        return reading.filter { $0.bundleId == bundleId }
    }

    /// The app with this bundle id (never a browser: a site is found by its host, `site(host:in:)`).
    static func app(bundleId: String?) -> ChatWindowApp? {
        targets(bundleId: bundleId).first { !$0.isSite }
    }

    /// The site a browser's page is on: its exact host, never a subdomain or a look-alike.
    static func site(host: String?, in bundleId: String) -> ChatWindowApp? {
        guard let host = host?.lowercased() else { return nil }
        return reading.first { $0.bundleId == bundleId && $0.host == host }
    }

    static func app(key: String) -> ChatWindowApp? {
        reading.first { $0.key == key }
    }
}
