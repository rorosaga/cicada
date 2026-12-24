import Foundation
import CicadaUI

/// G161 — one thing a source brought in, by name: `GET /sources/channels/{id}/items`' row. Titles only — never a
/// body; for Contacts the matched page's name and nothing from the card. `day` is an absolute `YYYY-MM-DD` (DR-58: the
/// relative word is made when read).
struct ChannelItem: Codable, Hashable, Identifiable, Sendable {
    enum Kind: String, Sendable { case episode, media, page, chat, unknown }

    let kind: Kind
    let id: String
    let title: String
    let day: String?
    /// G191 v4 — a bookmark channel's link that left the browser: when a sync first saw it gone (aware ISO). Nil for
    /// every other row and from an older backend.
    var left: String? = nil
    /// Sources v3 — a saved link's bare host ("example.com"), for the row's line; never the URL. Nil for other rows.
    var host: String? = nil
    /// Sources v3 — the key the site's mark is asked under (`SiteIcon`; a walled family's name, else the domain).
    var site: String? = nil
    /// Sources v3 — the newest answer to "What made you save this?" (G191), when the person gave one.
    var why: ChannelItemWhy? = nil
    /// Sources v4 — a Messages sitting's chat: who it is with and its photo's hash (the row's face). Nil elsewhere.
    var chat: ChannelItemChat? = nil
    /// Sources v4 — a watched day's video count (the row opens to that day's videos). Nil for every other row.
    var videos: Int? = nil
    /// Sources v4 (review of #358) — a Messages chat's sitting count (the row opens to its sittings).
    var sittings: Int? = nil
    /// marks-2 (owner 2026-10-20) — a saved YouTube video: the row draws its still, asked by this page's id
    /// (`GET /sources/saved/{id}/still`). Nil for every other row and from an older backend.
    var video: Bool? = nil
    /// Ruling 39 — the day Cicada received the item, sent only when it is days after `day` (the item's own date: a
    /// feed's back catalogue, an old bookmark). Nil for every other row and from an older backend.
    var received: String? = nil
    /// chats-ux-v2 (#559) — a chat row's message count over its sittings (absent for sittings written before counts
    /// were kept) and whether it is a group chat. Nil for every other row and from an older backend.
    var messages: Int? = nil
    var group: Bool? = nil
    /// 2026-11-03 (`channel_items._chat_rows`) — a chat row: whether the chat is ticked now (its green dot), whether
    /// the person pinned it (it lists first), when its newest stored message was said (`last_at`, the apps' order) and
    /// when Cicada last stored its words (`synced_at`), both aware ISO instants. Nil elsewhere and from an older backend.
    var ticked: Bool? = nil
    var pinned: Bool? = nil
    var lastAt: String? = nil
    var syncedAt: String? = nil
    /// 2026-11-04 — a meeting row: how long the meeting ran, in seconds, when its recorder wrote it down.
    var durationS: Int? = nil
    /// Ruling 61 — a book's row: it opens the book's page, and draws `cover` (Cicada's own path to the stored picture)
    /// or nothing at all, never a stand-in. Nil for every other row and from an older backend.
    var book: Bool? = nil
    var cover: String? = nil
    /// G161 (ROR-111) — the kind of place this item lives in (`ItemPlaceKind`), when one is known. Never the place
    /// itself: `ItemPlaceControl` asks for that on the click.
    var place: String? = nil
    /// G245 (plan 2.2) — a saved item's other lists (`["Bookmarks", "Likes"]`: the labels of every list the item is on,
    /// from the union its media page holds), the site's own folder names (`save_folders`), how deep it goes
    /// (`kept` · `read` · later `asked`, `watched`) and the post's own day when the list showed one (`posted`; `day`
    /// stays "kept on"). Nil for every other row and from a backend that does not send them yet.
    var lists: [String]? = nil
    var folders: [String]? = nil
    var depth: String? = nil
    var posted: String? = nil
    /// Who wrote the post, when the list showed one (the item card leads its footer with it). The backend sends none
    /// today; a row without one simply says less.
    var author: String? = nil
    /// G291: which of the person's own accounts it came from, sent only where they have several there.
    var savedFrom: [String]? = nil
    /// G246 (ruling 81) — what "Keep as a page" may offer on this row: `row` (a post drawn under its list) or `kept` (the
    /// person's own click holds its page). Nil for every other row, from an older backend and while the posts-as-rows
    /// switch is off — so a row draws no control it was not told to.
    var keep: String? = nil

    /// A.4 (G245) — a Notes row's one-line preview (the first line of its text after the title; nothing for a note of one
    /// line) and the instant Notes last modified it (aware ISO), which the list is ordered by. Nil elsewhere and from an
    /// older backend.
    var snippet: String? = nil
    var modifiedAt: String? = nil

    enum CodingKeys: String, CodingKey {
        case kind, id, title, day, left, host, site, why, chat, videos, sittings, video, received, messages, group
        case ticked, pinned, book, cover, place, lists, folders, depth, posted, author, savedFrom, keep, snippet, modifiedAt
        case lastAt = "last_at"
        case syncedAt = "synced_at"
        case durationS = "duration_s"
    }

    init(kind: Kind, id: String, title: String, day: String? = nil, left: String? = nil, host: String? = nil,
         site: String? = nil, why: ChannelItemWhy? = nil, chat: ChannelItemChat? = nil, videos: Int? = nil,
         video: Bool? = nil) {
        self.kind = kind; self.id = id; self.title = title; self.day = day; self.left = left
        self.host = host; self.site = site; self.why = why; self.chat = chat; self.videos = videos
        self.video = video
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        kind = Kind(rawValue: (try c.decodeIfPresent(String.self, forKey: .kind)) ?? "") ?? .unknown
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? ""
        day = try c.decodeIfPresent(String.self, forKey: .day)
        left = try? c.decodeIfPresent(String.self, forKey: .left)
        // Lenient: an older backend sends none of these, and a malformed one drops the field, never the row.
        host = try? c.decodeIfPresent(String.self, forKey: .host)
        site = try? c.decodeIfPresent(String.self, forKey: .site)
        why = try? c.decodeIfPresent(ChannelItemWhy.self, forKey: .why)
        chat = try? c.decodeIfPresent(ChannelItemChat.self, forKey: .chat)
        videos = try? c.decodeIfPresent(Int.self, forKey: .videos)
        sittings = try? c.decodeIfPresent(Int.self, forKey: .sittings)
        video = try? c.decodeIfPresent(Bool.self, forKey: .video)
        book = try? c.decodeIfPresent(Bool.self, forKey: .book)
        cover = try? c.decodeIfPresent(String.self, forKey: .cover)
        received = try? c.decodeIfPresent(String.self, forKey: .received)
        messages = try? c.decodeIfPresent(Int.self, forKey: .messages)
        group = try? c.decodeIfPresent(Bool.self, forKey: .group)
        ticked = try? c.decodeIfPresent(Bool.self, forKey: .ticked)
        pinned = try? c.decodeIfPresent(Bool.self, forKey: .pinned)
        lastAt = try? c.decodeIfPresent(String.self, forKey: .lastAt)
        syncedAt = try? c.decodeIfPresent(String.self, forKey: .syncedAt)
        durationS = try? c.decodeIfPresent(Int.self, forKey: .durationS)
        place = try? c.decodeIfPresent(String.self, forKey: .place)
        lists = Self.words(try? c.decodeIfPresent([String].self, forKey: .lists))
        folders = Self.words(try? c.decodeIfPresent([String].self, forKey: .folders))
        depth = try? c.decodeIfPresent(String.self, forKey: .depth)
        posted = try? c.decodeIfPresent(String.self, forKey: .posted)
        author = try? c.decodeIfPresent(String.self, forKey: .author)
        savedFrom = Self.words(try? c.decodeIfPresent([String].self, forKey: .savedFrom))
        keep = try? c.decodeIfPresent(String.self, forKey: .keep)
        snippet = try? c.decodeIfPresent(String.self, forKey: .snippet)
        modifiedAt = try? c.decodeIfPresent(String.self, forKey: .modifiedAt)
    }

    /// A list of words with the blanks and repeats dropped; nil when nothing is left (a row that names no list).
    private static func words(_ raw: [String]?) -> [String]? {
        guard let raw else { return nil }
        var seen = Set<String>()
        let out = raw.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty && seen.insert($0).inserted }
        return out.isEmpty ? nil : out
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(kind.rawValue, forKey: .kind)
        try c.encode(id, forKey: .id)
        try c.encode(title, forKey: .title)
        try c.encodeIfPresent(day, forKey: .day)
        try c.encodeIfPresent(place, forKey: .place)
        try c.encodeIfPresent(left, forKey: .left)
        try c.encodeIfPresent(host, forKey: .host)
        try c.encodeIfPresent(site, forKey: .site)
        try c.encodeIfPresent(why, forKey: .why)
        try c.encodeIfPresent(chat, forKey: .chat)
        try c.encodeIfPresent(videos, forKey: .videos)
        try c.encodeIfPresent(sittings, forKey: .sittings)
        try c.encodeIfPresent(video, forKey: .video)
        try c.encodeIfPresent(received, forKey: .received)
        try c.encodeIfPresent(messages, forKey: .messages)
        try c.encodeIfPresent(group, forKey: .group)
        try c.encodeIfPresent(ticked, forKey: .ticked)
        try c.encodeIfPresent(pinned, forKey: .pinned)
        try c.encodeIfPresent(lastAt, forKey: .lastAt)
        try c.encodeIfPresent(syncedAt, forKey: .syncedAt)
        try c.encodeIfPresent(durationS, forKey: .durationS)
        try c.encodeIfPresent(lists, forKey: .lists)
        try c.encodeIfPresent(folders, forKey: .folders)
        try c.encodeIfPresent(depth, forKey: .depth)
        try c.encodeIfPresent(posted, forKey: .posted)
        try c.encodeIfPresent(author, forKey: .author)
        try c.encodeIfPresent(keep, forKey: .keep)
        try c.encodeIfPresent(snippet, forKey: .snippet)
        try c.encodeIfPresent(modifiedAt, forKey: .modifiedAt)
    }
}

/// Sources v4 — the chat a Messages row came from: the app's conversation hash, who it is with, and the stored
/// photo's hash when the chat shares one (`GET /sources/messages/chats/{id}/photo?v=`).
///
/// 2026-11-03 — `picture`: the page the chat stands for draws its face by the one precedence (the person's own chat →
/// the owner's page; a linked correspondent → their page), an API path on Cicada (`/entities/<id>/picture?v=…` or
/// `/photo…`); it outranks `photo`. Nil when the chat stands for no page with a picture.
struct ChannelItemChat: Codable, Hashable, Sendable {
    let id: String
    let label: String
    var photo: String? = nil
    var picture: String? = nil
}

/// Sources v3 — why the person saved a link, as a row shows it: the reasons they tapped ("The design") and their own
/// words, one line (`channel_items._why`; the whole answer lives on the item's page).
struct ChannelItemWhy: Codable, Hashable, Sendable {
    var labels: [String] = []
    var text: String? = nil

    init(labels: [String] = [], text: String? = nil) { self.labels = labels; self.text = text }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        labels = (try? c.decodeIfPresent([String].self, forKey: .labels)) ?? []
        text = try? c.decodeIfPresent(String.self, forKey: .text)
    }

    enum CodingKeys: String, CodingKey { case labels, text }
}

/// One page of a channel's items, newest first. `total` is the list's own count — the server never promises it
/// equals the row's number (a notes index keeps deleted notes; a calendar keeps events that left the window).
struct ChannelItemsPage: Codable, Hashable, Sendable {
    let channel: String
    let total: Int
    let offset: Int
    let items: [ChannelItem]
    /// source-page-v3 — the channel's whole count whatever the search (`total` is the matches' count under one).
    var all: Int? = nil
    /// source-page-v3 — the day (`YYYY-MM-DD`) the newest item came in (ruling 39: the received day when later).
    var latest: String? = nil
    /// A.4 — Notes only: whether the last read could tell which notes are pinned (the app reads pins only with Full Disk
    /// Access it already holds). Nil from an older backend and before any read said; false is the page's cue to say so.
    var pinsRead: Bool? = nil

    enum CodingKeys: String, CodingKey { case channel, total, offset, items, all, latest, pinsRead }

    init(channel: String, total: Int, offset: Int = 0, items: [ChannelItem], all: Int? = nil, latest: String? = nil) {
        self.channel = channel; self.total = total; self.offset = offset; self.items = items
        self.all = all; self.latest = latest
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        channel = try c.decodeIfPresent(String.self, forKey: .channel) ?? ""
        items = try c.decodeIfPresent([ChannelItem].self, forKey: .items) ?? []
        total = try c.decodeIfPresent(Int.self, forKey: .total) ?? items.count
        offset = try c.decodeIfPresent(Int.self, forKey: .offset) ?? 0
        all = try? c.decodeIfPresent(Int.self, forKey: .all)
        latest = try? c.decodeIfPresent(String.self, forKey: .latest)
        pinsRead = try? c.decodeIfPresent(Bool.self, forKey: .pinsRead)
    }
}

/// What the list shows for one channel: every row loaded so far and the list's total.
struct ChannelItemsList: Equatable, Sendable {
    var items: [ChannelItem]
    var total: Int
    /// source-page-v3 — the channel's whole count and the day its newest item came in (nil from an older backend).
    var all: Int? = nil
    var latest: String? = nil

    var hasMore: Bool { items.count < total }
}

/// Where a row opens (G161). Pure, so the mapping is tested without a view: a captured document opens in the Reader,
/// a saved item in the Feed's detail column, a person's page as its card.
enum CapturedItemRoute: Equatable {
    case reader(episode: String, title: String)
    case feed(mediaEntityId: String)
    case entity(String)

    static func of(_ item: ChannelItem) -> CapturedItemRoute? {
        guard !item.id.isEmpty else { return nil }
        switch item.kind {
        case .episode: return .reader(episode: item.id, title: item.title)
        case .media: return .feed(mediaEntityId: item.id)
        case .page: return .entity(item.id)
        case .chat, .unknown: return nil   // a chat opens in place to its sittings (`ChatSittingsRow`)
        }
    }
}

/// The list's pure rules (DR-39, DR-58).
enum CapturedItems {
    /// Rows a page brings: the first twenty, then twenty more per "Show more".
    static let pageSize = 20

    /// DR-39 — collapsed by default, remembered per viewer per channel.
    static func openKey(_ channel: String) -> String { "cicada.sources.capturedOpen.\(channel)" }

    /// The row's compact age ("9d", "4w"), or the date for a day still ahead (a calendar event); the full date is its
    /// `.help`. Nil with no day — the row then shows no age rather than a guess.
    static func age(_ item: ChannelItem, today: ISODay, locale: Locale = .autoupdatingCurrent)
        -> (text: String, help: String)? {
        guard let day = ISODay(item.day) else { return nil }
        let text = day > today ? RelativeDay.absolute(day, today: today, locale: locale)
                               : RelativeDay.compactAge(day, today: today)
        return (text, withReceived(RelativeDay.full(day, locale: locale), item, locale: locale))
    }

    /// Ruling 39 — a row's full date, then the day Cicada received the item when the backend sent one ("3 May 2023 ·
    /// added 24 Oct 2026"). Said in the row's help and spoken label only: the row's own line stays one date.
    static func withReceived(_ full: String, _ item: ChannelItem, locale: Locale = .autoupdatingCurrent) -> String {
        guard let received = ISODay(item.received) else { return full }
        return "\(full) · \(Copy.Provenance.added(RelativeDay.full(received, locale: locale)))"
    }

    /// How many rows the next refresh asks for, so a revalidation covers every row already shown (the server caps a
    /// page at 200).
    /// G191 v4 — "No longer in Chrome since Oct 15" for a bookmark row that left its browser, nil otherwise.
    static func leftLine(_ item: ChannelItem, channel: String) -> String? {
        guard let since = item.left else { return nil }
        let browser = BrowserInventory.spec(forBookmarksChannel: channel)?.name ?? "the browser"
        return Copy.Bookmarks.noLongerIn([BookmarkLeft(browser: browser, channel: channel, since: since)])
    }

    static func refreshLimit(shown: Int) -> Int {
        let pages = max(1, (shown + pageSize - 1) / pageSize)
        return min(pages * pageSize, maxLimit)
    }

    static let maxLimit = 200

    /// What the list's rows are, in the row's own unit where that is what they are ("note", "bookmark") and in the
    /// list's where the row counts something else: Contacts counts cards but lists people, a feed or calendar
    /// subscription counts subscriptions but lists what they brought.
    static func noun(channel: String, countNoun: String?) -> (one: String, many: String) {
        switch channel {
        case "contacts-local": return ("person", "people")
        case "calendar": return ("event", "events")
        case "rss", FeedChannelText.substackChannel: return ("item", "items")
        default:
            guard let countNoun, !countNoun.isEmpty else { return ("item", "items") }
            return (countNoun, countNoun + "s")   // every registry noun is regular (`SourceChannel.countNoun`)
        }
    }
}

/// Sources v3 (owner 2026-10-19: "in two clicks … I can see all the things that I've saved in Chrome. Instead of
/// putting the Chrome logo maybe put the website's logo") — a saved row's words and mark, pure.
enum SavedItemText {
    /// The second line: the person's own words first (the reason the row exists, and the part a narrow column must not
    /// cut), then the reasons they tapped, then the site. Nil when the row has none of them.
    static func line(_ item: ChannelItem) -> String? {
        var parts: [String] = []
        if let words = words(item) { parts.append("“\(words)”") }
        parts += item.why?.labels ?? []
        if let host = item.host, !host.isEmpty { parts.append(host) }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// The why as it is spoken (VoiceOver): the words, then the reasons.
    static func whySpoken(_ item: ChannelItem) -> String? {
        let parts = (words(item).map { [$0] } ?? []) + (item.why?.labels ?? [])
        return parts.isEmpty ? nil : parts.joined(separator: ", ")
    }

    static func words(_ item: ChannelItem) -> String? {
        let text = (item.why?.text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return text.isEmpty ? nil : text
    }

    /// Which mark the row draws — the shared rule (`SavedLinkMarkModel`, owner 2026-10-20): the site's own key when
    /// the row has one, asked by the media page's id — or, for a saved link Sleep has not made a page of yet, by its
    /// episode's id (marks-2: that row asked nothing and drew a letter); else a monogram of the host or the title.
    /// Never the browser's mark: the row is the site, not where it was saved from.
    static func mark(_ item: ChannelItem) -> SavedLinkMarkModel.Mark {
        SavedLinkMarkModel.mark(site: item.site, host: item.host, title: item.title, door: door(item))
    }

    static func door(_ item: ChannelItem) -> SavedLinkMarkModel.Door? {
        switch item.kind {
        case .media: .media(item.id)
        case .episode: .episode(item.id)
        default: nil
        }
    }

    /// marks-2 — a saved YouTube video's row draws its still (asked by its page's id), not the site's mark.
    static func stillPath(_ item: ChannelItem) -> String? {
        guard item.kind == .media, item.video == true else { return nil }
        return SourcePictures.savedStillPath(mediaId: item.id)
    }

    /// The row's day — "Today", "Yesterday", a weekday this week, else "Oct 3" — with the full date as its `.help`
    /// (DR-58: computed when read). Nil with no day.
    static func day(_ item: ChannelItem, today: ISODay, locale: Locale = .autoupdatingCurrent)
        -> (text: String, help: String)? {
        guard let day = ISODay(item.day) else { return nil }
        return (RelativeDay.phrase(day, today: today, locale: locale),
                CapturedItems.withReceived(RelativeDay.full(day, locale: locale), item, locale: locale))
    }
}
