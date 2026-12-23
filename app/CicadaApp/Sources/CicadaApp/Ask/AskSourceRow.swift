import SwiftUI
import CicadaUI

/// The words behind an answer (owner 2026-12-21, from ui_b's picture): one sentence that supports it, who said it and when.
/// Which one is the backend's to say (`AskCitation.support`), never the page's first or nearest line.
/// Read from the conversation each time, never kept: a span that is held back, moved or gone gives no quote.
struct AskQuote: Equatable {
    let chip: EvidenceChipModel
    let words: String
    let said: String
    let meta: EvidenceDocMeta

    /// Nil when there are no stored words that may be shown.
    static func of(_ lead: EvidenceChipModel, _ span: EpisodeSpan) -> AskQuote? {
        guard case .stored(let evidence) = lead.source, evidence.isSpan, !span.held, !span.stale else { return nil }
        let words = ExcerptText.quoteParts(before: "", span: span.text, after: "").span
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return nil }
        // Who spoke is decided as it stands now: a turn since found to be an agent's is no longer the person's.
        let now = Evidence(episode: evidence.episode, start: evidence.start, end: evidence.end,
                           kind: span.kind == .unknown ? evidence.kind : span.kind, hash: evidence.hash,
                           model: evidence.model, effort: evidence.effort)
        let chip = EvidenceChipModel(source: .stored(now))
        // The app that received another agent's message did not say it, so it lends neither its name nor its mark.
        let meta = EvidenceDocMeta(title: nil, harness: span.typedByAgent ? nil : span.harness,
                                   origin: span.typedByAgent ? nil : span.origin, source: span.source,
                                   correspondent: span.typedByAgent ? nil : span.correspondent, day: span.day)
        let said = if span.typedByAgent {
            Copy.Provenance.fromAgent(nil)
        } else if chip.kind == .speaker {
            EvidenceLabel.speaker(kind: .speaker, agent: nil, speakerName: span.turnSpeaker)
        } else {
            EvidenceLabel.label(chip, meta: meta)
        }
        return AskQuote(chip: chip, words: words, said: said, meta: meta)
    }
}

/// One page an answer rests on: its mark and name (the page), and at the end the days it was talked about, each a
/// conversation (`EvidenceChip`: rest for the words, click for the Reader). Under the name, the sentence that supports the
/// answer, with who said it and when; a page with none keeps the plain row. "+N more" puts the days on lines of
/// their own.
struct AskSourceRow: View {
    let source: AskSource
    let type: EntityType
    let open: () -> Void
    @State private var hovering = false
    @State private var expanded = false
    @State private var quote: AskQuote?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Button(action: open) {
                    HStack(spacing: CicadaTheme.scaled(10)) {
                        AskSourceMark(id: source.id, name: source.name, type: type)
                        Text(source.name)
                            .font(CicadaTheme.rowFont)
                            .foregroundStyle(CicadaTheme.textPrimary)
                            .lineLimit(1)
                        Spacer(minLength: CicadaTheme.spacingSM)
                    }
                    .frame(minHeight: CicadaTheme.scaled(40))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.cicadaPlain)
                .pageHelp(AskSourceWords.about(source.snippet))
                .accessibilityLabel("Open \(source.name)")
                if !expanded { HStack(spacing: CicadaTheme.scaled(2)) { days }.fixedSize() }
            }
            if expanded {
                AskChipFlowLayout(spacing: CicadaTheme.scaled(2)) { days }
                    .padding(.leading, CicadaTheme.scaled(24))   // under the name: the mark and gap, less a day's own inset
                    .padding(.bottom, CicadaTheme.spacingSM)
            }
            AskQuoteBlock(support: source.support, subjectId: source.id, quote: $quote)
        }
        .padding(.horizontal, CicadaTheme.scaled(12))
        .rowHover($hovering)
    }

    private var days: some View {
        EvidenceChipRun(chips: source.chips.filter { $0.episode != quote?.chip.episode }, subjectId: source.id, expanded: $expanded)
            .environment(\.evidenceChipShowsDayOnly, true)
            .environment(\.evidenceDays, source.days)
    }
}

/// The sentence that supports the answer, then who said it and when; both open the Reader at the words. It takes no room
/// until there is one to show. `quote` tells the row which day it says, so the row does not say it twice.
struct AskQuoteBlock: View {
    let support: [EvidenceChipModel]
    let subjectId: String?
    @Binding var quote: AskQuote?
    @Environment(ProvenanceCache.self) private var cache: ProvenanceCache?
    @Environment(ProvenanceRouter.self) private var reader: ProvenanceRouter?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let quote { words(quote) }
        }
        .task(id: support.map(\.id) + ["\(cache?.spansRevision ?? 0)"]) { await load() }
    }

    private func words(_ quote: AskQuote) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
            Button { openReader(quote) } label: {
                RevealingText(text: "\u{201C}\(quote.words)\u{201D}")
                    .font(CicadaTheme.quoteFont(size: 14))
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineSpacing(CicadaTheme.scaled(2))
                    .lineLimit(3)
                    .multilineTextAlignment(.leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.cicadaPlain)
            .accessibilityHint(Copy.AskWords.openConversationHint)
            EvidenceChip(model: quote.chip, subjectId: subjectId, said: quote.said)
                .environment(\.evidenceDocIndex, EvidenceDocIndex(byEpisode: [quote.chip.episode: quote.meta]))
        }
        .padding(.leading, CicadaTheme.scaled(30))   // under the name: the 20 pt mark and its gap
        .padding(.bottom, CicadaTheme.scaled(12))
    }

    private func openReader(_ quote: AskQuote) {
        guard let target = quote.chip.target(subjectId: subjectId, meta: quote.meta) else { return }
        reader?.open(target)
    }

    private func load() async {
        guard let cache else { return }
        var found: AskQuote?
        for chip in support {
            guard case .stored(let evidence) = chip.source, case .loaded(let span) = await cache.span(evidence) else { continue }
            found = AskQuote.of(chip, span)
            if found != nil { break }
        }
        guard !Task.isCancelled else { return }
        quote = found
    }
}
