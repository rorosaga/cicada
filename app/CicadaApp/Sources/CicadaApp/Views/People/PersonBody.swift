import SwiftUI
import CicadaUI

/// R-PE18 — "· Written by [mark] Claude Code · Opus 5.5 · high effort · Sep 24", after the evidence chip.
struct SignedLineView: View {
    let claim: Claim

    var body: some View {
        if let who = SignedLine.who(claim) {
            HStack(spacing: CicadaTheme.scaled(4)) {
                Text(Copy.People.dot)
                Text(Copy.People.writtenByPrefix)
                switch SignedLine.mark(claim) {
                case .origin(let origin): OriginMark(origin: origin, size: CicadaTheme.scaled(12))
                case .logo(let name): LogoImage(name: name, size: CicadaTheme.scaled(12))
                case .bare: EmptyView()
                }
                Text([who, SignedLine.day(claim)].compactMap { $0 }.joined(separator: " · "))
            }
            .font(CicadaTheme.metaFont)
            .foregroundStyle(CicadaTheme.textTertiary)
            .lineLimit(1)
            .help(BeliefWords.help(claim))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(SignedLine.text(claim) ?? who)
        }
    }
}

/// F-12 — "What Cicada believes · N, newest first": four signed rows, then "Show N more" a page at a time. The rows
/// arrive ordered (`ClaimDigest.newestFirst`), so a render never re-sorts thousands of beliefs; and "more" reveals
/// `BeliefPaging.step` rows, never all of an owner-sized page at once (~2.7 ms a row to lay out in a debug build).
struct PersonBeliefsSection: View {
    let ordered: [Claim]
    /// False inside the card's "What Cicada believes" disclosure: it names the section, this says the order (DR-38).
    var showsLabel = true
    var onOpenTimeline: (Claim) -> Void = { _ in }
    /// Owner 2026-10-14 — the source a belief can be checked at, and opening it in "Where this comes from".
    var lookUp: (Claim) -> PageSource? = { _ in nil }
    var onLookUp: ((PageSource) -> Void)? = nil
    @State private var shown = PersonBeliefs.collapsed

    var body: some View {
        if !ordered.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                HStack {
                    if showsLabel {
                        SectionLabel(Copy.People.believes(ordered.count))
                        Spacer(minLength: 0)
                    }
                    Text(Copy.People.newestFirst).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                }
                LazyVStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    ForEach(ordered.prefix(shown)) { claim in
                        BeliefRow(claim: claim, onOpenTimeline: { onOpenTimeline(claim) }, signed: true,
                                  lookUp: lookUp(claim), onLookUp: onLookUp)
                    }
                }
                .padding(.horizontal, -CicadaTheme.scaled(10))
                if let more = BeliefPaging.more(shown: shown, total: ordered.count) {
                    TextButton(title: Copy.People.showMore(more)) {
                        Instant.run { shown = BeliefPaging.next(shown: shown, total: ordered.count) }
                    }
                    .padding(.leading, -CicadaTheme.scaled(10))
                }
            }
        }
    }
}

/// F-12 / R-PE17 — "How you know <name>" ("What you're connected to" on the owner's own page): the person's picture at
/// the centre, up to six neighbours around it on neutral wells with hue rings, each a button into its card; one plain
/// sentence and "Show on the graph ›" under it.
struct PersonMapSection: View {
    let personId: String
    let name: String
    var isOwner = false
    /// False inside the card's connections disclosure, which already names the map (DR-38).
    var showsLabel = true
    let navigate: (String) -> Void
    let showOnGraph: () -> Void

    @Environment(GraphViewModel.self) private var graphVM

    var body: some View {
        let map = graphVM.personMap(personId)
        if !map.nodes.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                if showsLabel {
                    SectionLabel(PersonMapLayout.title(name: name, isOwner: isOwner))
                }
                GeometryReader { geo in
                    ZStack {
                        Canvas { context, size in
                            let centre = CGPoint(x: size.width / 2, y: size.height / 2)
                            for node in map.nodes {
                                var path = Path()
                                path.move(to: centre)
                                path.addLine(to: CGPoint(x: node.x * size.width, y: node.y * size.height))
                                context.stroke(path, with: .color(CicadaTheme.ring(.strong)), lineWidth: 1)
                            }
                        }
                        EntityPicture(id: personId, name: name, type: .person, size: 44)
                            .position(x: geo.size.width / 2, y: geo.size.height / 2)
                        ForEach(map.nodes) { node in
                            Button { navigate(node.id) } label: {
                                VStack(spacing: CicadaTheme.scaled(2)) {
                                    Circle()
                                        .strokeBorder(CicadaTheme.entityColor(for: node.type), lineWidth: CicadaTheme.scaled(1.5))
                                        .background(Circle().fill(CicadaTheme.bgFocus))
                                        .frame(width: CicadaTheme.scaled(10), height: CicadaTheme.scaled(10))
                                    Text(node.isOwner ? Copy.you : node.name)
                                        .font(CicadaTheme.captionFont)
                                        .foregroundStyle(CicadaTheme.textSecondary)
                                    Text(node.label)
                                        .font(CicadaTheme.captionFont)
                                        .foregroundStyle(CicadaTheme.textTertiary)
                                }
                                .lineLimit(1)
                                .frame(maxWidth: CicadaTheme.scaled(110))
                            }
                            .buttonStyle(.cicadaPlain)
                            .help(Copy.People.openHelp(node.name))
                            .position(x: node.x * geo.size.width, y: node.y * geo.size.height)
                        }
                    }
                }
                .frame(height: CicadaTheme.scaled(200))
                .background(CicadaTheme.shape(CicadaTheme.cornerRadius).fill(CicadaTheme.bgOption))
                .ringed(.resting, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
                HStack(spacing: CicadaTheme.scaled(4)) {
                    Text(Copy.People.connected(map.total))
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                    InlineLink(title: Copy.People.showOnGraph, action: showOnGraph)
                }
            }
        }
    }
}
