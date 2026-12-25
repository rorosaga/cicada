import SwiftUI
import CicadaUI

/// Ruling 98 (owner 2026-12-04) — Delete's confirm, the same in every place a conversation shows (a page's sources, a
/// fact's citation, a search result, Chats, Sleep's waiting cards). Two choices, one tap each: plain Delete (the
/// default, ⏎), and "Delete and forget what it taught" with one dry-run line under it. Either way the conversation goes
/// to Recently Deleted. Applies DR-33 (a sheet, the Settings precedent), DR-40/DR-48 (neutral rows, one fill), DR-60
/// (⏎ and Esc never animate).
struct ConversationDeleteSheet: View {
    @State private var model: ConversationDeleteModel
    @Environment(\.dismiss) private var dismiss
    @Environment(Store.self) private var store: Store?

    init(request: ConversationDeleteRequest) {
        _model = State(initialValue: ConversationDeleteModel(request))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(model.request.title).font(CicadaTheme.headingFont)
            Text(Copy.RecentlyDeleted.staysFor(30))
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            VStack(spacing: CicadaTheme.spacingSM) {
                DeleteChoiceRow(title: Copy.RecentlyDeleted.plainTitle,
                                lines: [Copy.RecentlyDeleted.plainLine], isDefault: true,
                                isDisabled: model.working) { choose(forget: false) }
                DeleteChoiceRow(title: Copy.RecentlyDeleted.forgetTitle, lines: model.forgetLines, isDefault: false,
                                isDisabled: model.working || model.count == .counting) { choose(forget: true) }
            }
            ForEach(model.given, id: \.to) { row in
                Text(Copy.Share.gave(row.to, DayWords.day(iso: row.on, .long) ?? row.on))
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let problem = model.problem {
                Text(problem)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                Spacer()
                Button(Copy.RecentlyDeleted.cancel, role: .cancel) { dismiss() }
                    .keyboardShortcut(.cancelAction)
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(460))
        .task { await model.loadPreview() }
    }

    private func choose(forget: Bool) {
        Task {
            if await model.choose(forget: forget) {
                store?.toast = Copy.RecentlyDeleted.movedToast
                dismiss()
            }
        }
    }
}

/// One choice: its title, and under it a line (the first candidate that fits on one line, never wrapped).
private struct DeleteChoiceRow: View {
    let title: String
    /// Candidates, longest first. A second one is the same sentence without its closing clause.
    let lines: [String]
    let isDefault: Bool
    let isDisabled: Bool
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        let shape = CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
        Button(action: action) {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                Text(title).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary)
                // `ViewThatFits` takes the full sentence only while it stays on one line.
                ViewThatFits(in: .horizontal) {
                    Text(lines.first ?? "").lineLimit(1).fixedSize(horizontal: true, vertical: false)
                    Text(lines.last ?? "").lineLimit(2).fixedSize(horizontal: false, vertical: true)
                }
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textTertiary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, CicadaTheme.spacingMD)
            .padding(.vertical, CicadaTheme.spacingSM)
            .background(shape.fill(CicadaTheme.bgOption))
            .rowHoverFill(hovering: hovering && !isDisabled)
            .ringed(isDefault ? .strong : .resting, in: shape)
            .contentShape(shape)
        }
        .buttonStyle(.cicadaPlain)
        .keyboardShortcut(isDefault ? .defaultAction : nil)
        .disabled(isDisabled)
        .opacity(isDisabled ? NeutralButton.disabledOpacity : 1)
        .onHover { hovering = $0 }
        .accessibilityElement(children: .combine)
    }
}

extension View {
    /// Ruling 98 — present the shared Delete confirm for the request a surface sets (nil closes it).
    func conversationDeleteSheet(_ request: Binding<ConversationDeleteRequest?>) -> some View {
        sheet(item: request) { ConversationDeleteSheet(request: $0) }
    }
}
