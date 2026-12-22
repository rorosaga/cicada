import Foundation

/// G181 phase 3 — the words for where memory lives and for the person's devices (Settings →
/// Devices). DR-59: sentence case, plain verbs. Provider-neutral (owner 2026-09-30): an overlay is "your own private
/// network", never a product's name — the person's own address is the only name shown. No file path or environment
/// variable is shown (settings defaults, owner 2026-10-22); a device without the app is set up from headless.md.
extension Copy {
    public enum Devices {
        // MARK: Settings → Devices — where your memory lives
        public static let whereGroup = "Where your memory lives"
        public static let modeTitle = "Memory on"
        public static let thisMac = "This Mac"
        public static let aServer = "A server"
        public static let thisMacDetail = "Cicada keeps your memory in a folder on this Mac and consolidates it here."
        public static let serverDetail = "Your memory lives on a server you run. This Mac reads it and sends what it captures there; "
            + "nothing is kept in a memory folder here."
        public static let addressTitle = "Server address"
        public static let addressPlaceholder = "https://your-server.example.net"
        public static let addressHelp = "The address your own private network gives the server. Use https, or http only for a "
            + "tunnel that ends on this Mac."
        public static let tokenTitle = "Device token"
        public static let tokenPlaceholder = "cic_dev_…"
        public static let tokenHelp = "Make one on the server with `cicada device add <name>`, then paste it here. It is kept on "
            + "this Mac, readable only by you."
        public static let tokenSaved = "A device token is saved on this Mac."
        public static let tokenReplace = "Replace"
        public static let check = "Check and use"
        public static let checking = "Checking the server…"
        public static let useThisMac = "Use this Mac"
        public static let restart = "Restart Cicada"
        public static let restartHelp = "Cicada closes and opens again to switch where your memory lives"
        public static let restartByHand = "Quit Cicada and open it again to switch."
        public static let environmentSet = "Cicada's setup on this Mac fixes the server, so it can't be changed here."
        public static let backgroundNotNeeded = "Not needed while your memory lives on a server: nothing runs on this Mac for it."
        public static let agentsFollow = "Agents and the cicada command on this Mac follow this choice once Cicada restarts."

        public static func pendingServer(_ host: String) -> String { "Cicada will use \(host) when it opens again." }
        public static let pendingThisMac = "Cicada will use this Mac when it opens again."
        public static func checkedOK(_ host: String, device: String?) -> String {
            device.map { "\(host) answered and knows this Mac as \($0)." } ?? "\(host) answered and accepted the token."
        }
        public static let checkUnreachable = "The server didn't answer. Check the address and that your private network is on."
        public static let checkBadToken = "The server didn't accept this token. Make a new one on the server and paste it here."
        public static let checkNotDevice = "That isn't a device token. Make one on the server with `cicada device add <name>`."
        public static let checkNotCicada = "Something answered at that address, but it isn't a Cicada server."
        public static func checkFailed(_ code: Int) -> String { "The server answered with an error (\(code))." }
        public static let saveFailed = "Couldn't save the address on this Mac."

        // Address rule (runtime_layout.api_base, restated).
        public static let addressNotURL = "That isn't a web address."
        public static let addressNotHTTP = "The address must start with https://."
        public static let addressExtras = "The address can't carry a name, password, query or fragment."
        public static let addressNeedsHTTPS = "Use https, or http only for a tunnel that ends on this Mac (127.0.0.1)."

        // Errors in words.
        public static let queuedOffline = "The server isn't answering, so this waits on this Mac and is sent when it is back."
        public static let demoStaysLocal = "The demo runs only when your memory lives on this Mac."

        // MARK: Settings → Devices
        /// Ruling 36 D6 (2026-10-22): the page is "Devices" again; From anywhere is its folded last group.
        public static let sidebar = "Devices"
        /// The name between B1 and D6; Settings search still finds the page by it.
        public static let formerSidebar = "Devices & access"
        public static let subtitle = "Which of your devices and apps reach your memory"
        public static let devicesGroup = "Your devices"
        public static let connectionIndexTitle = "Server connection"
        public static func connectionServer(_ host: String) -> String { "This app is using \(host) now." }
        public static let connectionInvalid = "The server address isn't valid, so nothing is sent anywhere."
        public static func reachable(_ checked: String) -> String { "Reachable · checked \(checked)" }
        public static func unreachable(_ since: String?) -> String {
            since.map { "Not reachable · last answered \($0)" } ?? "Not reachable yet"
        }
        public static func waiting(_ n: Int) -> String {
            n == 1 ? "1 capture waits on this Mac for the server." : "\(n) captures wait on this Mac for the server."
        }
        /// G202 (D1–D3): captures kept for a server this Mac no longer uses — never sent to the one in use.
        public static func waitingElsewhere(_ n: Int) -> String {
            n == 1 ? "1 capture waits on this Mac for a server it no longer uses. It's kept, and sent only there."
                : "\(n) captures wait on this Mac for a server it no longer uses. They're kept, and sent only there."
        }
        public static let sendNow = "Send now"
        public static let none = "No other device reaches this memory yet."
        public static let add = "Add a device"
        public static let addHelp = "Make a token for another of your devices; it is shown once"
        public static let addOnServer = "Add or revoke a device on the server with `cicada device add <name>` and `cicada device revoke <id>`."
        public static let revoke = "Revoke"
        public static func revokeTitle(_ name: String) -> String { "Revoke \(name)?" }
        public static let revokeMessage = "It stops reaching your memory right away, and nothing new reaches it. Revoking "
            + "cannot take back the copy it already holds; an iPhone erases its own when it next connects, or after 30 days. What it already sent stays, and still says it came from it."
        public static let thisDevice = "this Mac"
        public static let thisServer = "this server"
        public static let aDevice = "a device"
        public static func added(_ when: String) -> String { "added \(when)" }
        public static func lastSeen(_ when: String) -> String { "last seen \(when)" }
        public static let neverSeen = "not seen yet"
        public static func revokedOn(_ when: String) -> String { "revoked \(when)" }
        public static let loadFailed = "Couldn't load the devices."
        public static let cancel = "Cancel"
        public static let done = "Done"

        // MARK: Provenance — one quiet word
        public static func from(_ label: String) -> String { "from \(label)" }
        public static func onServer(_ host: String) -> String { "on \(host)" }
    }

    /// G132 phase 1 — sharing this computer's memory with the person's other computers, and keeping a copy of another
    /// computer's here. DR-59: sentence case, plain verbs; provider-neutral; no path, variable or seq number shown.
    public enum MemoryCopy {
        public static let group = "One memory on your computers"
        public static let shareTitle = "Share this memory with my other computers"
        public static let shareDetail = "Your other computers can keep a full copy, read it when this one is asleep, and send "
            + "what they capture and change here. This computer still consolidates."
        public static let shareFixed = "Cicada's setup on this computer fixes this choice, so it can't be changed here."
        public static let copyTitle = "Keep a full copy here"
        public static let copyDetail = "This computer keeps a copy of the memory another of your computers holds, reads from it "
            + "when that computer is away, and sends its changes there."
        public static let copyOff = "Turn on sharing on the computer that holds your memory, then pair this one with the code its "
            + "Devices page shows."
        public static let homeTitle = "That computer's address"
        public static let homePlaceholder = "https://your-computer.example.net"
        public static let codeTitle = "Pairing code"
        public static let codePlaceholder = "The code its Devices page shows"
        public static let keep = "Keep a copy"
        public static let stop = "Stop keeping a copy"
        public static let copyAgain = "Copy again"
        public static let restarting = "Cicada is starting again to switch…"
        public static let failed = "That didn't work. Nothing was changed."
        public static let waitForSleep = "Sleep is running on this computer; this can change once it is done."
        public static let notForDemo = "A demo memory is never shared or copied. Open your own memory to use this."
        public static let whileSharing = "This computer shares its own memory with your other computers, so it doesn't keep "
            + "a copy of another's. Turn sharing off first."
        public static func behind(_ n: Int) -> String { n == 1 ? "1 change still to copy." : "\(n) changes still to copy." }
        public static func onItsWay(_ n: Int) -> String {
            n == 1 ? "1 change made here is on its way." : "\(n) changes made here are on their way."
        }
    }
}

extension Copy {
    /// G282 (owner 2026-12-14) — dated backups on another of the person's own computers. DR-59: plain verbs, no path,
    /// no em dash; provider-neutral.
    public enum Backup {
        public static let title = "Back up to another computer"
        public static let detail = "Keeps a version of every night for a week, every week for a month and every month "
            + "for half a year. Nothing on this Mac can change them."
        public static let off = "Off"
        public static let noComputer = "Pair another computer that runs Cicada first."
        public static let now = "Back up now"
        public static let nowAsked = "Asked. It starts within a few minutes."
        public static let restore = "Restore…"
        public static let restoreHelp = "Opens a version as a new memory beside this one."
        public static let restoreConfirm = "Restore"
        public static let none = "No backup yet. The first one starts within a few minutes."
        public static func last(_ when: String, versions: Int) -> String {
            "Last backup \(when) · \(versions) version\(versions == 1 ? "" : "s")"
        }
        public static func confirmTitle(_ memory: String, _ when: String) -> String { "Restore \(memory) as it was \(when)?" }
        public static let confirmDetail = "It opens as a new memory beside this one. Nothing here changes."
        public static func restoring(_ when: String) -> String { "Restoring the version of \(when)…" }
        public static func restored(_ name: String) -> String { "Restored as \(name)." }
        public static let open = "Open"
        public static let dismiss = "Done"
        public static let failed = "That didn't work. Nothing was changed."
    }
}

extension Copy {
    /// G92, ruling 51h — the off-Mac backup interest row. No price, and no name of anyone's service.
    public enum OffMacBackup {
        public static let title = "Back up off this Mac"
        public static let detail = "Not built yet. An encrypted copy elsewhere, in case this Mac is lost."
        public static let tellMe = "Tell me when"
        public static let tellMeHelp = "Opens a new email for you to send. Nothing is sent by itself."
    }
}
