import SwiftUI
import CicadaUI

/// What a hub node's page holds (owner 2026-12-04: hub nodes said "Couldn't read this page."). A hub is no entity
/// page, so it is never asked of `GET /entities/{id}`: its page is drawn from the graph the app already holds, the hub
/// node and its `member of` links, and so it can never fail to open. The server keeps a hub off the graph when none of
/// its members is a node (`graph_builder`), so a hub that is drawn always has pages to list. Pure: `HubCardTests`.
struct HubPage: Equatable {
    let id: String
    let name: String
    /// Every page the hub gathers, past the members the graph links (the hub tier keeps the most confident only).
    let count: Int
    /// The linked members that are nodes here, most confident first, then by name.
    let memberIds: [String]

    static func of(_ hubId: String, nodes: [GraphNode], edges: [GraphEdge]) -> HubPage? {
        guard let hub = nodes.first(where: { $0.id == hubId && $0.isHub }) else { return nil }
        let index = Dictionary(nodes.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        var seen = Set<String>()
        let members = edges
            .filter { $0.source == hubId && $0.label == "member of" }
            .compactMap { index[$0.target] }
            .filter { !$0.isHub && !$0.isFacet && seen.insert($0.id).inserted }
            .sorted { ($0.confidence, $1.name.lowercased()) > ($1.confidence, $0.name.lowercased()) }
        return HubPage(id: hub.id, name: hub.name, count: max(hub.memberCount, members.count), memberIds: members.map(\.id))
    }

    /// "58 pages", or "150 of 459 pages, most confident first" when the hub lists only its most confident.
    var countLine: String { Copy.Graph.hubCount(shown: memberIds.count, total: count) }
}

/// A hub's page in the Graph's detail column: its name, how many pages it gathers (said once), then each page as the
/// Clusters list's own row (DR-34 one height, DR-48 hover fill, a real picture or nothing). A row opens that page with
/// Back to the hub. No status, no confidence and no tabs: a hub is a gathering Sleep derives, never a belief. Both
/// appearances are first-class (DR-71); nothing here animates (DR-60).
struct HubCard: View {
    let page: HubPage
    let onClose: () -> Void
    var onEscape: (() -> Void)? = nil

    @Environment(GraphViewModel.self) private var graphVM
    @Environment(Store.self) private var store

    private var rows: [Entity] {
        let byId = Dictionary(graphVM.entities.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        return page.memberIds.compactMap { byId[$0] }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            ScrollView {
                let shown = rows
                let reservesPicture = EntityPictureLayout.anyDrawn(shown, store: store)
                LazyVStack(alignment: .leading, spacing: 0) {
                    ForEach(shown, id: \.id) { entity in
                        ClusterRow(entity: entity, showsType: false, style: .titles, selected: false,
                                   reservesPicture: reservesPicture) {
                            graphVM.pushEntity(id: entity.id)
                        }
                    }
                }
                .padding(.leading, CicadaTheme.scaled(EntityCardStyle.column.inset - 10))
                .padding(.trailing, CicadaTheme.scaled(10))
                .padding(.top, CicadaTheme.spacingMD)
                .padding(.bottom, CicadaTheme.scaled(72))
                .accessibilityIdentifier("hub-card-rows")
            }
            .fadedTopEdge()
        }
        .frame(maxHeight: .infinity)
        .background(CicadaTheme.bgBase)
        .columnEdge()
        .focusable()
        .focusEffectDisabled()
        .onExitCommand { onEscape?() }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: CicadaTheme.spacingSM) {
                if graphVM.canGoBack {
                    TextButton(title: Copy.Graph.backTo(graphVM.backTargetName)) { graphVM.goBackEntity() }
                        .keyboardShortcut("[", modifiers: .command)
                        .lineLimit(1)
                        .padding(.leading, -CicadaTheme.scaled(10))
                }
                Spacer(minLength: 0)
                IconButton(systemName: "xmark", help: Copy.Graph.closeHelp(page.name), action: onClose)
            }
            .frame(minHeight: CicadaTheme.scaled(28))
            Text(page.name)
                .font(CicadaTheme.displayFont(size: 22))
                .tracking(CicadaTheme.displayTracking(size: 22))
                .foregroundStyle(CicadaTheme.textPrimary)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, CicadaTheme.spacingSM)
                .accessibilityIdentifier("hub-card-title")
            Text(page.countLine)
                .font(CicadaTheme.metaFont)
                .monospacedDigit()
                .foregroundStyle(CicadaTheme.textTertiary)
                .padding(.top, CicadaTheme.scaled(6))
                .accessibilityIdentifier("hub-card-count")
        }
        .padding(.top, CicadaTheme.scaled(14))
        .padding(.leading, CicadaTheme.scaled(EntityCardStyle.column.inset))
        .padding(.trailing, CicadaTheme.scaled(20))
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
