import SwiftUI
import CicadaUI

/// G253 (owner 2026-12-01) — an agent's decision for the person, above the questions: who asked and how long it waits,
/// the question, why, then one button per option (the recommended one carries a check) and "Something else…" for their
/// own words. A tap answers as the person's (`QuestionResolution`); any agent they talk to can record it too. One group,
/// ringed (DR-37, DR-9); neutral buttons only (DR-40); no date or id (DR-54).
struct DecisionCard: View {
    let item: InboxItem
    let answer: (InboxItem, QuestionResolution) -> Void

    @State private var writing = false
    @State private var text = ""
    @FocusState private var fieldFocused: Bool

    private var info: DecisionInfo? { item.decision }

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.scaled(12)) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(3)) {
                HStack(spacing: CicadaTheme.spacingXS) {
                    // DR-52: the asker's own mark, bare, only when it has one (DR-48: never a stand-in glyph).
                    if let origin = info?.askerOrigin, OriginMark.hasRealMark(origin) {
                        OriginMark(origin: origin, size: 14)
                    }
                    Text(Copy.Decisions.eyebrow(asker: info?.askerName ?? AgentName.cap(AgentName.unknown), hoursLeft: info?.hoursLeft))
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                }
                Text(DayWords.inText(item.question ?? item.title))
                    .font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                if let why = info?.why, !why.isEmpty {
                    Text(why)
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if writing {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        InboxTextField(prompt: Copy.Decisions.answerPrompt, text: $text, isFocused: fieldFocused)
                            .focused($fieldFocused)
                            .onSubmit(send)
                        NeutralButton(title: Copy.Decisions.send, size: .compact,
                                      isDisabled: trimmed.isEmpty, action: send)
                        TextButton(title: Copy.Decisions.cancel) { writing = false; text = "" }
                    }
                    .padding(.top, CicadaTheme.spacingXS)
                } else {
                    FlowLayout(spacing: CicadaTheme.spacingSM) {
                        ForEach(item.options, id: \.key) { option in
                            NeutralButton(title: option.label,
                                          systemImage: option.recommended ? "checkmark" : nil,
                                          size: .compact) {
                                answer(item, QuestionResolution(action: "resolve", optionKey: option.key))
                            }
                        }
                        TextButton(title: item.options.isEmpty ? Copy.Decisions.answer : Copy.Decisions.somethingElse) {
                            writing = true
                            fieldFocused = true
                        }
                    }
                    .padding(.top, CicadaTheme.spacingXS)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(CicadaTheme.spacingMD)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .accessibilityElement(children: .contain)
    }

    private var trimmed: String { text.trimmingCharacters(in: .whitespacesAndNewlines) }

    private func send() {
        guard !trimmed.isEmpty else { return }
        answer(item, QuestionResolution(action: "resolve", answer: trimmed))
        writing = false
        text = ""
    }
}
