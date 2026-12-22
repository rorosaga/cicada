import SwiftUI
import CicadaUI

/// Cicada's own line under an answer (ruling 120, owner 2026-12-22): the open question about the same subject, as a person
/// would ask it, its answers as buttons, and *Not now*. No card, no count and no "question" label. One tap answers
/// (DR-42); the line then says what was noted, with Undo. A question that wants words, or is too long to be a button,
/// opens instead.
struct QuestionInAnswer: View {
    let item: InboxItem
    let noted: AskTurn.Noted?
    let note: (String) -> Void
    let pass: () -> Void
    let open: () -> Void
    @Environment(Store.self) private var store
    @Environment(InboxViewModel.self) private var inboxVM: InboxViewModel?

    /// *Undo* appears where the answers were: the second half of a double click must not take the answer back.
    static let undoPause: TimeInterval = 0.5

    static func undoes(_ noted: AskTurn.Noted, at now: Date = .now) -> Bool {
        now.timeIntervalSince(noted.at) >= undoPause
    }

    /// Two records that disagree are settled on what each one says, so their reason is read with the question.
    static func reason(_ item: InboxItem) -> String? {
        item.kind == .conflict ? item.askReason.flatMap { $0.isEmpty ? nil : $0 } : nil
    }

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.scaled(10)) {
            WormFace(mood: noted == nil ? .asking : .pleased, size: 22)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(10)) {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    PageLineText(item.askText)
                        .font(CicadaTheme.detailBodyFont)
                        .foregroundStyle(noted == nil ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                    if noted == nil, let reason = Self.reason(item) {
                        PageLineText(reason)
                            .font(CicadaTheme.metaFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(.top, CicadaTheme.scaled(2))
                if let noted { said(noted) } else { answers }
            }
        }
        .accessibilityElement(children: .contain)
    }

    private func said(_ noted: AskTurn.Noted) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Text(Copy.Catchup.noted(noted.label))
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if inboxVM?.held?.id == item.id {
                TextButton(title: Copy.Catchup.undo) {
                    if Self.undoes(noted) { inboxVM?.undo(reopen: false) }
                }
            }
        }
    }

    private var answers: some View {
        FlowLayout(spacing: CicadaTheme.spacingSM) {
            if let offer = InPlaceAnswers.offer(item) {
                ForEach(offer.chips) { chip in
                    let label = PageLine.plain(chip.label, links: store.linkIndex)
                    NeutralButton(title: label, size: .compact) {
                        guard let resolution = chip.resolution, inboxVM?.answer(item, resolution) == true else { return }
                        note(label)
                        AccessibilityNotification.Announcement(Copy.Catchup.noted(label)).post()
                    }
                    .accessibilityHint(item.askText)
                }
            } else {
                NeutralButton(title: Copy.Catchup.answer, size: .compact, action: open)
                    .accessibilityHint(item.askText)
            }
            TextButton(title: Copy.Catchup.notNow, action: pass)
                .accessibilityHint(item.askText)
        }
    }
}
