import Foundation
import SwiftUI

/// Discriminator for a unified inbox item. Matches `InboxKind` in
/// `api/models/schemas.py` (wire values are snake_case for `merge_suggestion`).
public enum InboxKind: String, Codable {
    case decay, conflict, clarification
    case mergeSuggestion = "merge_suggestion"
    // G113 slice 3: Sleep has written both kinds for months
    // (`inbox_generator.py`'s `divergence_nudge`/`normalization_audit`
    // branches); the API only just started decoding them (`InboxKind` in
    // `api/models/schemas.py`) instead of dropping the item and warning.
    case divergence
    case normalization
    // G129 slice 2: a bookmark removed from the browser — keep it or archive
    // the media entity it named.
    case removal
    // G141 PJ-6: a quiet thread or a passed milestone — "How did it go?".
    // Sleep's tail writes it; before this case it decoded as `.unknown` and
    // wore the "Update available" label, which reads as a software update.
    case followup
    // G198: an agent's change to a page's words or aliases, waiting for the person (the agent is not on their list
    // of agents that edit pages directly). Options `apply` / `dismiss` come from the server; `body` previews it.
    case pageEdit = "page_edit"
    // G205: an agent asking the person to do something only they can (today: sign in to a site so it can read a page).
    // Drawn as a small card above the questions, never as a question row; sent as a Mac notification once.
    case agentRequest = "agent_request"
    // G260 S6: Sleep suggests groups for his saves. Drawn as a card above the questions (`GroupSuggestionCard`): "Look at
    // them" opens the suggestion sheet, "Not now" closes it. The person's alone; nothing is sorted until he accepts.
    case groupSuggestion = "group_suggestion"
    // G260 S7: Sleep's one question about a new group ("You keep saving things about …"). A question row like any other:
    // the server's options (`make`, `dismiss`) are the buttons, and a name he types is his own for the group.
    case groupQuestion = "group_question"
    // G235: the one review of what may be sensitive. Drawn as a card above the questions, the person's alone.
    case sensitive
    // G251: "Read your WhatsApp chat with <name>?" — the person's alone to answer, in the app. Drawn as a card above
    // the questions (`ChatFollowCard`), offered once in the notch (`ChatFollowOfferCenter`). The server's options
    // (`yes`, `not_now`, `never`) are the buttons.
    case chatFollow = "chat_follow"
    // G253 (owner 2026-12-01): an agent's decision for the person, with options, its recommendation and an end. Drawn
    // as a card above the questions (`DecisionCard`); any agent the person talks to may also record the answer.
    case decision
    // Forward-compat fallback (matches `EntityType`/`Epistemic`/`SourceTrust`'s
    // existing pattern in this codebase). Before this, an unrecognized raw
    // value threw `DecodingError.dataCorrupted` out of `InboxItem.init(from:)`,
    // which propagates out of `[InboxItem]`'s array decode and drops EVERY
    // pending item, not just the one this build has never heard of — `removal`
    // is what exposed the gap, but any future kind hits the same failure
    // without this case.
    case unknown

    public init(from decoder: Decoder) throws {
        let raw = try decoder.singleValueContainer().decode(String.self)
        self = InboxKind(rawValue: raw) ?? .unknown
    }

    /// A kind in a person's words (inbox v2, owner 2026-10-26: "I don't really get … possible duplicates and stuff"):
    /// the tabs, the glyph's help and VoiceOver. "Decay", "Clarification", "Divergence" and "Predicate fold" were the
    /// pipeline's names; the wire values above never change.
    public var label: String {
        switch self {
        case .decay: "Fading"
        case .conflict: "Conflict"
        case .clarification: "Question"
        case .mergeSuggestion: "Possible duplicate"
        case .divergence: "Disagreement"
        case .normalization: "Wording"
        case .removal: "Removed bookmark"
        case .followup: "Follow-up"
        case .pageEdit: "Page edit"
        case .agentRequest: "Agent request"
        case .groupSuggestion: "Suggested groups"
        case .groupQuestion: "New group"
        case .sensitive: "May be sensitive"
        case .chatFollow: "Follow a chat"
        case .decision: "Decision"
        case .unknown: "Update available"
        }
    }

    /// The heading of a kind's group in the Inbox (inbox v2): what the questions under it are, plural.
    public var groupTitle: String {
        switch self {
        case .decay: "Fading pages"
        case .conflict: "Conflicts"
        case .clarification: "Questions"
        case .mergeSuggestion: "Possible duplicates"
        case .divergence: "Disagreements with an agent"
        case .normalization: "Wording to check"
        case .removal: "Removed bookmarks"
        case .followup: "Follow-ups"
        case .pageEdit: "Proposed page edits"
        case .agentRequest: "Agent requests"
        case .groupSuggestion: "Suggested groups"
        case .groupQuestion: "New groups"
        case .sensitive: "May be sensitive"
        case .chatFollow: "Chats to follow"
        case .decision: "Decisions"
        case .unknown: "Other questions"
        }
    }

    /// Leading-icon SF Symbol per kind.
    public var icon: String {
        switch self {
        case .decay: "clock.arrow.circlepath"
        case .conflict: "exclamationmark.triangle"
        case .clarification: "questionmark.circle"
        case .mergeSuggestion: "arrow.triangle.merge"
        case .divergence: "arrow.triangle.branch"
        case .normalization: "arrow.triangle.merge"
        case .removal: "bookmark.slash"
        case .followup: "arrow.uturn.backward.circle"
        case .pageEdit: "pencil"
        case .agentRequest: "person.crop.circle.badge.questionmark"
        case .groupSuggestion: "square.grid.2x2"
        case .groupQuestion: "square.grid.2x2"
        case .sensitive: "lock"
        case .chatFollow: "bubble.left.and.bubble.right"
        case .decision: "signpost.right"
        case .unknown: "questionmark.circle"
        }
    }

    public var color: Color { CicadaTheme.inboxColor(for: self) }
}
