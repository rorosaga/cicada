import SwiftUI
import CicadaUI

/// UI proposal A (2026-12-21) — a question's own answers as buttons beside the question, wherever it is read: the lead
/// question on Home and every row of the Questions page. A tap is exactly the card's and the chat's tap (the same
/// `CatchupAnswers` resolutions, the same held answer and Undo, DR-42); nothing here words, guesses or adds an answer.
enum InPlaceAnswers {
    /// A row keeps to one line of short answers; past that the question's own first ones, and *More* opens the rest.
    static let rowLimit = 3
    static let rowCharacters = 44
    /// "Not now, ask again in 30 days" puts the question off and settles nothing: it stays in the open question, with
    /// the chat's *Not now* (`inbox_service`'s follow-up options).
    static let snoozeKey = "remind_later"

    /// The answers a tap can settle: none for a question that needs the person's words, or one the chat may not ask.
    static func chips(_ item: InboxItem, open: [InboxItem]) -> [CatchupChip] {
        guard HomeQuestions.askable(item) else { return [] }
        return CatchupAnswers.chips(item, open: open).filter {
            $0.role == .answer && $0.resolution != nil && $0.resolution?.optionKey != snoozeKey
        }
    }

    /// The first answers a row has room for, and whether the question has more; none when even those would not fit.
    /// A chain of pairs is answered pair by pair in the open question.
    static func row(_ item: InboxItem, open: [InboxItem]) -> (chips: [CatchupChip], more: Bool) {
        let all = chips(item, open: open)
        let first = Array(all.prefix(rowLimit))
        guard !item.isChain, !first.isEmpty, first.reduce(0, { $0 + $1.label.count }) <= rowCharacters else { return ([], false) }
        return (first, all.count > first.count)
    }
}

/// The buttons themselves: neutral (DR-40, the questions have no primary answer), labelled for VoiceOver with the
/// question they answer.
struct InPlaceAnswerButtons: View {
    let item: InboxItem
    let chips: [CatchupChip]
    let open: [InboxItem]
    let answer: (InboxItem, QuestionResolution) -> Void

    var body: some View {
        ForEach(chips) { chip in
            NeutralButton(title: chip.label, size: .compact) {
                guard let resolution = chip.resolution else { return }
                answer(chip.itemId.flatMap { id in open.first { $0.id == id } } ?? item, resolution)
            }
            .fixedSize()
            .accessibilityHint(PageLine.plain(item.askText))
        }
    }
}
