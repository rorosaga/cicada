import SwiftUI
import CicadaUI

/// Owner 2026-12-21 and 2026-12-22 (ruling 120): a question's own answers as buttons where it is read. A tap is exactly
/// the card's and the chat's tap (`CatchupAnswers`' resolutions, the same held answer and Undo, DR-42); nothing here
/// words, guesses or adds an answer.
enum InPlaceAnswers {
    struct Offer: Equatable {
        let chips: [CatchupChip]
        /// The open question takes answers these buttons leave out.
        let more: Bool
    }

    /// Past this an answer is something to read, not a button.
    static let answerCharacters = 48
    /// "Not now, ask again in 30 days" puts the question off and settles nothing: it waits in the open question
    /// (`inbox_service`'s follow-up options).
    static let snoozeKey = "remind_later"

    /// The answers one tap can settle. Nil when the question has to be opened: a same-person chain (answered pair by
    /// pair, ruling 41), one that wants the person's words, a long answer, or one Cicada may not ask
    /// (`HomeQuestions.askable`).
    static func offer(_ item: InboxItem) -> Offer? {
        guard HomeQuestions.askable(item), !item.isChain else { return nil }
        switch FocusCardVariant.of(item) {
        case .options, .merge, .legacyDecay: break
        case .name, .freeText, .informational, .dismissOnly: return nil
        }
        let chips = CatchupAnswers.chips(item).filter {
            $0.role == .answer && $0.resolution != nil && $0.resolution?.optionKey != snoozeKey
        }
        guard !chips.isEmpty, chips.allSatisfy({ $0.label.count <= answerCharacters }) else { return nil }
        let served = item.options.filter { $0.key != snoozeKey }.count
        return Offer(chips: chips, more: item.allowOther || served > chips.count)
    }
}
