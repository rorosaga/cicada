import Foundation

/// A place on a Settings page that search, a deep link or an in-window pointer
/// can land on (G139, design §2.4). The raw value is a machine key: a bare
/// camelCase name for a static row, the same spelling as its `static let`
/// (`SettingsRowLintTests` relies on that), and `<kind>:<id>` for a row that
/// exists once per catalog item.
struct SettingsRowID: RawRepresentable, Hashable, Codable, Sendable {
    let rawValue: String
    init(rawValue: String) { self.rawValue = rawValue }
    init(_ rawValue: String) { self.rawValue = rawValue }

    // Storage (owner 2026-12-05): the total and bar, and Recently Deleted's link; each category is `storage:<id>`
    // and each bank `storageBank:<name>`.
    static let storageTotal = SettingsRowID("storageTotal")
    static let storageRecentlyDeleted = SettingsRowID("storageRecentlyDeleted")
    // General (Task 1)
    static let appearance = SettingsRowID("appearance")
    static let theme = SettingsRowID("theme")
    static let textSize = SettingsRowID("textSize")
    static let runSetup = SettingsRowID("runSetup")
    // General → the app's version (G182)
    static let appVersion = SettingsRowID("appVersion")
    // General → Credits (G268), under the version; only while a sponsor is named, so never in `staticIDs`
    static let credits = SettingsRowID("credits")
    // General → Install updates automatically (G182 phase 5), in the Version row's card
    static let autoUpdate = SettingsRowID("autoUpdate")
    // General → Report a problem… (tester readiness 2026-10-26), in the Version row's card
    static let reportProblem = SettingsRowID("reportProblem")
    // General → In the background (round-4 D3, G143)
    static let openAtLogin = SettingsRowID("openAtLogin")
    // General → Startup → Show in menu bar (round-4 decision 6, R-HO16)
    static let showInMenuBar = SettingsRowID("showInMenuBar")
    // General → Startup → Notch panels (owner 2026-12-03): one switch for every panel the notch opens on its own
    static let notchPanels = SettingsRowID("notchPanels")
    // General → Startup → Suggest connecting apps (G231): the notch's connect suggestion, and its No list
    static let connectSuggest = SettingsRowID("connectSuggest")
    static let backgroundService = SettingsRowID("backgroundService")
    // Devices → Where your memory lives (G181 phase 3): This Mac or a server
    static let memoryHome = SettingsRowID("memoryHome")
    // Devices (G181 phase 3): the server this app uses (in Where your memory lives), and the person's devices
    static let devicesConnection = SettingsRowID("devicesConnection")
    static let devicesList = SettingsRowID("devicesList")
    // Devices → Tailscale (ruling 51g, the card after Rex's, owner 2026-12-05)
    static let tailscale = SettingsRowID("tailscale")
    // Devices → One memory on your computers (G132 phase 1): share this memory, keep a full copy here
    static let memoryShare = SettingsRowID("memoryShare")
    static let memoryCopy = SettingsRowID("memoryCopy")
    // Devices → Relay (G132 phase 3b): the relay address (off), pairing and joining through it
    static let relay = SettingsRowID("relay")
    // Devices → Back up to another computer (G282): the computer chosen, the last backup, restore
    static let backupPlace = SettingsRowID("backupPlace")
    // Devices → Back up off this Mac (G92, ruling 51h): the interest row, in Where your memory lives
    static let offMacBackup = SettingsRowID("offMacBackup")
    // Agents → Command-line tool (G180, TODO ruling 21; on General's Setup card until the Hyrum audit's B11)
    static let commandLineTool = SettingsRowID("commandLineTool")
    // Agents → Agent skill (G76, 2026-12-05): Cicada's own skill in this Mac's agents (`cicada skill`)
    static let agentSkillSetup = SettingsRowID("agentSkillSetup")
    // Agents → Browser for agents (ROR-162, G250)
    static let agentBrowser = SettingsRowID("agentBrowser")
    // General → Getting to know Cicada (G152, G117 round 4)
    static let guidedTour = SettingsRowID("guidedTour")
    static let demoMemory = SettingsRowID("demoMemory")
    // Sleep (Task 2)
    static let sleepRuns = SettingsRowID("sleepRuns")
    static let sleepTime = SettingsRowID("sleepTime")
    static let sleepInterval = SettingsRowID("sleepInterval")
    static let sleepEngine = SettingsRowID("sleepEngine")
    /// Ruling 4b — "Scheduled runs may use my plan".
    static let sleepUsePlan = SettingsRowID("sleepUsePlan")
    static let scenerySource = SettingsRowID("scenerySource")
    static let sceneryTime = SettingsRowID("sceneryTime")
    static let sceneryWeather = SettingsRowID("sceneryWeather")
    static let sceneryPreview = SettingsRowID("sceneryPreview")
    static let mascot = SettingsRowID("mascot")
    // Engines (Task 2)
    static let engineChoice = SettingsRowID("engineChoice")
    static let engineOverage = SettingsRowID("engineOverage")
    static let enginePreview = SettingsRowID("enginePreview")
    static let engineAsk = SettingsRowID("engineAsk")
    static let engineAutoClaude = SettingsRowID("engineAutoClaude")
    // Sleep → Labs (G237); drawn only on a Claude API key, so never in `staticIDs`
    static let halfPriceSleep = SettingsRowID("halfPriceSleep")
    // Integrations (round-4 D2)
    static let calendarApp = SettingsRowID("calendarApp")
    // Integrations → Browsers (G191): ask why when a bookmark is made
    static let saveWhy = SettingsRowID("saveWhy")
    // Integrations (round 4, G154)
    static let contactsApp = SettingsRowID("contactsApp")
    // Agents and From anywhere (Task 3)
    static let agentsCloud = SettingsRowID("agentsCloud")
    // Agents' pointer to Skills (Task 8)
    static let agentsSkill = SettingsRowID("agentsSkill")
    /// G166 — the pointer from Agents to Reading the web (the reading switch left this page for its own).
    static let agentsReading = SettingsRowID("agentsReading")
    // Agents' Remembers automatically (G149)
    static let agentsAutoRecall = SettingsRowID("agentsAutoRecall")
    // Agents' Editing pages (G198): the agents that may edit a page's words directly
    static let agentsEditors = SettingsRowID("agentsEditors")
    // Reading the web (G166): the master switch, the hand-off prompt, how the agent reads, the sites that need a browser
    static let readingAgent = SettingsRowID("readingAgent")
    static let readingPrompt = SettingsRowID("reading:prompt")
    /// G245 (2026-11-24): the one shell line for the person's own scheduler.
    static let readingDaily = SettingsRowID("reading:daily")
    // G166 exploring (D2 amended): explore in the signed-in session, or a private context
    static let readingExploreSignedIn = SettingsRowID("readingExploreSignedIn")
    static let readingNeverExplore = SettingsRowID("readingNeverExplore")
    // G71 (2026-10-16): the YouTube lists the person's own agent keeps current
    static let readingYouTube = SettingsRowID("readingYouTube")
    static func readingYouTubeList(_ list: String) -> SettingsRowID { SettingsRowID("reading:youtube:\(list)") }
    static func readingNever(_ site: String) -> SettingsRowID { SettingsRowID("reading:never:\(site)") }
    static let readingMethods = SettingsRowID("readingMethods")
    static let watchingMethods = SettingsRowID("watchingMethods")
    static let readingSites = SettingsRowID("readingSites")
    static let readingSitesEmpty = SettingsRowID("reading:sitesEmpty")
    static let remoteSwitch = SettingsRowID("remoteSwitch")
    static let remoteReach = SettingsRowID("remoteReach")
    static let remoteNew = SettingsRowID("remoteNew")
    // You (Task 6)
    static let ownerName = SettingsRowID("ownerName")
    static let ownerHandle = SettingsRowID("ownerHandle")
    static let ownerEmail = SettingsRowID("ownerEmail")
    static let ownerPage = SettingsRowID("ownerPage")
    // You (D6): the owner's photo, and Your profiles — the owner page's Where-to-check links (G61)
    static let ownerPhoto = SettingsRowID("ownerPhoto")
    static let ownerProfiles = SettingsRowID("ownerProfiles")
    // Privacy & data (Task 6)
    /// G275: the app lock.
    static let appLock = SettingsRowID("appLock")
    static let memoryLocation = SettingsRowID("memoryLocation")
    static let banks = SettingsRowID("banks")
    static let bankExport = SettingsRowID("bankExport")
    static let memoryFile = SettingsRowID("memoryFile")
    static let bankDelete = SettingsRowID("bankDelete")
    /// Ruling 98: a way to Recently Deleted that does not need the sidebar.
    static let recentlyDeleted = SettingsRowID("recentlyDeleted")
    static let telemetry = SettingsRowID("telemetry")
    /// What Cicada asks for online, one row each (`OutboundGroup`). `outboundConnectors` is the read-only row
    /// Lookups replaced; `SettingsIndex.retiredRows` still lands it.
    static let outboundConnectors = SettingsRowID("outboundConnectors")
    static let outboundAll = SettingsRowID("outboundAll")
    static let outboundLookups = SettingsRowID("outboundLookups")
    static let outboundAgent = SettingsRowID("outboundAgent")
    static let outboundFeeds = SettingsRowID("outboundFeeds")
    static let outboundLogos = SettingsRowID("outboundLogos")
    static let outboundPeople = SettingsRowID("outboundPeople")
    static let outboundProfiles = SettingsRowID("outboundProfiles")
    static let outboundMaps = SettingsRowID("outboundMaps")
    static let outboundWeather = SettingsRowID("outboundWeather")
    static let outboundUpdates = SettingsRowID("outboundUpdates")
    static let outboundSkills = SettingsRowID("outboundSkills")
    static let credentials = SettingsRowID("credentials")
    static let sealKeys = SettingsRowID("sealKeys")
    static let remoteAccess = SettingsRowID("remoteAccess")
    static let transcripts = SettingsRowID("transcripts")
    /// Ruling 43: the agents' own memory notes, one switch per memory.
    static let agentNotes = SettingsRowID("agentNotes")
    /// G283, ruling 115: what Cicada asks its models, kept on this Mac.
    static let trainingRecord = SettingsRowID("trainingRecord")
    /// Ruling 84 (2026-11-26): the folders Cicada's own agent may read, the person's choice.
    static let agentReadFolders = SettingsRowID("agentReadFolders")
    // Privacy & data → Permissions (owner 2026-11-03): one row per macOS permission
    static let permissions = SettingsRowID("permissions")
    // Search & files (owner, 2026-10-14): the folder list and the two consent rows. Search version, Rebuild search,
    // the Advanced disclosure and Memory's Fetch link previews left the app (settings defaults, owner 2026-10-22).
    static let searchFolders = SettingsRowID("searchFolders")
    static let searchMeaning = SettingsRowID("searchMeaning")
    static let searchImages = SettingsRowID("searchImages")
    static let fadePace = SettingsRowID("fadePace")
    // Hyrum audit B1 (2026-10-22): three pages became groups on another page, and each group keeps the anchor its page
    // header had (`page:<old raw value>`), so a link, a search entry or a harness script that named the old page
    // lands on the group. `SettingsSection.retired` names their new pages; `SettingsAnchorsTests` holds both.
    static let memoryGroup = SettingsRowID("page:memory")
    static let fromAnywhere = SettingsRowID("page:remote")
    static let plansAndKeys = SettingsRowID("page:plansAndKeys")

    /// Every section's header — what a section-level hit lands on (R-O14).
    static func page(_ section: SettingsSection) -> SettingsRowID { SettingsRowID("page:\(section.rawValue)") }
    static func channel(_ id: String) -> SettingsRowID { SettingsRowID("channel:\(id)") }
    static func harness(_ id: String) -> SettingsRowID { SettingsRowID("harness:\(id)") }
    static func exportOnly(_ id: String) -> SettingsRowID { SettingsRowID("exportOnly:\(id)") }
    static func connection(_ id: String) -> SettingsRowID { SettingsRowID("connection:\(id)") }
    static func agent(_ id: String) -> SettingsRowID { SettingsRowID("agent:\(id)") }
    static func skill(_ id: String) -> SettingsRowID { SettingsRowID("skill:\(id)") }
    static func autoRecall(_ id: String) -> SettingsRowID { SettingsRowID("autoRecall:\(id)") }
    /// G166 — one switch per site Cicada's own reader could not read (a site is listed only once one of its pages hit
    /// a wall), and one radio per way the person's agent may read.
    static func readingSite(_ key: String) -> SettingsRowID { SettingsRowID("readingSite:\(key)") }
    static func readingMethod(_ id: String) -> SettingsRowID { SettingsRowID("readingMethod:\(id)") }
    static func watchingMethod(_ id: String) -> SettingsRowID { SettingsRowID("watchingMethod:\(id)") }
    /// G147 — one row per kind of page under "How things fade" (a suggestion or a chosen pace).
    static func fadeType(_ type: String) -> SettingsRowID { SettingsRowID("fadeType:\(type)") }

    /// The item id after `<kind>:`, when this row is one of that kind.
    func item(of kind: String) -> String? {
        let prefix = kind + ":"
        return rawValue.hasPrefix(prefix) ? String(rawValue.dropFirst(prefix.count)) : nil
    }
}
