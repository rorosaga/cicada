import Foundation

/// G166 — reading pages with the person's own agent: the Sources page, the first-use sheet and the
/// Feed's Read section. Its own file for the reason `Copy+Lists.swift` gives. These are instructions and choices, never
/// promises: Cicada cannot enforce what an agent does in its own browser, so no line here says an agent never posts
/// or is read-only (TODO ruling 14, R-RW8). No price, no count of tokens (DR-59).
extension Copy {
    public enum Reading {
        // MARK: the Sources page
        public static let pageTitle = "Reading the web"
        /// 2026-10-22 fix round: the Sources page's one row that opens Reading the web's switches in a sheet.
        public static let inBrowserTitle = "Reading in your browser"
        public static let inBrowserHelp = "Whether your agent may read pages in your browser for you, and which"
        public static let done = "Done"
        public static let pageSubtitle = "Which sites your own agent may read for you, and how it reads them."
        public static let withAgentGroup = "With an agent"
        // G71 (2026-10-16): the YouTube lists the person's own agent keeps current from their signed-in browser.
        public static let youtubeGroup = "Your YouTube lists"
        public static let youtubeIntro = "YouTube shares Watch later and your watch history with no one, so your own agent can read them in your browser and keep them current here. Watch later videos are saved like your other videos; watch history becomes one entry per day, never saved links. Cicada never signs in for you."
        public static let youtubeWatchLaterTitle = "Keep Watch later current"
        public static let youtubeHistoryTitle = "Keep watch history current"
        public static let youtubeWatchLaterOff = "Off: your agent never opens your Watch later."
        public static let youtubeHistoryOff = "Off: your agent never opens your watch history."
        public static let youtubeWaiting = "Waiting for your agent. It is offered with the pages to read."
        public static func youtubeLastRead(_ day: String) -> String { "Last read by your agent · \(day)" }
        public static func youtubePaused(_ day: String) -> String {
            "Your agent wasn't signed in to YouTube. Paused until \(day). Turn it on again to try sooner."
        }
        // G89 (2026-11-04): the Substack lists the person's own agent keeps current from their signed-in browser.
        public static let substackIntro = "Substack gives readers no way to connect another app, so your own agent reads "
            + "these pages in your browser and keeps them current here. Sleep reads saved and liked posts a few a night; "
            + "what you read becomes one entry per day; each subscription is followed through the publication's "
            + "public feed. Cicada never signs in for you."
        public static let substackSavedTitle = "Keep Saved current"
        public static let substackLikedTitle = "Keep Liked current"
        public static let substackHistoryTitle = "Keep reading history current"
        public static let substackSubscriptionsTitle = "Follow my subscriptions"
        public static let substackSavedOff = "Off: your agent never opens your Saved posts."
        public static let substackLikedOff = "Off: your agent never opens your liked posts."
        public static let substackHistoryOff = "Off: your agent never opens your reading history."
        public static let substackSubscriptionsOff = "Off: your agent never opens your subscriptions."
        public static func substackPaused(_ day: String) -> String {
            "Your agent wasn't signed in to Substack. Paused until \(day). Turn it on again to try sooner."
        }
        public static func substackFollowing(_ count: Int) -> String {
            count == 1 ? "Following 1 publication through its public feed."
                : "Following \(count) publications through their public feeds."
        }
        public static let switchTitle = "Let an agent read pages for you"
        public static let switchDetail = "When Cicada’s reader can’t open a page (a sign-in, a consent page, a refusal), your own agent can read it in your browser. You choose each page with “Ask an agent”, and which sites below. Cicada never signs in for you."
        public static let switchLabel = "Let an agent read pages for you"
        public static let loadFailed = "Couldn’t read this setting just now. Open this page again to retry."
        public static let saveFailed = "Couldn’t save that. Try again."
        /// Critic L6(b): the sheet's wording changed since the person last ticked it, so the switch reads off until
        /// they read it again.
        public static let reAskHelp = "The first-use sheet changed since you last agreed to it. The switch reads off until you read it and tick “I understand” again."
        public static func lastRead(_ day: String) -> String { "An agent has recorded a read · last \(day)" }
        public static let copyPrompt = "Copy for an agent"
        public static let copyPromptHelp = "The sentence to give your agent so it works through the pages waiting for it: ones you asked about and pages from sites you allowed"
        public static let promptCopied = "Copied. Give it to your agent."

        // MARK: How your agent reads
        public static let methodsGroup = "How your agent reads"
        /// The fold both method groups wait under while the switch is off (Hyrum audit B23).
        public static let methodsFold = "How your agent reads and watches"
        public static let methodsDetail = "Cicada tells your agent which you chose. It can’t see or limit what your agent does in your browser."
        public static let skillTag = "Skill"
        public static let addToGraph = "Add to your graph"
        public static let addToGraphHelp = "File this skill’s page in your graph, so an agent can find it there"
        public static let openInGraph = "Open in graph"
        public static let installSkill = "Install…"
        public static let installSkillHelp = "See what it needs and how to set it up"
        public static let skillInstalled = "Installed"
        public static let skillNotInstalled = "Not installed yet"
        public static let methodsFooter = "This applies to agents on this Mac that can load a skill. Apps you connect from anywhere use their own tools."
        // How your agent watches (ruling 17): the video hand-off's own choice, one per job.
        public static let watchMethodsGroup = "How your agent watches"
        public static let watchMethodsDetail = "Cicada tells your agent which you chose when it works your video queue. It can’t see or limit what your agent does, in your browser or on your Mac."
        public static func watchRadioLabel(_ title: String) -> String { "Watch with \(title)" }
        public static func methodRadioLabel(_ title: String) -> String { "Read with \(title)" }
        public static func pageNote(_ state: String) -> String? {
            switch state {
            case "created", "adopted": return "Added this skill to your graph."
            case "busy": return "Sleep is updating your memory. Add it to your graph again in a moment."
            case "foreign": return "A page with that name is already in your graph, so Cicada left it alone."
            case "demo": return "This is the demo memory, so nothing is added to it."
            default: return nil
            }
        }

        // MARK: Sites that need your browser
        public static let sitesGroup = "Sites that need your browser"
        public static let sitesIntro = "A site is listed when Cicada’s own reader couldn’t open one of its saved pages, or when a page you keep lists it as a place a question could be checked. You decide which sites your agent may read. Turning one on queues its waiting pages for your agent, and pages saved later join by themselves."
        public static let sitesEmpty = "No site needs your browser so far. One shows up here when Cicada’s reader can’t open a page you saved."
        public static let sitesIconNote = "Site icons come from an icon service, which is told the site’s name. Cicada doesn’t ask these sites for their icons."
        public static func siteSwitchLabel(_ site: String) -> String { "Let an agent read \(site)" }
        public static func waitingNotAllowed(_ n: Int) -> String { n == 1 ? "1 saved page is waiting" : "\(n) saved pages are waiting" }
        public static func waitUntilSignIn(_ n: Int) -> String {
            n == 1 ? "1 page waits until you sign in" : "\(n) pages wait until you sign in"
        }
        public static let grantedReadingOff = "Allowed · agent reading is off"
        public static func queued(_ n: Int) -> String { n == 1 ? "1 page is queued for your agent" : "\(n) pages are queued for your agent" }
        public static let nothingWaiting = "Nothing is waiting"
        // G61 S3 — the questions a source on this site could answer (counts only)
        public static func checksAllowed(_ n: Int) -> String {
            n == 1 ? "1 question your agent can check here" : "\(n) questions your agent can check here"
        }
        public static func checksIfAllowed(_ n: Int) -> String {
            n == 1 ? "1 question could be checked here" : "\(n) questions could be checked here"
        }
        public static func readCount(_ n: Int) -> String { n == 1 ? "1 read by an agent" : "\(n) read by an agent" }
        public static let needsLoginNote = "Your agent wasn’t signed in to this site. Sign in in your browser, then try again."
        public static let tryAgain = "Try again"
        public static let tryAgainHelp = "Queue this site’s pages for your agent again"
        public static func wallWords(_ wall: String?) -> String? {
            switch wall {
            case "walled": return "Cicada never asks this site for pages"
            case "login": return "Asks for a sign-in"
            case "consent": return "Shows a consent page"
            case "refused": return "Refused Cicada’s reader"
            default: return nil
            }
        }

        // MARK: First-use sheet
        public static let sheetTitle = "Let an agent read pages for you"
        public static let sheetHow = "You choose each page with “Ask an agent”, and which sites to allow. Cicada then offers those pages to your own agent, which can read them in your browser, signed in as you, and tell Cicada what it saw."
        public static let sheetOnlyAsks = "Cicada only asks. What your agent does in your browser is up to it and you."
        public static let sheetTerms = "Some sites, LinkedIn and X among them, forbid automated access even when you are signed in. You are responsible for following a site’s terms, and the site may restrict your account."
        public static let sheetInstruction = "Cicada asks your agent not to type credentials, and not to post, message or change anything. It can’t see or enforce what happens in your browser."
        /// Ack v3 (owner 2026-10-14, D3): the exploring paragraph. Its wording change is why an earlier "I understand"
        /// no longer counts (`reading_settings.ACK_VERSION`).
        public static let sheetExploring = "Exploring your saved sites opens each one in your browser, one after another, and keeps a dated picture of it. By default it uses your signed-in session, so sites see you as you; you can turn that off below. Some sites’ terms don’t allow automated visits: if a site objects, it is your account and your connection it objects to, not Cicada’s. You can mark any site Never explore."
        public static let sheetSaferExport = "If a site offers a download of your own data, that is safer."
        public static func sheetAlsoAllows(_ site: String) -> String { "This also lets an agent read pages from \(site)." }
        /// G206 — the saved-list mode: one list, never the site's other pages.
        public static func sheetAlsoReadsList(_ site: String) -> String {
            "This also lets your agent read your saved list on \(site): that list only, no other page of the site."
        }
        public static let sheetUnderstand = "I understand"
        public static let sheetNotNow = "Not now"
        public static let sheetTurnOn = "Turn on"
        public static let sheetTurnOnHelp = "Tick “I understand” first."

        // MARK: Home
        public static let homeBlockTitle = "Needs your browser"
        public static func homePagesNeedBrowser(_ n: Int) -> String {
            n == 1 ? "1 saved page needs your browser to be read" : "\(n) saved pages need your browser to be read"
        }
        public static let homeOpenReading = "Reading the web"

        // MARK: the Agents page
        public static let agentsRowTitle = "Reading pages"
        public static let agentsRowDetail = "Which sites your agent may read for you in your browser, and how it reads them."

        // MARK: Feed → Read
        public static let sectionLabel = "Read"
        public static let anAgent = "an agent"
        public static let cicadasReader = "Cicada’s reader"
        public static let thisSite = "this site"
        public static let notRead = "Not read by an agent"
        /// The wall Cicada's own reader hit on this page, in words (the site's own name never needed).
        public static func wallLine(_ wall: String) -> String {
            switch wall {
            case "consent": return "Cicada’s reader couldn’t open this page: it stopped at a consent page."
            case "refused": return "Cicada’s reader couldn’t open this page: the site refused it."
            default: return "Cicada’s reader couldn’t open this page: it needs a signed-in browser."
            }
        }
        public static func siteAllowedWaiting(_ site: String) -> String { "Waiting for your agent · \(site) is allowed" }
        public static let allowSiteHelp = "Let your agent read this site’s saved pages in your browser"
        public static func siteAllowedNote(_ site: String) -> String { "\(site) is allowed. Its saved pages are queued for your agent." }
        public static let waiting = "Waiting for your agent"
        public static func readBy(_ who: String) -> String { "Read by \(who)" }
        public static func readBy(_ who: String, _ day: String) -> String { "Read by \(who) · \(day)" }
        public static func needsLogin(_ host: String) -> String { "Needs you to sign in to \(host)" }
        public static func blocked(_ host: String) -> String { "\(host) blocked the read" }
        public static let notFound = "The page wasn’t found"
        public static let failed = "The read failed"
        public static func via(_ tool: String) -> String { "Read with: \(tool), as your agent reported" }
        public static let ask = "Ask an agent"
        public static let askAgain = "Ask again"
        public static let openInBrowser = "Open in browser"
        public static let openInBrowserHelp = "Open the link in your browser to sign in yourself, then ask again"
        public static let askedNote = "Asked. Give your agent the sentence copied to your clipboard."
        public static let askFailed = "Couldn't ask just now. Try again."
        /// The Feed row's flag and the toast for a login wall an agent hit: ambient, so a person on another page
        /// or item still learns of it (the Read section on the link has the detail and the way out).
        public static let rowFlag = "Needs sign-in"
        public static func walledToast(_ hosts: [String]) -> String {
            hosts.count == 1 ? "\(hosts[0]) needs you to sign in. It's marked in Sleep › Saved."
                             : "\(hosts.count) pages need you to sign in. They're marked in Sleep › Saved."
        }
        /// The agent's own one-sentence note, marked as its words (never Cicada's).
        public static func agentNote(_ who: String, _ note: String) -> String { "\(who) noted: \(note)" }
    }
}
