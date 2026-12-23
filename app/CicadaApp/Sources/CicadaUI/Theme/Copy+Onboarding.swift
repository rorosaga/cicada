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

    // MARK: F-02 (Task 4)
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

    // MARK: Onboarding v2 (G217, G92, ruling 36; 2026-10-22) — five steps, under 40 words each

    /// Welcome: what Cicada is, in one sentence.
    public static let welcomeLine = "One memory on this Mac that every agent you use reads and adds to."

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
    public static let agentsConnect = "Connect"
    public static let agentsDone = "Done"
    public static let agentsAnother = "Another agent"

    /// Home's Getting started after onboarding: what onboarding covered, as one line (`GettingStartedFold`).
    public static func gsCoveredInSetup(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        n == 1 ? "1 thing already set up" : "\(UsageFormat.count(n, locale: locale)) things already set up"
    }

    /// Longer sentences — the vocabulary rule only.
    public static var onboardingSentences: [String] {
        [seeHowClaudeHonest, seeHowChatGPTHonest, seeHowGeminiHonest, agentStepAlsoRecalls, agentStepRecallHow,
         welcomeDropsWaiting(1), welcomeDropsWaiting(3), welcomeLine]
    }
}
