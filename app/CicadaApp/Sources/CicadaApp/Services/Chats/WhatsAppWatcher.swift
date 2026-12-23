import Foundation
import Observation
import CicadaUI

/// G179 (2026-10-28) — the WhatsApp chats the person ticked, read by the APP from WhatsApp Desktop's store and posted
/// per memory: the Messages model (`MessagesWatcher`), for a second app.
///
/// **Nothing is read before a tick.** The tick list shows names and last activity only. **A tick is live from now:**
/// the chat's cursor starts at its newest row, so only what is said after the tick is read — and the backend refuses
/// anything older itself. **History on ask:** "Read history" asks the backend to open the chat back to its first
/// message and reads it from the start. **When it reads:** on launch and on a bank switch when something is ticked, on
/// a tick, on Refresh, and on an FSEvents change in WhatsApp's group container (it writes the store's `-wal` on every
/// message) — debounced `debounce` and floored at `minimumInterval`. Every read runs off the main actor
/// (`Task.detached`); the main actor only keeps state and posts.
///
/// **What "up to date" means (2026-11-03, live).** A pass posts only rows it found, so the backend's `last_sync` is the
/// last pass that had something to post (or re-post: the recheck window re-reads the last 48 hours), never the last
/// check. The owner's one ticked chat had nothing new for six days while WhatsApp kept writing other chats; those writes
/// kept running passes, each found nothing past the cursor, and the row said "synced" four days back (the last
/// re-read of the window). `check` keeps the last successful pass and the newest message in the ticked chats, and the
/// source page says both (`ChatCheck`, `SourcePageStatus.checked`).
///
/// **The reader's own copy is not a change (2026-11-03, live).** A pass clones the store and its `-wal`
/// (`FileManager.copyItem`, an APFS clone), and cloning a file raises an FSEvent on the source (`ItemCloned`, measured
/// 2026-11-03; its flags can also carry the file's recent `Modified`/`Created` history, so the flags cannot tell). So
/// every pass ran the next one at the 15 s floor, forever, re-posting the 48 h window on each — the verify run posted
/// 21 times in six minutes with nothing written. A change event now runs a pass only when the store's or the `-wal`'s
/// size or modification time moved since the last pass began (`WhatsAppReader.signature`).
@MainActor
@Observable
final class WhatsAppWatcher: ChatFollowSource {
    nonisolated static let channel = "whatsapp"
    nonisolated static let source = "whatsapp"

    enum Status: Equatable {
        case idle, syncing, watching
        case needsAccess(BrowserFileError)
        case missing
        case failed(String)
    }

    private(set) var status: Status = .idle
    private(set) var chats: [WhatsAppChat] = []
    private(set) var tickedIds: Set<String> = []
    private(set) var historyIds: Set<String> = []
    private(set) var cards: [String: MessagesContactCard] = [:]
    /// chats-ux-v2 — the profile picture WhatsApp keeps for each listed chat, ≤ 128 px, in memory only.
    private(set) var pictures: [String: Data] = [:]
    /// ROR-110 — `WhatsAppReader.lidAccounts` and the address book's signature when it was read: read again when WhatsApp
    /// writes it, since a chat moves to its linked id at any time (21 Dec 2026).
    @ObservationIgnored private var bridge: (lids: [String: String], signature: [Double])?
    /// What the last pass did with each ticked chat.
    private(set) var reads: [String: ChatRead] = [:]
    /// From when the backend keeps each ticked chat's messages: where a session the chat has just gained starts.
    @ObservationIgnored private var readsFrom: [String: Date] = [:]
    /// The memory and ticks the running pass covers, and whether the person moved a cursor back under it: a pass that
    /// did not cover them is followed by another.
    @ObservationIgnored private var passBank: String?
    @ObservationIgnored private var passTicks: Set<String> = []
    @ObservationIgnored private var rewound = false
    /// The backend did not say which chats are ticked (it was down or restarting).
    @ObservationIgnored private var ticksUnknown = false
    /// When the oldest change still waiting on the debounce came in: a store written without a pause is read anyway.
    @ObservationIgnored private var waitingSince: ContinuousClock.Instant?
    /// The photo last posted per ticked chat (its bytes' hash), so an unchanged one is never posted again.
    @ObservationIgnored private var postedPhotos: [String: Int] = [:]
    private(set) var listing = false
    /// File change → posted, seconds, the last 50 live passes — the area doc's number.
    private(set) var liveSeconds: [Double] = []
    /// 2026-11-03 — the last successful pass and the newest message in the ticked chats (`ChatCheck`); nil before this
    /// memory's first pass, or with nothing ticked.
    private(set) var check: ChatCheck?
    /// The newest message the pass in progress found in the ticked chats, kept as `check` once it succeeds.
    @ObservationIgnored private var passNewest: Date?
    @ObservationIgnored private let clock: @Sendable () -> Date

    @ObservationIgnored private let api: any ChatSourcesAPI
    @ObservationIgnored private let reader: WhatsAppReader
    @ObservationIgnored private let lights: BrowserWatcher?
    @ObservationIgnored private let activity: SyncActivity?
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let folder: URL
    @ObservationIgnored private let debounce: Duration
    @ObservationIgnored private let minimumInterval: Duration
    @ObservationIgnored private let makeWatch: FolderWatchFactory
    @ObservationIgnored private let bank: @MainActor () -> String
    @ObservationIgnored private let lookUpCards: @Sendable ([String]) async -> [String: MessagesContactCard]
    /// Whether Contacts may be read (a test passes a fake; `MessagesContacts`' one door otherwise).
    @ObservationIgnored private let lookUpContactsAllowed: @Sendable () -> Bool
    /// The phone handles this session actually looked up in Contacts: only for one of them can "no single card" be
    /// said (`MessagesWatcher.postedCard`, the Messages rule).
    @ObservationIgnored private(set) var lookedUp: Set<String> = []
    /// Group members' cards, by phone handle (only when Contacts is allowed) — never posted, only their ids.
    @ObservationIgnored private var memberCards: [String: MessagesContactCard] = [:]
    @ObservationIgnored private var watch: FSEventsWatch?
    @ObservationIgnored private var pending: Task<Void, Never>?
    @ObservationIgnored private var running: Task<String, Error>?
    @ObservationIgnored private var lastStarted: ContinuousClock.Instant?
    @ObservationIgnored private var changedAt: ContinuousClock.Instant?
    /// The store's signature when the last pass began: an event that leaves it unchanged is the pass's own clone.
    @ObservationIgnored private var readSignature: [Double]?
    /// sync_watch — passes that began reading, for the tests that prove a quiet catch-up beat reads nothing.
    @ObservationIgnored private(set) var passesStarted = 0

    init(api: any ChatSourcesAPI = APIClient.shared, reader: WhatsAppReader = WhatsAppReader(store: WhatsAppReader.standardStore),
         lights: BrowserWatcher? = nil, activity: SyncActivity? = nil, defaults: UserDefaults = .standard,
         folder: URL = WhatsAppReader.container, debounce: Duration = .seconds(3), minimumInterval: Duration = .seconds(15),
         makeWatch: FolderWatchFactory? = nil, bank: @escaping @MainActor () -> String = { "default" },
         lookUpCards: @escaping @Sendable ([String]) async -> [String: MessagesContactCard] = { await MessagesContacts.cards(for: $0) },
         lookUpContactsAllowed: @escaping @Sendable () -> Bool = { MessagesContacts.allowed },
         clock: @escaping @Sendable () -> Date = { Date() }, pulse: CatchUpPulse? = nil) {
        self.api = api
        self.clock = clock
        self.reader = reader
        self.lights = lights
        self.activity = activity
        self.defaults = defaults
        self.folder = folder
        self.debounce = debounce
        self.minimumInterval = minimumInterval
        self.makeWatch = makeWatch ?? { path, onChange in FSEventsWatch(path: path, handler: onChange) }
        self.bank = bank
        self.lookUpCards = lookUpCards
        self.lookUpContactsAllowed = lookUpContactsAllowed
        (pulse ?? .shared).subscribe(self) { [weak self] _ in self?.catchUp() }
    }

    /// sync_watch (9 Dec, #1318) — each `CatchUpPulse` beat (5 min, and wake) goes the way an FSEvents change does:
    /// `changed()` reads nothing unless the store's signature moved since the last good pass began.
    func catchUp() {
        if ticksUnknown { start(); return }
        guard !tickedIds.isEmpty, running == nil else { return }
        changed(live: false)
    }

    /// Look these handles up, and remember them as looked up only when Contacts could really be read.
    private func lookUp(_ handles: [String]) async -> [String: MessagesContactCard] {
        guard !handles.isEmpty else { return [:] }
        let allowed = lookUpContactsAllowed()
        let found = await lookUpCards(handles)
        if allowed { lookedUp.formUnion(handles) }
        return found
    }

    private func cursorKey(_ bank: String, _ id: String) -> String {
        ServerConnection.current.scoped("cicada.whatsapp.cursor.\(bank).\(id)")
    }

    func cursor(bank: String, id: String) -> Int64? {
        defaults.object(forKey: cursorKey(bank, id)) == nil ? nil : Int64(defaults.integer(forKey: cursorKey(bank, id)))
    }

    private func save(_ cursor: Int64, bank: String, id: String) { defaults.set(Int(cursor), forKey: cursorKey(bank, id)) }

    /// Each session of a chat keeps its own read position: the chat's own key for the session its id names, a key of its
    /// own for another (the linked id's). One WhatsApp adds later has none yet, so it starts where the backend does.
    nonisolated static func cursorId(_ chat: WhatsAppChat, _ session: WhatsAppSession) -> String {
        session.id == chat.id ? chat.id : "\(chat.id).\(session.id)"
    }

    private func keep(_ answer: ChatTickAnswer) {
        for state in answer.conversations {
            if let from = ChatFollowText.date(state.readsFrom) { readsFrom[state.id] = from }
        }
    }

    /// The phone-to-linked-id bridge, read off the main actor and again only when WhatsApp's address book moved.
    private func currentLids(urgent: Bool) async -> [String: String] {
        let reader = self.reader
        let signature = reader.addressBookSignature()
        if let bridge, bridge.signature == signature { return bridge.lids }
        let lids = await Task.detached(priority: urgent ? .userInitiated : .utility) { reader.lidAccounts() }.value
        // Gone or unreadable for now: what ties a chat's two ids stands, or the chat would come apart and go silent.
        if lids.isEmpty, let bridge { return bridge.lids }
        bridge = (lids, signature)
        return lids
    }

    // MARK: Lifecycle

    func start() { Task { await self.bankChanged() } }

    func bankChanged(urgent: Bool = false) async {
        let answer = try? await api.fetchChatTicks(source: Self.source)
        ticksUnknown = answer == nil   // the backend was restarting: asked again on the next beat, never taken for "none"
        tickedIds = answer?.tickedIds ?? []
        readsFrom = [:]
        if let answer { keep(answer) }
        // Chat images (2026-11-04): thumbnails of a chat unticked elsewhere go once the ticks are known.
        if let answer { ChatMediaCache.keepOnly(.whatsApp, ticked: answer.tickedIds) }
        historyIds = Set(answer?.conversations.filter(\.history).map(\.id) ?? [])
        check = nil   // another memory: its own first pass says when it was checked
        reads = reads.filter { tickedIds.contains($0.key) }
        guard !tickedIds.isEmpty else {
            disarm()
            return
        }
        arm()
        await run(urgent: urgent)
    }

    /// The name the backend may keep: the Contacts card's, else WhatsApp's own partner or group name — never the number.
    /// The person's own chat is named for what it is (its card is the person's own, never a correspondent's).
    func postedName(of chat: WhatsAppChat) -> String {
        if chat.isSelf { return Copy.Chats.selfChat }
        if let card = cards[chat.id], !card.name.isEmpty { return card.name }
        return chat.partnerName.allSatisfy({ $0.isNumber || "+ ()-".contains($0) }) ? "" : chat.partnerName
    }

    func name(of chat: WhatsAppChat) -> String {
        let posted = postedName(of: chat)
        return posted.isEmpty ? (chat.phoneHandle ?? Copy.Chats.unnamed) : posted
    }

    /// chats-ux-v2 — the picker's picture: the Contacts card's photo, else the one WhatsApp keeps for the chat.
    func thumbnail(of chat: WhatsAppChat) -> Data? { cards[chat.id]?.thumbnail ?? pictures[chat.id] }

    /// chats-ux-v2 (owner 2026-10-29: "why I can't search my chats") — the chats a search keeps, most recent first (the
    /// list's own order): a name fragment (case and accents ignored) or a fragment of a one-to-one chat's number.
    func filtered(_ query: String) -> [WhatsAppChat] {
        ChatSearch.filter(chats, query: query, name: { self.name(of: $0) }, digits: \.searchDigits)
    }

    /// ROR-110 (owner 2026-11-05) — the picker's two groups, as WhatsApp keeps them: the chats, then the archived ones.
    static func sections(_ chats: [WhatsAppChat]) -> (chats: [WhatsAppChat], archived: [WhatsAppChat]) {
        (chats.filter { !$0.archived }, chats.filter(\.archived))
    }

    // MARK: The list

    func loadList() async {
        listing = true
        defer { listing = false }
        let reader = self.reader
        let ticked = tickedIds
        do {
            // The store first: no read of the bridge without access.
            try await Task.detached(priority: .userInitiated) { try reader.checkAccess() }.value
            let lids = await currentLids(urgent: true)
            chats = try await Task.detached(priority: .userInitiated) { try reader.chats(lids: lids, ticked: ticked) }.value
            if status == .missing || isNeedsAccess { status = tickedIds.isEmpty ? .idle : .watching }
        } catch let error as BrowserFileError {
            status = Self.status(for: error)
            publish()
            return
        } catch {
            status = .failed(Copy.Chats.whatsAppUnreadable)
            return
        }
        // The person's own number is no correspondent: never looked up as one (its card is their own).
        let phones = chats.filter { !$0.isSelf }.compactMap(\.phoneHandle)
        let found = await lookUp(phones)
        cards = Dictionary(uniqueKeysWithValues: chats.compactMap { chat in
            chat.phoneHandle.flatMap { found[$0] }.map { (chat.id, $0) } })
        if let answer = try? await api.describeChats(source: Self.source, ids: chats.map { ($0.id, $0.group) }) {
            tickedIds = answer.tickedIds.union(tickedIds.subtracting(chats.map(\.id)))
            keep(answer)
            historyIds = Set(answer.conversations.filter(\.history).map(\.id))
        }
        // chats-ux-v2 — pictures last: the rows and their ticks never wait on them (≈80 ms for 300, measured).
        let listed = chats
        pictures = await Task.detached(priority: .userInitiated) {
            Dictionary(uniqueKeysWithValues: listed.compactMap { chat in reader.picture(chat).map { (chat.id, $0) } })
        }.value
    }

    private var isNeedsAccess: Bool { if case .needsAccess = status { true } else { false } }

    /// Tick or untick. A tick is the consent to LIVE reading: each of the chat's cursors starts at its newest row.
    func setTicked(_ chat: WhatsAppChat, _ on: Bool) async throws {
        let bank = self.bank()
        if on, chat.allSessions.allSatisfy({ cursor(bank: bank, id: Self.cursorId(chat, $0)) == nil }) {
            let reader = self.reader
            for session in chat.allSessions {
                let top = try await Task.detached(priority: .userInitiated) { try reader.newest(session) }.value
                save(top, bank: bank, id: Self.cursorId(chat, session))
            }
        }
        let answer = try await api.updateChat(source: Self.source, id: chat.id, name: postedName(of: chat), group: chat.group,
                                              ticked: on, history: nil)
        tickedIds = answer.tickedIds
        keep(answer)
        if !on {
            reads[chat.id] = nil
            // Chat images (2026-11-04): the thumbnails the chat panel kept of it go with the tick.
            ChatMediaStore.shared.forget(ChatMediaSource(channel: .whatsApp, chat: chat.id))
        }
        if on {
            arm()
            await run(urgent: true)
        } else if tickedIds.isEmpty {
            disarm()
        }
    }

    /// The person's ask: this chat's history, back to the first message WhatsApp keeps on this Mac.
    func readHistory(_ chat: WhatsAppChat) async throws {
        let answer = try await api.updateChat(source: Self.source, id: chat.id, name: postedName(of: chat), group: chat.group,
                                              ticked: nil, history: true)
        historyIds = Set(answer.conversations.filter(\.history).map(\.id))
        keep(answer)
        for session in chat.allSessions { save(0, bank: bank(), id: Self.cursorId(chat, session)) }
        rewound = running != nil
        await run(urgent: true)
    }

    func syncNow() async throws -> String {
        guard !tickedIds.isEmpty else { throw BrowserImportActions.ImportActionError.failed(Copy.Chats.tickFirst) }
        return try await run(urgent: true).get()
    }

    /// `urgent` is a pass the person is waiting on (a tick, a follow, Refresh): never at the priority a busy Mac starves.
    @discardableResult
    func run(urgent: Bool = false) async -> Result<String, Error> {
        if let running { return await running.result }
        guard !tickedIds.isEmpty else { return .failure(CancellationError()) }
        let bank = self.bank()
        passBank = bank
        passTicks = tickedIds
        rewound = false
        waitingSince = nil
        let task = Task { @MainActor [weak self] () throws -> String in
            guard let self else { throw CancellationError() }
            return try await BankScope.bound(to: bank) { try await self.perform(bank: bank, urgent: urgent) }
        }
        running = task
        lastStarted = .now
        activity?.began(Self.channel, detail: Copy.Chats.reading, cancel: { [weak self] in self?.running?.cancel() })
        status = .syncing
        publish()
        let result = await task.result
        running = nil
        activity?.ended(Self.channel)
        switch result {
        case .success:
            status = .watching
            // Only for the memory on screen: a pass that read for one the person has since left says nothing here.
            if self.bank() == bank { check = ChatCheck(at: clock(), newest: passNewest) }
            if let changedAt {
                liveSeconds = Array((liveSeconds + [Self.seconds(ContinuousClock.now - changedAt)]).suffix(50))
                self.changedAt = nil
            }
        case .failure(let error) where SyncCancellation.isCancellation(error): status = .watching
        case .failure(let error as BrowserFileError):
            status = Self.status(for: error)
            for id in passTicks { reads[id] = .failed(Copy.ChatFollow.cannotRead(Copy.Chats.whatsAppTitle)) }
        case .failure(let error): status = .failed(Self.failureMessage(error))
        }
        publish()
        if case .failure = result {
            // #578 review: a pass that did not finish (the backend down, a refused post) read nothing for good — the next
            // change event retries it, at the watcher's own debounce and floor, instead of matching its signature.
            readSignature = nil
            if !covered { changed(live: false) }
        } else {
            if !covered || !complete { readSignature = nil }   // more to read, though WhatsApp writes nothing more
            // #578 review: a write that landed during this pass raised its event while the pass ran, and that event
            // joined it (`if let running`) — so it is read now. The pass's own copy never moves the signature: no loop.
            changed()
        }
        return result
    }

    /// Whether the pass that ran read what is wanted now: a tick, a follow, a "Read history" or a memory switch made
    /// while it ran joined it (`run`), and it had already taken its list.
    private var covered: Bool { !rewound && passBank == bank() && tickedIds.isSubset(of: passTicks) }
    /// False when a chat stopped at its batch bound with rows left.
    @ObservationIgnored private var complete = true

    private func perform(bank: String, urgent: Bool) async throws -> String {
        let reader = self.reader
        let priority: TaskPriority = urgent ? .userInitiated : .utility
        passesStarted += 1
        complete = true
        readSignature = reader.signature()   // before the clone: a write after this moment still runs the next pass
        let ticked = passTicks
        try await Task.detached(priority: priority) { try reader.checkAccess() }.value
        let lids = await currentLids(urgent: urgent)
        let found: [WhatsAppChat]
        do {
            found = try await Task.detached(priority: priority) { try reader.chats(ids: ticked, lids: lids) }.value
        } catch {
            if !SyncCancellation.isCancellation(error) { for id in ticked { reads[id] = .failed(Self.failureMessage(error)) } }
            throw error
        }
        passNewest = found.compactMap(\.lastActivity).max()
        for id in ticked.subtracting(found.map(\.id)) { reads[id] = .notFound }
        var posted = 0
        var failure: Error?
        for chat in found {
            // One chat that cannot be read or sent never keeps the others from being read.
            do {
                posted += try await read(chat, bank: bank, priority: priority)
                reads[chat.id] = .read(newest: chat.lastActivity)
            } catch where SyncCancellation.isCancellation(error) {
                throw error
            } catch {
                reads[chat.id] = .failed(Self.failureMessage(error))
                failure = failure ?? error
            }
        }
        await postPhotos(found)
        if let failure { throw failure }
        return posted > 0 ? Copy.Chats.synced(posted) : Copy.Chats.upToDate
    }

    /// Read one ticked chat past its cursors and post it; how many messages were posted.
    private func read(_ chat: WhatsAppChat, bank: String, priority: TaskPriority) async throws -> Int {
        let reader = self.reader
        var posted = 0
        let name = postedName(of: chat)
        var names: [String: String] = [:]
        var memberPosted: [String: String] = [:]
        var contact: String?
        if chat.group {
            names = try await Task.detached(priority: priority) { try reader.memberNames(chat) }.value
            // One person across sources: each member's ONE card by Contacts id, the Messages rule.
            let jids = try await Task.detached(priority: priority) { try reader.memberJids(chat) }.value
            let handles = jids.compactMap { jid in WhatsAppChat.phoneHandle(jid: jid).map { (jid, $0) } }
            let missing = handles.map(\.1).filter { memberCards[$0] == nil && !lookedUp.contains($0) }
            for (handle, card) in await lookUp(missing) { memberCards[handle] = card }
            for (jid, handle) in handles {
                if let posted = MessagesWatcher.postedCard(memberCards[handle], looked: lookedUp.contains(handle)) {
                    memberPosted[jid] = posted
                }
            }
        } else if !chat.isSelf, let handle = chat.phoneHandle {
            if cards[chat.id] == nil, !lookedUp.contains(handle),
               let card = await lookUp([handle])[handle] { cards[chat.id] = card }
            contact = MessagesWatcher.postedCard(cards[chat.id], looked: lookedUp.contains(handle))
        }
        for session in chat.allSessions {
            let key = Self.cursorId(chat, session)
            var held = self.cursor(bank: bank, id: key)
            var cursor: Int64
            if let held {
                cursor = held
            } else if let from = readsFrom[chat.id], from.timeIntervalSince1970 > 0 {
                cursor = try await Task.detached(priority: priority) {
                    try reader.cursor(before: from, in: chat, session: session)
                }.value
            } else {
                cursor = 0   // the backend keeps nothing older than it may
            }
            var reachedEnd = false
            for batch in 0..<20 {   // bounded catch-up: at most 20 batches per pass; the window is re-read once
                let since = cursor
                let pass = try await Task.detached(priority: priority) {
                    try reader.read(chat, name: name, memberNames: names, since: since, recheck: batch == 0,
                                    contact: contact, memberCards: memberPosted, session: session)
                }.value
                try Task.checkCancellation()
                if pass.count > 0 { _ = try await api.postWhatsApp(pass.json) }
                posted += pass.count
                // "Read history" or a follow moved this position back while the batch was read: theirs stands, and the
                // next pass starts from it.
                guard self.cursor(bank: bank, id: key) == held else { break }
                cursor = pass.cursor
                save(cursor, bank: bank, id: key)
                held = cursor
                guard pass.hasMore else { reachedEnd = true; break }
                // A full batch that did not move the cursor would read the same rows forever: say so, never spin.
                if pass.cursor <= since { throw WhatsAppReadError.stalled }
            }
            if !reachedEnd { complete = false }
        }
        return posted
    }

    /// chats-ux-v2 — a ticked chat's WhatsApp picture, posted like a Messages chat's shared photo (`messages_photos`:
    /// outside every bank, the page's picture through the chat's correspondent). Posted only when it changed; a failure
    /// leaves the face a monogram, never the sync.
    ///
    /// 2026-11-03 (owner: "then why doesnt the pfp appear") — a group's and the person's own chat's picture are posted
    /// too: the picker drew them from this Mac while the page drew a monogram. They have no correspondent record, so
    /// they are only the chat's face on the Sources page, never a page's picture (`messages_photos.links`); the person's
    /// own chat draws the owner's page first when it has a picture (`channel_items._chat_pictures`).
    private func postPhotos(_ ticked: [WhatsAppChat]) async {
        let reader = self.reader
        let pairs = await Task.detached(priority: .utility) {
            ticked.map { chat in (chat.id, reader.picture(chat)) }
        }.value
        let changed = pairs.filter { id, data in postedPhotos[id] != data?.hashValue ?? 0 }
        guard !changed.isEmpty else { return }
        if (try? await api.putChatPhotos(changed.map { MessagesPhotoPayload(conversation: $0.0, photo: $0.1) })) != nil {
            for (id, data) in changed { postedPhotos[id] = data?.hashValue ?? 0 }
        }
    }

    // MARK: Following a chat (G251)

    /// Every one-to-one and group chat WhatsApp keeps, with the name the app shows for it — the Contacts card's, else
    /// WhatsApp's own, never a number — for the follow's own match. Not the picker's list: that one stops at
    /// `listLimit`, and a chat the person follows may rank below it.
    func followCandidates() async throws -> [ChatFollowCandidate] {
        var wide = reader
        wide.listLimit = 50_000
        let all = wide
        let ticked = tickedIds
        let listed: [WhatsAppChat]
        do {
            try await Task.detached(priority: .userInitiated) { try all.checkAccess() }.value
            let lids = await currentLids(urgent: true)
            listed = try await Task.detached(priority: .userInitiated) { try all.chats(lids: lids, ticked: ticked) }.value
        } catch {
            throw ChatFollowUnavailable(words: Copy.ChatFollow.cannotRead(Copy.Chats.whatsAppTitle))
        }
        let found = await lookUp(listed.filter { !$0.isSelf }.compactMap(\.phoneHandle))
        for chat in listed {
            if let handle = chat.phoneHandle, let card = found[handle] { cards[chat.id] = card }
        }
        return listed.map { chat in
            ChatFollowCandidate(id: chat.id, name: postedName(of: chat), shown: name(of: chat), isGroup: chat.group,
                                isSelf: chat.isSelf, lastActivity: chat.lastActivity)
        }
    }

    func isTicked(_ chatId: String) -> Bool { tickedIds.contains(chatId) }

    func chatRead(_ chatId: String) -> ChatRead? { reads[chatId] }

    /// The Contacts card's photo (`followCandidates` just looked the card up), else the one WhatsApp keeps for the chat.
    func followPicture(chatId: String) async -> Data? {
        if let photo = cards[chatId]?.thumbnail { return photo }
        let reader = self.reader
        return await Task.detached(priority: .utility) { () -> Data? in
            guard let chat = try? reader.chats(ids: [chatId], lids: reader.lidAccounts()).first else { return nil }
            return reader.picture(chat)
        }.value
    }

    /// The backend ticked the chat for a follow: start its cursor at the read-back's first row (a chat the person had
    /// ticked keeps its own, and a cursor already further back stays), then refresh the ticks and read. Every session the
    /// chat is kept under gets its start. One that could not be read now keeps no position, so the pass finds it.
    func beginFollow(chatId: String, readsFrom: Date, tickedBefore: Bool) async {
        let bank = self.bank()
        if !tickedBefore {
            let reader = self.reader
            let lids = await currentLids(urgent: true)
            let targets = try? await Task.detached(priority: .userInitiated) { () throws -> [(String, Int64)] in
                guard let chat = try reader.chats(ids: [chatId], lids: lids).first else { return [] }
                return try chat.allSessions.map { (Self.cursorId(chat, $0),
                                                   try reader.cursor(before: readsFrom, in: chat, session: $0)) }
            }.value
            for (key, target) in targets ?? [] {
                if let start = ChatFollowMatcher.startCursor(existing: cursor(bank: bank, id: key), target: target,
                                                             tickedBefore: false) {
                    save(start, bank: bank, id: key)
                }
            }
            if targets == nil { defaults.removeObject(forKey: cursorKey(bank, chatId)) }
            rewound = running != nil
        }
        await bankChanged(urgent: true)
    }

    func ticksChanged() async { await bankChanged() }

    /// The follow's "Read earlier messages": the backend opened the chat, so every session starts from its first row.
    func readEarlier(chatId: String) async {
        let bank = self.bank(), reader = self.reader
        let lids = await currentLids(urgent: true)
        let chat = try? await Task.detached(priority: .userInitiated) { try reader.chats(ids: [chatId], lids: lids).first }.value
        if let chat {
            for session in chat.allSessions { save(0, bank: bank, id: Self.cursorId(chat, session)) }
        } else {
            save(0, bank: bank, id: chatId)
        }
        rewound = running != nil
        await bankChanged(urgent: true)
    }

    // MARK: Watching

    private func arm() {
        guard watch == nil else { return }
        watch = makeWatch(folder.path) { [weak self] in self?.changed() }
        if status == .idle { status = .watching }
        publish()
    }

    private func disarm() {
        watch?.stop()
        watch = nil
        check = nil
        pending?.cancel()
        pending = nil
        waitingSince = nil
        if running == nil { status = .idle }
        publish()
    }

    /// `live` is false for a catch-up beat: it has no event to time, so it adds nothing to `liveSeconds`.
    private func changed(live: Bool = true) {
        guard !tickedIds.isEmpty else { return }
        // Nothing WhatsApp writes moved since the last pass began: the event is that pass's own copy (or a picture).
        if let readSignature, reader.signature() == readSignature { return }
        if live, changedAt == nil { changedAt = .now }
        // Each event restarts the debounce, so a store written every second would never be read: past `patience` the
        // pass already waiting goes ahead.
        if let waitingSince, ContinuousClock.now - waitingSince > Self.patience, pending != nil { return }
        if waitingSince == nil { waitingSince = .now }
        pending?.cancel()
        pending = Task { [weak self] in
            guard let self else { return }
            try? await Task.sleep(for: self.debounce)
            guard !Task.isCancelled else { return }
            if let last = self.lastStarted {
                let elapsed = ContinuousClock.now - last
                if elapsed < self.minimumInterval { try? await Task.sleep(for: self.minimumInterval - elapsed) }
                guard !Task.isCancelled else { return }
            }
            self.waitingSince = nil
            await self.run()
        }
    }

    private static let patience: Duration = .seconds(30)

    nonisolated static func seconds(_ d: Duration) -> Double {
        Double(d.components.seconds) + Double(d.components.attoseconds) / 1e18
    }

    static func failureMessage(_ error: Error) -> String {
        if let read = error as? WhatsAppReadError { return read.errorDescription ?? Copy.Chats.whatsAppUnreadable }
        return Copy.Chats.failure(error)
    }

    private static func status(for error: BrowserFileError) -> Status {
        if case .missing = error { return .missing }
        return .needsAccess(error)
    }

    private func publish() {
        let light: BrowserWatchState? = switch status {
        case .idle: tickedIds.isEmpty ? nil : .watching
        case .syncing: .syncing
        case .watching: .watching
        case .needsAccess: .blocked
        case .missing: .absent
        case .failed: .failed
        }
        let error: BrowserFileError? = if case .needsAccess(let e) = status { e } else { nil }
        lights?.publish(light, error: error, for: Self.channel)
    }
}
