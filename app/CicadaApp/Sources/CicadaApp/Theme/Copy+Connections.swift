import Foundation

/// Ruling 36 D6 / G217 — the words of Settings → Sleep, You's profiles, Devices and the Agents page. The owner's
/// bar (2026-10-22): less text everywhere, Settings under 400 words, a status is a dot and one word. Provider names
/// appear only where they show the person's own choice or name the row's own product (CLAUDE.md, provider-neutral copy).
extension Copy {
    enum Status {
        static let connected = "Connected"
        static let on = "On"
        static let off = "Off"
        static let saved = "Saved"
        static let active = "Active"
        static let seen = "Seen"
        static let waiting = "Waiting"
        static let paired = "Paired"
        /// Installed or detected, not wired (ruling 39, 2026-10-24). Onboarding, the Agents page, Sources, Devices
        /// and Settings → Sleep say it in this word; "Found" and "Not set up" are never a status.
        static let notConnected = "Not connected"
    }

    /// The one status rule for an agent or a paired device (fix round 2026-10-22; words ruling 39, 2026-10-24): the dot
    /// and the word agree. *Connected* (green) when seen within the backend's window, or when configured, when it
    /// brought conversations, or when it was ever seen — recency lives in its line ("3 min ago", "last seen Oct 21"),
    /// never in the dot's colour; *Not connected* (grey) otherwise. `.idle` only picks the line's wording.
    enum Presence: Equatable {
        case connected, idle, notConnected

        static let recentSeconds: TimeInterval = 600

        static func of(seen: Date?, configured: Bool, conversations: Int, now: Date = Date()) -> Presence {
            if let seen, now.timeIntervalSince(seen) <= recentSeconds { return .connected }
            return configured || conversations > 0 || seen != nil ? .idle : .notConnected
        }

        var word: String {
            switch self {
            case .connected, .idle: Status.connected
            case .notConnected: Status.notConnected
            }
        }

        var on: Bool { self != .notConnected }
    }

    enum Intelligence {
        /// The retired Settings page's name: no row wears it since 2026-12-05 (it folded into Sleep); search still finds it.
        static let title = "Intelligence"
        /// Settings → Sleep's group headers (option A, 2026-12-05).
        static let readsWith = "Reads with"
        static let when = "When"
        /// The line under the engine in use: Ask reads on the same engine as Sleep.
        static let sleepAndAsk = "Sleep and Ask both read with this."
        /// The pay-per-use group (owner 2026-12-05): set apart from the plans, which bill against a subscription.
        static let apiGroup = "API (pay per use)"
        /// The `ant` sign-in row: the account type is named, and so is what it is not (the owner's own Console login).
        static let antName = "Anthropic API · signed in with Anthropic's CLI"
        static let antBilling = "Billed per use to your Anthropic Console account, not your Claude plan."
        static let inUse = "In use"
        static let auto = "Auto"
        static let useAuto = "Use Auto"
        static let plans = "Plans"
        /// G49/G50 — the person's own agent tools, each signed in through itself.
        static let ownTools = "Your agent tools"
        static let notInstalled = "Not installed"
        /// 2026-12-05 (G237): the Anthropic sign-in row while its one click works: installing `ant`, then the browser.
        static let antInstalling = "Installing Anthropic's `ant` tool from its signed release."
        static let antBrowser = "Finish signing in in your browser."

        static func antProblem(_ error: Error) -> String {
            switch error as? AntTool.Failure {
            case .checksum, .signature:
                "The download didn't match Anthropic's signed release, so nothing was installed."
            case .download, .noRelease:
                "Cicada couldn't download Anthropic's `ant` tool. Check the connection and try again."
            case .unpack, .place:
                "Cicada couldn't install `ant` in ~/.local/bin."
            case .signIn, .none:
                "The sign-in didn't finish. Try again."
            }
        }
        /// The line under a plan whose tool isn't on this Mac, beside the command to copy (backend `install_hints`).
        static let pasteInTerminal = "Paste this in Terminal."
        /// Home's First read: the plan cards say "Not installed"; this leads to the row that gives the line.
        static func installHint(_ names: [String]) -> String { "To use your \(names.joined(separator: " or ")), install it in" }
        /// ROR-52 — the app is here; the tool Sleep needs isn't, or is too old. The row's line says which.
        static let notReady = "Not ready"
        static let keys = "API keys"
        static let signIn = "Sign in"
        static let signOut = "Sign out"
        static let use = "Use"
        static let addKey = "Add key"
        static let pasteKey = "Paste the key"
        static let verify = "Verify"
        static let saveUnchecked = "Save without checking"
        static let remove = "Remove"
        static let cancel = "Cancel"
        static let local = "A model on this machine"
        static let pinned = "Fixed by this machine's setup."
        static let useHelp = "Read with this from the next cycle"

        /// "…a1b2 · secrets file · checked Oct 22" — the last four, where it lives, and when its provider accepted it.
        static func keyLine(hint: String?, store: String?, verifiedAt: String?) -> String {
            var parts: [String] = []
            if let hint, !hint.isEmpty { parts.append(hint.hasPrefix("…") ? hint : "…\(hint)") }
            switch store {
            case "environment": parts.append("environment")
            case "file": parts.append("secrets file")
            default: break
            }
            if let date = verifiedAt.flatMap(ISODate.parse) {
                parts.append("checked \(date.formatted(.dateTime.month(.abbreviated).day()))")
            } else {
                parts.append("not checked")
            }
            return parts.joined(separator: " · ")
        }
    }

    enum Profiles {
        static let title = "Your profiles"
        static let photo = "Photo"
        static let paste = "Paste a profile link"
        static let add = "Add"
        static let remove = "Remove"
        static let connect = "Connect"
    }

    enum DevicesPage {
        static let revoke = "Revoke"
        static let pairTitle = "Pair a device"
        static let pairScan = "Open Cicada on your phone and scan this code."
        static let kindPhone = "Phone"
        static let kindComputer = "Computer"
        static let kindLabel = "What you are pairing"
        static let serveLead = "To pair by scanning, run this once:"
        static let newCode = "Make a new code"
        static let cancel = "Cancel"
        static let tooMany = "Five codes already wait. Cancel one first."
        static let expired = "This code expired."
        /// While the QR carries no address (the backend could not tell this machine's tailnet name).
        static let noAddress = "On the device, type the address you reach this Mac at, e.g. its Tailscale name."
        static let apps = "Claude and ChatGPT"
        static func waiting(_ n: Int) -> String { n == 1 ? "1 waiting" : "\(n) waiting" }
        /// 2026-10-29: a device's rights and key, each one word in its row (DR-38: said once).
        static let captureOnly = "Capture only"
        static let fullAccess = "Full access"
        static let keyBound = "Key-bound"
        static let notKeyBound = "Not yet key-bound"
        static func keyBoundSince(_ date: Date) -> String {
            "Key-bound since \(date.formatted(.dateTime.month(.abbreviated).day()))"
        }
        /// Review 2026-10-29: a device just paired under a name an older, still-active row carries.
        static func olderTwin(_ name: String) -> String { "An older \u{201C}\(name)\u{201D} is still paired." }
        static let revokeOlder = "Revoke the older one"

        /// Ruling 51g (owner 2026-12-04, after Rex): Cicada's own Tailscale connection. Tailscale is named because it
        /// is the person's own account and network, never as the one doing Cicada's job.
        enum Tailnet {
            static let title = "Tailscale"
            static let connecting = "Connecting…"
            static let finishSignIn = "Finish signing in to Tailscale in your browser."
            static let cancel = "Cancel"
            static let starting = "Starting"
            static let signIn = "Sign in"
            static let preparing = "Preparing to sign in…"
            static let httpsNeeded = "Turn on MagicDNS and HTTPS for your tailnet so your devices can reach this Mac."
            static let openDNS = "Open Tailscale DNS settings"
            static let dnsURL = URL(string: "https://login.tailscale.com/admin/dns")!
            static let gettingCertificate = "Getting this Mac's certificate. This can take a minute the first time."
            static func signedInAs(_ login: String) -> String { "Signed in as \(login)" }
            static let signOut = "Sign out"
            static let signOutTitle = "Sign this Mac out of Tailscale?"
            static let signOutMessage = "Your devices stop reaching this Mac until you connect again. Devices you paired "
                + "stay paired."
            static let missing = "This install has no Tailscale connection of its own. Use the Tailscale app below."
            static let useApp = "Use the Tailscale app instead"
            // 2026-12-05 (owner: the error should say what went wrong): which step failed, then why.
            static let failedOn = "Couldn't start Cicada's Tailscale connection."
            static let failedOff = "Couldn't turn off Serve over Tailscale."
            static let failedSignOut = "Couldn't sign this Mac out of Tailscale."
            static let failedHostname = "Couldn't change the hostname."
            static let noAnswer = "Cicada on this Mac did not answer."
            static func serverError(_ code: Int) -> String { "Cicada on this Mac hit an error (\(code))." }
            // Owner 2026-12-05: the card after Rex's Settings > Server > Tailscale, in its order.
            static let signedInTitle = "Signed in to Tailscale"
            static let signingInTitle = "Signing in to Tailscale"
            static let signedOutDetail = "Cicada has its own Tailscale connection. No Tailscale app needed."
            static let signInButton = "Sign In…"
            static let signOutButton = "Sign Out…"
            static let reopenButton = "Open Sign-In Again"
            static let serveTitle = "Serve over Tailscale"
            static let serveDetail = "Reach Cicada on this Mac from your devices over your tailnet."
            static let limitTitle = "Limit access to your Tailscale account"
            static func limitDetail(_ login: String?) -> String {
                guard let login, !login.isEmpty else { return "Cicada lets in only your own devices on your account." }
                return "Cicada lets in only your own devices, signed in as \(login)."
            }
            static let alwaysOn = "Always on"
            static let controlTitle = "Control Server"
            static let controlDefault = "Tailscale"
            static let hostnameTitle = "Preferred Hostname"
            static let hostnameDetail = "Used for this Mac's Tailscale address. Certificate logs make it public."
            static let hostnameLabel = "Tailscale hostname"
            static let addressTitle = "Remote Address"
            static let addressNone = "Turn on Serve over Tailscale to reach this Mac from anywhere."
            static let copyAddress = "Copy Remote Address"
            static let pairButton = "Pair"
            static let pairHelp = "Show a QR code to pair a device"
        }

        /// 2026-10-29 — the guided reach step: one state line and one next step, never a tutorial. Tailscale is named
        /// because it is the person's own overlay (the row's own product), never as the one doing Cicada's job.
        enum Reach {
            static let title = "Reach from your phone"
            static let check = "Check again"
            static let checking = "Checking…"
            static let getTailscale = "Get Tailscale"
            static let downloadURL = URL(string: "https://tailscale.com/download")!
            static let ready = "Your phone can reach this Mac."
            static func readyAt(_ url: String) -> String { "Your devices reach this Mac at \(url)." }
            // Owner 2026-10-29, "Yes, one click": the shown command, run on the person's click.
            static let runIt = "Run it for me"
            static let stop = "Stop serving"
            static let stopTitle = "Stop serving this Mac to your devices?"
            static func willRun(_ command: String) -> String {
                "Cicada will run: \(command)\nYour phone stops reaching this Mac until it is served again."
            }
            static let runFailed = "That did not run. Run the command yourself in Terminal."

            /// The one next step for each `reach.GUIDE_STEPS` word.
            static func step(_ step: String) -> String {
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
            static func failed(_ failed: String) -> String {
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
        static func expires(_ date: Date) -> String {
            "Expires \(date.formatted(.dateTime.hour().minute()))"
        }
    }

    /// ROR-162 (G250) — the Agents page's browser kept only for agents. Plain, provider-neutral; says who can drive it.
    enum AgentBrowser {
        static let title = "Browser for agents"
        static let open = "Open"
        static let opening = "Opening…"
        static let signIn = "Sign in"
        static let signedIn = "Signed in"
        static let forAgents = "Agents use it by default"
        static let running = "Running"
        static let stopped = "Not running"
        static let notSetUp = "Not set up yet"
        static let runningHint = "Agents drive it without asking you to allow each connection."
        static let stoppedHint = "Open it here, or an agent starts it when it needs it."
        static let notSetUpHint = "A Chrome of its own for agents. Open it, then sign in to each site below."
        static let anyProgram = "Any program on this Mac can use this browser without asking, so sign in there only to "
            + "the sites agents should reach."
        static let sitesLabel = "Sign in to the sites agents read"
        static let sitesLabelCarried = "Sites agents read"
        static let carryTitle = "Use your Chrome sign-ins"
        static let carryHint = "Copies your sign-ins to these sites from Chrome, so you don't sign in again. Nothing else "
            + "is copied, and Cicada never reads them."
        static let allow = "Allow"
        static let copying = "Copying…"
        static let carried = "Signed in with your Chrome"
        static let syncAgain = "Sync again"
        static let stop = "Stop"
        static let stopTitle = "Sign agents out of these sites?"
        static let stopDetail = "The browser for agents forgets the sign-ins it took from your Chrome. Your Chrome stays "
            + "signed in."
        static let stopAction = "Sign agents out"
        static let noChrome = "Chrome's sign-ins weren't found on this Mac"
        static let chromeUpdated = "Chrome was just updated. Open Chrome once, then try again"
        static let noSites = "No sites yet. Turn on the sites agents may read in Sources, and they show here."
        static let waiting = "Finish in the agent browser"
        static let unchecked = "Cicada can't check this one"
        static let forAgentsHelp = "New agent sessions use this browser. Off, they use your everyday browser, "
            + "which asks you to allow each connection."
        static func progress(_ done: Int, of total: Int) -> String {
            total > 0 && done == total ? (total == 1 ? "Signed in" : "All \(total) signed in") : "\(done) of \(total) signed in"
        }
        static func failed(_ why: String) -> String { why.isEmpty ? "It did not open." : "It did not open: \(why)" }
        static func carryFailed(_ why: String) -> String { "The sign-ins weren't copied: \(why)." }
    }

    enum AgentsPage {
        static let title = "Agents"
        static let addToken = "Add an agent token"
        static let tokenName = "Agent name"
        static let make = "Make token"
        static let copy = "Copy"
        static let copied = "Copied"
        static let copyPrompt = "Copy setup prompt"
        static let shownOnce = "Shown once. Paste it to the agent."
        static let products = "Products"
        static let trust = "Page edits"
        static let writesAtOnce = "Writes at once"
        static let proposes = "Proposes"
        static let importExport = "Import its chat export"
        static let tokens = "Agent tokens"
        static let revoke = "Revoke"
        static let back = "Agents"
        static let remembers = "Remembers automatically"
        static let commandLine = "Command-line tool"
        static func conversations(_ n: Int) -> String { n == 1 ? "1 conversation" : "\(n) conversations" }
        static func seen(_ date: Date, now: Date = Date()) -> String {
            // A minute timeline's `now` is the minute's start: a sighting later in that minute is never "in 24 seconds".
            let words = RelativeDateTimeFormatter()
            words.dateTimeStyle = .named      // "now", never "in 0 seconds"
            return words.localizedString(for: min(date, now), relativeTo: now)
        }
        /// "last seen Oct 21" — the day, for a row that is set up but not connected now.
        static func lastSeen(_ date: Date) -> String {
            "last seen \(date.formatted(.dateTime.month(.abbreviated).day()))"
        }
        static func connectsWord(_ raw: String) -> String? {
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
    enum RemoteConnect {
        static let title = "Claude and ChatGPT"
        static let subtitle = "Use your memory in claude.ai and ChatGPT, on the web and on your phone, while this Mac is on."
        static let ready = "Ready"
        static let notSetUp = "Not set up"

        static let tailscale = "Tailscale"
        static let address = "Public address"
        static let apps = "Add it to Claude or ChatGPT"

        static let checking = "Checking…"
        static let install = "Free. It gives this Mac an address only Cicada answers on."
        static let open = "Installed, but not running."
        static let signIn = "Not signed in on this Mac."
        static let update = "This version is too old for this."
        static let noAnswer = "Tailscale didn't answer."
        static let signedIn = "Signed in"
        static let certificate = "This puts the Mac's name and your tailnet's name on a public certificate log, and that can't be undone. Rename the Mac first if it names you."
        static let askOnce = "Tailscale asks you once to allow it. " + certificate
        static let approve = "Approve it on Tailscale's page. Cicada finishes as soon as you do."
        static let notYet = "Set, not answering yet. The first time can take up to 10 minutes."
        static func ownSilent(_ url: String) -> String { "\(url) didn't answer. Check that your tunnel points at Cicada." }
        static let appsHow = "Paste the address as a custom connector there. Its sign-in then shows a code to type here."
        static func connected(_ names: [String]) -> String {
            names.count == 1 ? "\(names[0]) is connected." : "\(names.dropLast().joined(separator: ", ")) and \(names.last!) are connected."
        }

        static let getTailscale = "Get Tailscale"
        static let openTailscale = "Open Tailscale"
        static let updateTailscale = "Update Tailscale"
        static let checkAgain = "Check again"
        static let turnOn = "Turn on"
        static let approveButton = "Open Tailscale's page"
        static let openClaude = "Open claude.ai"
        static let openChatGPT = "Open ChatGPT"
        static let copy = "Copy"
        static let copied = "Copied"
        static let turnOff = "Turn off"
        static let turnOffTitle = "Turn off access from outside this Mac?"
        static let turnOffMessage = "Claude and ChatGPT stop reaching your memory, and the public address closes. What they saved stays."
        static let ownAddress = "Use my own address"
        static let codeTitle = "Type the code from the sign-in page"
        static let denyAll = "Deny all"
        static let anApp = "An app"
        static let anotherApp = "another app"
        static func stepLabel(_ title: String, done: Bool) -> String { done ? "\(title), done" : title }
        static let connectedHeader = "Connected apps"
        static let newLink = "Connect with a link"
        static func past(_ n: Int) -> String { n == 1 ? "1 past connection" : "\(n) past connections" }

        static let tailscaleStore = URL(string: "https://apps.apple.com/app/tailscale/id1475387142")!
        static let claudeConnectors = URL(string: "https://claude.ai/customize/connectors")!
        static let chatGPTPlugins = URL(string: "https://chatgpt.com/plugins")!
    }
}
