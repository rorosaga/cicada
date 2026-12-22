import Foundation
import CicadaUI

/// A value copy of what the local tier reads, taken on the main actor and
/// handed to a detached build (design §3.2: "built off the main actor").
struct QuickIndexInputs: Sendable {
    var nodes: [GraphNode] = []
    var media: [MediaFeedItem] = []
    var sources: [SourceOverview] = []
    var inbox: [InboxItem] = []
    var banks: [MemoryBank] = []
    var activeBank: String? = nil
    var askHistory: [AskHistoryEntry] = []
    var isSleeping = false
    var unprocessed = 0
    var appearance: AppColorScheme = .dark
    /// G218 (owner 2026-10-26) — the Traces page is on the rail, so ⌘K offers "Go to Traces".
    var tracesPage = false

    @MainActor
    static func from(_ store: Store, askHistory: [AskHistoryEntry]) -> QuickIndexInputs {
        QuickIndexInputs(nodes: store.graph.value?.nodes ?? [], media: store.sources.value ?? [],
                         sources: store.sourcesOverview.value ?? [], inbox: store.visibleInbox,
                         banks: store.banks.value?.banks ?? [], activeBank: store.bank,
                         askHistory: askHistory,
                         isSleeping: store.status.value?.sleep.status == "running",
                         unprocessed: store.status.value?.episodes.unprocessed ?? 0,
                         appearance: CicadaTheme.mode, tracesPage: TracesPageVisibility.stored)
    }

    /// Changes whenever an input could have (R-SU5) — timestamps, counts and
    /// flags only, never a name or a query. `unprocessed` enters as a flag: a
    /// capture on every agent turn must not rebuild the index each time.
    ///
    /// DR-42 final review: `visibleInbox` also hides the answer inside its Undo window and the ones
    /// on the wire (`graceHiddenIds`), and neither moves a snapshot stamp or `hiddenInboxIds`. The
    /// grace set enters as its sorted inbox ids (opaque `inbox-NNN`, never a title), so a tap drops
    /// the question from ⌘K and Home's search at once and an Undo puts it back at once — a count
    /// alone would read a hold-then-undo, or one hold replacing another, as no change.
    @MainActor
    static func token(_ store: Store, askHistoryCount: Int) -> String {
        let stamps = [store.graph.loadedAt, store.sources.loadedAt, store.sourcesOverview.loadedAt,
                      store.inbox.loadedAt, store.banks.loadedAt]
            .map { $0.map { String($0.timeIntervalSince1970) } ?? "-" }
        let flags = ["\(store.hiddenInboxIds.count)", store.graceHiddenIds.sorted().joined(separator: ","),
                     "\(askHistoryCount)",
                     store.status.value?.sleep.status ?? "",
                     (store.status.value?.episodes.unprocessed ?? 0) > 0 ? "waiting" : "rested",
                     CicadaTheme.mode.rawValue, TracesPageVisibility.stored ? "traces" : "-"]
        return ([store.bank] + stamps + flags).joined(separator: "|")
    }

    /// How many of the lists have arrived: the index is built when one first does, so the first ⌘K is instant.
    @MainActor
    static func arrived(_ store: Store) -> Int {
        [store.graph.loadedAt, store.sources.loadedAt, store.sourcesOverview.loadedAt, store.inbox.loadedAt,
         store.banks.loadedAt].compactMap { $0 }.count
    }
}

/// The palette's instant tier (G136; round-3 design §3.2 "Tier 1"): an
/// immutable value over the Store's snapshots, folded once per build and
/// queried on every keystroke with no network. Budget: R-SU24.
struct QuickIndex: Sendable {
    struct Doc: Sendable {
        let row: FindRow
        /// `fields[0]` is always the row's title — its ranges bold the title.
        let fields: [QuickMatch.Field]
    }

    struct Result: Equatable, Sendable {
        var rows: [FindRow] = []
        /// Every local match per group before the materialisation cap — the honest "Show all N".
        var counts: [FindGroupID: Int] = [:]
    }

    /// Past this, a group stops materialising rows; its count stays exact.
    static let rowCap = 50
    static let empty = QuickIndex()

    private(set) var docs: [Doc] = []
    private(set) var byKey: [FindRowKey: Int] = [:]
    private(set) var suggested: [FindRow] = []
    private(set) var askedBefore: [FindRow] = []

    init() {}

    static func build(_ inputs: QuickIndexInputs) -> QuickIndex {
        var index = QuickIndex()
        let asked = askedDocs(inputs.askHistory)
        index.docs = entityDocs(inputs.nodes) + mediaDocs(inputs.media) + sourceDocs(inputs.sources)
            + inboxDocs(inputs.inbox) + settingsDocs() + PaletteActions.docs(inputs) + asked
        for (i, doc) in index.docs.enumerated() where index.byKey[doc.row.key] == nil {
            index.byKey[doc.row.key] = i
        }
        index.suggested = PaletteActions.suggested(inputs)
        index.askedBefore = asked.prefix(3).map(\.row)
        return index
    }

    func query(_ text: String) -> Result {
        let tokens = QuickMatch.tokens(text)
        guard !tokens.isEmpty else { return Result() }
        var byGroup: [FindGroupID: [(doc: Int, match: QuickMatch.Match)]] = [:]
        for (i, doc) in docs.enumerated() {
            if let found = QuickMatch.match(tokens, fields: doc.fields) {
                byGroup[doc.row.group, default: []].append((i, found))
            }
        }
        var result = Result()
        for group in FindGroupID.allCases {
            guard let hits = byGroup[group] else { continue }
            result.counts[group] = hits.count
            let ordered = hits.sorted { a, b in
                if a.match.score != b.match.score { return a.match.score > b.match.score }
                let ra = docs[a.doc].row, rb = docs[b.doc].row
                if ra.tieBreak != rb.tieBreak { return ra.tieBreak > rb.tieBreak }
                return ra.title < rb.title
            }
            for hit in ordered.prefix(Self.rowCap) {
                var row = docs[hit.doc].row
                row.score = hit.match.score
                row.titleRanges = hit.match.ranges(inField: 0)
                result.rows.append(row)
            }
        }
        return result
    }

    /// Nothing typed (design §3.6): Recent (ids resolved here; a gone id is
    /// dropped), then Asked before (three), then Suggested.
    func emptyState(recents: [FindRowKey]) -> FindResults {
        var results = FindResults()
        let recent = recents.compactMap { key -> FindRow? in
            guard let i = byKey[key] else { return nil }
            var row = docs[i].row
            row.group = .recent
            return row
        }
        if !recent.isEmpty { results.groups[.recent] = recent }
        if !askedBefore.isEmpty { results.groups[.askedBefore] = askedBefore }
        if !suggested.isEmpty { results.groups[.suggested] = suggested }
        return results
    }
}

extension QuickIndex {
    /// Graph nodes minus facets, hubs and media pages (R-SU5) — except a list of saved posts' own page (G246, ruling 81):
    /// the media rows below are one per saved link, and a list has none, so this is how find opens it.
    static func entityDocs(_ nodes: [GraphNode]) -> [Doc] {
        nodes.compactMap { node in
            guard !node.isFacet, !node.isHub, node.type != .hub, node.type != .media || node.mediaKind == "list" else { return nil }
            var fields = [QuickMatch.Field(node.name, weight: QuickMatch.Weight.name)]
            // G227: the qualifier is a word the person may type ("<name-a> IDE").
            if let qualifier = node.qualifier { fields.append(QuickMatch.Field(qualifier, weight: QuickMatch.Weight.keyword)) }
            fields += node.aliases.map { QuickMatch.Field($0, weight: QuickMatch.Weight.alias) }
            fields += node.tags.map { QuickMatch.Field($0, weight: QuickMatch.Weight.keyword) }
            if let summary = node.summary, !summary.isEmpty {
                fields.append(QuickMatch.Field(summary, weight: QuickMatch.Weight.body))
            }
            let isList = node.type == .media && node.mediaKind == "list"
            let row = FindRow(key: FindRowKey(kind: .entity, id: node.id), group: .entities, title: node.name,
                              qualifier: node.qualifier, detail: node.summary.flatMap(firstLine),
                              badge: isList ? Copy.Lists.listBadge : node.type.label,
                              // A list wears its site's real mark (DR-52), never a stand-in.
                              mark: isList && !(node.origin ?? "").isEmpty ? .origin(node.origin ?? "")
                                  : .entity(id: node.id, name: node.name, type: node.type),
                              tieBreak: Double(node.degree), destination: .entity(id: node.id),
                              secondary: .entityInClusters(id: node.id))
            return Doc(row: row, fields: fields)
        }
    }

    /// One row per media page, whatever number of URLs share its id.
    static func mediaDocs(_ items: [MediaFeedItem]) -> [Doc] {
        var seen = Set<String>()
        return items.compactMap { item in
            guard seen.insert(item.mediaEntityId).inserted else { return nil }
            let title = item.title.isEmpty ? item.url : item.title
            let row = FindRow(key: FindRowKey(kind: .media, id: item.mediaEntityId), group: .sources, title: title,
                              detail: item.site ?? item.channel, badge: item.mediaType,
                              mark: .entity(id: item.mediaEntityId, name: title, type: .media),
                              tieBreak: item.recencyDate.timeIntervalSince1970,
                              destination: .feedItem(mediaEntityId: item.mediaEntityId),
                              secondary: .openURL(item.url))
            return Doc(row: row, fields: FeedSearch.fields(item))
        }
    }

    /// The Sources page's cards, under the product names that page prints.
    static func sourceDocs(_ rows: [SourceOverview]) -> [Doc] {
        rows.map { source in
            let name = SourceDisplayName.of(source)
            var fields = [QuickMatch.Field(name, weight: QuickMatch.Weight.name),
                          QuickMatch.Field(source.label, weight: QuickMatch.Weight.alias)]
            fields += (source.origins + [source.harness].compactMap { $0 })
                .map { QuickMatch.Field($0, weight: QuickMatch.Weight.keyword) }
            let row = FindRow(key: FindRowKey(kind: .source, id: source.id), group: .sources, title: name,
                              badge: "Source", mark: .origin(source.mark), tieBreak: Double(source.episodes),
                              destination: .source(id: source.id))
            return Doc(row: row, fields: fields)
        }
    }

    /// A tie in the palette goes to the question the server asks first (`orderIndex`, ruling 70), for the whole list or
    /// not at all; an older server that serves none keeps the stored priority, as it always did.
    static func inboxDocs(_ items: [InboxItem]) -> [Doc] {
        let served = items.allSatisfy { $0.orderIndex != nil }
        return items.map { item in
            let row = FindRow(key: FindRowKey(kind: .inbox, id: item.id), group: .inbox, title: InboxSearch.title(item),
                              // Say it once — no page name under a question that already names it.
                              detail: item.entityName.isEmpty
                                  || InboxRowWords.repeats(name: item.entityName, in: InboxSearch.title(item))
                                  ? nil : item.entityName,
                              badge: item.kind.label,
                              mark: .symbol(item.kind.icon), tieBreak: served ? -Double(item.orderIndex ?? 0) : item.priority,
                              destination: .inbox(id: item.id))
            return Doc(row: row, fields: InboxSearch.fields(item))
        }
    }

    /// R-SU12, amended by DS-3b (R-HS19…R-HS21): every Settings page AND every row, from Settings'
    /// own index, so a setting is found from ⌘K by what it is called ("text size", "extra usage") and
    /// ranked by the same words the panel's field uses (`SettingsEntry.fields`, one `QuickMatch`).
    /// ⏎ lands on the row through the one door, `AppRouter.openSettings(_:row:)`. A page keeps its old
    /// key, `section.rawValue`, so a recent survives; a row is keyed by its row id. The dynamic per-item
    /// rows (channels, harnesses, connections, agents, recommended skills) stay in the panel: the Sources
    /// group already names channels and harnesses (DR-38), and the rest are not palette inputs.
    static func settingsDocs() -> [Doc] {
        (SettingsIndex.pageEntries + SettingsIndex.staticEntries).enumerated().map { i, entry in
            let isPage = entry.id == .page(entry.section)
            // Hyrum audit B1: a page that became a group keeps its page's key, so a recent of it still resolves.
            let formerPage = SettingsSection.retired.first { $0.value.row == entry.id }?.key
            let key = isPage ? entry.section.rawValue : formerPage ?? entry.id.rawValue
            let row = FindRow(key: FindRowKey(kind: .setting, id: key),
                              group: .settings, title: entry.title,
                              detail: isPage ? Copy.settings : Copy.PaletteSettings.detail(entry.section.title),
                              mark: .symbol(entry.section.icon), tieBreak: -Double(i),
                              destination: .settings(entry.section, row: isPage ? nil : entry.anchor))
            return Doc(row: row, fields: entry.fields + [QuickMatch.Field(Copy.settings, weight: QuickMatch.Weight.keyword)])
        }
    }

    static func askedDocs(_ history: [AskHistoryEntry]) -> [Doc] {
        history.map { entry in
            let row = FindRow(key: FindRowKey(kind: .askedBefore, id: entry.id), group: .askedBefore,
                              title: entry.question, mark: .symbol("arrow.uturn.left"),
                              tieBreak: entry.askedAt.timeIntervalSince1970,
                              destination: .askedBefore(question: entry.question), secondary: .ask(entry.question))
            return Doc(row: row, fields: [QuickMatch.Field(entry.question, weight: QuickMatch.Weight.name)])
        }
    }

    static func firstLine(_ text: String) -> String? {
        let line = text.split(whereSeparator: \.isNewline).first.map(String.init)?
            .trimmingCharacters(in: .whitespaces)
        return (line?.isEmpty ?? true) ? nil : line
    }
}
