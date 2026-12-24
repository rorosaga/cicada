import Foundation

/// G291: one of the person's own accounts on a source, as the backend knows it (`save_accounts.known`). Never the account
/// that posted something: that is a save's `author`.
struct OwnAccount: Decodable, Hashable, Sendable {
    /// The name as kept, what the routes filter by.
    var handle: String
    /// The name as the site writes it ("@name", "u/name", an email).
    var name: String
    var count: Int
    var profileUrl: String?
    private var picture: String?

    init(handle: String, name: String? = nil, count: Int = 0, profileUrl: String? = nil, picture: String? = nil) {
        self.handle = handle; self.name = name ?? "@" + handle; self.count = count
        self.profileUrl = profileUrl; self.picture = picture
    }

    enum CodingKeys: String, CodingKey { case handle, name, count, profileUrl, picture }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        handle = try c.decode(String.self, forKey: .handle)
        name = (try? c.decodeIfPresent(String.self, forKey: .name)) ?? "@" + handle
        count = (try? c.decodeIfPresent(Int.self, forKey: .count)) ?? 0
        profileUrl = try? c.decodeIfPresent(String.self, forKey: .profileUrl)
        picture = try? c.decodeIfPresent(String.self, forKey: .picture)
    }

    static let pictureRoute = "/sources/accounts/picture?"

    /// Only Cicada's own route: whatever else an answer names is never asked for.
    var picturePath: String? {
        guard let picture, picture.count <= 400, picture.hasPrefix(Self.pictureRoute), !picture.contains(".."),
              picture.allSatisfy({ $0.isASCII && !$0.isWhitespace }) else { return nil }
        return picture
    }

    /// The accounts a view tells apart: none while there is one.
    static func several(_ accounts: [OwnAccount]) -> [OwnAccount] { accounts.count > 1 ? accounts : [] }

    /// The accounts a row's names (`savedFrom`) are.
    static func named(_ names: [String]?, in accounts: [OwnAccount]) -> [OwnAccount] {
        let wanted = Set((names ?? []).map { $0.lowercased() })
        return accounts.filter { wanted.contains($0.name.lowercased()) }
    }
}
