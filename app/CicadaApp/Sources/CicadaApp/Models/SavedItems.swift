import Foundation
import CicadaUI

// G260 S2 (owner 2026-12-05: "SAVED becomes an extension of SOURCES: on the Sources page he can filter by source to see
// what he saved from each") — every save from every source, read from one route (`GET /saved/items`) under one filter.
// Sources › Saved and Graph › Grid (G260 S4) read the same filter, so a filter set on one travels to the other
// unchanged.

/// What the saves grid shows. Every field is optional: none is every save, newest first. The same fields the backend's
/// `saved_items.SavedFilter` takes, by the same names.
struct SavedFilter: Hashable, Sendable {
    enum Order: String, CaseIterable, Sendable {
        case newest, oldest
        /// G260 S4: like next to like, by the saves' pictures (the local picture index); the rest newest first.
        case look

        var title: String {
            switch self {
            case .newest: Copy.Saved.newest
            case .oldest: Copy.Saved.oldest
            case .look: Copy.Saved.byLook
            }
        }
    }

    /// A `/sources/overview` id holding saves (`instagram`, `chrome-bookmarks`); nil is every source.
    var source: String?
    /// One of the source's streams (`instagram.saved`), as `GET /sources/streams` names it.
    var stream: String?
    /// One of the site's own folders (a collection, a bookmark folder, a playlist), by name.
    var folder: String?
    var order: Order = .newest
    /// The find's words; empty is no find.
    var query = ""
    /// G260 S5: one of his groups (`SavedGroup.id`), `other`, or `none` (not in a group yet); nil is any.
    var group: String?
    /// G245: the account that posted it, within one source.
    var author: String?
    /// G291: the person's own account it was saved from (`OwnAccount.handle`), within one source.
    var account: String?

    /// The words the route is asked with: trimmed and cut like a source page's one search.
    var words: String { SourceSearch.normalized(query) }

    /// Choosing a source starts its chips again: a stream or folder is always one source's.
    func choosing(source: String?) -> SavedFilter {
        var next = self
        next.source = source
        next.stream = nil
        next.folder = nil
        next.author = nil
        next.account = nil
        return next
    }

    /// Whether it names less than a whole source: what "Select all" may take (the route refuses more).
    var isNarrow: Bool {
        source != nil && (stream != nil || folder != nil || author != nil || account != nil || group != nil || !words.isEmpty)
    }

    /// The same saves whatever their order: what a selection belongs to.
    func sameSaves(as other: SavedFilter) -> Bool {
        var a = self, b = other
        a.order = .newest
        b.order = .newest
        return a == b
    }

    /// The source's own page's "All N" (`SourceListKey.make(channel, stream:, folder:)`): the same list, here.
    static func from(listKey key: String, source: String) -> SavedFilter {
        let parts = SourceListKey.streamParts(key)
        return SavedFilter(source: source, stream: parts?.stream, folder: parts?.folder, account: SourceListKey.account(of: key))
    }

    /// `GET /saved/items?…`: every value but the unreserved characters encoded, so `&`, `=`, `+` and `#` stay words.
    func path(offset: Int, limit: Int) -> String {
        func encoded(_ value: String) -> String {
            value.addingPercentEncoding(withAllowedCharacters: SourceSearch.queryAllowed) ?? ""
        }
        var path = "/saved/items?offset=\(max(0, offset))&limit=\(max(1, limit))"
        if let source, !source.isEmpty { path += "&source=" + encoded(source) }
        if let stream, !stream.isEmpty { path += "&stream=" + encoded(stream) }
        if let folder, !folder.isEmpty { path += "&folder=" + encoded(folder) }
        if order != .newest { path += "&order=" + order.rawValue }
        if !words.isEmpty { path += "&q=" + encoded(words) }
        if let group, !group.isEmpty { path += "&group=" + encoded(group) }
        if let author, !author.isEmpty { path += "&author=" + encoded(author) }
        if let account, !account.isEmpty { path += "&account=" + encoded(account) }
        return path
    }
}

/// One source holding saves: the rail's row.
struct SavedSourceRow: Codable, Hashable, Identifiable, Sendable {
    let id: String
    let label: String
    /// An `OriginIconography` key.
    let mark: String
    /// The items route's channel its rows live under.
    let channel: String
    let count: Int
    let latest: String?
}

/// A stream chip of the chosen source.
struct SavedChip: Hashable, Identifiable, Sendable {
    /// The stream's id.
    let value: String
    let label: String
    let count: Int
    var id: String { value }
}

/// One save: the items route's row, the source it came from, and its stored picture's path.
struct SavedItem: Codable, Hashable, Identifiable, Sendable {
    let item: ChannelItem
    let source: String?
    /// `/entities/{id}/preview?v=…`, loaded with the bearer (`StoredPreview`); nil draws the placeholder.
    let preview: String?
    /// G260 S5: the group it sits in (`SavedGroup.id` or `other`); nil when it is not in a group yet.
    var group: String?
    var id: String { item.id }

    enum CodingKeys: String, CodingKey { case source, preview, group }

    init(item: ChannelItem, source: String?, preview: String? = nil, group: String? = nil) {
        self.item = item; self.source = source; self.preview = preview; self.group = group
    }

    init(from decoder: Decoder) throws {
        item = try ChannelItem(from: decoder)
        let c = try decoder.container(keyedBy: CodingKeys.self)
        source = try c.decodeIfPresent(String.self, forKey: .source)
        preview = try c.decodeIfPresent(String.self, forKey: .preview)
        group = try? c.decodeIfPresent(String.self, forKey: .group)
    }

    func encode(to encoder: Encoder) throws {
        try item.encode(to: encoder)
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encodeIfPresent(source, forKey: .source)
        try c.encodeIfPresent(preview, forKey: .preview)
        try c.encodeIfPresent(group, forKey: .group)
    }
}

/// `GET /saved/items` — lenient, so a backend a field ahead or behind never fails the page.
struct SavedItemsPage: Decodable, Hashable, Sendable {
    struct Stream: Decodable, Hashable, Sendable { let id: String; let label: String; let count: Int }
    struct Author: Decodable, Hashable, Sendable { let name: String; let count: Int }
    /// One of the site's own folders: how many saves it holds and the stored pictures its card shows (none is fine).
    struct Folder: Decodable, Hashable, Sendable {
        let name: String
        let count: Int
        var covers: [String] = []

        enum CodingKeys: String, CodingKey { case name, count, covers }

        init(name: String, count: Int, covers: [String] = []) {
            self.name = name; self.count = count; self.covers = covers
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            name = try c.decode(String.self, forKey: .name)
            count = (try? c.decodeIfPresent(Int.self, forKey: .count)) ?? 0
            covers = (try? c.decodeIfPresent([String].self, forKey: .covers)) ?? []
        }
    }

    var sources: [SavedSourceRow] = []
    /// Every save, each once.
    var all = 0
    var streams: [Stream] = []
    var folders: [Folder] = []
    /// G245: the accounts the source's saves were posted by, most saves first (before the account filter).
    var authors: [Author] = []
    /// G291: the person's own accounts on the source, most saves first (before that filter); empty with one.
    var accounts: [OwnAccount] = []
    /// G260 S5: his groups with their counts under the filter (before the group and the find), then Other and none.
    var groups: [SavedGroupCount] = []
    /// What the filter and the find keep.
    var total = 0
    /// What the filter keeps before the find.
    var within = 0
    var latest: String?
    var offset = 0
    var items: [SavedItem] = []

    enum CodingKeys: String, CodingKey { case sources, all, streams, folders, authors, accounts, groups, total, within, latest, offset, items }

    init(sources: [SavedSourceRow] = [], all: Int = 0, streams: [Stream] = [], folders: [Folder] = [], total: Int = 0,
         within: Int = 0, latest: String? = nil, offset: Int = 0, items: [SavedItem] = []) {
        self.sources = sources; self.all = all; self.streams = streams; self.folders = folders; self.total = total
        self.within = within; self.latest = latest; self.offset = offset; self.items = items
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sources = (try? c.decodeIfPresent([SavedSourceRow].self, forKey: .sources)) ?? []
        all = (try? c.decodeIfPresent(Int.self, forKey: .all)) ?? 0
        streams = (try? c.decodeIfPresent([Stream].self, forKey: .streams)) ?? []
        folders = (try? c.decodeIfPresent([Folder].self, forKey: .folders)) ?? []
        authors = (try? c.decodeIfPresent([Author].self, forKey: .authors)) ?? []
        accounts = (try? c.decodeIfPresent(LossyList<OwnAccount>.self, forKey: .accounts))?.items ?? []
        groups = (try? c.decodeIfPresent([SavedGroupCount].self, forKey: .groups)) ?? []
        total = (try? c.decodeIfPresent(Int.self, forKey: .total)) ?? 0
        within = (try? c.decodeIfPresent(Int.self, forKey: .within)) ?? total
        latest = try? c.decodeIfPresent(String.self, forKey: .latest)
        offset = (try? c.decodeIfPresent(Int.self, forKey: .offset)) ?? 0
        items = (try? c.decodeIfPresent([SavedItem].self, forKey: .items)) ?? []
    }

    /// The chosen source's chips: its streams, each with its count. A source's only stream holding every save it has is
    /// All again, so it is not drawn (DR-38). Its folders are cards over the grid (`SavedFolderCards`).
    func chips(sourceCount: Int?) -> [SavedChip] {
        let shown = streams.count == 1 && streams[0].count == sourceCount ? [] : streams
        return shown.map { SavedChip(value: $0.id, label: $0.label, count: $0.count) }
    }
}

/// The saves grid's pure rules.
enum SavedGrid {
    /// One page of saves; "Show more" reads the next.
    static let pageSize = 60

    /// A chip is on when the filter names it; "All" (no chip) is on when it names none.
    static func isOn(_ chip: SavedChip, in filter: SavedFilter) -> Bool { filter.stream == chip.value }

    /// A chip's click (one chip is on at a time, DR-45): a stream, with no folder open; nil is All.
    static func choosing(_ chip: SavedChip?, in filter: SavedFilter) -> SavedFilter {
        var next = filter
        next.stream = chip?.value
        next.folder = nil
        next.author = nil
        return next
    }

    /// The folder cards to draw: the source's folders while no folder is open and nothing else narrows the list.
    static func folderCards(_ page: SavedItemsPage, filter: SavedFilter) -> [SavedItemsPage.Folder] {
        guard filter.source != nil, filter.folder == nil, filter.author == nil, filter.group == nil, filter.words.isEmpty
        else { return [] }
        return page.folders
    }

    /// A card's click opens the folder; nil goes back to the source (or the stream it was opened from).
    static func opening(folder: String?, in filter: SavedFilter) -> SavedFilter {
        var next = filter
        next.folder = folder
        next.author = nil
        return next
    }

    /// The pictures a card draws: four make a square of four, fewer are the newest one alone.
    static func covers(_ folder: SavedItemsPage.Folder) -> [String] {
        folder.covers.count >= 4 ? Array(folder.covers.prefix(4)) : Array(folder.covers.prefix(1))
    }

    /// The header over the grid: "What you saved on Instagram", or every source's.
    static func title(source: SavedSourceRow?) -> String {
        source.map { Copy.Saved.fromSource($0.label) } ?? Copy.Saved.everySource
    }

    /// The line beside it: how many, and the newest day ("169 · newest 28 Nov").
    static func line(count: Int, latest: String?, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String {
        let n = UsageFormat.count(count, locale: locale)
        guard let day = ISODay(latest) else { return n }
        return Eyebrow.text(n, Copy.Saved.newestOn(RelativeDay.phrase(day, today: today, locale: locale)))
    }

    /// A tile's picture: its stored preview, else a saved video's still (`GET /sources/saved/{id}/still`).
    static func picture(_ save: SavedItem) -> String? { save.preview ?? SavedItemText.stillPath(save.item) }

    /// A tile's last line: the source when the grid holds every source, then one day. The day it was saved when that is
    /// known, else the day it was posted, said so; with neither, none (G245, owner 2026-12-21: a day the list was read
    /// is not a day it was saved).
    static func tileLine(_ save: SavedItem, source: SavedSourceRow?, today: ISODay,
                        locale: Locale = .autoupdatingCurrent) -> String {
        var parts: [String] = []
        if let source { parts.append(source.label) }
        if let day = ISODay(save.item.day) {
            parts.append(RelativeDay.phrase(day, today: today, locale: locale))
        } else if let posted = ISODay(save.item.posted) {
            let said = Copy.Streams.posted(RelativeDay.phrase(posted, today: today, locale: locale))
            parts.append(parts.isEmpty ? said.prefix(1).uppercased() + said.dropFirst() : said)   // it starts the line
        }
        return parts.joined(separator: " · ")
    }

    /// Who posted a save and which of his folders it is in; either is nil when unknown. What the filter or the title
    /// already says is not said again (DR-38).
    struct Who: Equatable {
        var author: String?
        var folder: String?
        var line: String { [author, folder].compactMap { $0 }.joined(separator: " · ") }
    }

    static func who(_ save: SavedItem, filter: SavedFilter) -> Who {
        var who = Who()
        if let author = save.item.author, !author.isEmpty, filter.author == nil,
           save.item.title.range(of: author, options: .caseInsensitive) == nil { who.author = author }
        let folders = (save.item.folders ?? []).filter { name in
            filter.folder.map { $0.caseInsensitiveCompare(name) != .orderedSame } ?? true
        }
        if let first = folders.first {
            who.folder = folders.count == 1 ? first : Copy.Saved.andMore(first, folders.count - 1)
        }
        return who
    }
}

/// The saves picked for one act (G245, "act on many"): some by hand, or everything the filter keeps less a few taken out.
struct SavedSelection: Equatable, Sendable {
    private(set) var ids: Set<String> = []
    private(set) var everything = false
    /// Taken out of "everything".
    private(set) var except: Set<String> = []

    func has(_ id: String) -> Bool { everything ? !except.contains(id) : ids.contains(id) }

    func count(total: Int) -> Int { everything ? max(0, total - except.count) : ids.count }

    mutating func toggle(_ id: String) {
        if everything { except.formSymmetricDifference([id]) } else { ids.formSymmetricDifference([id]) }
    }

    mutating func pickEverything() { self = SavedSelection(); everything = true }
    mutating func clear() { self = SavedSelection() }

    /// The route's body: the ids, or the filter with what was taken out of it.
    func body(filter: SavedFilter, expect: Int?) -> [String: Any] {
        var body: [String: Any] = [:]
        if everything {
            var narrow: [String: Any] = [:]
            narrow["source"] = filter.source
            narrow["stream"] = filter.stream
            narrow["folder"] = filter.folder
            narrow["author"] = filter.author
            narrow["account"] = filter.account
            narrow["group"] = filter.group
            if !filter.words.isEmpty { narrow["q"] = filter.words }
            body["filter"] = narrow
            if !except.isEmpty { body["except"] = except.sorted() }
        } else {
            body["ids"] = ids.sorted()
        }
        if let expect { body["expect"] = expect }
        return body
    }
}
