import Foundation
import CicadaUI

/// G249 (owner 2026-11-30) — a saved link's episode read as the post it is (`GET /episodes/{id}/text` → `post`,
/// `post_card.of` on the backend). The app only draws it: who, when, the words, the picture Cicada stores, the person's
/// reason and the real link. `url` is nil while the save holds a placeholder address (`placeholder`, ruling 77e).
struct EpisodePost: Codable, Hashable {
    var platform: String? = nil
    var url: String? = nil
    var placeholder: Bool = false
    var author: String? = nil
    var context: [String] = []
    var posted: String? = nil
    var title: String? = nil
    var text: String = ""
    var reason: String? = nil
    var reasonAt: String? = nil
    var reasonInherited: Bool = false
    var note: String? = nil
    var folder: String? = nil
    var saved: String? = nil
    var site: String? = nil
    var preview: String? = nil
    var mediaEntityId: String? = nil
    /// What became of a picture saved for its design (`save_looks.status`): a plain sentence, nil until Sleep judged it.
    var look: LookNote? = nil

    struct LookNote: Codable, Hashable {
        var state: String? = nil
        var message: String? = nil
    }

    init(platform: String? = nil, url: String? = nil, placeholder: Bool = false, author: String? = nil,
         context: [String] = [], posted: String? = nil, title: String? = nil, text: String = "",
         reason: String? = nil, note: String? = nil, folder: String? = nil, saved: String? = nil,
         site: String? = nil, preview: String? = nil) {
        self.platform = platform; self.url = url; self.placeholder = placeholder; self.author = author
        self.context = context; self.posted = posted; self.title = title; self.text = text; self.reason = reason
        self.note = note; self.folder = folder; self.saved = saved; self.site = site; self.preview = preview
    }

    /// Tolerant: a field an older or newer backend sends differently is read as absent, never a failed document.
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func s(_ k: CodingKeys) -> String? {
            guard let v = (try? c.decodeIfPresent(String.self, forKey: k)) ?? nil else { return nil }
            let t = v.trimmingCharacters(in: .whitespacesAndNewlines)
            return t.isEmpty ? nil : t
        }
        platform = s(.platform); url = s(.url); author = s(.author); posted = s(.posted); title = s(.title)
        reason = s(.reason); reasonAt = s(.reasonAt); note = s(.note); folder = s(.folder); saved = s(.saved)
        site = s(.site); preview = s(.preview); mediaEntityId = s(.mediaEntityId)
        placeholder = (try? c.decodeIfPresent(Bool.self, forKey: .placeholder)) ?? false
        reasonInherited = (try? c.decodeIfPresent(Bool.self, forKey: .reasonInherited)) ?? false
        look = (try? c.decodeIfPresent(LookNote.self, forKey: .look)) ?? nil
        if look?.message?.isEmpty != false { look = nil }
        context = (try? c.decodeIfPresent([String].self, forKey: .context)) ?? []
        text = ((try? c.decodeIfPresent(String.self, forKey: .text)) ?? nil) ?? ""
    }
}

/// G249 — a saved post's compact card on a queue row (`post_card.brief`).
struct EpisodePostBrief: Codable, Hashable {
    var author: String? = nil
    var excerpt: String? = nil
    var preview: String? = nil
    var placeholder: Bool = false
}

/// One table of what differs between sources, so there is one card and not one per site: the site's name, what its
/// post is called, the button's words, whether its pictures can be shown here, and how its author is written.
/// A site not listed is a web page. Pure (`PostCardTests`).
struct PostPlatform: Equatable {
    let key: String
    /// "LinkedIn", "X" — the site's own name.
    let name: String
    /// What one item is called there: "post", "pin", "repository", "video", "page".
    let noun: String
    /// The primary button.
    let openTitle: String
    /// A site Cicada never fetches (a login wall, ruling 14): a post's pictures and video stay there, and the card says
    /// so instead of drawing an empty box (DR-37).
    let walled: Bool

    static func of(_ raw: String?) -> PostPlatform {
        // A site key is a name ("linkedin") or, for a site with no family mark, its host ("youtube.com").
        var key = (raw ?? "").lowercased()
        if key.hasPrefix("www.") { key.removeFirst(4) }
        for suffix in [".com", ".net", ".org", ".tv"] where key.hasSuffix(suffix) { key.removeLast(suffix.count) }
        switch key {
        case "linkedin": return .init(key: key, name: "LinkedIn", noun: "post", openTitle: "Open on LinkedIn", walled: true)
        case "x", "twitter": return .init(key: "x", name: "X", noun: "post", openTitle: "Open on X", walled: true)
        case "instagram": return .init(key: key, name: "Instagram", noun: "post", openTitle: "Open on Instagram", walled: true)
        case "tiktok": return .init(key: key, name: "TikTok", noun: "video", openTitle: "Open on TikTok", walled: true)
        case "threads": return .init(key: key, name: "Threads", noun: "post", openTitle: "Open on Threads", walled: true)
        case "facebook": return .init(key: key, name: "Facebook", noun: "post", openTitle: "Open on Facebook", walled: true)
        case "reddit": return .init(key: key, name: "Reddit", noun: "post", openTitle: "Open on Reddit", walled: true)
        case "pinterest": return .init(key: key, name: "Pinterest", noun: "pin", openTitle: "Open pin", walled: false)
        case "substack": return .init(key: key, name: "Substack", noun: "post", openTitle: "Read on Substack", walled: false)
        case "github": return .init(key: key, name: "GitHub", noun: "repository", openTitle: "Open on GitHub", walled: false)
        case "youtube": return .init(key: key, name: "YouTube", noun: "video", openTitle: "Watch on YouTube", walled: false)
        case "medium": return .init(key: key, name: "Medium", noun: "story", openTitle: "Read on Medium", walled: false)
        // A screenshot or photo saved from the phone: no site, no link, the picture itself is the post.
        case "picture": return .init(key: key, name: "", noun: "picture", openTitle: "", walled: false)
        default: return .init(key: raw ?? "", name: "", noun: "page", openTitle: "Open page", walled: false)
        }
    }

    /// A picture saved from the phone: drawn as the picture with its reason, with no author, site or link.
    var isPicture: Bool { key == "picture" }

    /// The Reader's header for a post: "LinkedIn post", "Pin on Pinterest", else "Saved page".
    var headerTitle: String {
        if isPicture { return Copy.PostCard.savedPicture }
        guard !name.isEmpty else { return Copy.PostCard.savedPage }
        switch noun {
        case "pin": return "Pin on \(name)"
        case "repository": return "Repository on \(name)"
        case "video": return "\(name) video"
        default: return "\(name) \(noun)"
        }
    }
}

/// What the card draws, decided with no view in it (`PostCardTests`).
enum PostCardText {
    /// How many lines the words show before "See more".
    static let collapsedLines = 10
    /// Past this many characters, or more lines than `collapsedLines`, the words fold.
    static let foldChars = 600

    static func folds(_ text: String) -> Bool {
        text.count > foldChars || text.split(separator: "\n", omittingEmptySubsequences: false).count > collapsedLines
    }

    /// The avatar's letter: the author's first letter or digit (skipping "@"), else the site's.
    static func initial(_ post: EpisodePost, platform: PostPlatform) -> String {
        let source = post.author ?? (platform.name.isEmpty ? (post.site ?? "") : platform.name)
        return source.first { $0.isLetter || $0.isNumber }.map { String($0).uppercased() } ?? "•"
    }

    /// "Nov 27, 2026" for the post's own day; nil when the record has none (never a guess).
    static func postedDay(_ raw: String?) -> String? {
        guard let raw, let date = day.date(from: String(raw.prefix(10))) else { return nil }
        return shown.string(from: date)
    }

    /// The quiet footer: "Saved Nov 30, 2026 · Saved Items" — the save's own facts, never the body.
    static func footer(_ post: EpisodePost) -> String {
        var parts: [String] = []
        if let saved = postedDay(post.saved) { parts.append(Copy.PostCard.savedOn(saved)) }
        if let folder = post.folder { parts.append(folder) }
        return parts.joined(separator: " · ")
    }

    /// notch_posts' `unsavedAt` as the badge's words: "Unsaved Nov 30"; nil while still saved.
    static func unsaved(_ raw: String?) -> String? {
        guard let raw, !raw.isEmpty else { return nil }
        let date = iso.date(from: raw) ?? isoFraction.date(from: raw) ?? day.date(from: String(raw.prefix(10)))
        guard let date else { return Copy.PostCard.unsaved }
        return Copy.PostCard.unsavedOn(short.string(from: date))
    }

    /// The link the button opens: only a real http(s) address, never the placeholder.
    static func openURL(_ post: EpisodePost) -> URL? {
        guard !post.placeholder, let raw = post.url, let url = URL(string: raw),
              let scheme = url.scheme?.lowercased(), scheme == "https" || scheme == "http", url.host() != nil
        else { return nil }
        return url
    }

    private static let day: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()
    private static let shown: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "MMM d, yyyy"
        return f
    }()
    private static let short: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "MMM d"
        return f
    }()
    private static let iso: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()
    private static let isoFraction: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()
}
