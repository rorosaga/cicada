import SwiftUI
import CicadaUI

/// §5.3 / DR-36 — the detail column's widths, in units: the band runs to 880 (the approved mock), text stays ≤ 760.
enum ProjectLayout {
    static let detailMaxWidth: CGFloat = 880
    static let textMaxWidth: CGFloat = 760
}

enum ProjectsShelf: Hashable, Sendable { case moving, quiet, finished }

/// The person's projects as the page shows them (ruling 119): in motion, quiet, finished. In motion is `ProjectState`'s
/// own word, the one an agent is told; only the person finishes one. A part of a project is on that project's page, so a
/// shelf holds it only while a find is looking for it.
struct ProjectShelves: Equatable {
    var moving: [ProjectRow] = []
    var quiet: [ProjectRow] = []
    var finished: [ProjectRow] = []

    /// Quiet and finished show this many until the person asks for all of a shelf.
    static let cap = 5
    /// Past this many projects the page offers the shelves one at a time.
    static let many = 12

    var count: Int { moving.count + quiet.count + finished.count }

    subscript(shelf: ProjectsShelf) -> [ProjectRow] {
        switch shelf {
        case .moving: moving
        case .quiet: quiet
        case .finished: finished
        }
    }

    /// What one shelf draws: the rows in motion in full, a few of the others; "All 6" would hide a single row, so one more shows.
    func shown(_ shelf: ProjectsShelf, chosen: ProjectsShelf?) -> [ProjectRow] {
        guard chosen == nil || chosen == shelf else { return [] }
        let rows = self[shelf]
        return shelf == .moving || chosen == shelf || rows.count <= Self.cap + 1 ? rows : Array(rows.prefix(Self.cap))
    }

    /// The rows on screen in order: what the arrow keys walk.
    func ids(chosen: ProjectsShelf?) -> [String] {
        [ProjectsShelf.moving, .quiet, .finished].flatMap { shown($0, chosen: chosen) }.map(\.id)
    }
}

/// G141 — what the Projects list shows, pure. Every word that depends on today is computed here from the absolute days
/// the server sent (R-PJ6, DR-58); `today` is an argument, so a test pins it and midnight re-derives the list with no network.
enum ProjectsModel {
    static func state(_ row: ProjectRow, today: ISODay) -> ProjectState.Output {
        ProjectState.state(ProjectState.Input(row), today: today)
    }

    static func shelf(_ row: ProjectRow, today: ISODay) -> ProjectsShelf {
        if row.finishedOn != nil { return .finished }
        if state(row, today: today).section == .inMotion { return .moving }
        // Just started and nothing said yet: it is new, not quiet.
        let new = row.lastMomentDay == nil && ISODay(row.created).map { today - $0 <= ProjectState.quietFloorDays } ?? false
        return new ? .moving : .quiet
    }

    static func shelves(_ rows: [ProjectRow], query: String = "", today: ISODay) -> ProjectShelves {
        let ids = Set(rows.map(\.id))
        let finding = !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let shown = rows.filter { row in
            finding ? matches(row, query: query) : row.parent.map { $0 == row.id || !ids.contains($0) } ?? true
        }
        let by = Dictionary(grouping: shown) { shelf($0, today: today) }
        return ProjectShelves(moving: by[.moving] ?? [], quiet: newestFirst(by[.quiet] ?? []) { $0.last?.day ?? $0.lastMomentDay },
                              finished: newestFirst(by[.finished] ?? [], \.finishedOn))
    }

    /// Newest first; one with no day comes last; ties keep the server's order.
    private static func newestFirst(_ rows: [ProjectRow], _ day: (ProjectRow) -> String?) -> [ProjectRow] {
        rows.enumerated().sorted { a, b in
            let (x, y) = (day(a.element) ?? "", day(b.element) ?? "")
            return x == y ? a.offset < b.offset : x > y
        }.map(\.element)
    }

    /// DR-46 — find matches a project's name and one-liner, folded as the palette folds (one ranker, `QuickMatch`).
    static func matches(_ row: ProjectRow, query: String) -> Bool {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return true }
        return QuickMatch.matches(q, fields: [QuickMatch.Field(row.name, weight: QuickMatch.Weight.name),
                                             QuickMatch.Field(row.oneLiner, weight: QuickMatch.Weight.keyword)])
    }

    /// A milestone named after its own project ("Pick And Place Demo" on Pick And Place Demo) says only its day.
    static func milestoneName(_ name: String, project: String) -> String? {
        name.trimmingCharacters(in: .whitespaces).caseInsensitiveCompare(project.trimmingCharacters(in: .whitespaces))
            == .orderedSame ? nil : name
    }

    /// What the project is, in one line — the server's one-liner, or nothing (never a guess).
    static func oneLine(_ row: ProjectRow) -> String? {
        let text = row.oneLiner.trimmingCharacters(in: .whitespacesAndNewlines)
        return text.isEmpty ? nil : DayWords.inText(text)
    }

    /// The goal the row says is next, and when: "29 Dec, in 8 days", or "2 days late". A goal named after its own project
    /// says only its day.
    static func next(_ row: ProjectRow, today: ISODay, locale: Locale = .autoupdatingCurrent) -> (name: String?, due: String?, late: Bool)? {
        guard row.finishedOn == nil, let slug = state(row, today: today).next,
              let goal = row.milestones.first(where: { $0.slug == slug }) else { return nil }
        let name = milestoneName(goal.name, project: row.name).map { DayWords.inText($0) }
        guard let target = ISODay(goal.target) else { return (name ?? goal.name, nil, false) }
        let toGo = ProjectWhen.toGo(target, today: today)
        if let toGo, toGo.late { return (name, toGo.text, true) }
        return (name, [ProjectWhen.goalDay(target, today: today, locale: locale), toGo?.text].compactMap { $0 }.joined(separator: ", "), false)
    }

    /// The newest line of its Work, in the words its page opens with; a project with none says what it is.
    static func sentence(_ row: ProjectRow, today: ISODay, links: PageLinkIndex = .empty, locale: Locale = .autoupdatingCurrent) -> String {
        row.last.map { ProjectWorkWords.text($0, today: today, links: links, locale: locale) } ?? oneLine(row) ?? ""
    }

    static func accessibilityLabel(_ row: ProjectRow, today: ISODay, links: PageLinkIndex = .empty, isNew: Bool = false,
                                   locale: Locale = .autoupdatingCurrent) -> String {
        func day(_ raw: String?) -> String? { ISODay(raw).map { RelativeDay.phrase($0, today: today, locale: locale) } }
        let next = next(row, today: today, locale: locale).map { goal in
            Copy.ProjectPages.nextIs([goal.name, goal.due].compactMap { $0 }.joined(separator: ", "))
        }
        return [row.name, isNew ? Copy.ProjectPages.newMark : nil, sentence(row, today: today, links: links, locale: locale),
                row.finishedOn == nil ? day(row.last?.day) : day(row.finishedOn).map(Copy.ProjectPages.finishedOn), next]
            .compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: ", ")
    }

    /// ↑/↓ among the rows on screen (DR-68); the first press lands on an end.
    static func step(_ delta: Int, from id: String?, in ids: [String]) -> String? {
        guard let at = id.flatMap(ids.firstIndex) else { return delta >= 0 ? ids.first : ids.last }
        return ids[min(max(at + delta, 0), ids.count - 1)]
    }

    /// A moved milestone's previous target: the newest earlier claim in its chain — a `milestone`'s `target`, or a
    /// read-compat `due`'s own date, its `object` — so the chain crosses the `due` → `milestone` hop (R-PJ4).
    static func earlierTarget(_ m: ProjectMilestone) -> ISODay? {
        guard m.moved, m.chain.count > 1 else { return nil }
        let head = ISODay(m.target)
        for claim in m.chain.dropFirst() {
            if let day = ISODay(claim.target) ?? (claim.predicate == "due" ? ISODay(claim.object) : nil), day != head {
                return day
            }
        }
        return nil
    }

    /// R-PP24 — a ⌘K entity row lands in Projects when its node is a project.
    static func isProject(_ id: String, in graph: GraphResponse?) -> Bool {
        graph?.nodes.contains { $0.id == id && $0.type == .project } ?? false
    }
}
