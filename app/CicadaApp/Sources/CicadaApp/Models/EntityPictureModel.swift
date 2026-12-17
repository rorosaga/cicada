import Foundation

/// C11 (G146, round-4 decision 9) — which rung of the picture precedence a page's picture came from. The server
/// resolves it (`api/services/entity_picture.py`); `EntityPictureResolver` below is its twin.
enum PictureSource: String, Codable, Sendable, CaseIterable {
    case upload, initials, contacts, logo, thumbnail
    /// G159 (2026-10-09) — a person's public-profile photo, fetched once by the server from an identifier already on the
    /// page and served from Cicada's own copy (`/entities/{id}/photo`).
    case profile
    /// 2026-10-16 — the photo the page's ticked Messages chat shares ("Share Name and Photo"), read by the app, kept by
    /// the server outside every bank and served at the chat's linked page (`messages_photos`): rung 2a, after Contacts.
    case messages
}

/// A page's resolved picture. `url` is nil only for `initials` — the person chose the monogram.
struct EntityPictureRef: Equatable, Hashable, Sendable {
    var url: String?
    var source: PictureSource

    /// The wire pair (`picture`, `pictureSource`). Nil when the server sent no rung, or an image rung without a URL: a
    /// malformed answer draws the fallback, never a broken image (plan R-PE5).
    static func wire(url: String?, source: String?) -> EntityPictureRef? {
        guard let raw = source, let source = PictureSource(rawValue: raw) else { return nil }
        if source == .initials { return EntityPictureRef(url: nil, source: .initials) }
        guard let url, !url.isEmpty else { return nil }
        return EntityPictureRef(url: url, source: source)
    }
}

/// The rung inputs the server resolved from — on `GET /entities/{id}` and every picture write's answer, so the app can
/// paint a removal before the server answers (R-PE10). `logo` is already the rung's eligibility AND availability.
struct PictureInputs: Codable, Equatable, Hashable, Sendable {
    var type: String
    var choice: String?
    var uploadSha: String?
    var contactsSha: String?
    var logo: Bool
    var thumbnail: String?
    /// G159 — the public-profile rung: offered (decided server-side, like `logo`) and the stored copy's hash.
    var profile: Bool
    var profileSha: String?
    /// Review B1 — the identifiers' hash, which names the photo's URL until a copy is stored.
    var profileKey: String?
    /// Rung 2a (2026-10-16) — the hash of the photo the page's Messages chat shares.
    var messagesSha: String?

    init(type: String, choice: String? = nil, uploadSha: String? = nil, contactsSha: String? = nil,
         logo: Bool = false, thumbnail: String? = nil, profile: Bool = false, profileSha: String? = nil,
         profileKey: String? = nil, messagesSha: String? = nil) {
        self.type = type
        self.choice = choice
        self.uploadSha = uploadSha
        self.contactsSha = contactsSha
        self.logo = logo
        self.thumbnail = thumbnail
        self.profile = profile
        self.profileSha = profileSha
        self.profileKey = profileKey
        self.messagesSha = messagesSha
    }

    enum CodingKeys: String, CodingKey { case type, choice, uploadSha, contactsSha, logo, thumbnail, profile, profileSha,
                                                profileKey, messagesSha }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        type = (try? c.decodeIfPresent(String.self, forKey: .type)) ?? "concept"
        choice = (try? c.decodeIfPresent(String.self, forKey: .choice)) ?? nil
        uploadSha = (try? c.decodeIfPresent(String.self, forKey: .uploadSha)) ?? nil
        contactsSha = (try? c.decodeIfPresent(String.self, forKey: .contactsSha)) ?? nil
        logo = (try? c.decodeIfPresent(Bool.self, forKey: .logo)) ?? false
        thumbnail = (try? c.decodeIfPresent(String.self, forKey: .thumbnail)) ?? nil
        profile = (try? c.decodeIfPresent(Bool.self, forKey: .profile)) ?? false
        profileSha = (try? c.decodeIfPresent(String.self, forKey: .profileSha)) ?? nil
        profileKey = (try? c.decodeIfPresent(String.self, forKey: .profileKey)) ?? nil
        messagesSha = (try? c.decodeIfPresent(String.self, forKey: .messagesSha)) ?? nil
    }
}

/// The twin of `entity_picture.resolve` (R-PE3): one precedence, one table — `api/tests/fixtures/entity_picture.json`
/// runs on both sides, so a rung added on one side only turns the other red (the `timeline_state.json` precedent).
/// A person reaches rungs 1–2b only (upload or initials, Contacts, the photo their Messages chat shares, a public-profile
/// photo), a `tool` page the chat's photo then a logo, a media page only its stored preview, everything else only a logo.
enum EntityPictureResolver {
    /// RFC 3986's unreserved set — exactly what Python's `quote(s, safe="")` leaves alone.
    private static let unreserved = CharacterSet(
        charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")

    static func resolve(id: String, _ i: PictureInputs) -> EntityPictureRef? {
        let path = "/entities/\(quote(id))"
        if i.choice == "upload", isSha(i.uploadSha), let sha = i.uploadSha {
            return EntityPictureRef(url: "\(path)/picture?v=\(sha)", source: .upload)
        }
        if i.choice == "initials" { return EntityPictureRef(url: nil, source: .initials) }
        // Rung 2a: only the page types a chat's correspondent can be (`entity_picture.MESSAGES_TYPES`).
        let messages: EntityPictureRef? = messagesTypes.contains(i.type) && isSha(i.messagesSha)
            ? i.messagesSha.map { EntityPictureRef(url: "\(path)/picture?v=\($0)", source: .messages) } : nil
        if i.type == "person" {
            if isSha(i.contactsSha), let sha = i.contactsSha {
                return EntityPictureRef(url: "\(path)/picture?v=\(sha)", source: .contacts)
            }
            if let messages { return messages }
            guard i.profile else { return nil }
            // The stored bytes name it once there are any; until then the identifiers do, so a changed identifier is a
            // new URL and `PictureStore`'s disk cache can never pin a stale photo (review B1).
            let version: String
            if isSha(i.profileSha), let sha = i.profileSha {
                version = "?v=\(sha)"
            } else if isKey(i.profileKey), let key = i.profileKey {
                version = "?k=\(key)"
            } else {
                version = ""
            }
            return EntityPictureRef(url: "\(path)/photo\(version)", source: .profile)
        }
        if i.type == "media" {
            // The preview's key (`media_preview.Source.key`), never a URL: the stored copy on Cicada's own API.
            guard isSha(i.thumbnail), let key = i.thumbnail else { return nil }
            return EntityPictureRef(url: "\(path)/preview?v=\(key)", source: .thumbnail)
        }
        if let messages { return messages }
        return i.logo ? EntityPictureRef(url: "\(path)/logo", source: .logo) : nil
    }

    /// What shows once the person's own choice is gone — a removal's paint (R-PE10), DELETE's answer.
    static func detected(id: String, _ i: PictureInputs) -> EntityPictureRef? {
        var bare = i
        bare.choice = nil
        bare.uploadSha = nil
        return resolve(id: id, bare)
    }

    static let messagesTypes: Set<String> = ["person", "tool"]

    static func quote(_ id: String) -> String { id.addingPercentEncoding(withAllowedCharacters: unreserved) ?? id }

    static func isSha(_ value: String?) -> Bool {
        guard let value, value.unicodeScalars.count == 12 else { return false }
        return value.unicodeScalars.allSatisfy { ("0"..."9").contains($0) || ("a"..."f").contains($0) }
    }

    /// A people-photo identifier key: 16 lowercase hex (`person_photo.identity_key`).
    static func isKey(_ value: String?) -> Bool {
        guard let value, value.unicodeScalars.count == 16 else { return false }
        return value.unicodeScalars.allSatisfy { ("0"..."9").contains($0) || ("a"..."f").contains($0) }
    }

    static func isHTTPS(_ value: String?) -> Bool {
        guard let value, value.hasPrefix("https://"), value.unicodeScalars.count <= 2048 else { return false }
        return !value.unicodeScalars.contains { CharacterSet.whitespacesAndNewlines.contains($0) }
    }
}

/// R-PE6 — how a picture URL is loaded: a path on Cicada's own API with the bearer, a provider's https thumbnail with
/// nothing of Cicada's. Anything else is never loaded. Since media previews are stored by the backend
/// (`/entities/{id}/preview?v=…`) no resolved picture is `.external`; the case stays for an older backend's graph.
enum PictureURL: Hashable, Sendable {
    case api(path: String)
    case external(URL)

    static func parse(_ raw: String?) -> PictureURL? {
        guard let raw, !raw.isEmpty else { return nil }
        // `/design/<id>/image` (design taste, 2026-10-14): a saved look's screenshot, from the bank through the API.
        // `/explore/captures/…/thumb` (G191 v3): a site capture's thumbnail, from the bank (the bookmark history).
        // `/capture/pictures/<episode>` (2026-12-01): a picture saved from the phone, from outside the bank.
        if raw.hasPrefix("/entities/") || raw.hasPrefix("/design/") || raw.hasPrefix("/explore/captures/")
            || raw.hasPrefix("/capture/pictures/"),
           !raw.contains(".."), !raw.contains("//") {
            return .api(path: raw)
        }
        if EntityPictureResolver.isHTTPS(raw), let url = URL(string: raw), url.scheme == "https", url.host != nil {
            return .external(url)
        }
        return nil
    }

    var cacheKey: String {
        switch self {
        case .api(let path): "api:\(path)"
        case .external(let url): "ext:\(url.absoluteString)"
        }
    }
}

/// What every picture write answers (C11): the page's picture after it, and its inputs.
struct EntityPictureAnswer: Decodable, Equatable, Sendable {
    var entityId: String
    var picture: String?
    var pictureSource: String?
    var pictureInputs: PictureInputs?

    var ref: EntityPictureRef? { EntityPictureRef.wire(url: picture, source: pictureSource) }

    init(entityId: String, picture: String?, pictureSource: String?, pictureInputs: PictureInputs?) {
        self.entityId = entityId
        self.picture = picture
        self.pictureSource = pictureSource
        self.pictureInputs = pictureInputs
    }

    enum CodingKeys: String, CodingKey { case entityId, picture, pictureSource, pictureInputs }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        entityId = (try? c.decodeIfPresent(String.self, forKey: .entityId)) ?? ""
        picture = (try? c.decodeIfPresent(String.self, forKey: .picture)) ?? nil
        pictureSource = (try? c.decodeIfPresent(String.self, forKey: .pictureSource)) ?? nil
        pictureInputs = (try? c.decodeIfPresent(PictureInputs.self, forKey: .pictureInputs)) ?? nil
    }
}
