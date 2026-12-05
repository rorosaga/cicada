import Foundation

/// Round-4 phase B (G145, G153) — the paged onboarding's words, in their own file (Track I's R-IA19 reason: one file
/// per track, so parallel tracks never edit the same lines). Plain words for a person who has never heard "episode"
/// or "claim"; no price and no token count anywhere (2026-09-03). Two lists feed
/// `CopyConstantsTests.testOnboardingCopyIsShortPlainAndPriceless`: `onboardingLabels` (≤ 60 characters) and
/// `onboardingSentences` (the vocabulary rule only). A new string joins one, or the lint does not see it.
extension Copy {
    // MARK: Import rows (Task 2)

    /// R-OB10 — a staged export's row while its job runs: the job's own counts, in the reader's locale.
    public static func importReading(_ done: Int, of total: Int, noun: String,
                              locale: Locale = .autoupdatingCurrent) -> String {
        "Reading \(UsageFormat.count(done, locale: locale)) of \(UsageFormat.count(total, locale: locale)) \(noun)"
    }

    // MARK: Import categories and rows (Task 3)
    public static let importBrowsers = "Browsers"
    public static let importCalendar = "Calendar"
    public static let importCalendarAndContacts = "Calendar & contacts"
    public static let importNotesAndFiles = "Notes & files"
    public static let importVoice = "Voice & meetings"
    public static let importNotes = "Apple Notes"
    public static let importWispr = "Wispr Flow"
    public static let importTickToBringIn = "Tick to bring it in"
    public static let importCalendarMeta = "Every calendar on this Mac"
    public static let importCalendarIdle = "Your events"
    public static let importNotesMeta = "Every folder"
    /// R-OB11 — Notes syncs on demand; the row never says "keeps up". A tick runs the backend's osascript read at
    /// once, which raises macOS's Automation prompt (api/services/notes_sync.py), so the line names that prompt the way
    /// Calendar's does — G145: no permission prompt beyond the one a row names (final review).
    public static let importNotesIdle = "macOS asks once for Notes, then Cicada reads them now"
    /// The driver keeps the person's own dictation setting, so the meta follows it (`ImportContext.wisprDictation`)
    /// rather than promising dictation stays off.
    public static let importWisprMeta = "Meetings and notes"
    public static let importWisprMetaDictation = "Meetings, notes and dictation"
    /// G154 — what a tick does: one macOS prompt; it fills in people Cicada already knows and never adds a page.
    public static let importContactsMeta = "Fills in people Cicada already knows"
    public static let importContactsIdle = "Names and photos for the people you mention"
    /// G160 — what the sub-row reads; Chrome keeps no private window on disk, so none is ever read.
    public static let importTabGroupsMeta = "Group names, colours, tab titles and links"
    public static let importTabGroupsIdle = "Tick to bring them in. Never private windows"

    // MARK: F-02 (Task 4)
    /// D2 (owner 2026-12-03): one page for what Cicada may read on this Mac and what macOS asks for it.
    public static let importTitle = "Your Mac"
    public static let importTickHelp = "Tick to bring it in now"
    public static let importUntickHelp = "Untick to stop keeping up. What came in stays."
    public static let importDoneOnce = "Brought in. Sync again any time in \(settings) → \(integrations)."
    public static let importLockedHelp = "Reading now. A one-time read finishes on its own, and what came in stays."
    /// R-OB7 — a blocked browser's row before (and after) its tick: the tick opens the setting; the grant starts it.
    public static let importNeedsAccess = "Needs Full Disk Access. Tick it to open the setting; it starts once allowed."
    public static let importDropLead = "Drop an export, or"
    public static let importDropDetail = "A .zip, a folder or one file, read on this Mac."
    public static let importSeeHow = "See how ›"

    // MARK: F-03 (Task 4)
    public static let seeHowTitle = "Ask for your chat history"
    public static let seeHowReplay = "Replay"
    public static let seeHowDone = "Done"
    /// CIC8 (2026-10-29) — the walkthrough is for asking; someone already holding the .zip picks it from here.
    public static let seeHowHaveFile = "I have the file…"
    public static let seeHowClaudePath = "Settings → Privacy"
    public static let seeHowChatGPTPath = "Settings → Data controls"
    public static let seeHowGeminiPath = "My Activity → Gemini Apps"
    public static let seeHowClaudeHonest = "Claude emails a link, usually within minutes to hours, and it works for 24 hours. Drop the .zip on this page when it comes."
    public static let seeHowChatGPTHonest = "ChatGPT emails a link, which can take up to 7 days and works for 24 hours. Drop the .zip on this page when it comes: Cicada reads your conversations and skips the rest."
    public static let seeHowGeminiHonest = "Google emails a link, usually the same day, and it works for 7 days. Pick My Activity → Gemini Apps, not the Gemini product. Drop the .zip on this page when it comes."
    public static func seeHowOpenPage(_ vendor: String) -> String { "Open \(vendor)’s export page" }
    public static func seeHowSteps(_ n: Int) -> String { "\(n) steps" }
    public static func seeHowStepOf(_ n: Int, _ total: Int) -> String { "Step \(n) of \(total)" }
    public static func seeHowWhere(host: String, path: String) -> String { "\(host) · \(path)" }

    // MARK: F-04 (Task 5)
    /// R-OB12 — said on the step whose click also turns it on.
    public static let agentStepAlsoRecalls = "It also turns on Remembers automatically; undo that in \(settings) → \(agents)."
    public static let agentStepRecallHow = "Before your agent answers, Cicada adds a short note about who and what you mention. Undo it in \(settings) → \(agents)."
    public static let agentStepStartupHow = "Cicada offers context when a new local chat starts. Saving chats is its own step. Undo it in \(settings) → \(agents)."

    // MARK: F-05 (Task 5)

    // MARK: F-06 (Task 5)

    // MARK: The frame, F-01, F-07 (Task 6)
    public static let onboardingContinue = "Continue"
    public static let onboardingBack = "Back"
    public static let onboardingOpenCicada = "Open Cicada"
    public static func onboardingStepOf(_ n: Int, of total: Int) -> String { "Step \(n) of \(total)" }
    public static func onboardingComingIn(_ k: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(k, locale: locale)) still coming in"
    }
    /// A page's opening line: the source that just finished and what came in (its count line is already localised).
    public static func onboardingArrival(title: String, line: String?) -> String { line.map { "\(title) · \($0)" } ?? title }
    public static let welcomeTryTheDemo = "Try the demo"
    /// R-OB2 — a drop on Welcome is held until Get started; the card says so.
    public static func welcomeDropsWaiting(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        n == 1 ? "1 export is waiting. It comes in after Continue."
               : "\(UsageFormat.count(n, locale: locale)) exports are waiting. They come in after Continue."
    }
    public static let readyTitle = "You’re set."
    public static func readyQuoteLine(_ text: String) -> String { "“\(text)”" }
    public static func readyQuoteAuthor(_ author: String) -> String { "\(author), " }
    /// A year is a name, not a count: never grouped.
    public static func readyQuoteYear(_ year: Int) -> String { " (\(String(year)))" }

    // MARK: Onboarding v2 (G217, G92, ruling 36; 2026-10-22) — five steps, under 40 words each

    /// Welcome: what Cicada is, in one sentence.
    public static let welcomeLine = "One memory on this Mac that every agent you use reads and adds to."
    public static let onboardingSkip = "Skip this step"

    /// Intelligence (ruling 36 D1): a signed-in plan is pre-selected and said in words, with what will run; a key is
    /// an equal option one click away; a local model is never pitched.
    public static let intelTitle = "Who reads your memory"
    /// Onboarding v3: the worm speaks, lightly, in the first person (HeyClicky's "I hear best on…").
    public static let intelSubline = "I build your pages while you sleep."
    /// The plan's card names the plan once (ruling 39, 2026-10-24: "avoid repetition"). Settings → Sleep keeps
    /// its own headline (`Copy.EngineHeadline.usingPlan`); this card stands alone, so "you're signed in" goes unsaid.
    public static func intelUsing(_ plan: String) -> String { "Using your \(plan)" }
    /// D1 — "that step says in words what will run": the person's own harness, on the plan the line above names. The
    /// name is the person's own current choice (provider-neutral copy's one exception).
    public static func intelRuns(_ harness: String) -> String { "Cicada runs your own \(harness)." }
    public static let intelUseKey = "Use an API key"
    public static let intelUsePlan = "Use my plan"
    public static let intelMoreKeys = "More keys in"
    public static let intelMoreKeysWhere = "\(settings) → Sleep"
    public static let intelNothing = "Nothing can read yet. Sign in to a plan or add a key."

    /// Agents.
    public static let agentsTitle = "Connect your agents"
    public static let agentsSubline = "They read your memory and add to it."
    /// Tester readiness (2026-10-26) — the one prerequisite, said where agents are connected: consolidation runs on the
    /// person's own Claude Code or Codex plan (or a key they add). Names the two tools as what to have, never as a
    /// choice Cicada made for them (provider-neutral copy, owner 2026-09-30).
    public static let agentsNeedsPlan = "Reading your conversations needs a signed-in plan or an API key."
    public static let agentsConnect = "Connect"
    public static let agentsRun = "Run these"
    public static let agentsShowCommands = "Show commands"
    public static let agentsDone = "Done"
    public static let agentsNoneFound = "No agents found on this Mac."
    public static let agentsAnother = "Another agent"
    public static let agentsPersonal = "Personal agents"
    public static let agentsPersonalNames = "Grok Bot, Muse, Instinct, Dots"
    /// Onboarding v3 (DR-39): *Another agent* and *Personal agents* fold under one remembered disclosure.
    public static let agentsOther = "Other agents"
    /// The one live check (after HeyClicky's "Testing, testing, 1, 2, 3" chip): the exact words to say to the person's
    /// own agent — named only when it is theirs (provider-neutral copy), else "your agent".
    public static let agentsTryLead = "Then try it:"
    public static let agentsTryPrompt = "What do you remember about me?"
    public static func agentsTryAsk(_ agent: String?) -> String {
        "Ask \(agent ?? "your agent"): what do you remember about me?"
    }
    public static let agentsTryCopyHelp = "Copy the question"
    /// The moment the first call lands: the agent that called, by its own name.
    public static func agentsFirstCall(_ agent: String) -> String { "\(agent) just called me. It works." }

    /// Sources.
    public static let sourcesSubline = "Tick what I may read."
    public static let sourcesDropFile = "Drop a file"
    public static let sourcesHowToExport = "How to get an export"
    public static let sourcesOn = "On"
    public static let sourcesComingIn = "Coming in"
    public static let sourcesNeedsYou = "Needs you"
    public static let sourcesOff = "Off"
    /// R-OB7's consent, on the tile itself: the tick shows the drag helper and the source starts once it is allowed.
    public static let sourcesNeedsAccess = "Needs Full Disk Access. A tick shows you how"
    /// Onboarding v3 (DR-39): the tiles this Mac has data for lead; the accounts and Messages fold under one disclosure.
    public static let sourcesMore = "More sources"

    /// Saved lists (owner 2026-10-26, ruling 39's dated line): asked once, pre-ticked; the button's answer is the
    /// consent. One plain line on how (their own agent, their own signed-in browser, the cap) and on the sites' terms.
    public static let savedListsTitle = "Keep your saved lists current"
    public static let savedListsSubline = "Your own agent reads these in your signed-in browser, at most 10 times a day. "
        + "These sites' terms discourage automated access, even to your own account."
    public static let savedListsNoAgent = "No agent is connected yet, so nothing reads these until you connect one."
    public static let savedListsKeep = "Keep them current"
    /// The step's secondary while nothing is on: the ticked lists stay off.
    public static let savedListsNotNow = "Not now"
    public static let savedListsSaveFailed = "That didn't save. Try again, or turn the lists on later on the Sources page."

    /// Home's Getting started after onboarding: what onboarding covered, as one line (`GettingStartedFold`).
    public static func gsCoveredInSetup(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        n == 1 ? "1 thing already set up" : "\(UsageFormat.count(n, locale: locale)) things already set up"
    }

    /// Done: what happens next, in one line (`DoneLine`) — in the worm's voice since onboarding v3.
    public static let doneLead = "Talk to your agent; I'll remember."
    public static func doneScheduled(_ when: String) -> String { "I read \(when)." }
    /// The owner's words (2026-10-22): "Cicada reads tonight, and now for what you brought in".
    public static func doneScheduledAndNow(_ when: String) -> String { "I read \(when), and now for what you brought in." }
    public static let doneImportsNow = "I read what you brought in now."
    /// The same "now", when it runs on a key the person chose — named, never left unsaid (re-review 2026-10-22).
    public static func doneImportsNowOnKey(_ provider: String) -> String { "I read what you brought in now, on your \(provider) key." }
    public static func doneScheduledAndNowOnKey(_ when: String, _ provider: String) -> String {
        "I read \(when), and now, on your \(provider) key, for what you brought in."
    }
    public static let doneReadNow = "Read now on Home builds your first pages."

    /// Done (onboarding v3, 2026-10-24): it ends on the person's own memory, not "You're set." The flow's one wink is
    /// the title.
    public static let doneTitle = "That's it. I'll take it from here."
    public static let doneAlready = "In your memory"
    public static let doneReading = "Reading now"
    public static let doneEmpty = "Nothing yet."
    /// A conversation that came in with no title of its own.
    public static let doneUntitled = "A conversation"
    /// The count under the first few: "and 9 more".
    public static func doneMore(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "and \(UsageFormat.count(n, locale: locale)) more"
    }
    /// What a revealed row is, for VoiceOver: a page, or a conversation waiting to be read.
    public static let donePage = "Page"
    public static let doneWaiting = "Waiting to be read"


    /// Longer sentences — the vocabulary rule only.
    public static var onboardingSentences: [String] {
        [importDoneOnce, importLockedHelp, importNeedsAccess, seeHowClaudeHonest, seeHowChatGPTHonest,
         seeHowGeminiHonest, agentStepAlsoRecalls, agentStepRecallHow, welcomeDropsWaiting(1), welcomeDropsWaiting(3), welcomeLine, doneScheduledAndNow("tonight at 3:00"), doneImportsNowOnKey("OpenAI"), doneScheduledAndNowOnKey("tonight at 3:00", "OpenAI")]
    }
}
