import Foundation

/// G141 PJ-5 — the Projects reads. Not a Store domain (R-PJ7, R-PP3): fetched on demand into `ProjectsCache`,
/// revalidated with the ETag the server sends, and no `VersionVector` mapping — the provenance reads' precedent
/// (`ProvenanceAPI`). On a protocol so the cache's tests can fake it.
protocol ProjectsAPI: Sendable {
    func fetchProjects(etag: String?) async throws -> Conditional<ProjectsResponse>
    func fetchProjectTimeline(id: String, etag: String?) async throws -> Conditional<ProjectTimeline>
    /// Ruling 119: conversations and the person's lines, newest first. `day` asks for one day, unfolded; `before` for the
    /// page that ends before that day.
    func fetchProjectWork(id: String, day: String?, before: String?, etag: String?) async throws -> Conditional<ProjectWork>
    /// Ruling 119: the calendars of this Mac to pick from, as Cicada last read them.
    func fetchProjectCalendars(id: String) async throws -> ProjectCalendars
}

extension APIClient: ProjectsAPI {
    func fetchProjects(etag: String?) async throws -> Conditional<ProjectsResponse> {
        try await getConditional("/projects", etag: etag)
    }

    /// A project id lands in a PATH, so it is encoded the way every id-in-a-path is (`provenancePath`): a `/`, `?` or
    /// `#` never reshapes the URL.
    func fetchProjectTimeline(id: String, etag: String?) async throws -> Conditional<ProjectTimeline> {
        try await getConditional(Self.provenancePath("/projects", id, "/timeline"), etag: etag)
    }

    func fetchProjectWork(id: String, day: String?, before: String?, etag: String?) async throws -> Conditional<ProjectWork> {
        // Both are the server's own `YYYY-MM-DD`, or an `ISODay`'s: nothing to encode.
        let query = day.map { "?day=\($0)" } ?? before.map { "?before=\($0)" } ?? ""
        return try await getConditional(Self.provenancePath("/projects", id, "/work") + query, etag: etag)
    }

    func fetchProjectCalendars(id: String) async throws -> ProjectCalendars {
        guard let answer = try await getConditional(Self.provenancePath("/projects", id, "/calendars"), etag: nil).value as ProjectCalendars? else {
            throw APIError.serverUnreachable
        }
        return answer
    }
}
