import SwiftUI
import CicadaUI

/// ⌘K panel (G52, spec §5.9): a question field over `POST /ask`, rendering a
/// grounded markdown answer with wikilink-style citation chips, an explicit
/// "I don't know" gap list, and a confidence meter. Since G136 the ⌘K find
/// palette hosts it as its Ask mode (`hostedViewModel`); standalone it still
/// draws its own header and sheet size.
struct AskPanel: View {
    @Environment(Store.self) private var store
    @Environment(GraphViewModel.self) private var graphVM
    @Environment(\.dismiss) private var dismiss

    /// Called when a citation chip (or a history row with a cached answer)
    /// is tapped — the host switches to the Graph tab and closes itself.
    var onSelectEntity: (String) -> Void
    /// G136 (round-3 design §3.5, A11) — the ⌘K palette hosts this body in Ask
    /// mode. When set, the palette owns the question field and the view model,
    /// so this view draws the answer only: no header, no sheet size. `nil`
    /// keeps the standalone panel exactly as it was. Nothing below
    /// `// MARK: - Answer` changes — Track P edits that body in parallel.
    var hostedViewModel: AskViewModel? = nil
    /// UI proposal A — on Home the conversation stands on the window itself, with no card or inset of its own.
    var conversation = false

    @State private var ownViewModel: AskViewModel?
    private var vm: AskViewModel? { hostedViewModel ?? ownViewModel }
    @FocusState private var questionFocused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if hostedViewModel == nil {
                header
                Divider().background(CicadaTheme.border)
            }

            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: CicadaTheme.scaled(28)) {
                        if let vm {
                            if vm.turns.isEmpty, vm.error == nil {
                                if vm.history.isEmpty { emptyState } else { recentQuestions(vm) }
                            }
                            ForEach(vm.turns) { turn in
                                VStack(alignment: .leading, spacing: CicadaTheme.scaled(18)) {
                                    AskQuestionBubble(text: turn.question)
                                    if let answer = turn.answer {
                                        answerView(answer)
                                    } else {
                                        // DR-43: asking is said in words over a still skeleton, never a spinner.
                                        ListSkeleton(message: Copy.AskWords.asking, rows: 3)
                                    }
                                }
                                .id(turn.id)
                            }
                            if let error = vm.error { errorBanner(error) }
                        }
                    }
                    .padding(conversation ? 0 : CicadaTheme.spacingLG)
                    .padding(.bottom, conversation ? CicadaTheme.spacingXL : 0)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .softTopScrollEdge()
                // A new question goes to the top of the page with its answer under it; a key asked it, so it never
                // animates (DR-60).
                .onChange(of: vm?.turns.last?.id, initial: true) { _, id in
                    guard let id, (vm?.turns.count ?? 0) > 1 else { return }
                    DispatchQueue.main.async { Instant.run { proxy.scrollTo(id, anchor: .top) } }
                }
            }
        }
        .frame(width: hostedViewModel == nil ? 560 : nil, height: hostedViewModel == nil ? 460 : nil)
        .background(conversation ? Color.clear : CicadaTheme.surface)
        // The grounded answer (`MarkdownBody` at line ~109) can contain
        // `[[wikilinks]]` in its own prose, not just the citation chips
        // below — without this they rendered as accent-colored links that
        // did nothing on tap (bug 2). Same destination as a citation chip.
        .wikilinkNavigation(onSelect: onSelectEntity)
        .task {
            // Hosted: the palette made the view model, loaded its history and
            // owns the field's focus.
            guard hostedViewModel == nil else { return }
            if ownViewModel == nil {
                let newVM = AskViewModel(store: store)
                ownViewModel = newVM
                await newVM.loadHistory()
            }
            questionFocused = true
        }
    }

    // MARK: - Header / input

    private var header: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Image(systemName: "sparkle.magnifyingglass")
                .font(CicadaTheme.icon(.list))
                .foregroundStyle(CicadaTheme.accent)

            TextField("Ask your memory…", text: Binding(
                get: { vm?.question ?? "" },
                set: { vm?.question = $0 }
            ))
            .textFieldStyle(.plain)
            .font(CicadaTheme.font(size: 15))
            .foregroundStyle(CicadaTheme.textPrimary)
            .focused($questionFocused)
            .onSubmit { submit() }

            Button {
                dismiss()
            } label: {
                Image(systemName: "xmark.circle.fill")
                    .font(CicadaTheme.icon(.list))
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            .buttonStyle(.cicadaPlain)
        }
        .padding(CicadaTheme.spacingLG)
    }

    private func submit() {
        guard let vm else { return }
        Task { await vm.ask() }
    }

    // MARK: - Answer

    /// The answer, then what it could not find, then once, in one list, everything it rests on.
    @ViewBuilder
    private func answerView(_ answer: AskResponse) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(18)) {
            if answer.isEngineFailure {
                // The engine did not answer: its sentence says why and what to do, with no sources and no gaps.
                errorBanner(answer.answer)
            } else {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                    MarkdownBody(text: answer.answer)
                    ForEach(answer.gapRows, id: \.id) { row in
                        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                            Image(systemName: "questionmark.circle")
                                .font(CicadaTheme.icon(.inline))
                                .accessibilityLabel(Copy.AskWords.notInMemory)
                            PageLineText(row.text).font(CicadaTheme.bodyFont)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .help(Copy.AskWords.notInMemory)
                    }
                }
            }
            if !answer.citations.isEmpty || !answer.conversationRows.isEmpty { sources(answer) }
        }
    }

    private func sources(_ answer: AskResponse) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            if !answer.isEngineFailure {
                Text(Copy.AskWords.basis(confidence: EntityHeaderWords.confidence(answer.confidence),
                                         pages: answer.citations.count,
                                         conversations: answer.conversationRows.count))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .help(Copy.AskWords.confidenceHelp(Int((max(0, min(1, answer.confidence)) * 100).rounded())))
            }
            VStack(alignment: .leading, spacing: 0) {
                ForEach(answer.citationRows, id: \.id) { row in
                    if row.id > 0 { SoftGroupDivider(leading: Self.sourceDivider) }
                    AskSourceRow(citation: row.citation,
                                 type: graphVM.nodes.first { $0.id == row.citation.entityId }?.type ?? .concept,
                                 open: { onSelectEntity(row.citation.entityId) })
                }
                // The conversations it used that no page cites (Ask's search leg): each opens in the Reader (DR-31).
                ForEach(answer.conversationRows) { conversation in
                    if conversation.id != answer.conversationRows.first?.id || !answer.citations.isEmpty {
                        SoftGroupDivider(leading: Self.sourceDivider)
                    }
                    AskConversationRowView(conversation: conversation)
                }
            }
            .softCardGroup()
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.AskWords.sources)
    }

    /// Under the names: the row's inset, its 20 pt mark and the gap after it.
    private static var sourceDivider: CGFloat { CicadaTheme.scaled(12 + 20 + 10) }

    // MARK: - Empty / history / error

    private var emptyState: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            Text("Ask a question grounded in your memory graph.")
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textSecondary)
            Text("Answers cite the entities they draw on, and say what they don't know.")
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textTertiary)
        }
        .padding(.top, CicadaTheme.spacingSM)
    }

    private func recentQuestions(_ vm: AskViewModel) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            SectionLabel("Recent")

            ForEach(vm.history) { entry in
                AskRecentRow(question: entry.question) { vm.select(entry) }
            }
        }
    }

    private func errorBanner(_ message: String) -> some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(CicadaTheme.icon(.inline))
                .foregroundStyle(CicadaTheme.entityColor(for: .deadline))
            Text(message)
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textSecondary)
        }
        .padding(CicadaTheme.spacingSM)
        .background(CicadaTheme.entityColor(for: .deadline).opacity(0.1),
                    in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))   // DR-12: continuous
    }
}

// MARK: - AskChipFlowLayout
//
// Minimal wrapping HStack for citation chips — a plain `HStack` clips at the
// panel width and a fixed-width `LazyVGrid` doesn't fit a variable number of
// variable-width chips. `Layout` (macOS 13+) is the smallest primitive that
// wraps correctly.
struct AskChipFlowLayout: Layout {
    var spacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let maxWidth = proposal.width ?? .infinity
        var x: CGFloat = 0
        var y: CGFloat = 0
        var rowHeight: CGFloat = 0
        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x + size.width > maxWidth, x > 0 {
                x = 0
                y += rowHeight + spacing
                rowHeight = 0
            }
            x += size.width + spacing
            rowHeight = max(rowHeight, size.height)
        }
        return CGSize(width: maxWidth.isFinite ? maxWidth : x, height: y + rowHeight)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x: CGFloat = bounds.minX
        var y: CGFloat = bounds.minY
        var rowHeight: CGFloat = 0
        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x + size.width > bounds.maxX, x > bounds.minX {
                x = bounds.minX
                y += rowHeight + spacing
                rowHeight = 0
            }
            subview.place(at: CGPoint(x: x, y: y), proposal: .unspecified)
            x += size.width + spacing
            rowHeight = max(rowHeight, size.height)
        }
    }
}

/// What the person asked, on their side of the page, as the catch-up chat draws it (`CatchupView`).
struct AskQuestionBubble: View {
    let text: String

    var body: some View {
        Text(text)
            .font(CicadaTheme.detailBodyFont)
            .foregroundStyle(CicadaTheme.textPrimary)
            .textSelection(.enabled)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, CicadaTheme.scaled(14))
            .padding(.vertical, CicadaTheme.scaled(10))
            .background(CicadaTheme.shape(CicadaTheme.radiusLarge).fill(CicadaTheme.bgSelected))
            .frame(maxWidth: .infinity, alignment: .trailing)
            .padding(.leading, CicadaTheme.scaled(96))
            .accessibilityAddTraits(.isHeader)
    }
}

/// One page an answer rests on: its mark and name (the page), and at the end the days it was talked about, each a
/// conversation (`EvidenceChip`: rest for the words, click for the Reader). The page is named once.
private struct AskSourceRow: View {
    let citation: AskCitation
    let type: EntityType
    let open: () -> Void
    @State private var hovering = false
    @State private var expanded = false

    /// What the page is, for the tooltip: the passage's words before its first section, list or claims block. The
    /// passage arrives as the page's own markdown on one line, and its headings and ledger are no words to show.
    static func about(_ snippet: String?) -> String? {
        guard var text = snippet?.trimmingCharacters(in: .whitespacesAndNewlines) else { return nil }
        if text.hasPrefix("## Summary") { text = String(text.dropFirst("## Summary".count)) }
        for stop in ["```", "## ", " - ["] {
            if let cut = text.range(of: stop) { text = String(text[..<cut.lowerBound]) }
        }
        text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return text.isEmpty ? nil : text
    }

    var body: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Button(action: open) {
                HStack(spacing: CicadaTheme.scaled(10)) {
                    AskSourceMark(id: citation.entityId, name: citation.entityName, type: type)
                    Text(citation.entityName)
                        .font(CicadaTheme.rowFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(1)
                    Spacer(minLength: CicadaTheme.spacingSM)
                }
                .frame(maxHeight: .infinity)
                .contentShape(Rectangle())
            }
            .buttonStyle(.cicadaPlain)
            .pageHelp(AskSourceRow.about(citation.snippet))
            .accessibilityLabel("Open \(citation.entityName)")
            HStack(spacing: CicadaTheme.scaled(2)) {
                EvidenceChipRun(chips: citation.evidenceChips, subjectId: citation.entityId, expanded: $expanded)
            }
            .fixedSize()
            .environment(\.evidenceChipShowsDayOnly, true)
        }
        .padding(.horizontal, CicadaTheme.scaled(12))
        .frame(minHeight: CicadaTheme.scaled(40))
        .fixedSize(horizontal: false, vertical: true)
        .rowHover($hovering)
    }
}

/// A page's picture, or the coloured dot its type wears in the graph when it has none, in one 20 pt slot.
private struct AskSourceMark: View {
    let id: String
    let name: String
    let type: EntityType
    @Environment(Store.self) private var store: Store?

    var body: some View {
        Group {
            if let store, !EntityPictureLayout.isEmpty(type, picture: store.picture(for: id, held: nil)) {
                EntityPicture(id: id, name: name, type: type, size: 20)
            } else {
                Circle().fill(CicadaTheme.entityColor(for: type))
                    .frame(width: CicadaTheme.scaled(8), height: CicadaTheme.scaled(8))
            }
        }
        .frame(width: CicadaTheme.scaled(20), height: CicadaTheme.scaled(20))
        .accessibilityHidden(true)
    }
}

/// A question asked before (round 3, 2026-10-20): a row like every other (DR-48) — no fill at rest, the shared hover
/// fill under the pointer. It rested on the hover fill in a bare `RoundedRectangle` until then, so every row read as
/// hovered.
private struct AskRecentRow: View {
    let question: String
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            HStack {
                Text(question)
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                Spacer()
                Image(systemName: "arrow.up.left")
                    .font(CicadaTheme.icon(.badge))
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            .padding(.vertical, CicadaTheme.spacingSM)
            .padding(.horizontal, CicadaTheme.spacingMD)
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .rowHover($hovering)
    }
}

/// One conversation an answer used that no page cites (2026-10-19). DR-48: one kind glyph, hover is a fill, never a
/// lift; DR-34: the one-line row height from tokens; DR-54: title and day on the row, the episode id only in `.help`.
/// A click opens the conversation in the Reader (DR-31) — the palette steps aside for it, as for an evidence chip.
private struct AskConversationRowView: View {
    let conversation: AskConversation
    @Environment(Store.self) private var store: Store?
    @Environment(ProvenanceRouter.self) private var reader: ProvenanceRouter?
    @State private var hovering = false

    var body: some View {
        let title = AskConversationRow.title(conversation)
        Button(action: activate) {
            HStack(spacing: CicadaTheme.scaled(10)) {
                Image(systemName: "bubble.left.and.bubble.right")
                    .font(CicadaTheme.icon(.list))
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .frame(width: CicadaTheme.scaled(20))
                    .accessibilityHidden(true)
                Text(title)
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                    .truncationMode(.tail)
                Spacer(minLength: CicadaTheme.spacingSM)
                Text(AskConversationRow.day(conversation.day))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
                    .fixedSize()
            }
            .padding(.leading, CicadaTheme.scaled(12))
            .padding(.trailing, CicadaTheme.scaled(18))
            .frame(minHeight: CicadaTheme.scaled(40))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .rowHover($hovering)
        .help(AskConversationRow.help(conversation))
        .accessibilityLabel(Copy.AskWords.openConversationLabel(title))
        .accessibilityHint(Copy.AskWords.openConversationHint)
    }

    private func activate() {
        switch AskConversationRow.primary(conversation, readerAvailable: reader != nil) {
        case .open(let target): reader?.open(target)
        case .copy(let value):
            AppPasteboard.copy(value)
            let message = Copy.SleepDetailsWords.copied(nil)
            store?.flash(message)
            AccessibilityNotification.Announcement(message).post()
        }
    }
}
