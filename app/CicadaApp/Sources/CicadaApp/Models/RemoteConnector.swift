import Foundation
import CicadaUI

// G135 — the remote connector, as the app sees it. Wire types decode the
// camelCase `/remote/*` payloads; everything the page DECIDES is a pure
// function below, tested in `RemoteConnectorTests`.

/// One connector as `GET /remote/connectors` lists it. Never carries the token
/// or its hash — the token exists only in `RemoteConnectorCreated`, the one
/// response that minted it (R-R3).
struct RemoteConnector: Codable, Identifiable, Equatable {
    let id: String
    let label: String
    let app: String
    let scopes: [String]
    let createdAt: String
    var expiresAt: String? = nil
    var revokedAt: String? = nil
    var lastUsedAt: String? = nil
    var lastClient: String? = nil
    let state: String
    /// `link` (a shown-once secret) or `oauth` (the app signed in and renews its own access — ruling 32).
    var auth: String? = nil

    var isActive: Bool { state == "active" }
    var signedIn: Bool { auth == "oauth" }
    var remoteApp: RemoteApp { RemoteApp(rawValue: app) ?? .other }
    var grantedScopes: [RemoteScope] { RemoteScope.allCases.filter { scopes.contains($0.rawValue) } }
}

/// The shown-once payload (create or rotate). Identifiable so a rotate can
/// drive `.sheet(item:)`.
struct RemoteConnectorCreated: Codable, Equatable, Identifiable {
    let connector: RemoteConnector
    let token: String
    var link: String? = nil
    var mcpUrl: String? = nil
    var id: String { connector.id + "·" + String(token.suffix(6)) }
}

/// That a sign-in waits (ruling 32). The list carries no code, no name and no return address: a sign-in is approved
/// only by typing the code the person's own browser page shows (security review of #359 — whoever starts a sign-in
/// collects its result, so a list to click would let a stranger's look-alike through).
struct RemoteSignInWaiting: Codable, Identifiable, Equatable {
    let ref: String
    let createdAt: String
    let expiresAt: String

    var id: String { ref }
}

/// The waiting sign-in whose code the person typed, shown before their yes. `verified` only for an app that
/// publishes its identity (named with the host it was fetched from); any other is an unverified app, never named or
/// branded by what it claims.
struct RemoteSignInMatch: Codable, Identifiable, Equatable {
    let ref: String
    let verified: Bool
    var clientName: String? = nil
    let clientKind: String
    var clientHost: String? = nil
    var clientRegisteredAt: String? = nil
    let redirectHost: String
    let loopback: Bool
    let app: String
    let scopesAsked: [String]
    let createdAt: String
    let expiresAt: String
    /// Live connections from this same return address, which approving may end; nil from an older backend.
    var earlier: [Earlier]? = nil

    struct Earlier: Codable, Equatable, Identifiable {
        let id: String
        let label: String
        let app: String
        let createdAt: String
    }

    var id: String { ref }
    var remoteApp: RemoteApp { verified ? (RemoteApp(rawValue: app) ?? .other) : .other }
    /// The apps whose own ask is taken. "Verified" alone means only that some host published a client document, which
    /// anyone can do, so any other verified app starts like an unverified one (security review of #1524).
    private static let trustedAsk: Set<RemoteApp> = [.claude, .claudeCode, .chatgpt]

    /// What the app asked for, else the defaults; the person changes either before approving. Any app but Claude and
    /// ChatGPT starts within the defaults whatever it asked (the real Muse asks for every scope the connector lists), and
    /// raw conversations never start on, for anyone: the person adds them by hand.
    var initialScopes: Set<RemoteScope> {
        let asked = Set(RemoteScope.allCases.filter { scopesAsked.contains($0.rawValue) })
        let start = Self.trustedAsk.contains(remoteApp) ? asked.subtracting([.sources])
                                                        : asked.intersection(RemoteScope.defaults)
        return start.isEmpty ? RemoteScope.defaults : start
    }

    func title(now: Date = Date()) -> String {
        if verified, let host = clientHost {
            let name = clientName?.isEmpty == false ? clientName! : host
            return "\(name), published by \(host)"
        }
        return "Unverified app" + (RemoteSignInText.ago(clientRegisteredAt, now: now).map { " (registered \($0))" } ?? "")
    }

    var detail: String {
        loopback ? "Returns to a program on the device that started it" : "Returns to \(redirectHost)"
    }
}

enum RemoteSignInText {
    /// "just now", "3 min ago", "2 h ago", "4 days ago" — for when an unverified app registered.
    static func ago(_ iso: String?, now: Date = Date()) -> String? {
        guard let iso, let date = ISO8601DateFormatter().date(from: iso) else { return nil }
        let seconds = max(0, now.timeIntervalSince(date))
        switch seconds {
        case ..<60: return "just now"
        case ..<3600: return "\(Int(seconds / 60)) min ago"
        case ..<86400: return "\(Int(seconds / 3600)) h ago"
        default:
            let days = Int(seconds / 86400)
            return days == 1 ? "1 day ago" : "\(days) days ago"
        }
    }

    /// What the person typed or pasted, as the code it names; nil until it can be one. Spaces of every kind,
    /// invisible characters, any dash, width and case are forgiven, and a code inside longer pasted text ("Code:
    /// ABCD-EFGH") is found. The backend's `OAuthServer.normalize_code` follows the same rule (owner 2026-12-02: a
    /// pasted code with a leading space showed nothing).
    static func normalizedCode(_ raw: String) -> String? {
        let folded = raw.precomposedStringWithCompatibilityMapping.uppercased()
        let compact = String(folded.unicodeScalars.filter(isCodeScalar).map(Character.init))
        if isCode(compact) { return dashed(compact) }
        let range = NSRange(folded.startIndex..., in: folded)
        let found = codeInText.matches(in: folded, range: range)
        guard found.count == 1, let a = Range(found[0].range(at: 1), in: folded),
              let b = Range(found[0].range(at: 2), in: folded) else { return nil }
        let joined = String(folded[a]) + String(folded[b])
        return isCode(joined) ? dashed(joined) : nil
    }

    private static let alphabet = Set("ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
    /// Two runs of four from the alphabet, at most three separators between, no letter or digit touching either end.
    private static let codeInText = try! NSRegularExpression(
        pattern: "(?<![A-Z0-9])([A-HJ-NP-Z2-9]{4})[^A-Z0-9]{0,3}([A-HJ-NP-Z2-9]{4})(?![A-Z0-9])")

    private static func isCodeScalar(_ s: Unicode.Scalar) -> Bool {
        ("A"..."Z").contains(s) || ("0"..."9").contains(s)
    }

    private static func isCode(_ s: String) -> Bool { s.count == 8 && s.allSatisfy(alphabet.contains) }

    private static func dashed(_ s: String) -> String { String(s.prefix(4)) + "-" + String(s.suffix(4)) }
}

struct RemoteStatus: Codable, Equatable {
    let enabled: Bool
    let port: Int
    let listenerUp: Bool
    var listenerError: String? = nil
    var publicBaseUrl: String? = nil
    var detectedUrl: String? = nil
    var effectiveUrl: String? = nil
    let tailscale: String
    let ngrokInstalled: Bool
    var reachable: Bool? = nil
    let funnelCommand: String
    let ngrokCommand: String
    /// Only on the answer to turning the connector off: what became of its public address, in words.
    var funnelNote: String? = nil
}

/// Ruling 59 — `GET /remote/funnel`: the connector's public address, read from Tailscale each time, never stored. `step`
/// is one of `reach.FUNNEL_STEPS`; `command` exactly what a click on `off` runs; `url` only when a probe through that
/// address just passed (`answers`), never the configuration's say-so.
struct RemoteFunnel: Codable, Equatable {
    /// Another public mapping on this machine: left on an old port, the person's own, or the API's. Its off is to copy.
    struct Other: Codable, Equatable, Identifiable {
        let url: String
        let port: Int
        let message: String
        var command: String? = nil
        var kind: String? = nil

        var id: String { url }
    }

    let step: String
    var message: String? = nil
    var command: String? = nil
    var stopCommand: String? = nil
    var url: String? = nil
    var answers: Bool? = nil
    /// The listener is down and another program holds its port, so that program is what the address serves.
    var otherProgram: Bool? = nil
    var fixUrl: String? = nil
    var others: [Other]? = nil
    /// Does the tailnet let this Mac use Funnel yet (read from Tailscale's own node capabilities)? `false`: the click
    /// gets Tailscale's approve link, once. nil: not known, or an older backend.
    var allowed: Bool? = nil
    /// This Mac's name already has a certificate in use, so turning the address on publishes nothing new.
    var namePublic: Bool? = nil

    var isOpen: Bool { step == "on" }
    /// Drawn with the switch off too: the switch closes the connector's own door, but one can outlive it (it failed, it
    /// came from a terminal), and other mappings are never Cicada's to close.
    var needsSightWhileOff: Bool { isOpen || step == "terminal" || !(others ?? []).isEmpty }
    /// Nothing the app can act on: no Tailscale here, so the other ways in (ngrok, an address of their own) stay on show.
    var isAbsent: Bool { step == "install" }

    /// A plain poll asks nothing of the address, so it must not flip a known answer back to "Checking…".
    func keepingAnswer(of old: RemoteFunnel?) -> RemoteFunnel {
        guard answers == nil, isOpen, let old, old.isOpen, old.stopCommand == stopCommand else { return self }
        var merged = self
        merged.answers = old.answers
        merged.url = old.url
        merged.message = old.message
        return merged
    }

    /// Why a click was refused outright (a replica, say), in the backend's words. An off also gets the command, because
    /// the address is still open and this is how to close it from here.
    static func refusal(_ detail: String?, stopCommand: String?) -> String {
        guard let detail, !detail.isEmpty else { return Copy.remoteFunnelFailed }
        guard let stopCommand else { return detail }
        return "\(detail) To close it here, run: \(stopCommand)"
    }

    /// The only addresses offered as a link: Tailscale's own, where the person fixes what stopped the click.
    static func fixLink(_ raw: String?) -> URL? {
        guard let raw, let url = URL(string: raw), url.scheme == "https",
              let host = url.host, ["console.tailscale.com", "login.tailscale.com", "tailscale.com"].contains(host)
        else { return nil }
        return url
    }
}

/// `POST /remote/funnel`: what the click did, then the state read back.
struct RemoteFunnelRun: Codable, Equatable {
    let ok: Bool
    var message: String? = nil
    var fixUrl: String? = nil
    var ran: String? = nil
    let funnel: RemoteFunnel
}

/// What a connector may do, in plain verbs (R-R22). Order is the backend's
/// `catalog.SCOPES`, pinned by `api/tests/fixtures/remote_catalog.json`.
enum RemoteScope: String, CaseIterable, Identifiable, Hashable {
    case search, read, record, sources, answer, ask, reminders

    var id: String { rawValue }

    var title: String {
        switch self {
        case .search: "Search"
        case .read: "Read"
        case .record: "Record"
        case .sources: "Raw conversations"
        case .answer: "Answer questions"
        case .ask: "Ask"
        case .reminders: "Reminders"
        }
    }

    var detail: String {
        switch self {
        case .search: "Find things in your memory."
        case .read: "Open full pages and Cicada's questions."
        case .record: "Keep this app's chats, and save notes, links and facts, marked as from this app."
        case .sources: "Read what you said, word for word."
        case .answer: "Record your answers to Cicada's questions as yours."
        case .ask: "Let Cicada write answers for it. Uses your plan."
        case .reminders: "Read what you asked to be reminded of today, in your words."
        }
    }

    /// The word in the "Can …" sentence — the same words the backend primer
    /// uses (`handshake._REMOTE_VERBS`).
    var verb: String {
        switch self {
        case .search: "search"
        case .read: "read"
        case .record: "record"
        case .sources: "read raw conversations"
        case .answer: "answer questions"
        case .ask: "ask"
        case .reminders: "read today's reminders"
        }
    }

    var isDefault: Bool { self == .search || self == .read || self == .record }

    static var defaults: Set<RemoteScope> { Set(allCases.filter(\.isDefault)) }

    /// What Muse starts with (owner 2026-12-09, and Record since 2026-12-21: "both ways read and write"). Never the
    /// raw conversations; every one of them shows as a chip, the person's to change before Approve.
    static var museDefaults: Set<RemoteScope> { [.search, .read, .record, .ask, .reminders] }

    /// What a connection may do, in the words of its Permissions, for its row: "Search, read, record".
    static func short(_ scopes: [RemoteScope]) -> String {
        let words = allCases.filter(scopes.contains).map(\.verb).joined(separator: ", ")
        return words.prefix(1).uppercased() + words.dropFirst()
    }

    static func summary(_ scopes: Set<RemoteScope>) -> String {
        let verbs = allCases.filter(scopes.contains).map(\.verb)
        guard !verbs.isEmpty else { return "Can't delete or rewrite." }
        let joined = verbs.count == 1 ? verbs[0] : verbs.dropLast().joined(separator: ", ") + " and " + verbs.last!
        return "Can \(joined). Can't delete or rewrite."
    }
}

/// Every connector expires (R-R3, spec Decision 4: 7/30/90 days). A "No
/// expiry" choice shipped in Task 7 and came out at the final review.
enum RemoteExpiry: CaseIterable, Identifiable, Hashable {
    case sevenDays, thirtyDays, ninetyDays

    var id: Self { self }
    var days: Int {
        switch self {
        case .sevenDays: 7
        case .thirtyDays: 30
        case .ninetyDays: 90
        }
    }
    var title: String {
        switch self {
        case .sevenDays: "7 days"
        case .thirtyDays: "30 days"
        case .ninetyDays: "90 days"
        }
    }
}

struct RemoteSetupStep: Equatable {
    let text: String
    var snippet: String? = nil
}

/// The ten apps of the New connector grid (R-R26; Grok since round 4, R-AG7). `harness` is the id their
/// episodes and commits carry — and the key `OriginIconography` marks them by,
/// so the grid, the Sources card and the contributor strip draw one picture.
enum RemoteApp: String, CaseIterable, Identifiable {
    case claude
    case chatgpt
    case perplexity
    case grok
    case claudeCode = "claude-code"
    case codex
    case cursor
    case vscode
    case geminiCLI = "gemini-cli"
    /// The Gemini app on the web (owner 2026-12-02). It signs in unverified, so only the person names it Gemini.
    case gemini
    /// Muse (Meta's agent app, owner 2026-12-09). It adds a server from a chat request and signs in registered, so only
    /// the person names it Muse.
    case muse
    case other

    var id: String { rawValue }

    var name: String {
        switch self {
        case .claude: "Claude"
        case .chatgpt: "ChatGPT"
        case .perplexity: "Perplexity"
        case .grok: "Grok"
        case .claudeCode: "Claude Code"
        case .codex: "Codex"
        case .cursor: "Cursor"
        case .vscode: "GitHub Copilot"
        case .geminiCLI: "Gemini CLI"
        case .gemini: "Gemini"
        case .muse: "Muse"
        case .other: "Other app"
        }
    }

    var harness: String {
        switch self {
        case .claude: "claude-web"
        case .chatgpt: "chatgpt"
        case .perplexity: "perplexity"
        case .grok: "grok"
        case .claudeCode: "claude-code-remote"
        case .codex: "codex-remote"
        case .cursor: "cursor"
        case .vscode: "vscode"
        case .geminiCLI: "gemini-cli"
        case .gemini: "gemini-web"
        case .muse: "muse"
        case .other: "remote-app"
        }
    }

    var delivery: String {
        switch self {
        case .claude, .chatgpt, .perplexity, .grok, .gemini: "link"
        case .other, .muse: "both"
        default: "header"
        }
    }

    var usesLink: Bool { delivery != "header" }
    var usesHeader: Bool { delivery != "link" }
    var logoName: String? { OriginIconography.logoName(for: harness) }
    var symbol: String { OriginIconography.symbol(for: harness) }

    /// The honest limit under the steps (R4 §2: verified vendor docs; what is
    /// unverified is said to be).
    var note: String? {
        switch self {
        case .claude: "Free plans allow one custom connector. Tip: set the saving tools to “Needs approval”."
        case .chatgpt: "Works on the web with Plus, Pro, Business, Enterprise and Edu. Phone support for custom apps isn't documented yet."
        case .perplexity: "Paid plans only."
        case .grok: "Grok runs in the cloud, so it reaches your memory while this Mac is awake and online."
        default: nil
        }
    }

    /// At most three steps, each copyable where there is something to type.
    /// `mcpURL` and `token` are safe to interpolate unquoted: the backend
    /// normalises the URL to `https://host[:port]` and the token alphabet is
    /// base64url.
    func steps(link: String, mcpURL: String, token: String) -> [RemoteSetupStep] {
        switch self {
        case .claude:
            return [
                .init(text: "Open claude.ai → Settings → Connectors → Add custom connector."),
                .init(text: "Name it Cicada, paste this link and leave sign-in off.", snippet: link),
                .init(text: "That's it. It shows up in the Claude app on your phone too."),
            ]
        case .chatgpt:
            return [
                .init(text: "In ChatGPT on the web: Settings → Security and login → turn on Developer mode."),
                .init(text: "Add a new app with the + button, paste this link and choose no authentication.", snippet: link),
                .init(text: "ChatGPT asks you before it saves anything."),
            ]
        case .perplexity:
            return [
                .init(text: "Open Settings → Connectors → + Custom connector → Remote."),
                .init(text: "Paste this link, choose no authentication and Streamable HTTP.", snippet: link),
            ]
        // R-AG7: Grok registers a server from a chat message, so the link rides
        // inside the message — never a header, which it has nowhere to put.
        case .grok:
            return [
                .init(text: "Send Grok this message, with your link inside:",
                      snippet: "Please add this MCP server to your connectors so you can read and add to my memory in Cicada: \(link)"),
                .init(text: "Grok adds the link itself. Revoke it here any time."),
            ]
        case .claudeCode:
            return [
                .init(text: "Run this once in a terminal:",
                      snippet: "claude mcp add --transport http --scope user cicada-remote \(mcpURL) --header \"Authorization: Bearer \(token)\""),
                .init(text: "Check it with claude mcp list."),
            ]
        case .codex:
            return [
                .init(text: "Keep the token where Codex can read it:", snippet: "export CICADA_TOKEN=\(token)"),
                .init(text: "Add this to ~/.codex/config.toml:",
                      snippet: "[mcp_servers.cicada-remote]\nurl = \"\(mcpURL)\"\nbearer_token_env_var = \"CICADA_TOKEN\""),
            ]
        case .cursor:
            return [
                .init(text: "Keep the token where Cursor can read it:", snippet: "export CICADA_TOKEN=\(token)"),
                .init(text: "Add this to ~/.cursor/mcp.json:",
                      snippet: "{\n  \"mcpServers\": {\n    \"cicada-remote\": {\n      \"url\": \"\(mcpURL)\",\n      \"headers\": { \"Authorization\": \"Bearer ${env:CICADA_TOKEN}\" }\n    }\n  }\n}"),
            ]
        case .vscode:
            return [
                .init(text: "Add this to .vscode/mcp.json:",
                      snippet: "{\n  \"servers\": {\n    \"cicada-remote\": {\n      \"type\": \"http\",\n      \"url\": \"\(mcpURL)\",\n      \"headers\": { \"Authorization\": \"Bearer ${input:cicada-token}\" }\n    }\n  },\n  \"inputs\": [\n    { \"type\": \"promptString\", \"id\": \"cicada-token\", \"description\": \"Cicada token\", \"password\": true }\n  ]\n}"),
                .init(text: "VS Code asks for the token the first time. Paste this:", snippet: token),
            ]
        case .gemini:
            return [
                .init(text: "On gemini.google.com: Settings → Connected Apps → Custom apps → Add a custom app."),
                .init(text: "Paste this address, then follow its sign-in. It shows a code to type in Cicada.", snippet: mcpURL),
            ]
        case .muse:
            return [
                .init(text: "Open a chat with Muse and send this message, with the address inside:",
                      snippet: "Please add this MCP server as a connector, so you can read my memory in Cicada: \(mcpURL)"),
                .init(text: "When Muse asks for a key, paste this in its secure prompt, as the Authorization: Bearer value:", snippet: token),
            ]
        case .geminiCLI:
            return [
                .init(text: "Run this once in a terminal:",
                      snippet: "gemini mcp add --transport http --header \"Authorization: Bearer \(token)\" cicada-remote \(mcpURL)"),
                .init(text: "Check it with /mcp list inside Gemini CLI."),
            ]
        case .other:
            return [
                .init(text: "Apps that take a link: paste this one.", snippet: link),
                .init(text: "Apps that take an address and a header: use this address…", snippet: mcpURL),
                .init(text: "…with the header Authorization: Bearer and this token.", snippet: token),
            ]
        }
    }
}

enum RemoteConnectorText {
    static func date(_ iso: String?) -> Date? {
        guard let iso else { return nil }
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: iso)
    }

    static func expiry(_ c: RemoteConnector, now: Date = .now) -> String {
        if c.state == "revoked" { return "Revoked" }
        if c.state == "expired" { return "Expired" }
        guard let end = date(c.expiresAt) else { return "No expiry" }
        let days = Int((end.timeIntervalSince(now) / 86_400).rounded())
        switch days {
        case ..<1: return "Expires today"
        case 1: return "Expires in 1 day"
        default: return "Expires in \(days) days"
        }
    }

    /// A client's own name repeats the row's when its first word is the row's name: "gemini", "claude-ai".
    static func sameName(_ client: String, _ rowName: String?) -> Bool {
        guard let rowName, !rowName.isEmpty else { return false }
        let first = client.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber }).first.map(String.init)
        return first == rowName.lowercased()
    }

    /// `rowName`: the name the row already shows (Connected apps' provider rows), so a client named after it
    /// ("claude-ai" on Claude's row) is not said twice.
    static func lastUsed(_ c: RemoteConnector, now: Date = .now, locale: Locale = .autoupdatingCurrent,
                         rowName: String? = nil) -> String {
        guard let used = date(c.lastUsedAt) else { return Copy.AgentsPage.neverUsed }
        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .full
        formatter.locale = locale
        let when = formatter.localizedString(for: used, relativeTo: now)
        if let client = c.lastClient, !client.isEmpty, !sameName(client, rowName) { return "Last used \(when) by \(client)" }
        return "Last used \(when)"
    }
}
