import Foundation

/// The Skills tab in Clusters, a skill's own page, and onboarding's skills step (owner 2026-10-15; the Skills page itself
/// went on 2026-12-14, when skills became pages like any other type) — DR-59: sentence case, plain verbs, no "!", no
/// jargon in the main view (commits, folders and receipts live behind Details). Provider-neutral (owner 2026-09-30):
/// an agent is named only where it is the person's own (which agents have a skill), never as the one doing Cicada's job.
extension Copy {
    public enum Skills {
        public static let page = "Skills"
        /// DR-27 — the list hid beside a skill and the Reader: "‹ 4 skills" brings it back.
        public static func skillsBack(_ n: Int) -> String { n == 1 ? "‹ 1 skill" : "‹ \(UsageFormat.count(n)) skills" }
        public static let discover = "Discover"
        public static let drafts = "Drafts"
        public static let skillColumn = "Skill"
        public static let agentsColumn = "Agents"
        public static let statusColumn = "Status"
        public static let noAgents = "None"
        public static let local = "Local"
        public static let notChecked = "Not checked"
        public static let addHelp = "Add a skill from a GitHub link, owner/repo or an npx skills add line (⌘N)"
        public static let closeHelp = "Close (Esc)"
        public static let versionLabel = "Version"
        /// The owner (2026-10-15): the check runs from Cicada, so it says so.
        public static let checkedForCicada = "Checked for Cicada"
        public static let otherAppsDiffer = "An agent running in another app may have different permissions."
        public static let instructions = "Instructions"
        public static let refreshInstructions = "Refresh instructions"
        public static let removeEllipsis = "Remove…"
        public static func removeTitle(_ name: String) -> String { "Remove \(name) from every agent?" }
        public static func olderLine(tool: String?, text: String?) -> String {
            if let tool, let text { return "The tool is \(tool) but its instructions are from \(text)." }
            return "Its instructions are older than the tool it uses."
        }
        public static func changesTitle(from: String?, to: String?) -> String {
            switch (from, to) {
            case let (from?, to?): "\(from) → \(to)"
            case let (nil, to?): to
            default: whatChanged
            }
        }
        public static func eyebrowCount(_ n: Int) -> String { n == 1 ? "1 installed" : "\(UsageFormat.count(n)) installed" }
        public static let check = "Check for updates"
        public static let checking = "Checking…"
        public static let checkHelp = "Ask each skill's source whether there's a newer version. Nothing installs."
        public static let updateAll = "Update all"
        public static func updateAllHelp(_ n: Int) -> String { n == 1 ? "Install the 1 update found" : "Install the \(n) updates found" }
        public static let add = "Add a skill"
        public static let loading = "Looking at your agents' skills…"
        public static let loadFailedTitle = "Couldn't read your skills"
        public static let unreachable = "Cicada's backend isn't answering. Open Cicada and try again."
        public static let somethingWrong = "Something went wrong. Nothing was changed."
        public static func checkedAgo(_ text: String) -> String { "Last checked \(text)" }
        public static let neverChecked = "Not checked for updates yet"

        // Sections
        public static let waiting = "Your agents asked"
        public static let installed = "Installed"
        public static let suggested = "Suggested"
        public static let made = "Made by your agents"
        public static let emptyInstalledTitle = "No skills yet"
        /// Nothing sits below this line on Installed, and the header field left on 2026-10-20 — *Add a skill* is the
        /// way in now (looks pass 2026-10-23: it still said "Paste one in the field above").
        public static let emptyInstalledMessage = "Skills teach your agents something new. Add one, or pick from the suggested."
        public static let tabEmptyTitle = "No skills yet"

        // A row
        public static let updateAvailable = "Update available"
        public static let upToDate = "Up to date"
        public static let update = "Update"
        public static let whatChanged = "What changed"
        public static let releaseNotes = "Release notes"
        public static let olderText = "Its instructions are older than the tool it uses"
        public static let refresh = "Refresh"
        public static let refreshHelp = "Take the instructions from the tool installed now. The old ones are kept."
        public static let toolMissing = "The tool it uses isn't installed"
        public static let details = "Details"
        public static let hideDetails = "Hide details"
        public static let remove = "Remove"
        public static let removeHelp = "Remove it from every agent. Anything Cicada didn't write is kept aside."
        public static let madeByCicada = "Made by Cicada"
        public static let onThisMac = "On this Mac"
        public static func agentHelp(_ agent: String, on: Bool) -> String {
            on ? "Take it away from \(agent)" : "Give it to \(agent)"
        }
        public static let foldersLabel = "Folders"
        public static let commitLabel = "Commit"
        public static let installedLabel = "Installed"
        public static let licenceLabel = "Licence"
        public static let linkedFolder = "linked"
        public static let byCicada = "written by Cicada"
        public static let toolLabel = "Tool"
        public static func toolLine(_ version: String?, from: String?) -> String {
            var parts = [version.map { "v\($0)" } ?? "not installed"]
            if let from { parts.append("from \(from)") }
            return parts.joined(separator: " · ")
        }

        // Kinds and plugins (G201 slice (a), TODO ruling 35)
        public static let kindColumn = "Kind"
        public static let kindAboutYou = "About you"
        public static let kindGeneric = "Generic"
        public static let kindUnknown = "Not sure"
        public static let kindHelp = "About you: your people, projects and ways of working. Generic: how-to that any agent "
            + "could learn. Choose to correct Cicada's guess."
        public static let kindYours = "your choice"
        public static let pluginsTitle = "Plugins"
        public static let pluginsLine = "Claude Code's plugins and the skills each brings. Turn one on or off in Claude Code."
        /// The one harness whose plugins Cicada reads today — the person's own install, shown as theirs.
        public static let pluginsHarness = "Claude Code"
        public static let pluginOn = "On"
        public static let pluginOff = "Off"
        public static let pluginPerProject = "Per project"
        public static let pluginNoSkills = "No skills"
        public static let userOnly = "you run it"
        public static let userOnlyHelp = "Only you can start this one, so it adds nothing to each session."
        /// DR-59's dated exception (TODO ruling 35 §6, 2026-10-22): the installed set's weight, said as an estimate.
        public static let weightLead = "Loaded every session: "
        public static func weightPart(_ agent: String, skills: Int, tokens: Int) -> String {
            let noun = skills == 1 ? "1 skill" : "\(UsageFormat.count(skills)) skills"
            return "\(agent) \(noun), about \(UsageFormat.count(tokens)) tokens"
        }
        public static let weightHelp = "An estimate: the characters of each loaded skill's name and description, divided by "
            + "4. A skill only you can start loads no description."

        // Requests
        public static func asked(_ who: String, _ what: String) -> String { "\(who) wants to \(what)" }
        public static func askInstall(_ source: String) -> String { "add \(source)" }
        public static func askUpdate(_ name: String) -> String { "update \(name)" }
        public static func askOn(_ name: String, _ agent: String) -> String { "give \(name) to \(agent)" }
        public static func askOff(_ name: String, _ agent: String) -> String { "take \(name) away from \(agent)" }
        public static func askRefresh(_ name: String) -> String { "refresh \(name)'s instructions" }
        public static let review = "Review"
        public static let approve = "Approve"
        public static let dismiss = "Dismiss"

        // Suggested
        public static let install = "Install"
        public static let installing = "Installing…"
        public static let needsUv = "Needs uv, a small installer for command-line tools."
        public static let getUv = "How to install uv"
        public static let setUpInAgent = "Your agent sets this one up"
        public static let copyForAgent = "Copy for your agent"
        public static let copied = "Copied"

        // Made by your agents
        public static func madeBy(_ agent: String) -> String { "Drafted by \(agent)" }
        public static let held = "Waiting for you"
        public static let publish = "Publish"
        public static let publishHelp = "Give it to the agents you pick"
        public static let discard = "Discard"
        public static let readIt = "Read it"
        public static let noticedTitle = "Noticed by Sleep"
        public static let noticedLine = "Habits Sleep noticed in your conversations."
        public static func noticedState(_ state: String, _ n: Int) -> String {
            state == "held" ? "Seen in one conversation so far" : (n == 1 ? "Seen in 1 conversation" : "Seen in \(n) conversations")
        }
        public static let madeEmpty = "When an agent writes a skill for something you do often, it waits here until you publish it."

        // Add a skill
        public static let addTitle = "Add a skill"
        public static let addLead = "Paste a GitHub link, owner/repo, or an npx skills add line. Cicada shows you what's "
            + "inside before anything installs."
        public static let addPlaceholder = "Add from GitHub, or paste npx skills add…"
        public static let look = "Look"
        public static let looking = "Looking…"
        public static let chooseOne = "This holds several skills. Pick one:"
        public static func fromRepo(_ repo: String, _ commit: String) -> String { "From \(repo) at \(commit)" }
        public static let files = "Files"
        public static let scriptsWarning = "It includes scripts your agents can run on this Mac. Read them before you install."
        public static let giveTo = "Give it to"
        public static let installPinned = "Install"
        public static let installPinnedHelp = "Installs exactly what is shown, fixed to this version."
        public static let cancel = "Cancel"
        public static let close = "Close"
        public static let cutNote = "Shown in part; the whole file installs."

        // Managing skills (owner 2026-12-01)
        public static let notUsedLately = "Not used lately"
        public static let archived = "Archived"
        public static let archive = "Archive"
        public static let archiveEllipsis = "Archive…"
        public static func archiveTitle(_ name: String) -> String { "Archive \(name)?" }
        public static let archiveMessage = "It stops loading in every agent. Restore puts every copy back where it was."
        public static let restore = "Restore"
        public static func archivedOn(_ day: String) -> String { "Archived \(midSentence(day))" }
        public static let archivedEmpty = "Nothing archived."
        public static let showInFinder = "Show in Finder"
        public static let agentsSection = "Agents"
        /// Owner 2026-12-14: on a skill's own page, the agents that have it — "the providers it's currently available for".
        public static let availableFor = "Available for"
        public static let notOnThisMac = "Not on this Mac any more"
        public static let updating = "Updating…"
        public static let updated = "Updated"
        public static let fromYourAgents = "From your agents"
        public static func lastUsed(_ day: String) -> String { "Last used \(midSentence(day))" }
        /// "Today" and "Yesterday" go lower case mid-sentence; a weekday or "Oct 3" keeps its capital.
        public static func midSentence(_ day: String) -> String {
            ["Today", "Yesterday"].contains(day) ? day.lowercased() : day
        }
        public static func through(_ agent: String) -> String { "through \(agent)" }
        public static let cantLink = "Cicada can't copy this one."

        // Jobs
        public static func jobRunning(_ label: String) -> String { "Installing \(label)…" }
        public static func jobFailed(_ message: String) -> String { message }

        // Onboarding's step
        public static let onboardingTitle = "Give Cicada eyes and hands"
        public static let onboardingLead = "Skills that let your agents look at websites and use the apps on this Mac. "
            + "Continue installs what's on."
        public static let skip = "Skip"
        public static let onboardingFoot = "You can change these on each skill's page, under Skills in Clusters."
        public static let onboardingNoUv = "These need uv, a small installer for command-line tools. Install it, then "
            + "press Check again, or skip for now."
        public static let checkAgain = "Check again"
        public static let alreadyInstalled = "Installed"
        public static let offByDefault = "Not tried yet"
    }
}
