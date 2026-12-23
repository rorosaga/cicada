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
    /// Opens an open question that has to be read, or answered in words, before it is settled.
    var onOpenQuestion: (String) -> Void = { _ in }
    /// G136 (round-3 design §3.5, A11) — the ⌘K palette hosts this body in Ask
    /// mode. When set, the palette owns the question field and the view model,
    /// so this view draws the answer only: no header, no sheet size. `nil`
    /// keeps the standalone panel exactly as it was. Nothing below
    /// `// MARK: - Answer` changes — Track P edits that body in parallel.
    var hostedViewModel: AskViewModel? = nil
    /// Owner 2026-12-21 — on Home the conversation stands on the window itself, with no card or inset of its own.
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

            GeometryReader { room in
                ScrollViewReader { proxy in
                    ScrollView {
                        VStack(alignment: .leading, spacing: Self.turnGap) {
                            if let vm {
                                if vm.turns.isEmpty {
                                    if vm.history.isEmpty { emptyState } else { recentQuestions(vm) }
                                }
                                ForEach(vm.turns) { turn in
                                    turnView(turn, vm)
                                        // The last of several keeps a page's height, so its question can stand at the top
                                        // before its answer is long enough to push it there.
                                        .frame(minHeight: vm.turns.count > 1 && turn.id == vm.turns.last?.id
                                               ? max(0, room.size.height - 2 * inset - foot) : nil, alignment: .top)
                                        .id(turn.id)
                                }
                            }
                        }
                        .padding(inset)
                        .padding(.bottom, foot)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .softTopScrollEdge()
                    // A new question goes to the top of the page with its answer under it; a key asked it, so it never
                    // animates (DR-60). An answer that lands moves nothing the person is reading.
                    .onChange(of: vm?.turns.last?.id, initial: true) { _, id in
                        guard let id, (vm?.turns.count ?? 0) > 1 else { return }
                        DispatchQueue.main.async { Instant.run { proxy.scrollTo(id, anchor: .top) } }
                    }
                    .onChange(of: vm?.isAsking) { was, now in
                        guard was == true, now == false, let turn = vm?.turns.last else { return }
                        AccessibilityNotification.Announcement(turn.failure ?? Copy.AskWords.answered).post()
                    }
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

    private static var turnGap: CGFloat { CicadaTheme.scaled(28) }
    private var inset: CGFloat { conversation ? 0 : CicadaTheme.spacingLG }
    private var foot: CGFloat { conversation ? CicadaTheme.spacingXL : 0 }

    /// One question on the person's side, and under it its answer, or why there is none.
    private func turnView(_ turn: AskTurn, _ vm: AskViewModel) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(18)) {
            AskQuestionBubble(text: turn.question)
            if let failure = turn.failure {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    errorBanner(failure)
                    NeutralButton(title: Copy.AskWords.askAgain, size: .compact, isDisabled: vm.isAsking) {
                        Task { await vm.askAgain(turn) }
                    }
                }
                // What the search found stays useful when the engine could not write the answer.
                if let answer = turn.answer { sources(answer) }
            } else if let answer = turn.answer {
                answerView(answer, turn, vm)
            } else {
                // DR-43: asking is said in words over a still skeleton, never a spinner.
                ListSkeleton(message: Copy.AskWords.asking, rows: 3)
            }
        }
    }

    /// The answer, then what it could not find, then the open question about the same subject when there is one (ruling
    /// 120), then once, in one list, everything it rests on.
    private func answerView(_ answer: AskResponse, _ turn: AskTurn, _ vm: AskViewModel) -> some View {
        let noted = turn.noted(in: store.visibleInbox)
        let question = noted?.item ?? turn.openQuestion(in: store.visibleInbox)
        return VStack(alignment: .leading, spacing: CicadaTheme.scaled(18)) {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                MarkdownBody(text: answer.answer)
                ForEach(answer.gapRows(asking: question != nil), id: \.id) { row in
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
            if let question {
                QuestionInAnswer(item: question, noted: noted,
                                 note: { vm.note(question, as: $0, on: turn) },
                                 pass: { vm.passOver(turn) },
                                 open: { onOpenQuestion(question.id) })
            }
            sources(answer)
        }
    }

    @ViewBuilder private func sources(_ answer: AskResponse) -> some View {
        if !answer.sourceRows.isEmpty {
            AskSources(answer: answer, type: { id in graphVM.nodes.first { $0.id == id }?.type ?? .concept },
                       open: onSelectEntity)
        }
    }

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
            .accessibilityElement(children: .ignore)   // the selectable text inside would be read a second time
            .accessibilityLabel(text)
            .accessibilityAddTraits(.isHeader)
    }
}

/// Everything an answer rests on, once, in one list: a line saying how sure and what it rests on, then each page with
/// the days it was talked about, then the conversations no page cites. Five show; "All N" opens the rest (DR-81).
private struct AskSources: View {
    let answer: AskResponse
    let type: (String) -> EntityType
    let open: (String) -> Void
    @State private var showAll = false
    @Environment(ProvenanceRouter.self) private var reader: ProvenanceRouter?

    var body: some View {
        let rows = answer.sourceRows
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                // No answer, nothing to be sure about: the list then only says what it is.
                Text(answer.isEngineFailure ? Copy.AskWords.sources
                     : Copy.AskWords.basis(confidence: EntityHeaderWords.confidence(answer.confidence),
                                           pages: answer.pageSources.count, conversations: answer.conversationRows.count))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
                    .help(answer.isEngineFailure ? "" : Copy.AskWords.confidenceHelp(Int((max(0, min(1, answer.confidence)) * 100).rounded())))
                Spacer(minLength: CicadaTheme.spacingSM)
                if rows.count > AskResponse.sourceCap {
                    InlineLink(title: Copy.FullList.all(rows.count), help: Copy.FullList.allHelp) { showAll = true }
                }
            }
            VStack(alignment: .leading, spacing: 0) {
                let shown = Array(rows.prefix(AskResponse.sourceCap))
                ForEach(shown) { row in
                    if row.id != shown.first?.id { SoftGroupDivider(leading: Self.divider) }
                    self.row(row)
                }
            }
            .softCardGroup()
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.AskWords.sources)
        .sheet(isPresented: $showAll) {
            FullListSheet(title: Copy.AskWords.sources, spacing: 0) { ForEach(rows) { self.row($0) } }
        }
        // A day opens its conversation in the Reader, beside the window: the sheet steps aside for it.
        .onChange(of: reader?.revision) { _, _ in showAll = false }
    }

    @ViewBuilder private func row(_ row: AskSourceItem) -> some View {
        switch row {
        case .page(let source):
            AskSourceRow(source: source, type: type(source.id)) {
                showAll = false
                open(source.id)
            }
        case .conversation(let conversation):
            AskConversationRowView(conversation: conversation)
        }
    }

    /// Under the names: the row's inset, its 20 pt mark and the gap after it.
    private static var divider: CGFloat { CicadaTheme.scaled(12 + 20 + 10) }
}

enum AskSourceWords {
    /// What the page is, for the tooltip: the passage's words before its first section, list or claims block. The
    /// passage arrives as the page's own markdown on one line, and its headings and ledger are no words to show.
    static func about(_ snippet: String) -> String? {
        var text = snippet.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.hasPrefix("## Summary") { text = String(text.dropFirst("## Summary".count)) }
        for stop in ["```", "## ", " - ["] {
            if let cut = text.range(of: stop) { text = String(text[..<cut.lowerBound]) }
        }
        text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return text.isEmpty ? nil : text
    }
}

/// A page's picture, or the coloured dot its type wears in the graph when it has none, in one 20 pt slot.
struct AskSourceMark: View {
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
    @State private var quote: AskQuote?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            name
            AskQuoteBlock(support: conversation.support.filter(\.isSpan).map { EvidenceChipModel(source: .stored($0)) },
                          subjectId: nil, quote: $quote)
                .padding(.horizontal, CicadaTheme.scaled(12))
        }
        .rowHover($hovering)
    }

    @ViewBuilder private var name: some View {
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
                if quote == nil {   // the quote says its own day
                    Text(AskConversationRow.day(conversation.day))
                        .font(CicadaTheme.metaFont)
                        .monospacedDigit()
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(1)
                        .fixedSize()
                }
            }
            .padding(.leading, CicadaTheme.scaled(12))
            .padding(.trailing, CicadaTheme.scaled(18))
            .frame(minHeight: CicadaTheme.scaled(40))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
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
