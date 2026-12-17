import CryptoKit
import Foundation

// Ruling 96: what the window reader has already sent, so a re-render, a scroll or a reopen sends nothing twice, and
// what it must send now. Pure: a read goes in, the posts come out, and only a post the backend took is remembered
// (`confirm`). Hashes only: no word of a conversation is kept here (`docs/plans/2026-12-03-chat-window-reader.md`,
// rulings 1 to 4).

/// One post to `/capture/turn`: the person's turn, and its reply once finished, under one turn id.
struct ChatTurnPost: Equatable, Sendable {
    var conversation: String
    var turnId: String
    /// The hash of the person's words, remembered once the backend took the post.
    var words: String
    var user: String
    var reply: String?
}

struct ChatCaptureLedger: Codable, Equatable, Sendable {
    /// A person's turn the reader knows: its id (the chain), the hash of its words, whether it was sent (a turn seen as
    /// history is known but never sent), and the hash of the reply sent with it.
    struct Known: Codable, Equatable, Sendable {
        var id: String
        var words: String
        var sent: Bool
        var reply: String?
    }

    struct Conversation: Codable, Equatable, Sendable {
        var turns: [Known] = []
        var seen: Date
        /// Started in the window while the reader watched: every turn it shows is live, sent or not yet.
        var live = false
        /// A reply still changing: its hash and since when it has not changed.
        var pending: [String: Pending] = [:]
        /// A partial page's turns not yet placed (`ChatTranscriptRead.partial`): the hash of the person's words -> the
        /// hash of the answer last seen under them ("" for none), or `watchedLive` once the answer was seen changing.
        /// Optional so a ledger written before it still reads.
        var watch: [String: String]? = nil
    }

    struct Pending: Codable, Equatable, Sendable {
        var hash: String
        var since: Date
    }

    /// Keyed by the hash of the app and the conversation the window names.
    var conversations: [String: Conversation] = [:]

    /// How long an unfinished reply must stay the same before it is taken as finished.
    static let quiet: TimeInterval = 8
    static let maxTurns = 400
    static let maxConversations = 500
    static let maxWatched = 50
    static let watchedLive = "live"

    /// What a partial page's turn is, as far as the reader has watched it (`watched`).
    enum Watched { case live, history, waiting }

    static func hash(_ parts: String...) -> String {
        let digest = SHA256.hash(data: Data(parts.joined(separator: "\u{1F}").utf8))
        return digest.prefix(12).map { String(format: "%02x", $0) }.joined()
    }

    static func key(app: String, conversation: String) -> String { hash("conversation", app, conversation) }

    /// The turn id the backend keys a person's turn and its reply on: the chain of the person's turns.
    static func turnId(conversation: String, previous: String, words: String) -> String {
        "w" + hash("turn", conversation, previous, words)
    }

    /// The posts a read of one window owes. `fresh`: the conversation was just started in this window (it showed a new
    /// chat a moment before), so every turn it shows is live, not history.
    func plan(app: String, read: ChatTranscriptRead, fresh: Bool, now: Date) -> (posts: [ChatTurnPost], next: ChatCaptureLedger) {
        guard let conversation = read.conversation, !read.privateChat else { return ([], self) }
        var next = self
        let key = Self.key(app: app, conversation: conversation)
        // Pair each person's turn with the reply that follows it.
        var shown: [(words: String, text: String, reply: ChatTurnRead?)] = []
        for (i, turn) in read.turns.enumerated() where turn.speaker == .user {
            let after = read.turns.indices.contains(i + 1) && read.turns[i + 1].speaker == .assistant ? read.turns[i + 1] : nil
            shown.append((Self.hash("words", turn.text), turn.text, after))
        }
        guard !shown.isEmpty else { return ([], self) }

        var conv = next.conversations[key] ?? Conversation(seen: now)
        conv.seen = now
        var posts: [ChatTurnPost] = []
        var startAt: Int
        var previous: String
        if conv.turns.isEmpty {
            // First sight. Live only when just started (or one turn whose reply is still coming); else history. A partial
            // page's one turn may be the last of a long chat, so there only a chat started in the window is live.
            let live = conv.live || fresh
                || (!read.partial && shown.count == 1 && !(shown[0].reply?.finished ?? false))
            if live {
                conv.live = true
                startAt = 0
                previous = ""
            } else {
                var prev = "history"
                for s in shown {
                    let id = Self.turnId(conversation: conversation, previous: prev, words: s.words)
                    conv.turns.append(Known(id: id, words: s.words, sent: false, reply: nil))
                    prev = id
                }
                next.conversations[key] = conv
                return ([], next.pruned())
            }
        } else {
            // Where the window meets what is known, by the chain itself (a repeated "continue" is told apart by the
            // turn before it): the run of shown turns whose ids the ledger holds.
            guard let run = Self.align(shown.map(\.words), conv.turns, conversation: conversation) else {
                // Nothing shown is known. A full page: all of it is older history, or nothing the reader can place. A
                // partial page shows only what is on screen, so a turn the reader watched being answered is the newest
                // (an older turn scrolled into view never changes); it goes after what is known, and nothing else.
                if read.partial, let last = conv.turns.last {
                    posts = Self.watchedTail(shown, from: 0, previous: last.id, conversation: conversation,
                                             placeHistory: false, conv: &conv, now: now)
                }
                next.conversations[key] = conv
                return (posts, next.pruned())
            }
            // A known turn's reply, when it was sent and has changed (regenerated) or is now finished.
            for (s, k) in run {
                guard let reply = shown[s].reply, conv.turns[k].sent else { continue }
                let id = conv.turns[k].id
                guard let text = Self.finished(reply, id: id, conv: &conv, now: now),
                      Self.hash("reply", text) != conv.turns[k].reply else { continue }
                posts.append(ChatTurnPost(conversation: conversation, turnId: id, words: conv.turns[k].words,
                                          user: shown[s].text, reply: text))
            }
            let (shownAt, knownAt) = run.last!
            startAt = shownAt + 1
            previous = conv.turns[knownAt].id
            if read.partial {
                // A turn shown after the run that the ledger holds further on means the turns between were off screen
                // when it was read: nothing here is new.
                let later = Set(conv.turns[(knownAt + 1)...].map(\.words))
                if shown.dropFirst(startAt).contains(where: { later.contains($0.words) }) {
                    next.conversations[key] = conv
                    return (posts, next.pruned())
                }
                // After history (a turn first seen, never sent), the page may have been opened scrolled up: what comes
                // next is new only once the reader watches it being answered.
                if !conv.live && !conv.turns[knownAt].sent {
                    posts += Self.watchedTail(shown, from: startAt, previous: previous, conversation: conversation,
                                              placeHistory: true, conv: &conv, now: now)
                    next.conversations[key] = conv
                    return (posts, next.pruned())
                }
            }
        }
        // New turns are remembered only once the backend took them (`confirm`): one that failed is sent again.
        for s in shown.dropFirst(startAt) {
            let id = Self.turnId(conversation: conversation, previous: previous, words: s.words)
            let reply = s.reply.flatMap { Self.finished($0, id: id, conv: &conv, now: now) }
            posts.append(ChatTurnPost(conversation: conversation, turnId: id, words: s.words, user: s.text, reply: reply))
            previous = id
        }
        next.conversations[key] = conv
        return (posts, next.pruned())
    }

    /// A partial page's turns from `start`, each sent once the reader has watched its answer change (it is being
    /// answered now), chained after `previous`. A turn whose answer was finished and never changed is history: with
    /// `placeHistory` (it follows a known turn) it is remembered unsent and the chain goes on through it, else it is
    /// left. A turn still undecided stops the walk until a later read.
    static func watchedTail(_ shown: [(words: String, text: String, reply: ChatTurnRead?)], from start: Int,
                            previous first: String, conversation: String, placeHistory: Bool,
                            conv: inout Conversation, now: Date) -> [ChatTurnPost] {
        var posts: [ChatTurnPost] = []
        var previous = first
        var proven = false
        for s in shown.dropFirst(start) {
            let state: Watched = proven ? .live : watched(words: s.words, reply: s.reply, conv: &conv)
            switch state {
            case .waiting:
                return posts
            case .history:
                conv.watch?[s.words] = nil
                guard placeHistory else { continue }
                let id = turnId(conversation: conversation, previous: previous, words: s.words)
                conv.turns.append(Known(id: id, words: s.words, sent: false, reply: nil))
                previous = id
            case .live:
                // What follows a turn being answered now is newer still.
                proven = true
                let id = turnId(conversation: conversation, previous: previous, words: s.words)
                let reply = s.reply.flatMap { finished($0, id: id, conv: &conv, now: now) }
                posts.append(ChatTurnPost(conversation: conversation, turnId: id, words: s.words, user: s.text,
                                          reply: reply))
                previous = id
            }
        }
        return posts
    }

    /// Whether a partial page's turn is being answered now: its answer was seen and then seen changed (an older turn
    /// scrolled into view never changes; an answer merely coming into view is not a change). Finished and unchanged
    /// on a later read is history. Hashes only.
    static func watched(words: String, reply: ChatTurnRead?, conv: inout Conversation) -> Watched {
        var watch = conv.watch ?? [:]
        defer { conv.watch = watch }
        let now = reply.map { hash("reply", $0.text) } ?? ""
        guard let seen = watch[words] else {
            if watch.count >= maxWatched { watch = [:] }
            watch[words] = now
            return .waiting
        }
        if seen == watchedLive { return .live }
        if !seen.isEmpty, !now.isEmpty, seen != now {
            watch[words] = watchedLive
            return .live
        }
        watch[words] = now.isEmpty ? seen : now
        return seen == now && (reply?.finished ?? false) ? .history : .waiting
    }

    /// The backend took this post: remember it as sent, with its reply.
    func confirm(app: String, _ post: ChatTurnPost) -> ChatCaptureLedger {
        var next = self
        let key = Self.key(app: app, conversation: post.conversation)
        guard var conv = next.conversations[key] else { return self }
        let i: Int
        if let found = conv.turns.firstIndex(where: { $0.id == post.turnId }) {
            i = found
        } else {
            conv.turns.append(Known(id: post.turnId, words: post.words, sent: true, reply: nil))
            i = conv.turns.count - 1
        }
        conv.turns[i].sent = true
        conv.watch?[post.words] = nil
        if let reply = post.reply {
            conv.turns[i].reply = Self.hash("reply", reply)
            conv.pending[post.turnId] = nil
        }
        next.conversations[key] = conv
        return next
    }

    /// The finished text of a reply, or nil while it is still coming: the page shows it finished, or it has not changed
    /// for `quiet` seconds.
    static func finished(_ reply: ChatTurnRead, id: String, conv: inout Conversation, now: Date) -> String? {
        if reply.finished { return reply.text }
        let h = hash("reply", reply.text)
        if let p = conv.pending[id], p.hash == h {
            return now.timeIntervalSince(p.since) >= quiet ? reply.text : nil
        }
        conv.pending[id] = Pending(hash: h, since: now)
        return nil
    }

    /// The shown turns the ledger knows, paired with where it holds them: from a shown turn whose words a known turn
    /// has, forward while each next shown turn's chained id is known. The longest run wins; on a tie, the one that
    /// starts earliest in the window. Nil when no shown turn is known.
    static func align(_ shown: [String], _ known: [Known], conversation: String) -> [(Int, Int)]? {
        var index: [String: Int] = [:]
        for (i, k) in known.enumerated() { index[k.id] = i }
        var best: [(Int, Int)] = []
        for s0 in shown.indices {
            for k0 in known.indices where known[k0].words == shown[s0] {
                var run = [(s0, k0)]
                var previous = known[k0].id
                var s = s0 + 1
                while s < shown.count, let k = index[turnId(conversation: conversation, previous: previous, words: shown[s])] {
                    run.append((s, k))
                    previous = known[k].id
                    s += 1
                }
                if run.count > best.count { best = run }
            }
        }
        return best.isEmpty ? nil : best
    }

    func pruned() -> ChatCaptureLedger {
        var next = self
        for (k, var c) in next.conversations where c.turns.count > Self.maxTurns {
            c.turns.removeFirst(c.turns.count - Self.maxTurns)
            next.conversations[k] = c
        }
        if next.conversations.count > Self.maxConversations {
            let oldest = next.conversations.sorted { $0.value.seen < $1.value.seen }
                .prefix(next.conversations.count - Self.maxConversations)
            for (k, _) in oldest { next.conversations[k] = nil }
        }
        return next
    }
}
