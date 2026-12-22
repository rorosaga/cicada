import CicadaUI
import Foundation

/// The apps a person connects to their memory from the Agents page, the notch's suggestion on the
/// provider's own site, and the guided walkthrough (owner 2026-12-02: "separate claude from chatgpt connection … so i
/// can select the provider (custom can be an option)"). Each is its own connection with its own state; `custom` is any
/// other app that takes a remote MCP address and signs in with a code.
///
/// Pure: every lookup reads only its arguments, so the notch, Settings and the tests share one answer.
enum ConnectProvider: String, CaseIterable, Identifiable, Sendable {
    case claude
    case chatgpt
    /// The Gemini app on the web (Google: personal accounts in the US, added on the web, then on the phone too).
    case gemini
    /// Muse, on the web and the phone: it has no field for an address, so it is asked in a chat (`openURL`).
    case muse
    case custom

    var id: String { rawValue }

    /// The providers that always have a row in Connected apps: every one but `custom`, whose connections are listed one
    /// by one. Never a list written out by hand: Muse was missing from one, so its live connection had no row and no
    /// Revoke (0.9.2). With `connections(in:)` every live connection is in exactly one place.
    static let named: [ConnectProvider] = allCases.filter { $0 != .custom }

    /// The app its sign-in names (`RemoteSignInMatch.app`) and its connectors carry.
    var app: RemoteApp {
        switch self {
        case .claude: .claude
        case .chatgpt: .chatgpt
        case .gemini: .gemini
        case .muse: .muse
        case .custom: .other
        }
    }

    var name: String {
        switch self {
        case .claude: "Claude"
        case .chatgpt: "ChatGPT"
        case .gemini: "Gemini"
        case .muse: "Muse"
        case .custom: "Another app"
        }
    }

    /// Whose servers read what it is given, said beside its name on the Agents page; nil when nothing says.
    var company: String? {
        switch self {
        case .claude: "Anthropic"
        case .chatgpt: "OpenAI"
        case .gemini: "Google"
        case .muse: "Meta"
        case .custom: nil
        }
    }

    /// The sites the provider's chat lives on: the notch offers to connect it there.
    var hosts: [String] {
        switch self {
        case .claude: ["claude.ai"]
        case .chatgpt: ["chatgpt.com", "chat.openai.com"]
        case .gemini: ["gemini.google.com"]
        case .muse: ["muse.ai"]
        case .custom: []
        }
    }

    /// The page where a custom connector is added, opened by the walkthrough's first step.
    var addConnectorURL: URL? {
        switch self {
        case .claude: URL(string: "https://claude.ai/customize/connectors")
        case .chatgpt: URL(string: "https://chatgpt.com/plugins")
        case .gemini: URL(string: "https://gemini.google.com/app")
        case .muse, .custom: nil
        }
    }

    /// What Open opens. Muse takes a message instead of an address: a new chat with the request filled in, never sent
    /// (muse.ai's own `prompt` parameter, seen working on the web 2026-12-21). Its phone app claims `/thread/*`, so the
    /// same link opens there; the message is copied too, for an app that opens without filling it in.
    func openURL(serverURL: String?) -> URL? {
        guard self == .muse else { return addConnectorURL }
        guard let serverURL, var link = URLComponents(string: "https://muse.ai/thread/new") else { return nil }
        link.queryItems = [URLQueryItem(name: "prompt", value: copyText(serverURL: serverURL))]
        return link.url
    }

    /// What Copy copies: the address, or for Muse the whole message that asks it to connect.
    func copyText(serverURL: String) -> String {
        self == .muse ? Copy.ConnectApps.museMessage(serverURL) : serverURL
    }

    /// Its sign-in publishes who it is (a metadata document Cicada fetched from its own site), so the approval shows
    /// its name. Gemini and Muse register themselves instead, so the person names them when they type the code.
    var verifiesItself: Bool { self == .claude || self == .chatgpt }

    /// The provider whose site this is: the host itself or any subdomain of one of its hosts. Never `custom`.
    static func provider(forHost host: String) -> ConnectProvider? {
        let host = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
        guard !host.isEmpty else { return nil }
        return allCases.first { provider in
            provider.hosts.contains { host == $0 || host.hasSuffix("." + $0) }
        }
    }

    /// The provider a connector belongs to: its app, with every app that is not a listed provider under `custom`.
    static func provider(for app: RemoteApp) -> ConnectProvider {
        allCases.first { $0 != .custom && $0.app == app } ?? .custom
    }

    /// The live connections of this provider: active and signed in (a link connector is the older, shown-once way and
    /// counts under `custom` whatever app it was made for, since nothing proves which app holds it).
    func connections(in connectors: [RemoteConnector]) -> [RemoteConnector] {
        connectors.filter { c in
            guard c.isActive else { return false }
            let provider = c.signedIn ? ConnectProvider.provider(for: c.remoteApp) : .custom
            return provider == self
        }
    }

    /// Everything that reaches the memory over the internet now, once each: the listed providers in order, then the rest.
    static func live(in connectors: [RemoteConnector]) -> [(provider: ConnectProvider, connector: RemoteConnector)] {
        (named + [.custom]).flatMap { p in p.connections(in: connectors).map { (p, $0) } }
    }

    /// When its last signed-in connection ran out, so a row that went back to Connect says why. Never for a revoked
    /// one: that was the person's own click.
    func expired(in connectors: [RemoteConnector]) -> Date? {
        guard self != .custom else { return nil }
        return connectors.filter { $0.state == "expired" && $0.signedIn && ConnectProvider.provider(for: $0.remoteApp) == self }
            .compactMap { RemoteConnectorText.date($0.expiresAt) }.max()
    }

    /// Is this provider connected now: at least one active, signed-in connection of its app.
    func isConnected(in connectors: [RemoteConnector]) -> Bool {
        !connections(in: connectors).isEmpty
    }
}

extension SettingsRowID {
    /// A provider's row among the Agents page's connected apps. Landing on it starts that provider's walkthrough
    /// unless it is already connected.
    static func connectApp(_ provider: ConnectProvider) -> SettingsRowID {
        SettingsRowID("page:remote:\(provider.rawValue)")
    }

    /// A row that moved from Settings → Devices to the Agents page (owner 2026-12-21), by any of its older names.
    var isConnectedApps: Bool {
        [.fromAnywhere, .remoteSwitch, .remoteReach, .remoteNew].contains(self) || connectProvider != nil
    }

    /// The provider a `connectApp` row names, else nil.
    var connectProvider: ConnectProvider? {
        let prefix = "page:remote:"
        guard rawValue.hasPrefix(prefix) else { return nil }
        return ConnectProvider(rawValue: String(rawValue.dropFirst(prefix.count)))
    }
}
