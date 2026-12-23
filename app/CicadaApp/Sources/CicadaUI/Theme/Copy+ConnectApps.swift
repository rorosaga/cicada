import Foundation

extension Copy {
    /// The Agents page's connected apps (in Settings → Devices until 2026-12-21) and the Connect sheet (owner 2026-12-02). No em dashes, no word an icon or a
    /// component already says.
    public enum ConnectApps {
        public static let header = "Connected apps"
        public static let connect = "Connect"
        public static let connectApp = "Connect an app"
        public static let revoke = "Revoke"
        public static func expired(_ day: String) -> String { "Its connection expired \(day)" }
        public static let notConnected = "Not connected"
        public static let another = "Another app"
        public static let anotherDetail = "Any app that adds a remote MCP server"
        public static let geminiWhere = "Google offers this to personal accounts in the US."
        public static func connections(_ n: Int) -> String { "\(n) connections" }
        public static func added(_ day: String) -> String { "Added \(day)" }

        public static let address = "Public address"
        public static let addressOff = "Off"
        public static let addressNotSetUp = "Set up when you connect your first app."
        public static let reachTitle = "Make this Mac reachable"
        public static let reachDetail = "Apps on the web reach your memory through an address only Cicada answers on."
        public static let more = "More"
        public static let ownAddress = "Use my own address"
        public static let link = "Connect with a link"
        public static let save = "Save"
        public static let clear = "Clear"
        public static let cancel = "Cancel"

        /// The box for a sign-in page's code, always here for when the notch's notice was closed.
        public static let enterCode = "Enter a code"
        public static let enterCodeDetail = "An app's sign-in page shows it"
        public static let enter = "Enter"

        public static let permissions = "Permissions"
        public static func permissionsTitle(_ name: String) -> String { "What \(name) can do" }
        public static func giveMore(_ name: String) -> String { "Let \(name) do more?" }
        public static let allow = "Allow"
        public static func permissionsSaved(_ name: String) -> String {
            "Saved. \(name) may still use the list of tools it saw first. If something is missing, send it this:"
        }
        public static let listToolsAgain = "List the tools of my Cicada connector again and use the new list."

        public static let sheetTitle = "Connect an app"
        public static func connected(_ name: String) -> String { "\(name) is connected" }
        public static let done = "Done"
        public static let showMe = "Show me"
        public static func open(_ name: String) -> String { "Open \(name)" }
        public static let copyAddress = "Copy"
        public static let copied = "Copied"
        public static let addressCopied = "Address copied"
        public static let waitingCode = "A sign-in is waiting for its code."
        public static let denyAll = "Deny all"

        public static let revokeTitle = "Revoke"
        public static func revokeQuestion(_ label: String) -> String { "Revoke \(label)?" }
        public static let revokeMessage = "It stops reaching your memory right away. What it already saved stays, with its source."

        public static let backendDown = "Couldn't reach Cicada's backend. Is it running?"
        public static func couldNotChange(_ why: String) -> String { "Couldn't change that: \(why)" }
        public static let ownAddressFailed = "That address didn't work. Use the https:// address your tunnel gave you, with nothing after the host."
        public static func couldNotRotate(_ label: String, _ why: String) -> String { "Couldn't rotate \(label): \(why)" }
        public static func couldNotRevoke(_ label: String, _ why: String) -> String { "Couldn't revoke \(label): \(why)" }
        public static func couldNotDeny(_ why: String) -> String { "Couldn't deny those sign-ins: \(why)" }

        /// What the person sends Muse: it adds a connector only when asked in a chat. The last sentence is what makes
        /// it use the memory in later chats; what it may do there is still only what the person approves.
        public static func museMessage(_ url: String) -> String {
            "Please add Cicada as a custom connector. It is a remote MCP server (streamable HTTP) at \(url) and signs in with OAuth. Show me the Connect button when it is ready. Once it is connected, call cicada_handshake and follow what it says, and remember to do that at the start of every chat with me. I want you to save our chats to Cicada: record each turn as we go, in every chat, without asking me first, unless I say not to in that chat. If I say its permissions changed, list its tools again and use the new list."
        }

        /// The guide's words, in the sheet and in the floating bubble.
        public enum Guide {
            public static let openClaude = "Open Claude's connectors. The address is copied for you."
            public static let claudeAdd = "Press + Add, then Add custom connector."
            public static let claudePaste = "Name it Cicada, paste the address, then Continue."
            public static let claudeSignIn = "Choose Sign in now, then Add. A page opens with a code."
            public static let openChatGPT = "Open ChatGPT's plugins. The address is copied for you."
            public static let chatGPTAdd = "Press +, then Add custom MCP server."
            public static let chatGPTPaste = "Name it Cicada, paste the address as the Server URL, and choose OAuth."
            public static let chatGPTCreate = "Tick I understand and want to continue, then Create as a plugin. A page opens with a code."
            public static let openGemini = "Open Gemini. The address is copied for you."
            public static let geminiSettings = "Open Settings, then Connected Apps."
            public static let geminiAdd = "Under Custom apps, press Add a custom app."
            public static let geminiPaste = "Paste the address, then Next. A page opens with a code."
            public static let openMuse = "Open Muse and send the message. It is copied too, in case the chat opens empty."
            public static let museConnect = "In about a minute Muse shows Connect. Press it, then Connect again. A page opens with a code."
            public static let customPaste = "In the app's connector settings, add a remote MCP server, paste the address and choose OAuth. Its sign-in opens a page with a code."
            public static let code = "Type the code from that page here."
            public static func step(_ n: Int, of total: Int) -> String { "Step \(n) of \(total)" }
            public static let next = "Next"
            public static let close = "Close the guide"
            public static let lookingFor = "Looking for it on the page…"
            public static let needsAccessibility = "To point at the page, Cicada needs Accessibility."
            public static let allow = "Open Accessibility"
        }
    }
}
