import SwiftUI
import CicadaUI

/// "What Cicada decided" (G118 slice 4): inside "Where this comes from", beside "Who wrote it", one row per thing Sleep
/// decided on this page on its own (closed a belief, archived the page, joined another page into it, folded a repeated
/// line), with the deciding model's own why, and who decided and when.
///
/// The why is Cicada's reasoning, never the person's words: the label's note says so once, and the why is set in meta
/// type, never the quote face (DR-18). Read from the overview the card already holds (`decisions`, `page-sources-3`):
/// no request of its own. A page Sleep never decided anything about, or an older backend, draws nothing (DR-81).
/// Quiet by design: section label (DR-20/DR-47), the decider's picture (DR-52/DR-77), meta type, the first five with
/// "Show all" (DR-81), no card of its own (DR-37).
struct WhatCicadaDecidedSection: View {
    let decisions: [PageDecision]

    @State private var showAll = false
    @Environment(Store.self) private var store: Store?

    var body: some View {
        let shown = showAll ? decisions : Array(decisions.prefix(PageDecisionWords.visible))
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                SectionLabel(Copy.PageSources.decidedLabel)
                Text(Copy.PageSources.decidedNote)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                ForEach(Array(shown.enumerated()), id: \.offset) { _, d in row(d) }
            }
            if decisions.count > PageDecisionWords.visible {
                TextButton(title: showAll ? Copy.Inbox.showFewer : Copy.Inbox.showAll(decisions.count)) {
                    showAll.toggle()
                }
                .padding(.leading, -CicadaTheme.scaled(10))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .help(Copy.PageSources.decidedHelp)
    }

    private func row(_ d: PageDecision) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(3)) {
            Text(renderWikilinks(PageDecisionWords.title(d), links: store.links))
                .font(CicadaTheme.rowFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
            Text(renderWikilinks(PageDecisionWords.why(d), links: store.links))
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .lineLimit(4)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: CicadaTheme.spacingSM) {
                ContributorAvatar(author: d.isRule ? ContributorIdentity.systemAuthor : d.by,
                                  kind: PageDecisionWords.avatarKind(d), provider: nil, size: CicadaTheme.scaled(12))
                Text(PageDecisionWords.detail(d))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Spacer(minLength: 0)
            }
            .padding(.top, CicadaTheme.scaled(1))
        }
        .accessibilityElement(children: .combine)
    }
}
