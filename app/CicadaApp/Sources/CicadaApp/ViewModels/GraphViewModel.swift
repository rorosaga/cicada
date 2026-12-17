import Foundation
import Observation
import OSLog
import SwiftUI
import CicadaUI

private let graphLog = Logger(subsystem: "com.cicada.app", category: "graph-push")

enum ZoomAction {
    case zoomIn, out, reset, fit
    /// The open list bubble's × (owner 2026-11-25): back to the view it was opened from; `Now` for Esc, never animated.
    case closeBubble, closeBubbleNow
}

/// Thin projection over `Store.graph` (§5.5). Nodes/edges/rosters are synced
/// from the store's snapshot rather than fetched independently — `loadGraph()`
/// just asks the Store to refresh; the actual data always comes from
/// `store.graph.value`, so a tab switch that recreates this VM's view renders
/// from whatever the Store already has in memory, instantly.
@Observable
@MainActor
final class GraphViewModel {
    private let store: Store

    /// Keyed on `store.graph.loadedAt` so a re-render doesn't re-map every
    /// node into an `Entity` stub on every access. `syncFromStore()` is the
    /// only place these are written.
    private(set) var entities: [Entity] = []
    private(set) var nodes: [GraphNode] = []
    private(set) var edges: [GraphEdge] = []
    /// Owner 2026-11-25: the lists drawn as one bubble each, and the bubble each folded page sits in (for Clusters and
    /// Home to group by the same answer). Written only by `syncFromStore`.
    private(set) var bubbles: [GraphBubble] = []
    private(set) var bubbleOf: [String: String] = [:]
    /// The bubbles' source marks as data URLs (`GraphMarks`), sent to graph.js with the bubbles.
    @ObservationIgnored private var markURLs: [String: String] = [:]
    /// Per-snapshot lookups the entity card reads on every render, rebuilt only when `syncFromStore` replaces
    /// `nodes`/`edges`: a person card scanned 2,000 nodes and 5,000 edges per render for its map, its projects and
    /// each fact's type (`OwnerScaleBenchTests`).
    @ObservationIgnored private var nodeIndex: [String: GraphNode] = [:]
    @ObservationIgnored private var personMaps: [String: PersonMap] = [:]
    @ObservationIgnored private var personProjects: [String: [String]] = [:]
    /// Distinct observer wire-strings present in the graph (from `GET /graph`'s
    /// top-level `observers` roster). Drives the §3 observer filter bar.
    private(set) var observerRoster: [String] = []
    /// Distinct contexts present across nodes/edges. Drives the §2 context
    /// legend. Derived client-side from the loaded graph.
    private(set) var contextRoster: [String] = []
    /// The whose-beliefs tab that is on (`nil` = All). It lived in the retired `ObserverFilterBar`'s own
    /// `@State`, which a rebuilt view forgot while the filter kept dimming (R-DG3).
    private(set) var observerSelection: String?
    private var lastSyncedLoadedAt: Date?
    /// ROR-135 — the hover card's state: which node's card is up, and the warm-up of the pictures it draws.
    let hover = GraphHoverModel()

    /// The pages whose picture the hover card may draw, busiest first, for `GraphHoverModel.warm`: one the picture
    /// precedence resolved to an image (initials and a missing picture draw from the name alone).
    func hoverWarmCandidates(limit: Int = 300) -> [(id: String, picture: EntityPictureRef)] {
        nodes.lazy.filter { !$0.isFacet && $0.pictureRef != nil && $0.pictureRef?.source != .initials }
            .sorted { $0.degree > $1.degree }.prefix(limit)
            .compactMap { node in store.picture(for: node.id, held: node.pictureRef).map { (node.id, $0) } }
    }
    var hoverBank: String { store.bank }

    /// True only when the graph has more than one distinct observer. A
    /// single-observer graph (e.g. everything asserted by `agent`) can't be
    /// meaningfully filtered — every segment would show the same slice — so
    /// the whose-beliefs tabs show only on this rather than just
    /// `observerRoster.isEmpty`.
    var hasObserverDiversity: Bool {
        observerRoster.count > 1
    }
    var selectedEntity: Entity?
    /// G260 S4 — which of the Graph page's own views shows under the `.graph` tab: Graph or Grid (Clusters is its
    /// own tab). Starts from the view last shown (`GraphPageMemory`); every reveal of a node lands on Graph.
    var pageView: GraphPageView = GraphPageMemory.initialPageView()
    /// The Graph view's find words (⌘F), kept here so they travel to Grid's find and back (`GraphPageNav`).
    var findText = ""
    /// Bug 3 / G108 — the entity card's "go deeper, then come back" trail for
    /// the graph tab's floating card. Pure logic lives in
    /// `EntityNavigationStack` (unit tested independently); this VM just
    /// owns one instance and keeps it in step with `selectedEntity`.
    private var navHistory = EntityNavigationStack<Entity>()
    /// Whether the entity card's Back control has somewhere to return to.
    var canGoBack: Bool { !navHistory.isEmpty }
    /// Name of the entity Back would return to — nil at the trail's root, so
    /// the card's Back label can say what it actually goes back TO.
    var backTargetName: String? { navHistory.backTarget?.name }
    var isGraphReady = false
    var zoomAction: ZoomAction?
    /// Owner 2026-11-25: the list bubble open on the canvas (graph.js says so), for the chip that names it.
    var openBubbleId: String?
    var openBubble: GraphBubble? { openBubbleId.flatMap { id in bubbles.first { $0.id == id } } }
    /// Sticky pan mode from the toolbar toggle; `GraphView.updateNSView` mirrors
    /// it into graph.js (`setPanToggle`). Holding Shift is the momentary twin.
    var panModeOn = false
    /// G123: a node id the web view should land on (zoom to its neighbourhood)
    /// on the next update; consumed by `GraphView.updateNSView`.
    var pendingReveal: String?
    /// DS-3a R-DG11 — the last canvas event the PAGE answers (Esc, a click on empty canvas), and a counter
    /// so two identical events in a row are two changes `onChange` sees.
    private(set) var canvasEvent: CanvasEvent?
    private(set) var canvasEventCount = 0

    func receive(_ event: CanvasEvent) {
        canvasEvent = event
        canvasEventCount &+= 1
    }
    var pendingFilterUpdate = false
    /// Flips true whenever a fresh graph snapshot lands (initial load, a
    /// Sleep cycle, an SSE-driven refresh) so `GraphView.updateNSView` knows
    /// to push `graphDataJSON` into the WKWebView. Set by `syncFromStore()`,
    /// which is called both explicitly from `loadGraph()` and reactively via
    /// an `withObservationTracking` loop registered in `init`, so a currently
    /// -mounted Graph tab picks up a store-driven refresh even if nothing
    /// local called `loadGraph()`.
    var pendingGraphUpdate = false
    /// The JSON string `GraphView.updateNSView` should hand to graph.js, built
    /// **off** the main actor by `prepareGraphPush` (§5.6). `updateNSView` only
    /// evaluates it — serialising a 1800-node graph on the main actor during a
    /// view update was the old hitch.
    var pendingPushJSON: String?
    /// Whether `pendingPushJSON` is a `updateGraphDelta` payload (`true`) or a
    /// full `updateGraph` payload (`false`).
    var pendingPushIsDelta = false
    var errorMessage: String?
    /// Base64 data URLs for the highest-degree nodes that have a logo, ready
    /// for `graph.js::setNodeLogos`. Consumed by `GraphView.updateNSView`.
    var pendingLogoPushJSON: String?
    @ObservationIgnored private let logos: LogoStore
    /// The nodes the last snapshot said have a mark: one that gains it since (Sleep cached it) is sent on its own.
    @ObservationIgnored private var markedNodes: Set<String> = []

    func clearPendingLogoPush() { pendingLogoPushJSON = nil }

    /// ROR-134: the nearest-pages JSON for `graph.js::setMeaningPairs`, waiting for `GraphView.updateNSView`.
    var pendingMeaningPushJSON: String?
    func clearPendingMeaningPush() { pendingMeaningPushJSON = nil }
    /// Turning the mode on reads the pairs first and only then flips the filter, so graph.js lays out once with them
    /// (the push is evaluated before the filter). A failed read leaves the mode off — nothing is shown half-done.
    func setByMeaning(_ on: Bool) async {
        guard on else { filter.byMeaning = false; return }
        guard let json = try? await APIClient.shared.fetchGraphMeaningJSON() else { return }
        pendingMeaningPushJSON = json
        filter.byMeaning = true
    }

    /// Fetch (from `LogoStore`'s memory/disk cache, or the API once) the marks
    /// for the busiest logo-bearing nodes and hand them to the canvas.
    ///
    /// Bounded by `limit` on purpose: pushing 1800 base64 PNGs through
    /// `evaluateJavaScript` would be tens of megabytes of string. Only runs
    /// while the toggle is on — with logos off, nothing is fetched at all.
    func pushVisibleLogos(limit: Int = 60) async {
        guard filter.showLogos else { return }
        let bank = store.bank
        let candidates = (store.graph.value?.nodes ?? [])
            .filter(\.hasLogo)
            .sorted { $0.degree > $1.degree }
            .prefix(limit)
        guard !candidates.isEmpty else { return }

        var payload: [String: String] = [:]
        for node in candidates {
            if let url = await logos.dataURL(entityId: node.id, bank: bank) {
                payload[node.id] = url
            }
        }
        guard !payload.isEmpty,
              let data = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: data, encoding: .utf8)
        else { return }
        pendingLogoPushJSON = json
    }

    /// The snapshot the webview was last told about — the `old` side of the
    /// next diff. `nil` until the first push, which is therefore always full.
    private var lastPushedSnapshot: GraphResponse?
    /// Latest snapshot waiting to be turned into a push payload.
    private var queuedSnapshot: GraphResponse?
    private var isPreparingPush = false
    /// Set when the next push must be a full replace regardless of history
    /// (first push, bank switch / blank branch).
    private var forceFullNextPush = true

    /// `store.graph.isEmpty && store.graph.isRefreshing` — true only while
    /// there is genuinely nothing to show yet.
    var isLoading: Bool { store.graph.isEmpty && store.graph.isRefreshing }

    /// Nothing to draw because the memory could not be read — not because it is empty (`Store.couldNotRead`).
    var couldNotRead: Bool { store.graph.isEmpty && store.couldNotRead(.graph) }

    /// The unread state's one action, when the backend itself is fine and only this read failed.
    func retryRead() { Task { await store.refresh([.graph]) } }
    var offersRetry: Bool { store.reach == .up }

    /// Shared filter state for the Graph and Topics tabs. Any mutation pushes
    /// `applyFilters` to graph.js on the next update pass — filtering happens
    /// in JS so node positions survive filter toggles.
    var filter = GraphFilter() {
        didSet { if filter != oldValue { pendingFilterUpdate = true } }
    }

    var filteredEntities: [Entity] {
        entities.filter { filter.matches($0) }
    }

    init(store: Store, logos: LogoStore = .shared) {
        self.store = store
        self.logos = logos
        syncFromStore()
        observeStore()
    }

    /// Registers a one-shot `withObservationTracking` on `store.graph.loadedAt`
    /// and re-registers itself after every fire, so this VM stays in sync with
    /// the Store for as long as it exists — not just while a view happens to
    /// call `loadGraph()`.
    private func observeStore() {
        withObservationTracking {
            _ = store.graph.loadedAt
        } onChange: { [weak self] in
            Task { @MainActor [weak self] in
                self?.syncFromStore()
                self?.observeStore()
            }
        }
    }

    /// Re-derive `nodes`/`edges`/rosters/`entities` from `store.graph.value`
    /// if the snapshot actually moved since the last sync. No-op on a 304 or
    /// an unrelated store refresh.
    private func syncFromStore() {
        guard store.graph.loadedAt != lastSyncedLoadedAt else { return }
        lastSyncedLoadedAt = store.graph.loadedAt
        guard let response = store.graph.value else {
            // The Store reset the graph snapshot to nil — this happens on a
            // bank switch (`Store.refresh` clears every domain before
            // re-hydrating the new bank). Without this branch the VM kept
            // rendering the *previous* bank's nodes/edges/rosters until the
            // new bank's `/graph` fetch landed, so switching banks looked
            // like nothing happened for a beat, or briefly showed a graph
            // that belongs to a different bank entirely.
            nodes = []
            edges = []
            bubbles = []
            bubbleOf = [:]
            openBubbleId = nil
            resetGraphMemos()
            markedNodes = []
            entities = []
            observerRoster = []
            contextRoster = []
            // A bank switch drops the lens with the roster it was chosen from.
            observerSelection = nil
            filter.observers = []
            selectedEntity = nil
            // ROR-134: the pairs belong to the bank they were read for.
            filter.byMeaning = false
            pendingMeaningPushJSON = nil
            // A bank switch invalidates any "go deeper" trail just as much
            // as the selection itself — the entities in it belong to a graph
            // that's no longer loaded.
            navHistory.reset()
            // A blank always goes over the full path: there is no meaningful
            // delta from "the previous bank's graph" to "nothing".
            forceFullNextPush = true
            lastPushedSnapshot = nil
            schedulePush(GraphResponse())
            return
        }

        nodes = response.nodes
        if !response.observers.isEmpty {
            observerRoster = response.observers
        } else {
            observerRoster = Array(Set(response.nodes.flatMap { $0.observers })).sorted()
        }
        // F1 R-FX3 — real contexts only; see `ClaimContext`.
        contextRoster = ClaimContext.roster(nodes: response.nodes, links: response.links)
        entities = response.nodes.map { node in
            // Stub entity: the full markdown body is loaded lazily via
            // `selectEntity`/`store.entity(_:)`. §5.7 — seed `markdownContent`
            // from the node's server-supplied `summary` so a detail card has
            // something real to render on the very first frame instead of an
            // empty body.
            Entity(
                id: node.id,
                name: node.name,
                type: node.type,
                status: node.status,
                confidence: node.confidence,
                created: "",
                lastReferenced: node.lastReferenced ?? "",
                decayRate: 0,
                sourceEpisodes: [],
                tags: node.tags,
                related: [],
                version: 0,
                markdownContent: node.summary ?? "",
                history: [],
                decayClass: node.decayClass,
                pictureURL: node.picture,
                pictureSource: node.pictureSource,
                quiet: node.quiet,
                qualifier: node.qualifier,
                displayName: node.displayName,
                mediaKind: node.mediaKind,
                origin: node.origin,
                mediaChannel: node.mediaChannel
            )
        }
        edges = response.links
        bubbles = response.bubbles
        bubbleOf = Dictionary(response.bubbles.flatMap { b in b.members.map { ($0, b.id) } },
                              uniquingKeysWith: { first, _ in first })
        markURLs = GraphMarks.dataURLs(for: response.bubbles.compactMap(\.mark))
        resetGraphMemos()
        schedulePush(response)
        sendNewLogos(response)
    }

    /// A mark that appears while the graph is open reaches the canvas without the switch being touched. A "no logo"
    /// answer remembered from before it existed is dropped first, or the store would never ask again.
    private func sendNewLogos(_ response: GraphResponse) {
        let marked = Set(response.nodes.filter(\.hasLogo).map(\.id))
        let gained = marked.subtracting(markedNodes)
        markedNodes = marked
        guard !gained.isEmpty else { return }
        let bank = store.bank
        Task { @MainActor [weak self, logos] in
            await logos.forgetMisses(gained, bank: bank)
            await self?.pushVisibleLogos()
        }
    }

    private func resetGraphMemos() {
        nodeIndex = Dictionary(nodes.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        personMaps = [:]
        personProjects = [:]
    }

    /// The page of hub `id`, drawn from this snapshot; nil for any other node (owner 2026-12-04).
    func hubPage(_ id: String) -> HubPage? {
        guard node(id)?.isHub == true else { return nil }
        return HubPage.of(id, nodes: nodes, edges: edges)
    }

    /// A node by id, from the snapshot's index. Reads `nodes` so a view that asks re-renders when it changes.
    func node(_ id: String) -> GraphNode? {
        _ = nodes
        return nodeIndex[id]
    }

    /// `PersonMapLayout.make` for this snapshot, computed once per person.
    func personMap(_ personId: String) -> PersonMap {
        _ = nodes
        _ = edges
        if let hit = personMaps[personId] { return hit }
        let map = PersonMapLayout.make(personId: personId, nodes: nodes, edges: edges)
        personMaps[personId] = map
        return map
    }

    /// `PersonMapLayout.projects` for this snapshot, computed once per person.
    func personProjectIds(_ personId: String) -> [String] {
        _ = nodes
        _ = edges
        if let hit = personProjects[personId] { return hit }
        let ids = PersonMapLayout.projects(personId: personId, nodes: nodes, edges: edges)
        personProjects[personId] = ids
        return ids
    }

    // MARK: - Push preparation (§5.6)

    /// Queue a snapshot for the webview. The diff + `JSONSerialization` happen
    /// in a detached task; only the resulting string comes back to the main
    /// actor, where `GraphView.updateNSView` picks it up.
    ///
    /// Internal rather than private so `GraphPushTests` can drive the push
    /// pipeline without a webview.
    func schedulePush(_ snapshot: GraphResponse) {
        queuedSnapshot = snapshot
        prepareGraphPush()
    }

    private func prepareGraphPush() {
        guard !isPreparingPush, let next = queuedSnapshot else { return }
        queuedSnapshot = nil
        isPreparingPush = true

        // Fall back to a full push when we can't trust the delta chain:
        // the first push, a bank switch/blank, or a still-unconsumed payload
        // (whose changes would otherwise be dropped by overwriting it with a
        // delta computed against a snapshot the webview never saw).
        let old = (forceFullNextPush || pendingPushJSON != nil) ? nil : lastPushedSnapshot
        forceFullNextPush = false
        lastPushedSnapshot = next
        // The push *after* a blank is always full too: a delta whose `old` is
        // the empty snapshot is all-`added`, and a payload with no `nodes` key
        // can't be replayed as a full update by graph.js. This is the bank
        // switch path (blank, then the new bank's first snapshot).
        if next.nodes.isEmpty { forceFullNextPush = true }

        let marks = markURLs
        Task.detached(priority: .userInitiated) { [weak self] in
            let delta = GraphDiff.diff(old: old, new: next)
            let json = GraphViewModel.encode(delta, marks: marks)
            let summary = delta.isFull
                ? "FULL nodes=\(delta.added.count) links=\(delta.links?.count ?? 0)"
                : "DELTA added=\(delta.added.count) updated=\(delta.updated.count) removed=\(delta.removed.count) links=\(delta.links.map { String($0.count) } ?? "unchanged")"
            graphLog.info("graph push: \(summary, privacy: .public)")
            await self?.applyPreparedPush(
                json: json, isDelta: !delta.isFull, isEmpty: delta.isEmpty,
                isFull: delta.isFull, updatedIDs: delta.updated.map(\.id)
            )
        }
    }

    private func applyPreparedPush(
        json: String, isDelta: Bool, isEmpty: Bool, isFull: Bool = false, updatedIDs: [String] = []
    ) {
        isPreparingPush = false
        // A node the server re-hashed is a node whose entity page changed, so
        // the memoised full body in the Store is stale. A full push means the
        // whole snapshot was replaced (first load, bank switch) — drop the lot.
        if isFull {
            store.invalidateAllEntities()
        } else {
            for id in updatedIDs { store.invalidateEntity(id) }
        }
        if !isEmpty {
            pendingPushJSON = json
            pendingPushIsDelta = isDelta
            pendingGraphUpdate = true
        }
        // Drain anything that arrived while we were serialising.
        prepareGraphPush()
    }

    /// Consumed by `GraphView.updateNSView` once the payload has been handed
    /// to graph.js.
    func clearPendingPush() {
        pendingPushJSON = nil
        pendingPushIsDelta = false
        pendingGraphUpdate = false
    }

    /// Serialise a delta (or a full snapshot) into the payload graph.js wants.
    /// `nonisolated static` so it can run off the main actor.
    nonisolated static func encode(_ delta: GraphDelta, marks: [String: String] = [:]) -> String {
        let fallback = "{\"nodes\":[],\"links\":[]}"
        var data: [String: Any]
        if delta.isFull {
            data = [
                "nodes": delta.added.map(nodeDict),
                "links": (delta.links ?? []).map(linkDict),
                "bubbles": (delta.bubbles ?? []).map(bubbleDict),
            ]
        } else {
            data = [
                "added": delta.added.map(nodeDict),
                "updated": delta.updated.map(nodeDict),
                "removed": delta.removed,
                "isFull": false,
            ]
            if let links = delta.links { data["links"] = links.map(linkDict) }
            if let bubbles = delta.bubbles { data["bubbles"] = bubbles.map(bubbleDict) }
        }
        // The bubbles' source marks travel with the bubbles (only a few dozen small PNGs, and only when they change).
        if delta.bubbles?.isEmpty == false {
            let wanted = Set(delta.bubbles?.compactMap(\.mark) ?? [])
            let sent = marks.filter { wanted.contains($0.key) }
            if !sent.isEmpty { data["marks"] = sent }
        }
        guard let jsonData = try? JSONSerialization.data(withJSONObject: data),
              let jsonString = String(data: jsonData, encoding: .utf8)
        else { return fallback }
        return jsonString
    }

    /// Single node→dict encoder shared by the full and delta payloads, so a
    /// node can never arrive at graph.js with a different shape depending on
    /// which path pushed it.
    nonisolated static func nodeDict(_ node: GraphNode) -> [String: Any] {
        var d: [String: Any] = [
            "id": node.id,
            "name": node.name,
            "type": node.type == .unknown ? "unknown" : node.type.rawValue,
            "status": node.status.rawValue,
            "confidence": node.confidence,
            "tags": node.tags,
            "degree": node.degree,
            "isHub": node.isHub,
            "hasPending": node.hasPending,
            "memberCount": node.memberCount,
        ]
        if let hubId = node.hubId { d["hubId"] = hubId }
        // Claim-layer fields (§2b/§2c): only attach when populated so the
        // payload stays lean for plain entity nodes.
        if !node.observers.isEmpty { d["observers"] = node.observers }
        if !node.contexts.isEmpty { d["contexts"] = node.contexts }
        if node.isFacet {
            d["isFacet"] = true
            if let parentId = node.parentId { d["parentId"] = parentId }
        }
        if let context = node.context { d["context"] = context }
        if node.hasLogo { d["hasLogo"] = true }
        // Owner ruling 2026-10-20: an imported page not mentioned yet — graph.js dims it and rings it (`drawQuiet`).
        if node.quiet { d["quiet"] = true }
        return d
    }

    /// A bubble for graph.js (owner 2026-11-25): what it draws closed (name, mark, count) and what it lays out open.
    nonisolated static func bubbleDict(_ bubble: GraphBubble) -> [String: Any] {
        var d: [String: Any] = [
            "id": bubble.id,
            "name": bubble.name,
            "kindNoun": bubble.kindNoun,
            "count": bubble.count,
            "members": bubble.members,
            "folders": bubble.folders.map { ["key": $0.key, "name": $0.name, "members": $0.members] as [String: Any] },
            "outside": bubble.outside,
        ]
        if let mark = bubble.mark { d["mark"] = mark }
        if let pageId = bubble.pageId { d["pageId"] = pageId }
        return d
    }

    nonisolated static func linkDict(_ edge: GraphEdge) -> [String: Any] {
        var d: [String: Any] = [
            "source": edge.source,
            "target": edge.target,
            "label": edge.label,
        ]
        if let context = edge.context { d["context"] = context }
        if let claimId = edge.claimId { d["claimId"] = claimId }
        return d
    }

    func toggleType(_ type: EntityType) {
        filter.toggleType(type)
    }

    func toggleContext(_ context: String) {
        filter.toggleContext(context)
    }

    /// Segmented observer selection (§3a). `nil` clears the filter (All); a
    /// wire-string selects exactly that observer; "external" selects every
    /// `external:*` observer in the roster. Non-matching nodes are dimmed (not
    /// deleted) by graph.js via the same focus-alpha mechanism.
    func setObserver(_ wire: String?) {
        observerSelection = wire
        guard let wire else { filter.observers = []; return }
        if wire == "external" {
            filter.observers = Set(observerRoster.filter { $0.hasPrefix("external:") })
        } else if wire == "__owner__" {
            // G117 R2 — mirrors the "external" branch immediately above: the
            // roster scan is the same not-agent/not-external rule
            // Observer.init now applies, kept in sync deliberately (both
            // read the SAME three-keyword protocol) so the "You" segment
            // selects every observer the backend resolved as the owner,
            // whatever slug that turned out to be.
            filter.observers = Set(observerRoster.filter { $0 != "agent" && !$0.hasPrefix("external:") })
        } else {
            filter.observers = [wire]
        }
    }

    /// JSON string for graph.js `applyFilters`.
    var filterJSON: String {
        guard let data = try? JSONSerialization.data(withJSONObject: filter.jsPayload),
              let json = String(data: data, encoding: .utf8)
        else { return "{}" }
        return json
    }

    /// Full unfiltered payload for graph.js `updateGraph` — includes the v2
    /// encoding fields (degree, isHub, hasPending, memberCount, hubId, tags).
    /// Kept for the Coordinator's one-shot initial push (which happens when
    /// graph.js signals `graphReady`, possibly before any prepared payload
    /// exists). Routed through the same encoders as the delta path.
    var graphDataJSON: String {
        GraphViewModel.encode(
            GraphDelta(added: nodes, updated: [], removed: [], links: edges, isFull: true, bubbles: bubbles),
            marks: markURLs
        )
    }

    /// A FRESH pick from OUTSIDE the card — a graph node click, a search/Ask
    /// jump, an Activity entity chip. Resets the "go deeper" trail: a
    /// stale multi-level history from an old exploration is worse than none.
    func selectEntity(id: String) {
        navHistory.reset()
        applySelection(id: id)
    }

    /// G123: zoom the graph to a node's neighbourhood and open its card.
    /// Every navigation that arrives from outside the canvas goes through here
    /// — the search field's ⏎, an Ask answer's citation, an entity chip on a
    /// source page — so they all land on the node instead of opening a card
    /// while the viewport stays wherever it was left. A click on the canvas
    /// itself does not: you are already looking at the node you hit.
    func revealEntity(id: String) {
        pageView = .graph   // G260 S4: a node is shown on the Graph view, whichever view was showing
        pendingReveal = id
        selectEntity(id: id)
    }

    /// A typeahead row: the node and the scalar runs to bold in its name.
    struct SearchHit {
        let node: GraphNode
        let ranges: [[Int]]
    }

    /// G123 through `QuickMatch` (G136 S5): the name, then tags — the
    /// palette's ranker, so the two never order one name differently. Over
    /// the graph snapshot already in memory — no request per keystroke.
    func searchHits(_ query: String, limit: Int = 8) -> [SearchHit] {
        QuickMatch.rank(nodes, query: query, limit: limit, fields: Self.searchFields,
                        tieBreak: { Double($0.degree) }, name: { $0.name.lowercased() })
            .map { SearchHit(node: $0.item, ranges: $0.match.ranges(inField: 0)) }
    }

    nonisolated static func searchFields(_ node: GraphNode) -> [QuickMatch.Field] {
        [QuickMatch.Field(node.name, weight: QuickMatch.Weight.name)]
            + node.aliases.map { QuickMatch.Field($0, weight: QuickMatch.Weight.alias) }
            + node.tags.map { QuickMatch.Field($0, weight: QuickMatch.Weight.keyword) }
    }

    func searchMatches(_ query: String, limit: Int = 8) -> [GraphNode] {
        searchHits(query, limit: limit).map(\.node)
    }

    @ObservationIgnored private var clusterSearchCache: (stamp: Date?, count: Int, index: ClusterSearchIndex)?

    /// Clusters' index (G136 S5): folded once per graph snapshot, on the first
    /// keystroke after it changed — never per keystroke, and never for a
    /// snapshot nobody searches. `entities` and `lastSyncedLoadedAt` move
    /// together in `syncFromStore`, so the pair is the snapshot's identity.
    func clusterSearchIndex() -> ClusterSearchIndex {
        if let cache = clusterSearchCache, cache.stamp == lastSyncedLoadedAt, cache.count == entities.count {
            return cache.index
        }
        let index = ClusterSearchIndex(entities)
        clusterSearchCache = (lastSyncedLoadedAt, entities.count, index)
        return index
    }

    /// G123's ranking, now `QuickMatch`'s (G136 R-SU4): the palette and this
    /// typeahead can never order one name differently. `GraphSearchRankTests`
    /// pins the behaviour it had before.
    nonisolated static func rankNames(_ items: [(id: String, name: String, degree: Int)], query: String, limit: Int = 8) -> [String] {
        QuickMatch.rank(items, query: query, limit: limit,
                        fields: { [QuickMatch.Field($0.name, weight: QuickMatch.Weight.name)] },
                        tieBreak: { Double($0.degree) },
                        name: { $0.name.lowercased() }).map { $0.item.id }
    }

    /// Navigate DEEPER from within an already-open card — a wikilink tap, a
    /// transclusion click, a claim citation (routed here via
    /// `EntityDetailCard.navigate(to:)`). Remembers the entity being left so
    /// `goBackEntity()` can return to it, to arbitrary depth.
    ///
    /// History is committed only once a destination is ACCEPTED: a graph
    /// stub on the spot (the responsive path), any other id only when its
    /// full body actually arrives. A wikilink to an id the bank doesn't have
    /// used to push history first and fail the fetch second — a Back control
    /// pointing at the card the user never left (PR #29 round 2).
    func pushEntity(id: String) {
        if entities.contains(where: { $0.id == id }) {
            navHistory.push(leaving: selectedEntity)
            applySelection(id: id)
            return
        }
        let origin = selectedEntity
        Task {
            guard let fullEntity = await store.entity(id) else { return }
            // The user moved on (a node click, Back, a tab switch) while the
            // fetch was in flight — a late arrival must not yank them away.
            guard selectedEntity?.id == origin?.id else { return }
            navHistory.push(leaving: origin)
            selectedEntity = fullEntity
        }
    }

    /// Return to the entity that was open before the last `pushEntity` call.
    /// No-op at the trail's root (no Back control is shown there anyway).
    func goBackEntity() {
        guard let previous = navHistory.pop() else { return }
        selectedEntity = previous
    }

    /// Set a placeholder immediately for responsive UI, then fetch full
    /// entity data from the Store's memoised entity cache. No manual
    /// main-actor hop needed — the whole VM is already @MainActor.
    private func applySelection(id: String) {
        let id = ClaimContext.cardTarget(for: id, in: nodes)
        // Speed 2026-12-04: a page read before draws whole at once (the Store's copy), never the stub's "Reading the
        // page…"; the read below still runs and swaps in what changed since.
        let node = entities.first(where: { $0.id == id })
        if let seen = store.peekEntity(id) {
            selectedEntity = Self.keepingNodeMarks(seen, node: node)
        } else if let node {
            selectedEntity = node
        }
        // A hub's page is drawn from the graph (`HubPage`), never read from `/entities` (it has no page there).
        if self.node(id)?.isHub == true { return }
        Task {
            await loadFullEntity(id: id)
        }
    }

    func clearSelection() {
        selectedEntity = nil
        navHistory.reset()
    }

    /// Drop the "go deeper" trail without touching the current selection —
    /// called on a tab switch (bug 3 / G108). The card the user last had
    /// open, if any, is left exactly as they saw it; only the stale
    /// click-through history behind it is cleared.
    func resetNavigationHistory() {
        navHistory.reset()
    }

    /// Ask the Store to refresh the graph domain. `syncFromStore()` picks up
    /// the new snapshot either here (on return) or reactively via the
    /// `observeStore()` loop if some other refresh beat this one to it.
    func loadGraph() async {
        errorMessage = nil
        await store.refresh([.graph])
        syncFromStore()
        if store.graph.value == nil {
            errorMessage = store.toast
        }
    }

    /// Fetch the full entity (through the Store's LRU cache) and swap it in
    /// over the graph-node stub, both in `entities` and — when it's the open
    /// card — in `selectedEntity`. Called by `selectEntity` and by
    /// `EntityDetailCard`'s `.task(id:)`, which renders the node `summary`
    /// immediately and upgrades to the real body when this returns.
    /// False when the full body could not be read (the card then says so, with a retry — never a spinner forever).
    @discardableResult
    func loadFullEntity(id: String) async -> Bool {
        guard let read = await store.entity(id) else { return false }
        var fullEntity = read
        if let idx = entities.firstIndex(where: { $0.id == id }) {
            fullEntity = Self.keepingNodeMarks(read, node: entities[idx])
            entities[idx] = fullEntity
            // The body just grew from the node summary to the full page, and
            // Clusters searches it (G136 S5) — refold on the next keystroke
            // rather than serve the stub's text from `clusterSearchIndex()`.
            clusterSearchCache = nil
        }
        if selectedEntity?.id == id {
            selectedEntity = fullEntity
        }
        return true
    }

    /// A media page's kind, origin and channel come with the graph's node, not with the page: opening the page must not
    /// take its mark away from Clusters' row (G246: a list's page lost the site's mark the moment it opened).
    static func keepingNodeMarks(_ page: Entity, node: Entity?) -> Entity {
        guard let node else { return page }
        var page = page
        page.mediaKind = page.mediaKind ?? node.mediaKind
        page.origin = page.origin ?? node.origin
        page.mediaChannel = page.mediaChannel ?? node.mediaChannel
        return page
    }

    /// Drop the memoised body and re-read it, so a write through `APIClient`
    /// (the decay override) is reflected by the card instead of showing the
    /// pre-write cached entity.
    func reloadEntity(id: String) async {
        store.invalidateEntity(id)
        await loadFullEntity(id: id)
    }
}
