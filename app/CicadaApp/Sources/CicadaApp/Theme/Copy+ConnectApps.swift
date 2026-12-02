import Foundation

extension Copy {
    /// Settings → Devices → Connected apps and the Connect sheet (owner 2026-12-02). No em dashes, no word an icon or a
    /// component already says.
    enum ConnectApps {
        static let header = "Connected apps"
        static let connect = "Connect"
        static let connectApp = "Connect an app"
        static let revoke = "Revoke"
        static let notConnected = "Not connected"
        static let another = "Another app"
        static let anotherDetail = "Any app that adds a remote MCP server"
        static let geminiWhere = "Google offers this to personal accounts in the US."
        static func connections(_ n: Int) -> String { "\(n) connections" }
        static func added(_ day: String) -> String { "Added \(day)" }

        static let address = "Public address"
        static let addressOff = "Off"
        static let addressNotSetUp = "Set up when you connect your first app."
        static let reachTitle = "Make this Mac reachable"
        static let reachDetail = "Apps on the web reach your memory through an address only Cicada answers on."
        static let more = "More"
        static let ownAddress = "Use my own address"
        static let link = "Connect with a link"
        static let save = "Save"
        static let clear = "Clear"

        static let sheetTitle = "Connect an app"
        static func connected(_ name: String) -> String { "\(name) is connected" }
        static let done = "Done"
        static let showMe = "Show me"
        static func open(_ name: String) -> String { "Open \(name)" }
        static let copyAddress = "Copy"
        static let copied = "Copied"
        static let addressCopied = "Address copied"
        static let waitingCode = "A sign-in is waiting for its code."
        static let denyAll = "Deny all"

        static let revokeTitle = "Revoke"
        static func revokeQuestion(_ label: String) -> String { "Revoke \(label)?" }
        static let revokeMessage = "It stops reaching your memory right away. What it already saved stays, with its source."
        static func past(_ n: Int) -> String { n == 1 ? "1 past connection" : "\(n) past connections" }

        static let backendDown = "Couldn't reach Cicada's backend. Is it running?"
        static func couldNotChange(_ why: String) -> String { "Couldn't change that: \(why)" }
        static let ownAddressFailed = "That address didn't work. Use the https:// address your tunnel gave you, with nothing after the host."
        static func couldNotRotate(_ label: String, _ why: String) -> String { "Couldn't rotate \(label): \(why)" }
        static func couldNotRevoke(_ label: String, _ why: String) -> String { "Couldn't revoke \(label): \(why)" }
        static func couldNotDeny(_ why: String) -> String { "Couldn't deny those sign-ins: \(why)" }

        /// The guide's words, in the sheet and in the floating bubble.
        enum Guide {
            static let openClaude = "Open Claude's connectors. The address is copied for you."
            static let claudeAdd = "Press + Add, then Add custom connector."
            static let claudePaste = "Name it Cicada, paste the address, then Continue."
            static let claudeSignIn = "Choose Sign in now, then Add. A page opens with a code."
            static let openChatGPT = "Open ChatGPT's plugins. The address is copied for you."
            static let chatGPTAdd = "Press +, then Add custom MCP server."
            static let chatGPTPaste = "Name it Cicada, paste the address as the Server URL, and choose OAuth."
            static let chatGPTCreate = "Tick I understand and want to continue, then Create as a plugin. A page opens with a code."
            static let openGemini = "Open Gemini. The address is copied for you."
            static let geminiSettings = "Open Settings, then Connected Apps."
            static let geminiAdd = "Under Custom apps, press Add a custom app."
            static let geminiPaste = "Paste the address, then Next. A page opens with a code."
            static let customPaste = "In the app's connector settings, add a remote MCP server, paste the address and choose OAuth. Its sign-in opens a page with a code."
            static let code = "Type the code from that page here."
            static func step(_ n: Int, of total: Int) -> String { "Step \(n) of \(total)" }
            static let next = "Next"
            static let close = "Close the guide"
            static let lookingFor = "Looking for it on the page…"
            static let needsAccessibility = "To point at the page, Cicada needs Accessibility."
            static let allow = "Open Accessibility"
        }
    }
}
