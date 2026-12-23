import SwiftUI
import CicadaUI

/// G251 — the question to read a chat, drawn like the sensitive review (a card above the questions, never a question
/// row): the stored title and sentence, then the server's options as buttons. Names only, never a message. The
/// person's alone to answer, here or in the notch: an answer is posted as theirs (`ChatFollowAnswerBody`), and a Yes
/// goes straight to finding the chat (`ChatFollowModel.answerQuestion`). One group, ringed (DR-37, DR-9); Yes is the
/// quiet neutral button and the rest the quieter text ones (DR-40); no date or id (DR-54).
struct ChatFollowCard: View {
    let item: InboxItem

    @Environment(Store.self) private var store
    @Environment(ChatFollowModel.self) private var model: ChatFollowModel?
    @State private var answered = false

    var body: some View {
        if !answered {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                HStack(spacing: CicadaTheme.spacingSM) {
                    // The chat service's own mark (the title no longer names it), when this Mac has one.
                    SaveWhySourceMark(origin: ChatFollowCard.origin(of: item))
                    Text(DayWords.inText(item.title))
                        .font(CicadaTheme.metaMediumFont).foregroundStyle(CicadaTheme.textPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                AskedByLine(item: item, wraps: true)
                if let question = item.question, !question.isEmpty {
                    Text(question)
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                // What is behind the question: here it is plain text under it, the notch keeps it behind a "?".
                if let details = item.details, !details.isEmpty {
                    Text(details)
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack(spacing: CicadaTheme.spacingSM) {
                    if Self.hasLengths(item) {
                        // The Yes is a button whose options are the lengths; its own title says what it is.
                        ChatFollowLengthButton(title: item.yesLabel ?? Copy.ChatFollowAsk.follow,
                                               confirmTitle: Copy.ChatFollowAsk.confirmUntil) { length, day in
                            answer(length.rawValue, until: length.endTime(picked: day))
                        }
                    }
                    ForEach(Self.others(item)) { option in
                        if option.key == "yes" {
                            NeutralButton(title: option.label, size: .compact) { answer(option.key) }
                        } else {
                            TextButton(title: option.label) { answer(option.key) }
                        }
                    }
                }
                .padding(.top, CicadaTheme.spacingXS)
            }
            .padding(CicadaTheme.spacingMD)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
            .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
            .accessibilityElement(children: .contain)
        }
    }

    /// The origin the app's marks are filed under for the chat service the question is about.
    static func origin(of item: InboxItem) -> String {
        switch item.chatSource ?? "" {
        case "telegram": "telegram-chats"
        case let other: other
        }
    }

    /// The server's lengths (today, week, month, until, always) are one Yes button's menu. A question from before the
    /// lengths (the old `yes`) has no such menu and shows its options as they are.
    static func hasLengths(_ item: InboxItem) -> Bool {
        item.options.contains { ChatFollowLength(rawValue: $0.key) != nil }
    }

    /// The buttons beside the Yes: Not now and Never, or every option of a question from before the lengths.
    static func others(_ item: InboxItem) -> [InboxOption] {
        let rest = item.options.filter { ChatFollowLength(rawValue: $0.key) == nil }
        return rest.filter { $0.key == "yes" } + rest.filter { $0.key != "yes" }
    }

    /// Optimistic: the card leaves at the answer and comes back with a toast if the answer never landed.
    private func answer(_ key: String, until: String? = nil) {
        answered = true
        Task {
            let ok: Bool
            if let model {
                ok = await model.answerQuestion(id: item.id, optionKey: key, until: until)
            } else {
                ok = (try? await APIClient.shared.answerChatFollow(id: item.id, optionKey: key, until: until)) != nil
            }
            if ok {
                await store.refresh([.inbox])
            } else {
                answered = false
                store.toast = Copy.ChatFollowAsk.failed
            }
        }
    }
}
