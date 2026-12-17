import Foundation
import CicadaUI

/// The Skills page's routes (owner 2026-10-15; `api/routers/skills.py`). Not a Store domain: the page loads it when
/// shown and after each action, and caches it in memory (`SkillsPageModel`). On a protocol so the model's tests fake it.
protocol SkillsAPI: Sendable {
    func skillsPage() async throws -> SkillsPageData
    func checkSkillUpdates(auto: Bool) async throws
    func previewSkill(source: String, choose: String?) async throws -> SkillPreview
    func installSkill(planId: String?, suggestion: String?, agents: [String], requestId: String?) async throws
        -> SkillJob?
    func updateSkill(_ name: String, requestId: String?) async throws -> SkillJob?
    func updateAllSkills() async throws -> SkillJob?
    func setSkill(_ name: String, agent: String, on: Bool, requestId: String?) async throws
    func refreshSkill(_ name: String, requestId: String?) async throws
    func removeSkill(_ name: String) async throws
    func publishDraft(_ name: String, agents: [String]) async throws
    func discardDraft(_ name: String) async throws
    func dismissSkillRequest(_ id: String) async throws
    func skillJob(_ id: String) async throws -> SkillJob
    /// The person flips a skill's kind (TODO ruling 35 §5); `nil` hands it back to Cicada's rule.
    func setSkillKind(key: String, kind: String?) async throws
    /// A skill's whole instructions (SKILL.md after its frontmatter), for the detail.
    func skillText(_ name: String) async throws -> String
    /// Take a skill out of every agent, every copy kept (owner 2026-12-01).
    func archiveSkill(_ name: String) async throws
    func restoreSkill(id: String) async throws
    /// A page in the graph for every skill the person has (owner 2026-12-14); how many pages this call wrote.
    func syncSkillPages() async throws -> Int
}

extension SkillsAPI {
    func syncSkillPages() async throws -> Int { 0 }
}

private struct SkillPagesEnvelope: Decodable {
    var created: [String] = []
    var adopted: [String] = []
}

private struct SkillTextEnvelope: Decodable { var markdown: String }

/// A job, when the answer carries one (`{"job": {...}}`).
private struct JobEnvelope: Decodable { var job: SkillJob? }

extension APIClient: SkillsAPI {
    nonisolated static func skillPath(_ parts: String...) -> String {
        var allowed = CharacterSet.urlPathAllowed
        allowed.remove(charactersIn: "/?#")
        return "/skills/" + parts.map { $0.addingPercentEncoding(withAllowedCharacters: allowed) ?? $0 }
            .joined(separator: "/")
    }

    private func decode<T: Decodable>(_ type: T.Type, _ data: Data) throws -> T {
        do { return try JSONDecoder().decode(type, from: data) } catch { throw APIError.decodingError("\(error)") }
    }

    private func requestBody(_ requestId: String?) -> [String: Any] {
        requestId.map { ["requestId": $0] } ?? [:]
    }

    func skillsPage() async throws -> SkillsPageData {
        try decode(SkillsPageData.self, try await skillsRequest("GET", "/skills"))
    }

    func checkSkillUpdates(auto: Bool) async throws {
        _ = try await skillsRequest("POST", "/skills/check", body: ["auto": auto])
    }

    func previewSkill(source: String, choose: String?) async throws -> SkillPreview {
        var body: [String: Any] = ["source": source]
        if let choose { body["choose"] = choose }
        return try decode(SkillPreview.self, try await skillsRequest("POST", "/skills/preview", body: body))
    }

    func installSkill(planId: String?, suggestion: String?, agents: [String], requestId: String?) async throws
        -> SkillJob? {
        var body: [String: Any] = ["agents": agents]
        if let planId { body["planId"] = planId }
        if let suggestion { body["suggestion"] = suggestion }
        if let requestId { body["requestId"] = requestId }
        let data = try await skillsRequest("POST", "/skills/install", body: body, timeout: 300)
        return (try? JSONDecoder().decode(JobEnvelope.self, from: data))?.job
    }

    func updateSkill(_ name: String, requestId: String?) async throws -> SkillJob? {
        let data = try await skillsRequest("POST", Self.skillPath(name, "update"), body: requestBody(requestId))
        return try decode(JobEnvelope.self, data).job
    }

    func updateAllSkills() async throws -> SkillJob? {
        try decode(JobEnvelope.self, try await skillsRequest("POST", "/skills/update-all", body: [:])).job
    }

    func setSkill(_ name: String, agent: String, on: Bool, requestId: String?) async throws {
        var body: [String: Any] = ["on": on]
        if let requestId { body["requestId"] = requestId }
        _ = try await skillsRequest("PUT", Self.skillPath(name, "agents", agent), body: body)
    }

    func refreshSkill(_ name: String, requestId: String?) async throws {
        _ = try await skillsRequest("POST", Self.skillPath(name, "refresh"), body: requestBody(requestId))
    }

    func removeSkill(_ name: String) async throws {
        _ = try await skillsRequest("DELETE", Self.skillPath(name))
    }

    func publishDraft(_ name: String, agents: [String]) async throws {
        _ = try await skillsRequest("POST", Self.skillPath("drafts", name, "publish"), body: ["agents": agents])
    }

    func discardDraft(_ name: String) async throws {
        _ = try await skillsRequest("DELETE", Self.skillPath("drafts", name))
    }

    func dismissSkillRequest(_ id: String) async throws {
        _ = try await skillsRequest("POST", Self.skillPath("requests", id, "dismiss"), body: [:])
    }

    func skillJob(_ id: String) async throws -> SkillJob {
        try decode(SkillJob.self, try await skillsRequest("GET", Self.skillPath("jobs", id)))
    }

    func setSkillKind(key: String, kind: String?) async throws {
        _ = try await skillsRequest("PUT", "/skills/kinds", body: ["key": key, "kind": kind ?? NSNull()])
    }

    func skillText(_ name: String) async throws -> String {
        try decode(SkillTextEnvelope.self, try await skillsRequest("GET", Self.skillPath(name, "text"))).markdown
    }

    func archiveSkill(_ name: String) async throws {
        _ = try await skillsRequest("POST", Self.skillPath(name, "archive"), body: [:])
    }

    func restoreSkill(id: String) async throws {
        _ = try await skillsRequest("POST", "/skills/archived/restore", body: ["id": id])
    }

    func syncSkillPages() async throws -> Int {
        let wrote = try decode(SkillPagesEnvelope.self, try await skillsRequest("POST", "/skills/pages", body: [:]))
        return wrote.created.count + wrote.adopted.count
    }
}

/// The sentence a refusal carries (`{"detail": "…"}`), or a plain one when the backend could not be reached.
enum SkillsError {
    static func words(_ error: Error) -> String {
        if case APIError.httpError(_, let body) = error,
           let data = body.data(using: .utf8),
           let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let detail = object["detail"] as? String, !detail.isEmpty {
            return detail
        }
        if case APIError.serverUnreachable = error { return Copy.Skills.unreachable }
        if (error as? URLError) != nil { return Copy.Skills.unreachable }
        return Copy.Skills.somethingWrong
    }
}
