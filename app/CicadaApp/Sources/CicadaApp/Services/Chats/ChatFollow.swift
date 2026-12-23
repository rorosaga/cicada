import Foundation
import CicadaUI

// G251 (owner 2026-11-30) — the app's half of "Cicada follows the real chat while a conversation is about one". The
// backend (`api/services/chat_follow.py`) holds the requests and the person's answers; it never sees a chat list (the
// G179 rail), so the app finds the chat (this file's matcher), reads back two weeks, and shows what is followed. Pure
// parts only: no view, no reader, so each rule is tested without a Mac's chat store.

/// One request on `GET /sources/chat-follow`. Lenient — a backend a field ahead or behind never blanks the list.
struct ChatFollowRow: Decodable, Equatable, Identifiable, Sendable {
    /// `whatsapp:<page>` — the request's address in every route.
    var key: String
    /// `whatsapp`, `imessage` or `telegram`.
    var source: String
    var label = ""
    var page = ""
    var name: String?
    /// The page's title and aliases, for the app's own match: filled while the app still has its chat to find.
    var names: [String] = []
    /// `asked`, `approved`, `following`, `declined`, `never`, `stopped`, `no_chat`.
    var state = "asked"
    /// `said`, `pasted` or `agent`: how the topic came up.
    var why: String?
    var reason: String?
    /// The conversation that raised it, an episode id.
    var episode: String?
    var raisedAt: String?
    var decidedAt: String?
    var decidedBy: String?
    var conversation: String?
    var since: String?
    var readsFrom: String?
    var lastMentioned: String?
    var lastMessageAt: String?
    var messages: Int?
    var stoppedAt: String?
    /// `person`, `ended` (the time granted ran out) or `unticked`.
    var stoppedWhy: String?
    /// How long the person granted (`today`, `week`, `month`, `until`, `always`) and when it ends (nil for always).
    var length: String?
    var until: String?

    var id: String { key }

    enum CodingKeys: String, CodingKey {
        case key, source, label, page, name, names, state, why, reason, episode, raisedAt, decidedAt, decidedBy
        case conversation, since, readsFrom, lastMentioned, lastMessageAt, messages, stoppedAt, stoppedWhy
        case length = "duration", until
    }

    init(key: String, source: String, label: String = "", page: String = "", name: String? = nil, names: [String] = [],
         state: String = "asked", why: String? = nil, reason: String? = nil, episode: String? = nil,
         since: String? = nil, readsFrom: String? = nil, lastMessageAt: String? = nil, messages: Int? = nil,
         stoppedWhy: String? = nil, decidedBy: String? = nil, conversation: String? = nil, length: String? = nil,
         until: String? = nil, stoppedAt: String? = nil) {
        self.length = length
        self.until = until
        self.stoppedAt = stoppedAt
        self.key = key
        self.source = source
        self.label = label
        self.page = page
        self.name = name
        self.names = names
        self.state = state
        self.why = why
        self.reason = reason
        self.episode = episode
        self.since = since
        self.readsFrom = readsFrom
        self.lastMessageAt = lastMessageAt
        self.messages = messages
        self.stoppedWhy = stoppedWhy
        self.decidedBy = decidedBy
        self.conversation = conversation
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        key = try c.decode(String.self, forKey: .key)
        source = c.lenient(.source, "")
        label = c.lenient(.label, "")
        page = c.lenient(.page, "")
        name = c.lenient(.name)
        names = c.lenient(.names, [])
        state = c.lenient(.state, "asked")
        why = c.lenient(.why)
        reason = c.lenient(.reason)
        episode = c.lenient(.episode)
        raisedAt = c.lenient(.raisedAt)
        decidedAt = c.lenient(.decidedAt)
        decidedBy = c.lenient(.decidedBy)
        conversation = c.lenient(.conversation)
        since = c.lenient(.since)
        readsFrom = c.lenient(.readsFrom)
        lastMentioned = c.lenient(.lastMentioned)
        lastMessageAt = c.lenient(.lastMessageAt)
        messages = c.lenient(.messages)
        stoppedAt = c.lenient(.stoppedAt)
        stoppedWhy = c.lenient(.stoppedWhy)
        length = c.lenient(.length)
        until = c.lenient(.until)
    }

    /// The person's name as the request carries it.
    var shownName: String { (name?.isEmpty == false ? name : nil) ?? Copy.ChatFollow.unnamedPerson }
}

struct ChatFollowAnswer: Decodable, Equatable, Sendable {
    /// Per source (`whatsapp`, `imessage`): the switch that reads without asking.
    var allowAll: [String: Bool] = [:]
    var follows: [ChatFollowRow] = []
    /// What a conversation only named: the app looks whether each chat is live before anything is asked.
    var noticed: [ChatFollowRow] = []

    enum CodingKeys: String, CodingKey { case allowAll, follows, noticed }

    init(allowAll: [String: Bool] = [:], follows: [ChatFollowRow] = [], noticed: [ChatFollowRow] = []) {
        self.allowAll = allowAll
        self.follows = follows
        self.noticed = noticed
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        allowAll = c.lenient(.allowAll, [:])
        follows = c.lenient(.follows, [])
        noticed = c.lenient(.noticed, [])
    }
}

/// The routes under `/sources/chat-follow`.
protocol ChatFollowAPI: Sendable {
    func fetchChatFollow() async throws -> ChatFollowAnswer
    /// The one chat found (or picked) for a request: the backend ticks it and reads back two weeks.
    func followChat(key: String, id: String, name: String?) async throws -> ChatFollowAnswer
    /// No chat, or several, matched.
    func followUnmatched(key: String) async throws -> ChatFollowAnswer
    /// Whether that person's chat had a message in the last two weeks: a live one is offered, a quiet one dropped.
    func followLive(key: String, live: Bool) async throws -> ChatFollowAnswer
    /// The person's ask: a followed chat's earlier messages, back to its first.
    func followEarlier(key: String) async throws -> ChatFollowAnswer
    func stopFollow(key: String) async throws -> ChatFollowAnswer
    func setFollowAllowAll(source: String, on: Bool) async throws -> ChatFollowAnswer
    /// `POST /sources/chat-follow/{key}/extend` — a new end for a follow, by the question's own lengths; `until` is the
    /// end the app sends for `today` and `until` (ISO 8601 with an offset).
    func extendFollow(key: String, length: String, until: String?) async throws -> ChatFollowAnswer
    /// `POST /inbox/{id}/resolve` — the person's answer to a `chat_follow` question, by the server's own option key;
    /// `until` is the end for `today` and `until`, sent as `answer`.
    func answerChatFollow(id: String, optionKey: String, until: String?) async throws
}

/// The body of the person's answer to a `chat_follow` question (G251). Only the person may give it, in the app: it
/// carries no `via`, no `quote`, no `relayedBy` and no session, which is what the backend reads as an agent's or a
/// relayed answer and refuses (403).
enum ChatFollowAnswerBody {
    static func make(optionKey: String, until: String? = nil) -> [String: String] {
        var body = ["action": "resolve", "optionKey": optionKey]
        if let until, !until.isEmpty { body["answer"] = until }
        return body
    }
}

// MARK: - The match

/// One chat as the matcher sees it: the app's own name for it, never a number.
struct ChatFollowCandidate: Equatable, Identifiable, Sendable {
    let id: String
    /// What the app calls the chat — the Contacts card's name, else the chat's own — empty when it only knows a number
    /// (never matched).
    let name: String
    /// What the picker shows: `name`, else the number the app holds (shown on this Mac, never sent).
    let shown: String
    var isGroup = false
    var isSelf = false
    var lastActivity: Date? = nil

    /// A one-to-one chat with another person: the only kind a follow reads.
    var isPerson: Bool { !isGroup && !isSelf }
}

enum ChatFollowOutcome: Equatable {
    case one(ChatFollowCandidate)
    case none
    case several([ChatFollowCandidate])
}

enum ChatFollowMatcher {
    /// Whitespace folded, case folded, composed — the only slack a name gets. Never fuzzy: "Ana" is not "Anna".
    static func fold(_ text: String) -> String {
        text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
            .precomposedStringWithCanonicalMapping
            .folding(options: [.caseInsensitive], locale: nil)
    }

    /// The one-to-one chats whose name is exactly one of the page's names (its title or an alias), once each.
    static func matches(names: [String], among chats: [ChatFollowCandidate]) -> [ChatFollowCandidate] {
        let wanted = Set(names.map(fold).filter { !$0.isEmpty })
        guard !wanted.isEmpty else { return [] }
        var seen = Set<String>()
        return chats.filter { $0.isPerson && !$0.name.isEmpty && wanted.contains(fold($0.name)) && seen.insert($0.id).inserted }
    }

    static func match(names: [String], among chats: [ChatFollowCandidate]) -> ChatFollowOutcome {
        let hits = matches(names: names, among: chats)
        switch hits.count {
        case 0: return .none
        case 1: return .one(hits[0])
        default: return .several(hits)
        }
    }

    /// What "Pick the chat" offers: the chats that matched when several did, else every one-to-one chat — most recent
    /// first, as the apps list them.
    static func pickList(names: [String], among chats: [ChatFollowCandidate]) -> [ChatFollowCandidate] {
        let hits = matches(names: names, among: chats)
        return hits.count > 1 ? hits : chats.filter(\.isPerson)
    }

    /// Whether the chat of these names had a message since `cutoff` (owner 2026-12-21: only a chat going on is offered;
    /// a sentence about something said once, long ago, asks nothing). When it can't be told, it is not live: no such
    /// chat, one with no date, or several the names fit of which some are quiet (which one was meant is unknown).
    static func isLive(names: [String], among chats: [ChatFollowCandidate], since cutoff: Date) -> Bool {
        let hits = matches(names: names, among: chats)
        return !hits.isEmpty && hits.allSatisfy { ($0.lastActivity ?? .distantPast) >= cutoff }
    }

    /// The cursor to write when a followed chat's read-back starts, or nil to leave it alone. A chat the person had
    /// ticked keeps its own, whatever it is — never moved. Another starts at the read-back's first row, or at an
    /// older cursor a past tick left (reading more is safe: the backend drops what is older than the window, and a
    /// row it already holds is skipped).
    static func startCursor(existing: Int64?, target: Int64, tickedBefore: Bool) -> Int64? {
        tickedBefore ? nil : min(existing ?? target, target)
    }
}

// MARK: - The words

enum ChatFollowText {
    /// The backend's instants: ISO 8601 with an offset, whole seconds.
    static func date(_ iso: String?) -> Date? {
        guard let iso, !iso.isEmpty else { return nil }
        let plain = ISO8601DateFormatter()
        if let date = plain.date(from: iso) { return date }
        let fractional = ISO8601DateFormatter()
        fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return fractional.date(from: iso)
    }

    static func day(_ iso: String?, now: Date = .now, calendar: Calendar = .current) -> String? {
        MessagesRowText.lastActivity(date(iso), now: now, calendar: calendar)
    }

    /// A request's state in words. `unavailable` is why the app could not look for the chat (a source it cannot read).
    static func state(_ row: ChatFollowRow, unavailable: String? = nil) -> String {
        switch row.state {
        case "asked": return Copy.ChatFollow.stateAsked
        case "approved": return unavailable ?? Copy.ChatFollow.stateLooking
        case "no_chat": return unavailable ?? Copy.ChatFollow.stateNoChat
        case "declined": return Copy.ChatFollow.stateDeclined
        case "following": return following(row)
        case "stopped": return stopped(row.stoppedWhy, at: day(row.stoppedAt))
        default: return row.state
        }
    }

    /// "Following · 5 days left", "Following · until Dec 24" (a date the person picked), "Following · always".
    static func following(_ row: ChatFollowRow, now: Date = DayWords.today, calendar: Calendar = .current) -> String {
        guard row.length != "always", let end = date(row.until) else {
            return row.length == "always" ? Copy.ChatFollow.followingAlways : Copy.ChatFollow.stateFollowing
        }
        if row.length == "until" {
            return Copy.ChatFollow.followingUntil(DayWords.day(end, now: now, timeZone: calendar.timeZone))
        }
        let left = end.timeIntervalSince(now)
        if left <= 0 || left < 86_400 { return Copy.ChatFollow.followingEndsToday }
        return Copy.ChatFollow.followingDaysLeft(Int((left / 86_400).rounded(.up)))
    }

    /// Whether a follow's time can still be given more: it goes on, or waits for its chat.
    static func canExtend(_ row: ChatFollowRow) -> Bool { canStop(row) }

    static func stopped(_ why: String?, at day: String? = nil) -> String {
        switch why {
        case "person": Copy.ChatFollow.stoppedByYou
        case "ended": day.map(Copy.ChatFollow.endedOn) ?? Copy.ChatFollow.ended
        case "unticked": Copy.ChatFollow.stoppedUnticked
        default: Copy.ChatFollow.stoppedOther
        }
    }

    /// Why Cicada follows (or asked about) the chat, in the person's terms — never a message word.
    static func why(_ row: ChatFollowRow) -> String? {
        let name = row.shownName
        let reason = row.reason?.trimmingCharacters(in: .whitespacesAndNewlines)
        switch row.why {
        case "said": return Copy.ChatFollow.whySaid(name: name, source: row.label)
        case "pasted": return Copy.ChatFollow.whyPasted(name: name, source: row.label)
        case "agent":
            if let reason, !reason.isEmpty { return Copy.ChatFollow.whyAgent(reason: reason) }
            return Copy.ChatFollow.whyAgentBare
        default:
            if let reason, !reason.isEmpty { return reason }
            return nil
        }
    }

    /// "Since Nov 30 · 42 messages read · newest Dec 2": what the follow has done. A request not yet following has
    /// nothing to say here. `explained`: the line under it says why nothing was read, so this one does not repeat it.
    static func detail(_ row: ChatFollowRow, explained: Bool = false, now: Date = .now,
                       calendar: Calendar = .current) -> String? {
        var parts: [String] = []
        if let since = day(row.since, now: now, calendar: calendar) { parts.append(Copy.ChatFollow.since(since)) }
        switch row.state {
        case "following":
            if let n = row.messages, n > 0 || !explained { parts.append(n == 0 ? Copy.ChatFollow.nothingRead : Copy.ChatFollow.messagesRead(n)) }
            if let newest = day(row.lastMessageAt, now: now, calendar: calendar) {
                parts.append(Copy.ChatFollow.newest(newest))
            }
        case "stopped":
            if let n = row.messages, n > 0 { parts.append(Copy.ChatFollow.messagesRead(n)) }
            if let stopped = day(row.stoppedAt, now: now, calendar: calendar) { parts.append(Copy.ChatFollow.stoppedOn(stopped)) }
        default: break
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// The request is something the person can still end: following, or waiting on the chat.
    static func canStop(_ row: ChatFollowRow) -> Bool { ["following", "approved", "no_chat"].contains(row.state) }

    /// The request that asks for a chat to be picked.
    static func canPick(_ row: ChatFollowRow) -> Bool { row.state == "no_chat" }

    /// A request is listed unless the person said never (the backend keeps it so Cicada never asks again). What is
    /// still going on comes first; what ended or was put off follows, each kept in the backend's newest-first order.
    static func listed(_ rows: [ChatFollowRow], source: String) -> [ChatFollowRow] {
        let mine = rows.filter { $0.source == source && $0.state != "never" }
        let live = ["following", "approved", "no_chat", "asked"]
        return mine.filter { live.contains($0.state) } + mine.filter { !live.contains($0.state) }
    }
}

/// A line under a chat that explains its silence; `attention` when something is wrong, not merely quiet.
struct ChatReadNote: Equatable {
    let text: String
    let attention: Bool
    /// The chat has messages from before the window: the note offers to read them.
    var earlier = false
}

enum ChatReadText {
    static func note(_ read: ChatRead, app: String, readsFrom: Date?, messages: Int, now: Date = .now,
                     calendar: Calendar = .current) -> ChatReadNote? {
        switch read {
        case .failed(let words): return ChatReadNote(text: words, attention: true)
        case .notFound: return ChatReadNote(text: Copy.ChatFollow.chatNotFound(app), attention: true)
        case .read(let newest):
            // Only a window with nothing in it is explained; messages on their way need no line.
            guard messages == 0, let readsFrom, newest.map({ $0 < readsFrom }) ?? true,
                  let from = MessagesRowText.lastActivity(readsFrom, now: now, calendar: calendar) else { return nil }
            let last = MessagesRowText.lastActivity(newest, now: now, calendar: calendar)
            return ChatReadNote(text: Copy.ChatFollow.nothingSince(from, newest: last, app: app), attention: false,
                                earlier: last != nil)
        }
    }
}
