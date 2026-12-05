import Foundation

/// Round 4 C8 — every sentence of the Agents page' selector and numbered steps (and of phase B's onboarding,
/// which reuses the same two components). One extension so the words the table tests pin
/// (`AgentStepsTests`) live in one place; plain words for a non-technical reader, no prices, no counts of tokens.
extension Copy {
    public static let agentsYourAgents = "Your agents"
    public static func agentsConnectedSummary(_ n: Int) -> String {
        n == 0 ? "Connect as many as you like" : "\(n) connected · connect as many as you like"
    }
    public static func agentConnectTitle(_ name: String) -> String { "Connect \(name)" }
    public static let agentFoundOnMac = "Found on this Mac."
    public static let agentNotFoundOnMac = "Not found on this Mac yet. You can still copy the setup."
    public static let agentRunsInCloud = "Runs in the cloud and reaches this Mac through From anywhere."
    public static let agentConnectedBadge = "Connected"
    public static func agentStepSend(_ name: String) -> String { "Copy and send this to \(name)" }
    public static func agentStepSendRuns(_ name: String) -> String { "\(name) runs the setup itself and asks you to approve its commands." }
    public static func agentStepSendConfig(_ name: String) -> String { "\(name) adds Cicada to its own settings and changes nothing else." }
    public static let agentStepPreparing = "Getting the setup ready…"
    public static let agentStepOpenCursor = "Open in Cursor"
    public static let agentStepCursorHow = "Cursor asks you to confirm. Then open a new chat."
    public static let agentStepSaveChats = "Save chats on their own"
    public static let agentStepSaveChatsHow = "Cicada keeps what you type and each final reply in a local chat, never files, tools or thinking."
    /// Ruling 39 (2026-10-24, "avoid repetition"): the step's title, its line, its button (*Set up Claude Desktop*) and
    /// the button's caption (`agentSetUpClaudeHow`) each say a different thing.
    public static let agentStepClaudeApp = "Add Cicada to Claude Desktop"
    public static let agentStepClaudeAppHow = "One click, then quit and reopen it."
    public static let agentStepClaudeWeb = "Use it on claude.ai and your phone too"
    public static func agentStepReach(_ name: String) -> String { "Let \(name) reach this Mac" }
    public static func agentStepLink(_ name: String) -> String { "Create a link for \(name)" }
    public static let agentStepAdvanced = "Advanced"
    public static let agentStepConfirm = "Confirm"
    public static func agentStepConfirmHow(_ name: String) -> String { "Cicada sees \(name) connect. This turns green by itself." }
    public static func agentWaiting(_ name: String) -> String { "Waiting for \(name)…" }
    public static let agentConnectedNow = "Connected just now"
    public static func agentConnectedAgo(_ relative: String) -> String { "Connected \(relative)" }
    public static let agentConnectedPlain = "Connected"
    public static let agentNoAutosave = "Saves when you or it asks. It has no automatic save."
    public static let agentCreateLink = "Create a link"
    public static let agentOpenFromAnywhere = "Open From anywhere"
    public static let agentNeedsReach = "Turn on From anywhere first. It needs a tunnel you run."
    public static let agentsFooter = "Connect or disconnect agents any time on the Agents page"
    public static let agentsDoItByHand = "Do it by hand"

    // 2026-10-14 — a paste-able prompt beside every one-click path, and a row for any other agent.
    /// Who the generic row's prompt goes to: whichever agent the person uses, never a name Cicada picks.
    public static let agentAnyAddressee = "your agent"
    public static let agentAnyTitle = "Connect another agent"
    public static let agentAnyHeader = "For an agent that isn't in the list."
    public static let agentStepSendAny = "It adds Cicada to its own settings and changes nothing else. If it can't, it tells you what to add."
    public static func agentStepOrSend(_ name: String) -> String { "Or copy and send this to \(name)" }
}
