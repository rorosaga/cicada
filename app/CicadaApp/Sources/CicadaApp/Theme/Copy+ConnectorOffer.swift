import Foundation
import CicadaUI

extension Copy {
    /// Owner 2026-12-02 — the notch on claude.ai, chatgpt.com, gemini.google.com or muse.ai: the offer, then the connection run
    /// from the notch (`ConnectorFlow`). No em dashes; a label says a thing once.
    enum ConnectorOffer {
        /// The offer's one line under "Connect Claude to Cicada?".
        static func reads(_ provider: String) -> String { "Use your memory in \(provider), on the web and your phone." }

        static func connecting(_ provider: String) -> String { "Connecting \(provider)" }
        static let checking = "Checking your memory's address…"
        static let noBackend = "Cicada isn't answering. Open it and try again."
        static let needsAddress = "Your memory needs a public address first. Settings sets it up with you."
        static let openSettings = "Open Settings"

        static func addTitle(_ provider: String) -> String { "Add Cicada to \(provider)" }
        /// Where the copied address goes, in the provider's own words for its screens.
        static func addHow(_ provider: ConnectProvider) -> String {
            switch provider {
            case .claude: "Address copied. In Claude, add a custom connector, paste it, then Connect."
            case .chatgpt: "Address copied. In ChatGPT, create an app with it under Apps, then Connect."
            case .gemini: "Address copied. In Gemini, add a custom app with it, then Connect."
            case .muse: "Open Muse and send the message, then press Connect when it shows. The message is copied too."
            case .custom: "Address copied. Add it to your app as a remote MCP server."
            }
        }
        static func open(_ provider: String) -> String { "Open \(provider)" }
        static let copy = "Copy"
        static let copied = "Copied"
        static func waiting(_ provider: String) -> String { "Waiting for \(provider) to sign in…" }
        static let close = "Close"

        /// The notice for a waiting sign-in nobody started from Cicada: it says no app's name (`SignInPromptPolicy`).
        static let someoneAsks = "An app is asking to connect"
        static let notYou = "Didn't start this? Close it."
    }
}
