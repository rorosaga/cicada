import SwiftUI
import CicadaUI

/// One belief as a row (§10 Entity card, R-DG22): the sentence in 14, then at most two chips — the evidence chip
/// run (who spoke; a click opens the Reader, DR-57) and the age `Tag` — and a clock for its timeline. Everything
/// the retired `ClaimChip` footer printed as six pills (observer, context, trust, confidence, author) is in
/// `.help`. Hover is a fill, never a lift (DR-48). `ClaimChip` stays for transclusions and timeline rows.
struct BeliefRow: View {
    let claim: Claim
    var onOpenTimeline: (() -> Void)? = nil
    /// F-12 (R-PE17) — on the person card a belief is signed: the signed line takes the age `Tag`'s place, since it
    /// carries the day (DR-38).
    var signed = false
    /// Owner 2026-10-14 — the way back from a belief to where to check it: the best source for its fact, if any.
    var lookUp: PageSource? = nil
    var onLookUp: ((PageSource) -> Void)? = nil
    @State private var showAllEvidence = false
    @State private var hovering = false
    @Environment(Store.self) private var store: Store?

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
                Text(renderWikilinks(claim.text, links: store.links))
                    .font(CicadaTheme.detailBodyFont)
                    .strikethrough(!claim.isValid)
                    .foregroundStyle(claim.isValid ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                    .help(BeliefWords.help(claim))
                let chips = EvidenceChipModel.chips(evidence: claim.evidence, sourceEpisodes: claim.sourceEpisodes,
                                                    subjectId: claim.subject, days: claim.episodeDays)
                ClaimFooterFlow(spacing: 6) {
                    EvidenceChipRun(
                        chips: chips,
                        subjectId: claim.subject.isEmpty ? nil : claim.subject,
                        expanded: $showAllEvidence)
                    // G118 slice 3: who began the agent turn that wrote this belief; nothing without a trace.
                    TraceMark(trace: claim.trace, subjectId: claim.subject.isEmpty ? nil : claim.subject)
                    if signed, SignedLine.who(claim) != nil {
                        SignedLineView(claim: claim)
                    } else if !BeliefWords.ageRepeatsChips(claim, chipEpisodes: shownEpisodes(chips)),
                              let age = BeliefWords.age(claim, now: .now) {
                        Tag(text: age.text).help(age.help)
                    }
                    if let lookUp, let onLookUp {
                        LookUpChip(source: lookUp, entityId: claim.subject) { onLookUp(lookUp) }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let onOpenTimeline {
                IconButton(systemName: "clock", help: Copy.Graph.beliefTimelineHelp, action: onOpenTimeline)
            }
        }
        .padding(.leading, CicadaTheme.scaled(10))
        .padding(.trailing, CicadaTheme.spacingXS)
        .padding(.vertical, CicadaTheme.spacingSM)
        .rowHover($hovering)
    }

    /// The episodes of the chips the run draws: all of them once expanded, else the first `visibleLimit`.
    private func shownEpisodes(_ chips: [EvidenceChipModel]) -> [String] {
        (showAllEvidence ? chips : Array(chips.prefix(EvidenceLabel.visibleLimit))).map(\.episode)
    }
}
