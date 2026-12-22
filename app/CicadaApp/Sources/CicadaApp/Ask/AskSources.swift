import SwiftUI
import CicadaUI

/// Proposal ui-b — an answer's sources, each said once: the words it rests on, then who said them, when, and on which
/// page. It replaces two lists of the same pages (accent pills over a table of chips), where the words themselves stood
/// behind a hover.
struct AskSourceRow: View {
    let citation: AskCitation
    let openPage: () -> Void

    @Environment(ProvenanceCache.self) private var cache: ProvenanceCache?
    @Environment(ProvenanceRouter.self) private var reader: ProvenanceRouter?
    @Environment(Store.self) private var store: Store?
    @State private var quote: String?
    @State private var numbers: [String: String] = [:]
    @State private var expanded = false
    @State private var hovering = false

    private var chips: [EvidenceChipModel] { citation.evidenceChips }

    /// The first stored span: the sentence the row quotes and the one a click opens.
    private var lead: Evidence? {
        for chip in chips { if case let .stored(ev) = chip.source, ev.isSpan { return ev } }
        return nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
            Button(action: open) {
                words
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.cicadaPlain)
            .accessibilityHint(lead == nil ? Copy.Catchup.openPage(citation.entityName) : Copy.AskWords.openConversationHint)
            FlowLayout(spacing: CicadaTheme.scaled(6)) {
                EvidenceChipRun(chips: chips, subjectId: citation.entityId, expanded: $expanded)
                if quote != nil {
                    QuietLink(title: citation.entityName, help: Copy.Catchup.openPage(citation.entityName), action: openPage)
                }
            }
        }
        .padding(.horizontal, CicadaTheme.scaled(14))
        .padding(.vertical, CicadaTheme.scaled(12))
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(hovering ? CicadaTheme.bgHover : Color.clear)
        .onHover { hovering = $0 }
        .task(id: [citation.entityId, "\(AppLock.shared.showsNumbers)"]) { await load() }
    }

    /// The person's or the agent's own words when a span holds them; the page's name when there are none to quote, so a
    /// page's sentence is never dressed as something that was said.
    @ViewBuilder private var words: some View {
        if let quote {
            Text("\u{201C}\(NumberTokens.shown(quote, numbers))\u{201D}")
                .font(CicadaTheme.quoteFont(size: 14))
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineSpacing(CicadaTheme.scaled(2))
                .lineLimit(3)
                .multilineTextAlignment(.leading)
        } else {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(3)) {
                Text(citation.entityName)
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                if !citation.snippet.isEmpty {
                    PageLineText(citation.snippet)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                }
            }
        }
    }

    private func open() {
        if let lead, let reader,
           let target = EvidenceChipModel(source: .stored(lead)).target(subjectId: citation.entityId, meta: nil) {
            reader.open(target)
        } else {
            openPage()
        }
    }

    /// The words come from the conversation each time (spans, never copies). A span that moved or is held back is not
    /// quoted: the row falls back to the page.
    private func load() async {
        guard let lead, let cache, case let .loaded(span) = await cache.span(lead), !span.held, !span.stale else {
            quote = nil
            return
        }
        let clean = ExcerptText.quoteParts(before: "", span: span.text, after: "").span
            .trimmingCharacters(in: .whitespacesAndNewlines)
        numbers = await NumberTokens.reveal(NumberTokens.ids(in: clean))?.numbers ?? [:]
        quote = clean.isEmpty ? nil : clean
    }
}

/// How sure an answer is, in words and only when it matters: a sure answer says nothing (its number is the Sources
/// label's hover), a shaky one says so before the person leans on it.
enum AskDoubt {
    static let floor = 0.6

    static func line(_ confidence: Double) -> String? {
        confidence < floor ? Copy.AskWords.unsure : nil
    }

    static func help(_ confidence: Double) -> String {
        Copy.AskWords.confidence(Int((max(0, min(1, confidence)) * 100).rounded()))
    }
}
