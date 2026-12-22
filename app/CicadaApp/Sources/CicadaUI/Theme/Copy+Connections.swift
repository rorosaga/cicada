import Foundation

/// Ruling 36 D6 / G217 — the words of Settings → Sleep, You's profiles, Devices and the Agents page. The owner's
/// bar (2026-10-22): less text everywhere, Settings under 400 words, a status is a dot and one word. Provider names
/// appear only where they show the person's own choice or name the row's own product (CLAUDE.md, provider-neutral copy).
extension Copy {
    public enum Status {
        public static let connected = "Connected"
        public static let on = "On"
        public static let off = "Off"
        public static let saved = "Saved"
        public static let active = "Active"
        public static let seen = "Seen"
        public static let waiting = "Waiting"
        public static let paired = "Paired"
        /// Installed or detected, not wired (ruling 39, 2026-10-24). Onboarding, the Agents page, Sources, Devices
        /// and Settings → Sleep say it in this word; "Found" and "Not set up" are never a status.
        public static let notConnected = "Not connected"
    }

    /// The one status rule for an agent or a paired device (fix round 2026-10-22; words ruling 39, 2026-10-24): the dot
    /// and the word agree. *Connected* (green) when seen within the backend's window, or when configured, when it
    /// brought conversations, or when it was ever seen — recency lives in its line ("3 min ago", "last seen Oct 21"),
    /// never in the dot's colour; *Not connected* (grey) otherwise. `.idle` only picks the line's wording.
    public enum Presence: Equatable {
        case connected, idle, notConnected

        public static let recentSeconds: TimeInterval = 600

        public static func of(seen: Date?, configured: Bool, conversations: Int, now: Date = Date()) -> Presence {
            if let seen, now.timeIntervalSince(seen) <= recentSeconds { return .connected }
            return configured || conversations > 0 || seen != nil ? .idle : .notConnected
        }

        public var word: String {
            switch self {
            case .connected, .idle: Status.connected
            case .notConnected: Status.notConnected
            }
        }

        public var on: Bool { self != .notConnected }
    }


    public enum Profiles {
        public static let title = "Your profiles"
        public static let photo = "Photo"
        public static let paste = "Paste a profile link"
        public static let add = "Add"
        public static let remove = "Remove"
        public static let connect = "Connect"
    }

    public enum DevicesPage {
        public static let revoke = "Revoke"
        public static let pairTitle = "Pair a device"
        public static let pairScan = "Open Cicada on your phone and scan this code."
        public static let kindPhone = "Phone"
        /// What the code in the sheet hands over, said before it is scanned (the backend's `device_tokens.PHONE_CAN`).
        public static let phoneCan = "The phone can read and search every page, ask your memory, send links and notes, answer questions, run and set up "
            + "Sleep, and connect apps and sources, until you remove it here."
        public static let kindComputer = "Computer"
        public static let kindLabel = "What you are pairing"
        public static let serveLead = "To pair by scanning, run this once:"
        public static let newCode = "Make a new code"
        public static let cancel = "Cancel"
        public static let tooMany = "Five codes already wait. Cancel one first."
        public static let expired = "This code expired."
        /// While the QR carries no address (the backend could not tell this machine's tailnet name).
        public static let noAddress = "On the device, type the address you reach this Mac at, e.g. its Tailscale name."
        public static let apps = "Connected apps"
        public static func waiting(_ n: Int) -> String { n == 1 ? "1 waiting" : "\(n) waiting" }
        /// 2026-10-29: a device's rights and key, each one word in its row (DR-38: said once).
        public static let captureOnly = "Phone access"
        /// The dot's meaning on a device row (said by the dot's hover and VoiceOver, never printed: DR-38): connected
        /// now, heard from within `recentDays`, or not heard from for longer, or never.
        public static let connectedNow = "Connected now"
        public static let seenRecently = "Seen recently, not connected now"
        public static let notSeenForDays = "Not seen for days. Remove it if it is gone."
        public static let neverSeen = "Never connected"
        public static let recentDays = 3
        /// On a row not heard from for days: one click to the same Revoke confirmation.
        public static let removeStale = "Remove"
        /// Ruling 111b: a phone whose token is not tied to its key, and one left unused for 60 days.
        public static let sendsOnly = "Sends only"
        public static let lapsed = "Not used for 60 days, pair it again"
        public static let fullAccess = "Full access"
        public static let keyBound = "Key-bound"
        public static let notKeyBound = "Not yet key-bound"
        public static func keyBoundSince(_ date: Date) -> String {
            "Key-bound since \(date.formatted(.dateTime.month(.abbreviated).day()))"
        }
        /// Review 2026-10-29: a device just paired under a name an older, still-active row carries.
        public static func olderTwin(_ name: String) -> String { "An older \u{201C}\(name)\u{201D} is still paired." }
        public static let revokeOlder = "Revoke the older one"

        /// Ruling 51g (owner 2026-12-04, after Rex): Cicada's own Tailscale connection. Tailscale is named because it
        /// is the person's own account and network, never as the one doing Cicada's job.
        public enum Tailnet {
            public static let title = "Tailscale"
            public static let connecting = "Connecting…"
            public static let finishSignIn = "Finish signing in to Tailscale in your browser."
            public static let cancel = "Cancel"
            public static let starting = "Starting"
            public static let signIn = "Sign in"
            public static let preparing = "Preparing to sign in…"
            public static let httpsNeeded = "Turn on MagicDNS and HTTPS for your tailnet so your devices can reach this Mac."
            public static let openDNS = "Open Tailscale DNS settings"
            public static let dnsURL = URL(string: "https://login.tailscale.com/admin/dns")!
            public static let gettingCertificate = "Getting this Mac's certificate. This can take a minute the first time."
            public static let certificateFailed = "The certificate for this Mac's address failed. Cicada is trying again."
            public static func signedInAs(_ login: String) -> String { "Signed in as \(login)" }
            public static let signOut = "Sign out"
            public static let signOutTitle = "Sign this Mac out of Tailscale?"
            public static let signOutMessage = "Your devices stop reaching this Mac until you connect again. Devices you paired "
                + "stay paired."
            public static let missing = "This install has no Tailscale connection of its own. Use the Tailscale app below."
            public static let useApp = "Use the Tailscale app instead"
            // 2026-12-05 (owner: the error should say what went wrong): which step failed, then why.
            public static let failedOn = "Couldn't start Cicada's Tailscale connection."
            public static let failedOff = "Couldn't turn off Serve over Tailscale."
            public static let failedSignOut = "Couldn't sign this Mac out of Tailscale."
            public static let failedHostname = "Couldn't change the hostname."
            public static let noAnswer = "Cicada on this Mac did not answer."
            public static func serverError(_ code: Int) -> String { "Cicada on this Mac hit an error (\(code))." }
            // Owner 2026-12-05: the card after Rex's Settings > Server > Tailscale, in its order.
            public static let signedInTitle = "Signed in to Tailscale"
            public static let signingInTitle = "Signing in to Tailscale"
            public static let signedOutDetail = "Cicada has its own Tailscale connection. No Tailscale app needed."
            public static let signInButton = "Sign In…"
            public static let signOutButton = "Sign Out…"
            public static let reopenButton = "Open Sign-In Again"
            public static let serveTitle = "Serve over Tailscale"
            public static let serveDetail = "Reach Cicada on this Mac from your devices over your tailnet."
            public static let limitTitle = "Limit access to your Tailscale account"
            public static func limitDetail(_ login: String?) -> String {
                guard let login, !login.isEmpty else { return "Cicada lets in only your own devices on your account." }
                return "Cicada lets in only your own devices, signed in as \(login)."
            }
            public static let alwaysOn = "Always on"
            public static let controlTitle = "Control Server"
            public static let controlDefault = "Tailscale"
            public static let hostnameTitle = "Preferred Hostname"
            public static let hostnameDetail = "Used for this Mac's Tailscale address. Certificate logs make it public."
            public static let hostnameLabel = "Tailscale hostname"
            public static let addressTitle = "Remote Address"
            public static let addressNone = "Turn on Serve over Tailscale to reach this Mac from anywhere."
            public static let copyAddress = "Copy Remote Address"
            public static let pairButton = "Pair"
            public static let pairHelp = "Show a QR code to pair a device"
        }

        /// 2026-10-29 — the guided reach step: one state line and one next step, never a tutorial. Tailscale is named
        /// because it is the person's own overlay (the row's own product), never as the one doing Cicada's job.
        public enum Reach {
            public static let title = "Reach from your phone"
            public static let check = "Check again"
            public static let checking = "Checking…"
            public static let getTailscale = "Get Tailscale"
            public static let downloadURL = URL(string: "https://tailscale.com/download")!
            public static let ready = "Your phone can reach this Mac."
            public static func readyAt(_ url: String) -> String { "Your devices reach this Mac at \(url)." }
            // Owner 2026-10-29, "Yes, one click": the shown command, run on the person's click.
            public static let runIt = "Run it for me"
            public static let stop = "Stop serving"
            public static let stopTitle = "Stop serving this Mac to your devices?"
            public static func willRun(_ command: String) -> String {
                "Cicada will run: \(command)\nYour phone stops reaching this Mac until it is served again."
            }
            public static let runFailed = "That did not run. Run the command yourself in Terminal."

            /// The one next step for each `reach.GUIDE_STEPS` word.
            public static func step(_ step: String) -> String {
                switch step {
                case "install": "Install Tailscale on this Mac and your phone, signed in to the same account."
                case "open": "Open Tailscale on this Mac."
                case "sign-in": "Sign in to Tailscale on this Mac."
                case "turn-on": "Tailscale is off on this Mac. Turn it on from its menu."
                case "serve": "Serve this Mac to your own devices, privately. Cicada can run it, or run it in Terminal:"
                case "unfunnel": "This Mac's Cicada is open to the internet. Close it with:"
                case "ready": "Your devices reach this Mac on Tailscale."
                default: "Cicada could not read Tailscale's state."
                }
            }

            /// Where the live check stopped (`reach.CHECK_FAILURES`), and what to do about it.
            public static func failed(_ failed: String) -> String {
                switch failed {
                case "dns": "Stopped at the name: turn on MagicDNS in your Tailscale admin console."
                case "overlay": "Stopped at Tailscale: the name was found but nothing answered. Turn on HTTPS "
                    + "certificates in your Tailscale admin console, then check again."
                case "backend": "Stopped at Cicada: Tailscale answered but did not reach Cicada behind it."
                case "not-cicada": "Something other than Cicada answers at that address."
                case "other-cicada": "Another Cicada answers at that address, not this one."
                default: "The check did not finish. Try again."
                }
            }
        }
        public static func expires(_ date: Date) -> String {
            "Expires \(date.formatted(.dateTime.hour().minute()))"
        }
    }

    /// ROR-162 (G250) — the Agents page's browser kept only for agents. Plain, provider-neutral; says who can drive it.
    public enum AgentBrowser {
        public static let title = "Browser for agents"
        public static let open = "Open"
        public static let opening = "Opening…"
        public static let signIn = "Sign in"
        public static let signedIn = "Signed in"
        public static let forAgents = "Agents use it by default"
        public static let running = "Running"
        public static let stopped = "Not running"
        public static let notSetUp = "Not set up yet"
        public static let runningHint = "Agents drive it without asking you to allow each connection."
        public static let stoppedHint = "Open it here, or an agent starts it when it needs it."
        public static let notSetUpHint = "A Chrome of its own for agents. Open it, then sign in to each site below."
        public static let anyProgram = "Any program on this Mac can use this browser without asking, so sign in there only to "
            + "the sites agents should reach."
        public static let sitesLabel = "Sign in to the sites agents read"
        public static let sitesLabelCarried = "Sites agents read"
        public static let carryTitle = "Use your Chrome sign-ins"
        public static let carryHint = "Copies your sign-ins to these sites from Chrome, so you don't sign in again. Nothing else "
            + "is copied, and Cicada never reads them."
        public static let allow = "Allow"
        public static let copying = "Copying…"
        public static let carried = "Signed in with your Chrome"
        public static let syncAgain = "Sync again"
        public static let stop = "Stop"
        public static let stopTitle = "Sign agents out of these sites?"
        public static let stopDetail = "The browser for agents forgets the sign-ins it took from your Chrome. Your Chrome stays "
            + "signed in."
        public static let stopAction = "Sign agents out"
        public static let noChrome = "Chrome's sign-ins weren't found on this Mac"
        public static let chromeUpdated = "Chrome was just updated. Open Chrome once, then try again"
        public static let noSites = "No sites yet. Turn on the sites agents may read in Sources, and they show here."
        public static let waiting = "Finish in the agent browser"
        public static let unchecked = "Cicada can't check this one"
        public static let forAgentsHelp = "New agent sessions use this browser. Off, they use your everyday browser, "
            + "which asks you to allow each connection."
        public static func progress(_ done: Int, of total: Int) -> String {
            total > 0 && done == total ? (total == 1 ? "Signed in" : "All \(total) signed in") : "\(done) of \(total) signed in"
        }
        public static func failed(_ why: String) -> String { why.isEmpty ? "It did not open." : "It did not open: \(why)" }
        public static func carryFailed(_ why: String) -> String { "The sign-ins weren't copied: \(why)." }
    }

    public enum AgentsPage {
        public static let title = "Agents"
        public static let addToken = "Add an agent token"
        public static let tokenName = "Agent name"
        public static let make = "Make token"
        public static let copy = "Copy"
        public static let copied = "Copied"
        public static let copyPrompt = "Copy setup prompt"
        public static let shownOnce = "Shown once. Paste it to the agent."
        public static let products = "Products"
        public static let trust = "Page edits"
        public static let writesAtOnce = "Writes at once"
        public static let proposes = "Proposes"
        public static let importExport = "Import its chat export"
        public static let tokens = "By token"
        public static let neverUsed = "Never used"
        public static let tokensCaption = "Each works wherever you pasted it."
        /// What can reach the memory, by where it runs (owner 2026-12-21). The captions carry the truth a place alone
        /// would hide: an agent that runs here still sends what it reads to the company behind its model.
        public static let here = "On your computers"
        public static let hereCaption = "They can read and write your whole memory. What they read goes to the company behind their AI."
        public static let away = "Over the internet"
        public static let awayCaption = "They run on their company's servers and can do only what you allowed."
        public static let awayNone = "No app is connected over the internet."
        public static let others = "Other agents"
        public static let disconnect = "Disconnect"
        public static let disconnectRun = "Run this in Terminal. What it already saved stays."
        public static let disconnectAlso = "Then run this in Terminal, so it stops saving its chats."
        public static func disconnectByHand(_ name: String) -> String {
            "Remove cicada from the MCP servers in \(name)'s settings. What it already saved stays."
        }
        public static let revoke = "Revoke"
        public static let back = "Agents"
        public static let remembers = "Remembers automatically"
        public static let commandLine = "Command-line tool"
        public static func conversations(_ n: Int) -> String { n == 1 ? "1 conversation" : "\(n) conversations" }
        public static func seen(_ date: Date, now: Date = Date()) -> String {
            // A minute timeline's `now` is the minute's start: a sighting later in that minute is never "in 24 seconds".
            let words = RelativeDateTimeFormatter()
            words.dateTimeStyle = .named      // "now", never "in 0 seconds"
            return words.localizedString(for: min(date, now), relativeTo: now)
        }
        /// "last seen Oct 21" — the day, for a row that is set up but not connected now.
        public static func lastSeen(_ date: Date) -> String {
            "last seen \(date.formatted(.dateTime.month(.abbreviated).day()))"
        }
        public static func connectsWord(_ raw: String) -> String? {
            switch raw {
            case "stdio": "on this machine"
            case "remote": "from anywhere"
            case "rest": "by token"
            case "messages": "in Messages"
            case "export": "by export"
            default: nil
            }
        }
    }
}

extension Copy {
    /// Connect claude.ai and ChatGPT (owner 2026-12-01): three steps, a few words each. Pinned by RemoteConnectFlowTests.
    /// Tailscale is named because it is the person's own tool and the thing they install (provider-neutral copy names a
    /// tool only where it is the person's own choice or step).
    public enum RemoteConnect {
        public static let title = "Claude and ChatGPT"
        public static let subtitle = "Use your memory in claude.ai and ChatGPT, on the web and on your phone, while this Mac is on."
        public static let ready = "Ready"
        public static let notSetUp = "Not set up"

        public static let tailscale = "Tailscale"
        public static let address = "Public address"
        public static let apps = "Add it to Claude or ChatGPT"

        public static let checking = "Checking…"
        public static let install = "Free. It gives this Mac an address only Cicada answers on."
        public static let open = "Installed, but not running."
        public static let signIn = "Not signed in on this Mac."
        public static let update = "This version is too old for this."
        public static let noAnswer = "Tailscale didn't answer."
        public static let signedIn = "Signed in"
        public static let certificate = "This puts the Mac's name and your tailnet's name on a public certificate log, and that can't be undone. Rename the Mac first if it names you."
        public static let askOnce = "Tailscale asks you once to allow it. " + certificate
        public static let approve = "Approve it on Tailscale's page. Cicada finishes as soon as you do."
        public static let notYet = "Set, not answering yet. The first time can take up to 10 minutes."
        public static func ownSilent(_ url: String) -> String { "\(url) didn't answer. Check that your tunnel points at Cicada." }
        public static let appsHow = "Paste the address as a custom connector there. Its sign-in then shows a code to type here."
        public static func connected(_ names: [String]) -> String {
            names.count == 1 ? "\(names[0]) is connected." : "\(names.dropLast().joined(separator: ", ")) and \(names.last!) are connected."
        }

        public static let getTailscale = "Get Tailscale"
        public static let openTailscale = "Open Tailscale"
        public static let updateTailscale = "Update Tailscale"
        public static let checkAgain = "Check again"
        public static let turnOn = "Turn on"
        public static let approveButton = "Open Tailscale's page"
        public static let openClaude = "Open claude.ai"
        public static let openChatGPT = "Open ChatGPT"
        public static let copy = "Copy"
        public static let copied = "Copied"
        public static let turnOff = "Turn off"
        public static let turnOffTitle = "Turn off access from outside this Mac?"
        public static let turnOffMessage = "Claude and ChatGPT stop reaching your memory, and the public address closes. What they saved stays."
        public static let ownAddress = "Use my own address"
        public static let codeTitle = "Type the code from the sign-in page"
        public static let denyAll = "Deny all"
        public static let anApp = "An app"
        public static let anotherApp = "another app"
        public static func stepLabel(_ title: String, done: Bool) -> String { done ? "\(title), done" : title }
        public static let connectedHeader = "Connected apps"
        public static let newLink = "Connect with a link"
        public static func past(_ n: Int) -> String { n == 1 ? "1 past connection" : "\(n) past connections" }

        public static let tailscaleStore = URL(string: "https://apps.apple.com/app/tailscale/id1475387142")!
        public static let claudeConnectors = URL(string: "https://claude.ai/customize/connectors")!
        public static let chatGPTPlugins = URL(string: "https://chatgpt.com/plugins")!
    }
}
