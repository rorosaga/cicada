import Foundation

/// G260 S3 — `GET /sources/saved/{id}/like`: the saves that look like one save, from every source, by its picture
/// (else its words), best first. The same body an agent reads through `cicada_find_saved`. Read when a save's card
/// opens on Sources › Saved; not a Store domain and never kept.
struct LookAlike: Codable, Hashable, Identifiable, Sendable {
    let id: String
    let title: String
    let url: String?
    let site: String?
    /// `/entities/{id}/preview?v=…` (or a video's still): loaded with the bearer by `StoredPreview`.
    let picture: String?
    let score: Double
}

struct LookAlikes: Codable, Equatable, Sendable {
    enum Basis: String, Codable, Sendable { case picture, words }

    let of: String
    /// Nil: the save has neither a picture nor words of its own in the index yet.
    let basis: Basis?
    let items: [LookAlike]

    static let shown = 8

    static func path(_ id: String, k: Int = shown) -> String {
        var allowed = CharacterSet.urlPathAllowed
        allowed.remove(charactersIn: "/?#")
        let encoded = id.addingPercentEncoding(withAllowedCharacters: allowed) ?? id
        return "/sources/saved/\(encoded)/like?k=\(k)"
    }
}

/// On a protocol so a test or an offscreen render fakes it.
protocol LookAlikesAPI: Sendable {
    func fetchLookAlikes(of id: String) async throws -> LookAlikes?
}

extension APIClient: LookAlikesAPI {
    func fetchLookAlikes(of id: String) async throws -> LookAlikes? {
        let result: Conditional<LookAlikes> = try await getConditional(LookAlikes.path(id), etag: nil)
        return result.value
    }
}
