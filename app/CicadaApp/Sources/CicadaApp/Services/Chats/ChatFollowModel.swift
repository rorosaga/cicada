import Foundation
import Observation
import CicadaUI

/// A chat source the follow can find a chat in and start reading (WhatsApp, Messages, Telegram). The conformances live
/// beside each reader: only the reader knows its own list and its own cursor.
@MainActor
protocol ChatFollowSource: AnyObject {
    /// Every chat on this source with the app's own name for it. Throws `ChatFollowUnavailable` — in words — when the
    /// list cannot be read now (no access, not installed, not connected).
    func followCandidates() async throws -> [ChatFollowCandidate]
    /// Whether the person already ticks this chat (before the follow ticked it).
    func isTicked(_ chatId: String) -> Bool
    /// The backend has ticked the chat: start its read-back — a chat the person had not ticked before starts at
    /// `readsFrom`, one they had keeps its own cursor — then read.
    func beginFollow(chatId: String, readsFrom: Date, tickedBefore: Bool) async
    /// The ticks moved on the backend (a follow ended): look again, stop reading what is no longer ticked.
    func ticksChanged() async
    /// The picture of one chat from `followCandidates` (a Contacts photo, WhatsApp's profile picture, Telegram's chat
    /// photo): only what this source already holds for its chat list, never a message. Nil when it has none.
    func followPicture(chatId: String) async -> Data?
    /// The person asked for the chat's earlier messages and the backend opened it: read from its first message.
    func readEarlier(chatId: String) async
    /// What the last pass did with this chat; nil before one ran, or where the backend does the reading (Telegram).
    func chatRead(_ chatId: String) -> ChatRead?
}

extension ChatFollowSource {
    func followPicture(chatId: String) async -> Data? { nil }
    func readEarlier(chatId: String) async {}
    func chatRead(_ chatId: String) -> ChatRead? { nil }
}

/// A chat list that cannot be read now, said in words for the Followed row.
struct ChatFollowUnavailable: Error, Equatable {
    let words: String
}

/// G251 (owner 2026-11-30) — the app's half of "Cicada follows the real chat while a conversation is about one".
///
/// **Offering (owner 2026-12-21).** A conversation that names a chat asks nothing by itself: the request is `noticed`,
/// and this model says whether that person's chat had a message in the last two weeks. Live, the backend writes the
/// question (`offered` re-reads the Inbox); quiet, it is dropped. An open question is looked at again now and then, and
/// goes when its chat goes quiet. A list that cannot be read says nothing, so nothing is offered.
///
/// **Finding.** Whenever the follow list holds an `approved` request (on launch, on a memory switch, after the inbox
/// moves, and every few minutes), the app matches the page's names against that source's own chat list (never a
/// group, never the person's own chat; exact after whitespace and case, never fuzzy). Exactly one chat → the backend
/// ticks it and the app reads back two weeks (`ChatFollowSource.beginFollow`). None, or several → the backend is told
/// (`unmatched`) and the Followed list offers "Pick the chat". A request left without a chat is tried again when its
/// list can be read, at most every `retryNoChat`, never telling the backend a second time.
///
/// **Not a Store domain.** `GET /sources/chat-follow` ships no ETag, so the list is held here, in memory, per memory
/// (a switch empties it), and re-read as above and whenever a page that shows it opens.
@MainActor
@Observable
final class ChatFollowModel {
    nonisolated static let sourceKeys = ["whatsapp", "imessage", "telegram"]
    /// The days a follow reads back — the backend's `READ_BACK_DAYS`, the fallback when a row carries no start.
    nonisolated static let readBackDays = 14

    private(set) var follows: [ChatFollowRow] = []
    private(set) var allowAll: [String: Bool] = [:]
    private(set) var loaded = false
    /// Per source: why its chat list could not be read (an approved request waits on it, in words).
    private(set) var unavailable: [String: String] = [:]
    /// The requests being acted on (a find, a stop, a pick).
    private(set) var working: Set<String> = []
    /// A request's last refusal, in the backend's own sentence.
    private(set) var errors: [String: String] = [:]
    /// The allow-all switch's last failure, per source.
    private(set) var switchErrors: [String: String] = [:]

    @ObservationIgnored private let api: any ChatFollowAPI
    @ObservationIgnored private var sources: [String: any ChatFollowSource]
    @ObservationIgnored private let bank: @MainActor () -> String
    @ObservationIgnored private let minimumInterval: Duration
    @ObservationIgnored private let retryNoChat: Duration
    @ObservationIgnored private let clock: @Sendable () -> Date
    @ObservationIgnored private let now: @Sendable () -> ContinuousClock.Instant
    @ObservationIgnored private var lastPass: ContinuousClock.Instant?
    @ObservationIgnored private var lastTried: [String: ContinuousClock.Instant] = [:]
    /// When an open question's chat was last looked at.
    @ObservationIgnored private var lastLooked: [String: ContinuousClock.Instant] = [:]
    nonisolated static let lookAgain: Duration = .seconds(6 * 3600)
    /// The Inbox moved: a question was written or dropped.
    @ObservationIgnored var offered: @MainActor () async -> Void = {}
    @ObservationIgnored private var passRunning = false
    @ObservationIgnored private var passWanted = false
    @ObservationIgnored private var loop: Task<Void, Never>?
    /// What `chatPicture` found per request this run (a found nothing is remembered too).
    @ObservationIgnored private var pictures: [String: Data?] = [:]
    @ObservationIgnored private var finding: Task<Void, Never>?
    /// Each source's chat list as last read, or being read: the offer's picture reads it moments before the answer needs it.
    @ObservationIgnored private var lists: [String: (at: ContinuousClock.Instant, task: Task<ListResult, Never>)] = [:]
    /// How long a list stands for the next question about it. A name it does not hold is always looked for in a new one.
    nonisolated static let listLife: Duration = .seconds(120)
    typealias ListResult = Result<[ChatFollowCandidate], ChatFollowUnavailable>

    init(api: any ChatFollowAPI = APIClient.shared, sources: [String: any ChatFollowSource] = [:],
         bank: @escaping @MainActor () -> String = { "default" }, minimumInterval: Duration = .seconds(180),
         retryNoChat: Duration = .seconds(1800), clock: @escaping @Sendable () -> Date = { Date() },
         now: @escaping @Sendable () -> ContinuousClock.Instant = { .now }) {
        self.api = api
        self.sources = sources
        self.bank = bank
        self.minimumInterval = minimumInterval
        self.retryNoChat = retryNoChat
        self.clock = clock
        self.now = now
    }

    /// The readers, once they exist (the app builds them beside this model).
    func attach(_ sources: [String: any ChatFollowSource]) { self.sources = sources }

    // MARK: Lifecycle

    /// On launch: look now, then every few minutes for as long as the app runs.
    func start() {
        guard loop == nil else { return }
        loop = Task { [weak self] in
            await self?.refresh(gap: .zero)
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(300))
                guard !Task.isCancelled else { return }
                await self?.refresh()
            }
        }
    }

    /// Another memory: its own requests, found again from nothing.
    func bankChanged() async {
        follows = []
        allowAll = [:]
        loaded = false
        unavailable = [:]
        errors = [:]
        lastTried = [:]
        lastLooked = [:]
        pictures = [:]
        lists = [:]
        await refresh(gap: .zero)
    }

    /// The person's answer to a `chat_follow` question, from the Inbox card or the notch: posted as theirs, and done once
    /// the backend holds it. Finding the chat goes on behind it (21 Dec 2026: the notch said "Saving your answer…" for a
    /// minute while every chat's name was looked up). Nothing is lost if it fails or the app quits: the request stays
    /// `approved` on the backend, so launch and every look after it find it again, and the row says what went wrong.
    /// False when the backend did not take the answer; the question stays in the Inbox.
    func answerQuestion(id: String, optionKey: String, until: String? = nil) async -> Bool {
        do {
            try await api.answerChatFollow(id: id, optionKey: optionKey, until: until)
        } catch {
            return false
        }
        finding = Task { [weak self] in await self?.refresh(gap: .zero) }
        return true
    }

    /// Tests: wait for the search the last answer started.
    func settle() async { await finding?.value }

    /// The picture of the chat a request is about, for the notch's offer: the chat list is read (names and pictures only,
    /// never a message — owner 2026-11-05) and the request's names matched the way the follow itself matches them, and
    /// only when exactly one chat has them. Nil when the source cannot be read now, no single chat matches, or the
    /// chat has no picture on this Mac; asked once per request per run.
    func chatPicture(forKey key: String) async -> Data? {
        if let known = pictures[key] { return known }
        let answer = (try? await api.fetchChatFollow())
        guard let row = answer?.follows.first(where: { $0.key == key }), let source = sources[row.source],
              case .success(let chats) = await list(of: source, key: row.source).result else { return nil }
        guard case .one(let chat) = ChatFollowMatcher.match(names: row.names, among: chats) else {
            pictures[key] = .some(nil)
            return nil
        }
        let data = await source.followPicture(chatId: chat.id)
        pictures[key] = .some(data)
        return data
    }

    /// The rows of one source's page, newest first, bar the ones the person said never to.
    func rows(for source: String) -> [ChatFollowRow] { ChatFollowText.listed(follows, source: source) }

    func isOn(_ source: String) -> Bool { allowAll[source] ?? false }

    /// The follow that reads this chat now, for the chat's own panel.
    func following(_ source: String?, chat: String) -> ChatFollowRow? {
        follows.first { $0.state == "following" && $0.conversation == chat && $0.source == source }
    }

    /// Why a followed chat has sent nothing, in words: a failed read, a chat gone from the app, or an empty window.
    func readNote(for row: ChatFollowRow) -> ChatReadNote? {
        guard row.state == "following", let chat = row.conversation, let read = sources[row.source]?.chatRead(chat)
        else { return nil }
        return ChatReadText.note(read, app: Self.label(row.source), readsFrom: ChatFollowText.date(row.readsFrom),
                                 messages: row.messages ?? 0)
    }

    // MARK: Reading the list and finding the chats

    /// Read the list and find a chat for every approved request. `gap` is how soon after the last pass another may run:
    /// the default for the periodic look, a few seconds when the inbox moved, none on launch or a memory switch.
    func refresh(gap: Duration? = nil) async {
        if passRunning {
            passWanted = true   // what changed after the running pass read the list is read by one more
            return
        }
        if let last = lastPass, now() - last < (gap ?? minimumInterval) { return }
        passRunning = true
        defer { passRunning = false }
        repeat {
            passWanted = false
            let bank = self.bank()
            await BankScope.bound(to: bank) { await self.pass(bank: bank) }
            lastPass = now()
        } while passWanted
    }

    private func pass(bank: String) async {
        guard let answer = try? await api.fetchChatFollow(), self.bank() == bank else { return }
        await apply(answer)
        var moved = false
        for row in answer.noticed + answer.follows.filter(isDueALook) {
            guard let source = sources[row.source] else { continue }
            guard case .success(let chats) = await candidates(of: source, key: row.source).result, self.bank() == bank
            else { continue }
            let live = ChatFollowMatcher.isLive(names: row.names, among: chats,
                                                since: clock().addingTimeInterval(-Double(Self.readBackDays) * 86_400))
            lastLooked[row.key] = now()
            if live, row.state == "asked" { continue }
            guard let next = try? await api.followLive(key: row.key, live: live) else { continue }
            await apply(next)
            moved = true
        }
        if moved { await offered() }
        var readAgain: Set<String> = []
        for row in follows where isWaiting(row) {
            guard let source = sources[row.source] else { continue }
            let list = await candidates(of: source, key: row.source)
            var outcome = Self.match(row, list.result)
            // Only a list read just now says a chat is not there, or that there are several.
            if case .one? = outcome {} else if list.reused, readAgain.insert(row.source).inserted {
                outcome = Self.match(row, await candidates(of: source, key: row.source, fresh: true).result)
            }
            guard self.bank() == bank, let outcome else { continue }
            switch outcome {
            case .one(let chat): await follow(row, chat)
            case .none, .several:
                if row.state == "approved" { await markUnmatched(row) }
                lastTried[row.key] = now()
            }
        }
    }

    private func isDueALook(_ row: ChatFollowRow) -> Bool {
        guard row.state == "asked", !row.names.isEmpty else { return false }
        return lastLooked[row.key].map { now() - $0 >= Self.lookAgain } ?? true
    }

    /// An approved request looks for its chat; one that found none is tried again, rarely.
    private func isWaiting(_ row: ChatFollowRow) -> Bool {
        switch row.state {
        case "approved": return true
        case "no_chat":
            guard let last = lastTried[row.key] else { return true }
            return now() - last >= retryNoChat
        default: return false
        }
    }

    /// Nil when the list could not be read (nothing is said about the chat then).
    private static func match(_ row: ChatFollowRow, _ list: ListResult) -> ChatFollowOutcome? {
        guard case .success(let chats) = list else { return nil }
        return ChatFollowMatcher.match(names: row.names, among: chats)
    }

    /// One source's chats, from the list read or being read in the last `listLife` unless `fresh`; and whether it was.
    private func list(of source: any ChatFollowSource, key: String, fresh: Bool = false)
        async -> (result: ListResult, reused: Bool) {
        if !fresh, let held = lists[key], now() - held.at < Self.listLife { return (await held.task.value, true) }
        let task = Task { @MainActor () -> ListResult in
            do {
                return .success(try await source.followCandidates())
            } catch {
                return .failure(error as? ChatFollowUnavailable
                                ?? ChatFollowUnavailable(words: Copy.ChatFollow.cannotRead(Self.label(key))))
            }
        }
        lists[key] = (now(), task)
        let result = await task.value
        // A list that could not be read is not kept: the next look tries again.
        if case .failure = result, lists[key]?.task == task { lists[key] = nil }
        return (result, false)
    }

    private func candidates(of source: any ChatFollowSource, key: String, fresh: Bool = false)
        async -> (result: ListResult, reused: Bool) {
        let read = await list(of: source, key: key, fresh: fresh)
        if case .failure(let error) = read.result { unavailable[key] = error.words } else { unavailable[key] = nil }
        return read
    }

    private func markUnmatched(_ row: ChatFollowRow) async {
        guard let answer = try? await api.followUnmatched(key: row.key) else { return }
        await apply(answer)
    }

    /// Tick the chat at the backend, then read back from the day the answer names.
    private func follow(_ row: ChatFollowRow, _ chat: ChatFollowCandidate) async {
        guard let source = sources[row.source] else { return }
        working.insert(row.key)
        defer { working.remove(row.key) }
        let tickedBefore = source.isTicked(chat.id)
        do {
            let answer = try await api.followChat(key: row.key, id: chat.id, name: chat.name.isEmpty ? nil : chat.name)
            errors[row.key] = nil
            await apply(answer, ticksChangedFor: [])
            let since = answer.follows.first { $0.key == row.key }?.readsFrom
            let readsFrom = ChatFollowText.date(since)
                ?? clock().addingTimeInterval(-Double(Self.readBackDays) * 86_400)
            await source.beginFollow(chatId: chat.id, readsFrom: readsFrom, tickedBefore: tickedBefore)
        } catch {
            errors[row.key] = Copy.Chats.failure(error)
        }
    }

    // MARK: The person's acts

    /// The person's Stop: what was read stays.
    func stop(_ row: ChatFollowRow) async {
        working.insert(row.key)
        defer { working.remove(row.key) }
        do {
            let answer = try await api.stopFollow(key: row.key)
            errors[row.key] = nil
            await apply(answer, ticksChangedFor: [row.source])
        } catch {
            errors[row.key] = Copy.Chats.failure(error)
        }
    }

    /// The person gave a follow more time (or less, or always): the Followed list's Extend. `length` is one of the
    /// question's own; `picked` the day for "Until…".
    func extend(_ row: ChatFollowRow, _ length: ChatFollowLength, picked: Date? = nil) async {
        working.insert(row.key)
        defer { working.remove(row.key) }
        do {
            let answer = try await api.extendFollow(key: row.key, length: length.rawValue,
                                                    until: length.endTime(picked: picked))
            errors[row.key] = nil
            await apply(answer, ticksChangedFor: [])
        } catch {
            errors[row.key] = Copy.Chats.failure(error)
        }
    }

    /// The person's "Read earlier messages" on a followed chat with nothing in its window.
    func readEarlier(_ row: ChatFollowRow) async {
        guard let chat = row.conversation, let source = sources[row.source] else { return }
        working.insert(row.key)
        defer { working.remove(row.key) }
        do {
            let answer = try await api.followEarlier(key: row.key)
            errors[row.key] = nil
            await apply(answer, ticksChangedFor: [])
            await source.readEarlier(chatId: chat)
            if let read = try? await api.fetchChatFollow() { await apply(read) }   // how many it read
        } catch {
            errors[row.key] = Copy.Chats.failure(error)
        }
    }

    /// The chats "Pick the chat" offers: the ones that matched when several did, else every one-to-one chat.
    func pickList(for row: ChatFollowRow) async -> Result<[ChatFollowCandidate], ChatFollowUnavailable> {
        guard let source = sources[row.source] else {
            return .failure(ChatFollowUnavailable(words: Copy.ChatFollow.cannotRead(row.label)))
        }
        switch await candidates(of: source, key: row.source, fresh: true).result {
        case .success(let chats): return .success(ChatFollowMatcher.pickList(names: row.names, among: chats))
        case .failure(let error): return .failure(error)
        }
    }

    /// The person picked the chat.
    func pick(_ row: ChatFollowRow, _ chat: ChatFollowCandidate) async { await follow(row, chat) }

    func setAllowAll(source: String, on: Bool) async {
        do {
            let answer = try await api.setFollowAllowAll(source: source, on: on)
            switchErrors[source] = nil
            await apply(answer, ticksChangedFor: [])
            // A switch turned on approves nothing already asked; what a later conversation raises is found at once.
            await refresh(gap: .zero)
        } catch {
            switchErrors[source] = Copy.Chats.failure(error)
        }
    }

    // MARK: The answer

    /// Keep the answer. A follow that ended since the last one (its time ran out, unticked elsewhere) moved the
    /// backend's ticks, so its source looks at them again — or the person's own Stop says which source to.
    private func apply(_ answer: ChatFollowAnswer, ticksChangedFor stopped: Set<String> = []) async {
        var moved = stopped
        for row in answer.follows where row.state == "stopped" {
            if follows.first(where: { $0.key == row.key })?.state == "following" { moved.insert(row.source) }
        }
        follows = answer.follows
        allowAll = answer.allowAll
        loaded = true
        for key in moved { await sources[key]?.ticksChanged() }
    }

    static func label(_ source: String) -> String {
        switch source {
        case "whatsapp": Copy.Chats.whatsAppTitle
        case "telegram": Copy.Chats.telegramTitle
        default: "Messages"
        }
    }
}
