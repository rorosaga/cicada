import SwiftUI
import CicadaUI

/// Owner 2026-12-21 — a question's own answers as buttons where it is read: Home's lead question and every row of the
/// Questions page. A tap is exactly the card's and the chat's tap (`CatchupAnswers`' resolutions, the same held answer
/// and Undo, DR-42); nothing here words, guesses or adds an answer. A question that has to be read first still opens.
enum InPlaceAnswers {
    struct Offer: Equatable {
        let chips: [CatchupChip]
        /// The open question takes answers these buttons leave out: *More* opens it.
        let more: Bool
    }

    /// The answers a row falls back to, with *More*, when it has no room for them all.
    static let rowLimit = 3
    /// Past this an answer is something to read, not a button.
    static let answerCharacters = 48
    /// "Not now, ask again in 30 days" puts the question off and settles nothing: it waits in the open question
    /// (`inbox_service`'s follow-up options).
    static let snoozeKey = "remind_later"

    /// The answers one tap can settle. Nil when the question has to be opened: a conflict (two records to compare), a
    /// same-person chain (answered pair by pair, ruling 41), one that wants the person's words, a long answer, or one
    /// Cicada may not ask (`HomeQuestions.askable`).
    static func offer(_ item: InboxItem) -> Offer? {
        guard HomeQuestions.askable(item), item.kind != .conflict, !item.isChain else { return nil }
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

    /// The answers a one-line row has room for, in a list `units` wide: all of them, else the first three and *More*, else
    /// none and the row opens. The question gives way first, by its tail (its whole words are the tooltip and VoiceOver's
    /// label), but never past half: with less than that on screen it has to be read before it is answered.
    static func row(_ item: InboxItem, units: CGFloat) -> Offer? {
        guard let offer = offer(item) else { return nil }
        let question = CGFloat(PageLine.plain(item.askText).count) * 7
        let least = min(question, max(240, question / 2))
        let first = Array(offer.chips.prefix(rowLimit))
        let short = Offer(chips: first, more: offer.more || offer.chips.count > first.count)
        // With every answer on the row, the row itself is the way to anything else: it opens the question.
        return [Offer(chips: offer.chips, more: false), short].first { units - rowChrome - width($0) >= least }
    }

    /// The row's own insets and indent (70) and its source, which is never cut ("Claude Code · 21 Dec", with its gap).
    private static let rowChrome: CGFloat = 70 + 160

    /// 7 pt a character and 32 a button: its padding and the gap after it.
    private static func width(_ offer: Offer) -> CGFloat {
        let labels = offer.chips.map(\.label) + (offer.more ? [Copy.Inbox.moreAnswers] : [])
        return labels.reduce(0) { $0 + CGFloat($1.count) * 7 + 32 }
    }
}

/// When an answered question leaves, the next one takes its place under the pointer: a second click that was meant for
/// the first (or one already on its way as the Undo window ends) would answer a question nobody read. For a moment
/// after the questions move, a tap answers nothing.
@MainActor
final class AnswerSettle {
    static let pause: TimeInterval = 0.5
    private var movedAt: Date?

    func moved(at now: Date = .now) { movedAt = now }

    func allows(at now: Date = .now) -> Bool {
        guard let movedAt else { return true }
        return now.timeIntervalSince(movedAt) >= Self.pause
    }
}

/// The buttons themselves: neutral (DR-40, no answer is the primary one), each telling VoiceOver the question it
/// answers. *More* opens the question.
struct InPlaceAnswerButtons: View {
    let question: String
    let offer: InPlaceAnswers.Offer
    let answer: (QuestionResolution) -> Void
    let open: () -> Void
    @Environment(Store.self) private var store

    /// A bordered button and the quiet *More* differ by a few points: one height, so their words share a line.
    private var height: CGFloat { CicadaTheme.scaled(NeutralButton.Size.compact.height) }

    var body: some View {
        ForEach(offer.chips) { chip in
            NeutralButton(title: PageLine.plain(chip.label, links: store.linkIndex), size: .compact) {
                if let resolution = chip.resolution { answer(resolution) }
            }
            .fixedSize()
            .frame(minHeight: height)
            .accessibilityHint(question)
        }
        if offer.more {
            NeutralButton(title: Copy.Inbox.moreAnswers, size: .compact, quiet: true, action: open)
                .fixedSize()
                .frame(minHeight: height)
                .accessibilityHint(question)
        }
    }
}
