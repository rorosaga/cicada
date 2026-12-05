import Foundation
import CicadaUI

/// Design §3.2's merge rule, as pure functions: local rows render first; server
/// rows dedupe against them by `(kind, id)` and APPEND in their group; rows
/// already shown for this query never reorder; a new keystroke re-sorts
/// everything; the top hit comes from the local tier only.
enum FindMerge {
    static func fresh(query: String, local: QuickIndex.Result) -> FindResults {
        var results = FindResults(query: query)
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return results }
        results.ask = FindRow(key: FindRowKey(kind: .ask, id: "ask"), group: .ask,
                              title: "Ask Cicada: “\(trimmed)”", mark: .symbol("sparkle.magnifyingglass"),
                              trailing: "⌘⏎", destination: .ask(trimmed))
        var groups = Dictionary(grouping: local.rows, by: \.group)
        results.localCounts = local.counts
        // An Asked-before row repeats a question; it never stands for the thing searched.
        var top: FindRow?
        for row in local.rows where row.group != .askedBefore {
            if let best = top, !(row.score > best.score || (row.score == best.score && row.group < best.group)) { continue }
            top = row
        }
        if var hit = top {
            groups[hit.group]?.removeAll { $0.key == hit.key }
            results.localCounts[hit.group] = max(0, (local.counts[hit.group] ?? 1) - 1)
            results.topHitGroup = hit.group
            hit.group = .topHit
            results.topHit = hit
        }
        results.groups = groups.filter { !$0.value.isEmpty }
        return results
    }

    static func append(_ server: [FindRow], totals: [FindGroupID: FindCount], to results: FindResults,
                       top: FindRowKey? = nil) -> FindResults {
        var out = results
        var seen = out.keys
        var arrived: Set<FindRowKey> = []
        for row in server where seen.insert(row.key).inserted {
            out.groups[row.group, default: []].append(row)
            arrived.insert(row.key)
        }
        for (group, count) in totals { out.serverCounts[group] = count }
        // G259: the server's answer to a described saved thing becomes the top hit, only when the local tier gave none
        // and only for a row this pass brought (a row already shown never moves, §3.2).
        if out.topHit == nil, let top, arrived.contains(top),
           let group = out.groups.first(where: { $0.value.contains { $0.key == top } })?.key,
           var hit = out.groups[group]?.first(where: { $0.key == top }) {
            out.groups[group]?.removeAll { $0.key == top }
            if out.groups[group]?.isEmpty == true { out.groups[group] = nil }
            out.topHitGroup = group
            hit.group = .topHit
            out.topHit = hit
        }
        return out
    }
}

enum FindStep: Equatable, Sendable { case next, previous, first, last, nextGroup, previousGroup }

/// The keyboard walk over what renders (design §3.4). The selection is a
/// key, never an index, so an append can never move it (§3.2).
enum FindSelection {
    static func flat(_ sections: [FindSection]) -> [(group: FindGroupID, key: FindRowKey)] {
        sections.flatMap { section in section.rows.map { (group: section.group, key: $0.key) } }
    }

    /// The top hit, else the first row that is not the Ask row, else the Ask row.
    static func initial(_ sections: [FindSection]) -> FindRowKey? {
        if let top = sections.first(where: { $0.group == .topHit })?.rows.first { return top.key }
        if let first = sections.first(where: { $0.group != .ask })?.rows.first { return first.key }
        return sections.first?.rows.first?.key
    }

    /// R-SU11: clamps at both ends.
    static func move(_ current: FindRowKey?, _ step: FindStep, in sections: [FindSection]) -> FindRowKey? {
        let rows = flat(sections)
        guard !rows.isEmpty else { return nil }
        guard let current, let index = rows.firstIndex(where: { $0.key == current }) else { return initial(sections) }
        switch step {
        case .next: return rows[min(index + 1, rows.count - 1)].key
        case .previous: return rows[max(index - 1, 0)].key
        case .first: return rows[0].key
        case .last: return rows[rows.count - 1].key
        case .nextGroup:
            let group = rows[index].group
            return rows[index...].first(where: { $0.group != group })?.key ?? current
        case .previousGroup:
            let group = rows[index].group
            guard let previous = rows[..<index].last(where: { $0.group != group })?.group else { return current }
            return rows.first(where: { $0.group == previous })?.key
        }
    }
}

/// R-SU6 — ids only, per bank, and only what the local tier can draw again.
enum FindRecents {
    static let limit = 6
    static let recordable: Set<FindKind> = [.entity, .media, .source, .inbox, .setting, .action, .bank]

    static func push(_ key: FindRowKey, into list: [FindRowKey]) -> [FindRowKey] {
        guard recordable.contains(key.kind) else { return list }
        return Array(([key] + list.filter { $0 != key }).prefix(limit))
    }
}

/// Every string a row speaks, pure so VoiceOver's text is tested (design §3.8).
enum FindRowText {
    static func kindLabel(_ row: FindRow) -> String {
        switch row.key.kind {
        case .ask: "Ask"
        case .entity: row.badge ?? "Entity"
        case .conversation: "Conversation"
        case .belief: row.history == nil ? "Belief" : "Earlier belief"
        case .media: "Media"
        case .source: "Source"
        case .inbox: "Question"
        case .backlog: "Backlog item"
        case .setting: "Setting"
        case .action: "Action"
        case .bank: "Memory bank"
        case .askedBefore: "Asked before"
        case .file: { if row.badge == "Photo" { return "Photo" }
            if case .still = row.mark { return "Video frame" }; return "Recording" }()
        }
    }

    static func accessibilityLabel(_ row: FindRow, links: PageLinkIndex = .empty) -> String {
        // DR-56 — VoiceOver hears the same clean words the row shows, never `user:`, `**` or a link's brackets.
        let quote = row.snippet.map { PageLine.plain($0, links: links, excerpt: true) }
            .map { snippet in row.speaker.map { "\($0): \(snippet)" } ?? snippet }
        return [kindLabel(row), PageLine.plain(row.title, links: links), row.qualifier,
                row.detail.map { PageLine.plain($0, links: links) }, row.history, quote]
            .compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: ", ")
    }

    static func announcement(_ row: FindRow, position: Int, of total: Int, links: PageLinkIndex = .empty) -> String {
        "\(kindLabel(row)), \(PageLine.plain(row.title, links: links)), \(position) of \(total)"
    }

    /// The footer line, announced to VoiceOver as it updates. The number is
    /// `FindResults.exactMatchTotal` — what matched, never the rows built —
    /// and when that is unknown the line names only the groups (R-SU15;
    /// final review, finding 3).
    static func footer(query trimmed: String, results: FindResults) -> String {
        guard !trimmed.isEmpty else { return "" }
        guard results.rowCount > 0 else { return "Nothing matches “\(trimmed)”." }
        let g = results.groupCount
        let groups = "\(g) \(g == 1 ? "group" : "groups")"
        guard let n = results.exactMatchTotal else { return "Results in \(groups)" }
        return "\(UsageFormat.count(n)) \(n == 1 ? "result" : "results") in \(groups)"
    }

    static func moreLabel(_ count: FindCount) -> String {
        switch count {
        case .exact(let n): "Show all \(UsageFormat.count(n))"
        case .atLeast: "More…"
        }
    }

    static func primaryVerb(_ destination: FindDestination) -> String {
        switch destination {
        case .entity, .belief: "Show on graph"
        case .entityInClusters: "Open in Clusters"
        case .feedItem: "Preview"
        case .openURL: "Open in browser"
        case .source, .conversations: "Open in Sources"
        case .conversation, .evidence: FindReaderSeam.isAvailable ? "Open conversation" : "Open in Sources"
        case .inbox: "Answer"
        case .backlogItem: "Open in Projects"
        // R-HS20: ⏎ opens it, through `AppRouter.openSettings`. R-SU12's
        // explain-only verb existed because no closure could open the
        // `Settings{}` scene; DS-1 replaced the scene with the in-window panel.
        case .settings: "Open in Settings"
        case .tab: "Go"
        case .action: "Run"
        case .bank: "Switch"
        case .ask: "Ask"
        case .askedBefore: "Show answer"
        case .addedFile: "Open file"
        case .revealAddedFile: "Show in Finder"
        }
    }

    static func secondaryVerb(_ destination: FindDestination?) -> String? {
        switch destination {
        case .entityInClusters?: "Open in Clusters"
        case .openURL?: "Open in browser"
        case .conversations?: "All from this app"
        case .evidence?: "Where it was said"
        case .ask?: "Ask again"
        case .revealAddedFile?: "Show in Finder"
        default: nil
        }
    }
}
