import Foundation

/// R-PP16: where the Reader opens for a row of a project's page (DR-31, G118: spans, not copies). Pure.
enum ProjectSource {
    /// Only an http(s) address with a host opens: a stored `file://` or custom scheme never does.
    static func webLink(_ raw: String?) -> URL? {
        guard let raw, let url = URL(string: raw), ["http", "https"].contains(url.scheme?.lowercased() ?? ""),
              !(url.host ?? "").isEmpty else { return nil }
        return url
    }

    static func target(_ item: ProjectItem, projectId: String) -> ReaderTarget? {
        guard let quote = item.quote, !quote.episode.isEmpty else { return nil }
        let subject = item.claim?.subject ?? item.project ?? projectId
        let title = item.conversation?.title
        let harness = item.conversation?.harness
        if quote.status == "stale" {
            return ReaderTarget(episode: quote.episode, focus: .stale, subjectId: subject, knownTitle: title,
                                knownHarness: harness)
        }
        if let own = item.claim?.evidence.first(where: { $0.episode == quote.episode && $0.isSpan }) {
            return ReaderTarget.evidence(own, subjectId: subject, knownTitle: title, knownHarness: harness)
        }
        if let start = quote.start, let end = quote.end, end > start {
            let derived = quote.kind == "derived" || quote.status == "derived"
            return ReaderTarget(episode: quote.episode, focus: .span(start: start, end: end, hash: nil, derived: derived),
                                subjectId: subject, knownTitle: title, knownHarness: harness)
        }
        return ReaderTarget(episode: quote.episode, focus: .none, subjectId: subject, knownTitle: title,
                            knownHarness: harness)
    }

    static func target(_ m: ProjectMilestone, projectId: String) -> ReaderTarget? {
        // ROR-16 — the words when there are any, else the source they came from.
        guard let head = m.chain.first,
              let cited = head.evidence.first(where: \.isSpan) ?? head.evidence.first(where: { !$0.episode.isEmpty })
        else { return nil }
        return ReaderTarget.evidence(cited, subjectId: head.subject.isEmpty ? projectId : head.subject)
    }
}
