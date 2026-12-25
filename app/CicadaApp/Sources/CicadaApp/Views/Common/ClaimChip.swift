import SwiftUI
import CicadaUI

// MARK: - ClaimChip
//
// The atomic unit of the claim-layer demo (§5 of d2-companion-showcase.md). A
// claim renders as a rounded card: a body line + a single provenance footer
// (observer badge · context pill · ⊥ trust-pill + confidence-ring · authored-by
// pill · source-episode chip · clock → timeline). Superseded claims dim +
// strikethrough so a stale belief is never mistaken for current. Reused
// everywhere a claim is shown: transclusion, the perspective tab, timeline rows.

struct ClaimChip: View {
    let claim: Claim
    /// Optional clock-icon callback — opens the §4 belief timeline for this
    /// claim's `(subject, predicate, context)` key. Hidden when nil.
    var onOpenTimeline: (() -> Void)? = nil
    /// G118 slice 2 — "+N more" evidence chips expand in place (R-PU10).
    @State private var showAllEvidence = false
    @Environment(Store.self) private var store: Store?

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            Text(claimAttributed)
                .font(CicadaTheme.bodyFont)
                .strikethrough(!claim.isValid)
                .foregroundStyle(claim.isValid ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)

            // Provenance footer — wraps so a long roster of pills never clips.
            ClaimFooterFlow(spacing: 6) {
                ObserverBadge(claim.observer)
                ContextPill(claim.context)
                TrustPill(claim.sourceTrust)
                ConfidenceRing(claim.confidence)
                AuthorPill(claim.authoredBy, kind: claim.authorKind, provider: claim.authorProvider)
                // G118 slice 2 (A9) — every piece of evidence, not the first
                // episode id as inert monospace: hover for the words, click
                // for the conversation.
                EvidenceChipRun(
                    chips: EvidenceChipModel.chips(evidence: claim.evidence,
                                                   sourceEpisodes: claim.sourceEpisodes,
                                                   subjectId: claim.subject, days: claim.episodeDays),
                    subjectId: claim.subject.isEmpty ? nil : claim.subject,
                    expanded: $showAllEvidence
                )
                if let onOpenTimeline {
                    Button(action: onOpenTimeline) {
                        Image(systemName: "clock")
                            .font(CicadaTheme.font(size: 11, weight: .medium))
                    }
                    .buttonStyle(.cicadaPlain)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .help("Belief timeline")
                }
            }

            if claim.isValid, claim.unsure != nil {
                Text(Copy.Pages.notConfirmed)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            if !claim.isValid, let to = DayWords.day(iso: claim.validTo) {
                Text("superseded \(to)")
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
        }
        .padding(CicadaTheme.spacingMD)
        .glassCard(cornerRadius: CicadaTheme.cornerRadiusSmall)
        .opacity(claim.isValid ? 1 : 0.6)
    }

    /// The claim text with `[[wikilinks]]` highlighted in the accent color,
    /// mirroring the entity-card body rendering.
    private var claimAttributed: AttributedString {
        renderWikilinks(claim.text, links: store.links)
    }
}

// MARK: - Provenance pills

/// Who holds the belief — symbol + label, colored by observer.
struct ObserverBadge: View {
    let observer: Observer
    init(_ observer: Observer) { self.observer = observer }

    var body: some View {
        Label(observer.label, systemImage: observer.sfSymbol)
            .font(CicadaTheme.font(size: 10, weight: .medium))
            .foregroundStyle(color)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(0.15))
            .clipShape(Capsule())
    }

    private var color: Color {
        switch observer {
        case .agent: return CicadaTheme.accent
        case .rodrigo: return CicadaTheme.info
        case .external: return CicadaTheme.mediaPink
        }
    }
}

/// The context this belief lives in — a colored swatch + name.
struct ContextPill: View {
    let context: String
    init(_ context: String) { self.context = context }

    var body: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            Circle()
                .fill(CicadaTheme.contextColor(context))
                .frame(width: 7, height: 7)
            Text(ClaimContext.displayName(context))
                .font(CicadaTheme.font(size: 10, weight: .regular))
                .foregroundStyle(CicadaTheme.textSecondary)
        }
        .padding(.horizontal, 6)
        .padding(.vertical, 2)
        .background(CicadaTheme.surfaceHover)
        .clipShape(Capsule())
    }
}

/// The source-trust axis — ORTHOGONAL to confidence. user_stated = solid green,
/// agent_reflected = hollow amber, etc.
struct TrustPill: View {
    let trust: SourceTrust
    init(_ trust: SourceTrust) { self.trust = trust }

    var body: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            Image(systemName: filled ? "checkmark.seal.fill" : "checkmark.seal")
                .font(CicadaTheme.font(size: 9, weight: .medium))
            Text(trust.label)
                .font(CicadaTheme.font(size: 10, weight: .regular))
        }
        .foregroundStyle(color)
        .padding(.horizontal, 6)
        .padding(.vertical, 2)
        .background(color.opacity(0.12))
        .clipShape(Capsule())
    }

    private var filled: Bool {
        trust == .userStated || trust == .external
    }

    private var color: Color {
        switch trust {
        case .userStated: return CicadaTheme.success   // solid green — human stated
        case .agentExtracted: return CicadaTheme.info
        case .agentReflected: return CicadaTheme.warning // hollow amber — agent guess
        case .external: return CicadaTheme.mediaPink
        case .unknown: return CicadaTheme.textTertiary
        }
    }
}

/// A tiny circular gauge for `confidence` — visually SEPARATE from trust so the
/// two orthogonal axes the architecture insists on read at a glance.
struct ConfidenceRing: View {
    let confidence: Double
    init(_ confidence: Double) { self.confidence = max(0, min(1, confidence)) }

    var body: some View {
        ZStack {
            Circle()
                .stroke(CicadaTheme.border, lineWidth: 2)
            Circle()
                .trim(from: 0, to: confidence)
                .stroke(ringColor, style: StrokeStyle(lineWidth: 2, lineCap: .round))
                .rotationEffect(.degrees(-90))
            Text(String(format: "%.0f", confidence * 100))
                .font(CicadaTheme.font(size: 7, weight: .semibold, design: .rounded))
                .foregroundStyle(CicadaTheme.textSecondary)
        }
        .frame(width: 18, height: 18)
        .help(String(format: "confidence %.0f%%", confidence * 100))
    }

    private var ringColor: Color {
        if confidence >= 0.66 { return CicadaTheme.success }
        if confidence >= 0.33 { return CicadaTheme.warning }
        return CicadaTheme.danger
    }
}

/// Who wrote the claim, with the face the contributors strip gives them
/// (G118 slice 2, §4.6): `ContributorAvatar` at 14 pt beside the display
/// name — a provider's real mark, "You", or Cicada's own bookworm — instead
/// of the raw model id as text. A long model id is its own honest name
/// (`ContributorIdentity.displayName`), so it is elided, never replaced, and
/// the full id is on hover.
struct AuthorPill: View {
    let author: String
    let kind: String
    let provider: String?

    init(_ author: String, kind: String? = nil, provider: String? = nil) {
        self.author = author
        self.kind = ContributorIdentity.kind(author: author, serverKind: kind)
        self.provider = provider
    }

    private var name: String { ContributorIdentity.displayName(author: author, kind: kind) }

    var body: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            ContributorAvatar(author: author, kind: kind, provider: provider, size: CicadaTheme.scaled(14))
            Text(name)
                .font(CicadaTheme.font(size: 10, weight: .regular))
                .lineLimit(1)
                .truncationMode(.middle)
        }
        .foregroundStyle(CicadaTheme.textSecondary)
        .padding(.leading, 2)
        .padding(.trailing, 6)
        .padding(.vertical, 1)
        .background(CicadaTheme.surfaceHover.opacity(0.6))
        .clipShape(Capsule())
        .help(author)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Written by \(name)")
    }
}

// MARK: - Wikilink rendering helper (shared with the claim layer)

/// Parse `[[Wikilinks]]` / `[[id|Alias]]` into an `AttributedString` where
/// the link text is highlighted in the accent color AND carries a real
/// `cicada://entity/<ref>` link attribute — a `Text` showing this is tappable
/// wherever a `.wikilinkNavigation` handler is ambient (see MarkdownBody.swift),
/// exactly like any other wikilink in the app. The URL is minted by
/// `MarkdownBody.entityLink(for:)` (the ref verbatim, resolved to a real id
/// at click time) rather than re-deriving its own convention, so a claim's
/// wikilink and an entity body's wikilink for the same name can never resolve
/// to two different ids.
/// Compiled once: every belief row renders through `renderWikilinks`, and an owner-sized page has thousands.
private let wikilinkPattern = try? NSRegularExpression(pattern: "\\[\\[([^\\[\\]|]+)(?:\\|([^\\[\\]]+))?\\]\\]")

func renderWikilinks(_ text: String, links: PageLinkIndex? = nil) -> AttributedString {
    // Emphasis marks and code ticks are markup, not words (2026-11-23); a link reads as the page's own name when the
    // caller has the graph (`PageLineText`, `Store.links`), else as the words it was written under.
    let spoken = DayWords.inText(text)
    let text = spoken.contains(where: { "*_`".contains($0) })
        ? ExcerptText.stripMarkup(spoken, keepLines: false, lines: false, underscores: true).text : spoken
    var result = AttributedString()
    guard let regex = wikilinkPattern else {
        var plain = AttributedString(text)
        plain.foregroundColor = CicadaTheme.textPrimary
        return plain
    }
    let nsText = text as NSString
    var lastEnd = 0
    let matches = regex.matches(in: text, range: NSRange(location: 0, length: nsText.length))
    for match in matches {
        let beforeRange = NSRange(location: lastEnd, length: match.range.location - lastEnd)
        if beforeRange.length > 0 {
            result.append(AttributedString(nsText.substring(with: beforeRange)))
        }
        let name = nsText.substring(with: match.range(at: 1)).trimmingCharacters(in: .whitespaces)
        let alias = match.range(at: 2).location != NSNotFound
            ? nsText.substring(with: match.range(at: 2)).trimmingCharacters(in: .whitespaces)
            : nil
        var link = AttributedString(links.map { $0.resolve(name)?.name ?? alias ?? PageLine.humanised(name) } ?? alias ?? name)
        link.foregroundColor = CicadaTheme.accent
        link.font = CicadaTheme.bodyFont.weight(.medium)
        link.underlineStyle = .single
        link.link = URL(string: MarkdownBody.entityLink(for: name))
        result.append(link)
        lastEnd = match.range.location + match.range.length
    }
    if lastEnd < nsText.length {
        result.append(AttributedString(nsText.substring(from: lastEnd)))
    }
    return result
}

// MARK: - Wrapping flow layout for the provenance footer

/// A simple wrapping horizontal layout so a claim's provenance pills wrap to the
/// next line instead of clipping on a narrow card. (Local copy so ClaimChip has
/// no cross-file dependency on EntityDetailCard's private FlowLayout.)
struct ClaimFooterFlow: Layout {
    var spacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        FlowRows.layout(subviews, maxWidth: proposal.width ?? .infinity, spacing: spacing).size
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        FlowRows.place(subviews, in: bounds, spacing: spacing)
    }
}
