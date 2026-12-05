import Foundation
import Observation

// G260 S4 (owner 2026-12-05: one Graph page, "Graph | Map | Grid", and the Clusters page folded in as its own view) —
// every save under the same `SavedFilter` as Sources › Saved, at once and compact (`GET /saved/map`), for Graph › Map's
// canvas and Graph › Grid's sections. The filter itself is `SavedItemsModel.filter`, so a source picked on Sources ›
// Saved is the source the Map and the Grid open on, and the other way round.

/// One save on the Map or the Grid: what a tile draws, nothing more.
struct SavedMapRow: Codable, Hashable, Identifiable, Sendable {
    let id: String
    let title: String
    /// The saved source it is listed under (`SavedSourceRow.id`).
    let source: String?
    /// `YYYY-MM-DD`.
    let day: String?
    /// The stored picture's API path (`/entities/{id}/preview?v=…`, or a saved video's still); nil draws the source mark.
    let picture: String?
    /// G260 S5: the group it sits in (`SavedGroup.id` or `other`); nil when it is not in a group yet.
    var group: String? = nil
}

/// `GET /saved/map` — lenient, so a backend a field ahead or behind never fails the page.
struct SavedMapAnswer: Decodable, Hashable, Sendable {
    var sources: [SavedSourceRow] = []
    var all = 0
    /// G260 S5: his groups with their counts under the filter, then Other and none.
    var groups: [SavedGroupCount] = []
    var total = 0
    var within = 0
    var latest: String?
    var items: [SavedMapRow] = []

    enum CodingKeys: String, CodingKey { case sources, all, groups, total, within, latest, items }

    init(sources: [SavedSourceRow] = [], all: Int = 0, groups: [SavedGroupCount] = [], total: Int = 0, within: Int = 0,
         latest: String? = nil, items: [SavedMapRow] = []) {
        self.sources = sources; self.all = all; self.groups = groups; self.total = total; self.within = within
        self.latest = latest; self.items = items
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sources = (try? c.decodeIfPresent([SavedSourceRow].self, forKey: .sources)) ?? []
        all = (try? c.decodeIfPresent(Int.self, forKey: .all)) ?? 0
        groups = (try? c.decodeIfPresent([SavedGroupCount].self, forKey: .groups)) ?? []
        total = (try? c.decodeIfPresent(Int.self, forKey: .total)) ?? 0
        within = (try? c.decodeIfPresent(Int.self, forKey: .within)) ?? total
        latest = try? c.decodeIfPresent(String.self, forKey: .latest)
        items = (try? c.decodeIfPresent([SavedMapRow].self, forKey: .items)) ?? []
    }
}

extension SavedFilter {
    /// `GET /saved/map?…`: the grid's filter without its page.
    var mapPath: String {
        let grid = path(offset: 0, limit: 1)
        let query = grid.split(separator: "?", maxSplits: 1).last.map(String.init) ?? ""
        let kept = query.split(separator: "&").filter { !$0.hasPrefix("offset=") && !$0.hasPrefix("limit=") }
        return kept.isEmpty ? "/saved/map" : "/saved/map?" + kept.joined(separator: "&")
    }
}

/// The Map's areas and the Grid's sections, pure: one per source, in the sources' own order (newest save first), each
/// holding its saves in the answer's order. A save whose source the answer does not list goes last, under "Other".
enum SavedAreas {
    struct Area: Hashable, Identifiable, Sendable {
        let id: String
        let label: String
        /// An `OriginIconography` key; nil for the catch-all.
        let mark: String?
        let rows: [SavedMapRow]
    }

    static let otherId = "_other"

    static func bySource(_ answer: SavedMapAnswer) -> [Area] {
        var held: [String: [SavedMapRow]] = [:]
        var other: [SavedMapRow] = []
        let known = Set(answer.sources.map(\.id))
        for row in answer.items {
            if let source = row.source, known.contains(source) { held[source, default: []].append(row) } else { other.append(row) }
        }
        var areas = answer.sources.compactMap { source -> Area? in
            guard let rows = held[source.id], !rows.isEmpty else { return nil }
            return Area(id: source.id, label: source.label, mark: source.mark, rows: rows)
        }
        if !other.isEmpty { areas.append(Area(id: otherId, label: Copy.GraphViews.otherArea, mark: nil, rows: other)) }
        return areas
    }
}

/// On a protocol so the model's tests fake it.
protocol SavedMapAPI: Sendable {
    func fetchSavedMap(_ filter: SavedFilter, etag: String?) async throws -> Conditional<SavedMapAnswer>
}

extension APIClient: SavedMapAPI {
    func fetchSavedMap(_ filter: SavedFilter, etag: String?) async throws -> Conditional<SavedMapAnswer> {
        try await getConditional(filter.mapPath, etag: etag)
    }
}

/// What Graph › Map and Graph › Grid have read, in memory (one per app; forgotten on a bank switch). Not a Store domain:
/// revalidated with the route's ETag (the `/saved/items` precedent).
///
/// **Never blank** (DR-43): each filter's answer is kept; while another is read the last one drawn stays on screen, and
/// a failed read keeps what is held.
@MainActor
@Observable
final class SavedMapModel {
    enum Phase: Equatable { case idle, loading, loaded, gone, failed(String) }

    private(set) var answers: [SavedFilter: SavedMapAnswer] = [:]
    private(set) var phases: [SavedFilter: Phase] = [:]
    private(set) var lastShown: SavedMapAnswer?
    /// Moves whenever a new answer is held, so the canvas re-sends its rows only then.
    private(set) var generation = 0

    @ObservationIgnored private let api: any SavedMapAPI
    @ObservationIgnored private var tags: [SavedFilter: String] = [:]
    @ObservationIgnored private var epoch = 0

    init(api: any SavedMapAPI = APIClient.shared) { self.api = api }

    /// The filter as the route is asked it: the whole filter, order included (each area keeps the answer's order, so
    /// "By look" puts like next to like inside every area).
    static func key(_ filter: SavedFilter) -> SavedFilter { filter }

    func shown(for filter: SavedFilter) -> SavedMapAnswer? { answers[Self.key(filter)] ?? lastShown }
    func isStale(for filter: SavedFilter) -> Bool { answers[Self.key(filter)] == nil && lastShown != nil }
    func phase(for filter: SavedFilter) -> Phase { phases[Self.key(filter)] ?? .idle }

    /// Whether a page is a save, from the unfiltered answer when one is held (nil: not read yet).
    func isSave(_ id: String) -> Bool? {
        guard let all = answers[SavedFilter()] else { return nil }
        if saveIds.generation != generation || saveIds.ids.isEmpty && !all.items.isEmpty {
            saveIds = (generation, Set(all.items.map(\.id)))
        }
        return saveIds.ids.contains(id)
    }
    @ObservationIgnored private var saveIds: (generation: Int, ids: Set<String>) = (-1, [])

    func reset() {
        epoch &+= 1
        answers = [:]
        phases = [:]
        tags = [:]
        lastShown = nil
        generation &+= 1
    }

    /// Read (or revalidate) the filter's answer. A 304 keeps what is held; a 404 (a source that holds nothing any
    /// more) with nothing held is gone; a failure with nothing held says so.
    func refresh(_ filter: SavedFilter) async {
        let want = Self.key(filter)
        let started = epoch
        let held = answers[want]
        if held == nil { phases[want] = .loading }
        do {
            let answer = try await api.fetchSavedMap(want, etag: held == nil ? nil : tags[want])
            guard started == epoch else { return }
            if let value = answer.value {
                if value != answers[want] { generation &+= 1 }
                answers[want] = value
                tags[want] = answer.etag
                phases[want] = .loaded
            } else {
                phases[want] = answers[want] == nil ? .gone : .loaded
            }
            if let value = answers[want], lastShown != value {
                lastShown = value
                generation &+= 1
            }
        } catch {
            guard started == epoch, !SyncCancellation.isCancellation(error) else { return }
            if answers[want] == nil { phases[want] = .failed(Copy.Saved.couldntRead) }
        }
    }
}
