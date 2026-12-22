import AppKit
import Foundation
import Observation
import OSLog
import CicadaUI

/// G251 (owner 2026-11-30: "this should all happen automatically") — a `chat_follow` question is time-sensitive (the
/// chat is live), so the notch offers it once, through the notch's own window (`NotchPanelHost`), beside the Inbox card
/// that stays answerable. Names only: the stored title and question, never a message.
///
/// The respect rules are the notch's (owner 2026-11-25): a click elsewhere never closes the panel, only an answer or
/// its own timer, shown as a bar filling left to right; the pointer resting on it holds it; after an answer it shows
/// the check briefly and goes. It never cuts into the ask-why question or the connect offer showing: it waits its turn,
/// and the ask-why question taking the notch while it shows sends it back to wait.
enum ChatFollowOfferPolicy {
    /// How long an untouched offer stays. A little longer than the connect offer's: it is a consent question with a
    /// sentence of its own to read. The pointer resting on it holds it; the bar shows it.
    static let timeout: TimeInterval = 20
    /// A click on the panel this soon after it shows was aimed at what was beneath it.
    static let armDelay: TimeInterval = SaveWhyPolicy.armDelay
    /// How long it stays after an answer that went through (the check), and after one that did not (the note).
    static let confirmShow: TimeInterval = ConnectSuggestPolicy.confirmShow
    static let noteShow: TimeInterval = ConnectSuggestPolicy.noteShow
    /// The longest an answer waits for the backend before the panel goes (the question stays in the Inbox).
    static let answerBound: TimeInterval = 30
    /// How often a waiting offer looks again at whether the notch is free.
    static let lookEvery: TimeInterval = 2
    /// How many shown questions the disk remembers.
    static let seenMax = 400
}

/// One question as the notch shows it: the stored words and the server's own options, in the server's order.
struct ChatFollowOfferItem: Equatable, Sendable {
    struct Answer: Equatable, Sendable, Identifiable {
        let key: String
        let label: String
        var id: String { key }
    }

    let id: String
    /// What the notch says: the server's title, its name shortened to a first name when no other page shares it.
    var title: String
    /// The one short line under it.
    let question: String
    /// The sentence behind the "?"; nothing else is hidden there.
    let details: String
    let answers: [Answer]
    /// The Yes button's own title ("Follow", or Telegram's "Follow, they agreed").
    let yesLabel: String
    /// What tells this question from another that reuses its id after the first was answered: its page and its day.
    let marker: String
    /// The chat service (`whatsapp`, `imessage`, `telegram`), the person's page and the name the question uses.
    let source: String
    let entityId: String
    let name: String

    init(id: String, title: String, question: String, details: String = "", answers: [Answer], marker: String,
         source: String = "whatsapp", entityId: String = "", name: String = "", yesLabel: String = Copy.ChatFollowAsk.follow) {
        self.yesLabel = yesLabel
        self.id = id
        self.title = title
        self.question = question
        self.details = details
        self.answers = answers
        self.marker = marker
        self.source = source
        self.entityId = entityId
        self.name = name
    }

    /// Nil for anything that is not an open `chat_follow` question with answers to give.
    init?(_ item: InboxItem) {
        guard item.kind == .chatFollow, item.status == "pending" else { return nil }
        let answers = item.options.map { Answer(key: $0.key, label: $0.label) }
        guard !answers.isEmpty else { return nil }
        self.init(id: item.id, title: item.title, question: item.question ?? item.body, details: item.details ?? "",
                  answers: answers, marker: "\(item.entityId)|\(item.createdDate)", source: item.chatSource ?? "whatsapp",
                  entityId: item.entityId, name: item.entityName,
                  yesLabel: item.yesLabel ?? Copy.ChatFollowAsk.follow)
    }

    /// The request's key on `GET /sources/chat-follow`, the same one the backend files it under.
    var followKey: String { "\(source):\(entityId)" }

    /// The origin the app's own marks are filed under (`OriginIconography`): the chat service's logo, never a new one.
    var origin: String { source == "telegram" ? "telegram-chats" : source }

    /// The title with the person's first name for their whole name, for a notch with little room: only when the caller
    /// says no other page shares that first name, and never when the name is not in the title.
    func shortened(to first: String?) -> ChatFollowOfferItem {
        var copy = self
        if let first, !first.isEmpty, !name.isEmpty, first != name, title.contains(name) {
            copy.title = title.replacingOccurrences(of: name, with: first)
        }
        return copy
    }

    /// The first name to say for `name` — its first word — unless it is a single word or another person's page begins
    /// with the same one (a first name two people share says nothing).
    static func uniqueFirstName(_ name: String, others: [String]) -> String? {
        guard let first = firstName(name) else { return nil }
        let clash = others.contains { other in
            other != name && (firstName(other) ?? other).caseInsensitiveCompare(first) == .orderedSame
        }
        return clash ? nil : first
    }

    /// The first word of a name with more than one, for `shortened`.
    static func firstName(_ name: String) -> String? {
        let words = name.split(separator: " ", omittingEmptySubsequences: true)
        return words.count > 1 ? String(words[0]) : nil
    }
}

extension ChatFollowOfferItem {
    /// The lengths the server offers, in its order (today, week, month, always, until).
    var lengths: [ChatFollowLength] { answers.compactMap { ChatFollowLength(rawValue: $0.key) } }
    /// The buttons that answer at once beside the Follow: Not now and Never — and, for a question from before the
    /// lengths, its own Yes.
    var immediate: [Answer] { answers.filter { ChatFollowLength(rawValue: $0.key) == nil } }
    /// Whether Follow opens the lengths (it answers the old `yes` itself when the question has none).
    var hasLengths: Bool { !lengths.isEmpty }
}

/// The offer's clock and its answer, pure: every rule runs against injected uptime seconds.
struct ChatFollowOfferState: Equatable {
    enum Input: Equatable {
        /// An answer by option key; `until` is the end for `today` and `until` (ISO 8601 with an offset).
        case answer(String, until: String? = nil)
        /// Follow was pressed (the lengths show), a length asked for a date, or Back.
        case step(Step)
        /// The day under "Until…", moved by this many days (never before tomorrow).
        case moveDay(Int)
        /// The pointer entered or left the card.
        case hover(Bool)
        /// The ask-why question is about to drop from the same notch: it goes first.
        case superseded
        /// The question was answered somewhere else (the Inbox) or is gone.
        case gone
        /// The "?" was opened or closed: what is behind the question shows, and the timer waits while it does.
        case details(Bool)
        case tick
    }

    /// What the card asks now: the question, for how long, or until which day.
    enum Step: Equatable { case question, lengths, date }

    enum Outcome: Equatable {
        case answered(String), failed, timedOut, superseded, gone
    }

    let item: ChatFollowOfferItem
    let shownAt: TimeInterval
    private(set) var hovering = false
    private(set) var detailsOpen = false
    private(set) var step = Step.question
    /// The day "Until…" shows, from tomorrow on.
    private(set) var day: Date
    /// When the untouched-panel clock started: at showing, and again whenever the pointer leaves.
    private(set) var clockFrom: TimeInterval
    /// The key pressed, and when; nil before an answer.
    private(set) var chosen: String?
    private(set) var chosenAt: TimeInterval?
    /// Whether the answer went through, once it is known; and when.
    private(set) var went: Bool?
    private(set) var finishedAt: TimeInterval?

    private let earliest: Date
    private let calendar: Calendar
    private(set) var chosenUntil: String?

    init(item: ChatFollowOfferItem, shownAt: TimeInterval, now: Date = .now, calendar: Calendar = .current) {
        self.earliest = ChatFollowLength.earliestPick(now: now, calendar: calendar)
        self.day = ChatFollowLength.defaultPick(now: now, calendar: calendar)
        self.calendar = calendar
        self.item = item
        self.shownAt = shownAt
        self.clockFrom = shownAt
    }

    var isAnswering: Bool { chosen != nil && went == nil }
    var hasButtons: Bool { chosen == nil }

    /// When the bar the panel shows started filling: from the showing, and from empty again each time the pointer
    /// leaves. nil while the pointer rests on the card, and once an answer was pressed (no timer of the person's runs).
    var countdownFrom: TimeInterval? { chosen == nil && !hovering && !detailsOpen && step == .question ? clockFrom : nil }

    /// What came of the answer: "yes" moves on to finding the chat; the others are said and kept.
    mutating func finish(went: Bool, at now: TimeInterval) {
        guard chosen != nil, self.went == nil else { return }
        self.went = went
        finishedAt = now
    }

    /// The outcome an input ends the panel with, or nil while it stays. `now` is uptime seconds.
    mutating func handle(_ input: Input, at now: TimeInterval) -> Outcome? {
        switch input {
        case .answer(let key, let until):
            guard chosen == nil, now - shownAt >= ChatFollowOfferPolicy.armDelay,
                  item.answers.contains(where: { $0.key == key }) else { return nil }
            // A length that needs an end (Today's, a picked day's) never goes without one.
            if key == "until", until == nil { return nil }
            chosen = key
            chosenUntil = until
            chosenAt = now
            return nil
        case .step(let next):
            guard chosen == nil else { return nil }
            if next != .question, now - shownAt < ChatFollowOfferPolicy.armDelay { return nil }
            if next == .lengths, !item.hasLengths { return nil }
            step = next
            if next == .question { clockFrom = now }
            return nil
        case .moveDay(let delta):
            guard chosen == nil, step == .date else { return nil }
            let moved = calendar.date(byAdding: .day, value: delta, to: day) ?? day
            day = max(earliest, moved)
            return nil
        case .hover(let inside):
            hovering = inside
            if !inside { clockFrom = now }
            return nil
        case .details(let open):
            guard chosen == nil else { return nil }
            detailsOpen = open
            if !open { clockFrom = now }
            return nil
        case .superseded:
            // After an answer the answer stands (it is on its way); before one, the question waits its turn.
            return chosen == nil ? .superseded : nil
        case .gone:
            return chosen == nil ? .gone : nil
        case .tick:
            if let chosen, let chosenAt {
                guard let went, let finishedAt else {
                    return now - chosenAt >= ChatFollowOfferPolicy.answerBound ? .failed : nil
                }
                if !went, hovering { return nil }
                let stay = went ? ChatFollowOfferPolicy.confirmShow : ChatFollowOfferPolicy.noteShow
                guard now - finishedAt >= stay else { return nil }
                return went ? .answered(chosen) : .failed
            }
            guard !hovering, !detailsOpen, step == .question, now - clockFrom >= ChatFollowOfferPolicy.timeout else { return nil }
            return .timedOut
        }
    }
}

/// Which questions the notch has offered, kept on disk (the app's defaults: per Mac, per viewer chrome, never in a
/// bank, never any words): a question shown once never comes back by itself, not after a relaunch either. It stays
/// answerable in the Inbox.
struct ChatFollowOfferSeen {
    static let key = "cicada.chatFollowOffer.seen"
    let defaults: UserDefaults

    static func entry(bank: String, item: ChatFollowOfferItem) -> String { "\(bank)\u{1}\(item.id)\u{1}\(item.marker)" }

    private var all: [String] { defaults.stringArray(forKey: Self.key) ?? [] }

    func contains(_ entry: String) -> Bool { all.contains(entry) }

    func insert(_ entry: String) {
        var list = all.filter { $0 != entry }
        list.append(entry)
        if list.count > ChatFollowOfferPolicy.seenMax { list.removeFirst(list.count - ChatFollowOfferPolicy.seenMax) }
        defaults.set(list, forKey: Self.key)
    }

    func remove(_ entry: String) {
        defaults.set(all.filter { $0 != entry }, forKey: Self.key)
    }
}

/// What shows the offer. The live one is `ChatFollowOfferPanelController`; tests record calls.
@MainActor
protocol ChatFollowOfferPresenting: AnyObject {
    func show(_ center: ChatFollowOfferCenter)
    func hide()
    /// The card grew or shrank (the "?" opened): fit the window to it.
    func refit()
}

/// Decides when the notch offers a `chat_follow` question, shows it, and answers it. Every way the world reaches it is
/// injected, so the once-only rule and the queue run in tests against a fake clock and fake neighbours. Logs ids and
/// enums only (`com.cicada.app`, category `chat-follow-offer`), never a name or a word.
@MainActor
@Observable
final class ChatFollowOfferCenter {
    static let logger = Logger(subsystem: "com.cicada.app", category: "chat-follow-offer")

    private(set) var state: ChatFollowOfferState?
    private(set) var lastOutcome: ChatFollowOfferState.Outcome?
    /// The picture the open offer wears, once found; initials until then and when there is none.
    private(set) var avatar: NSImage?
    /// Offers waiting for the notch, in the order they came.
    @ObservationIgnored private(set) var queue: [ChatFollowOfferItem] = []

    @ObservationIgnored private let seen: ChatFollowOfferSeen
    @ObservationIgnored private let uptime: () -> TimeInterval
    @ObservationIgnored private let wait: (TimeInterval) async -> Void
    @ObservationIgnored private let ticks: Bool
    @ObservationIgnored private weak var presenter: ChatFollowOfferPresenting?
    @ObservationIgnored private var bank = ""
    @ObservationIgnored private var offeredThisRun: Set<String> = []
    @ObservationIgnored private var ticking: Task<Void, Never>?
    @ObservationIgnored private var looking: Task<Void, Never>?
    @ObservationIgnored private var pictureTask: Task<Void, Never>?
    @ObservationIgnored private var answering: [Task<Void, Never>] = []

    // The world, set by the app at launch (`CicadaApp.startChatFollowOffer`).
    /// The active memory is known and its setup ran, and it is not the demo.
    @ObservationIgnored var isReady: () -> Bool = { false }
    /// Another voice has the notch (the ask-why question or the connect offer): this one waits.
    @ObservationIgnored var notchBusy: () -> Bool = { false }
    /// The person's answer, posted as theirs (never `via: agent`); true when the backend took it.
    @ObservationIgnored var answer: (String, String, String?) async -> Bool = { _, _, _ in false }
    /// Something the answer moved: the Inbox, and the model that finds the chat.
    @ObservationIgnored var answered: (String, String) async -> Void = { _, _ in }
    /// The first name to say in the title for this person's page, or nil to keep the whole name (another page shares
    /// the first name, or there is only one word).
    @ObservationIgnored var firstName: (ChatFollowOfferItem) -> String? = { _ in nil }
    /// The picture of the chat or the person, if this Mac holds one: the chat's own when the chat list names exactly one
    /// chat for the person, else the person's page's. Names and pictures of the chat list only, never a message.
    @ObservationIgnored var picture: (ChatFollowOfferItem) async -> NSImage? = { _ in nil }

    init(defaults: UserDefaults = .standard, uptime: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime },
         wait: @escaping (TimeInterval) async -> Void = { try? await Task.sleep(for: .seconds($0)) },
         ticks: Bool = true) {
        self.seen = ChatFollowOfferSeen(defaults: defaults)
        self.uptime = uptime
        self.wait = wait
        self.ticks = ticks
    }

    func attach(presenter: ChatFollowOfferPresenting) { self.presenter = presenter }

    /// Whether the offer is on the notch now.
    var isShowing: Bool { state != nil }

    /// The notch has two other voices and the ask-why question always wins (DESIGN_RULES §9 2026-11-03): an offer open
    /// when it is about to show goes back to waiting. Chained after whatever already listens (the connect offer).
    func yields(to saveWhy: SaveWhyCenter) {
        let previous = saveWhy.willShow
        saveWhy.willShow = { [weak self] in
            previous?()
            self?.input(.superseded)
        }
    }

    // MARK: Arrival

    /// The inbox as it is now: every open `chat_follow` question in it, in the active memory. A question not seen
    /// before waits for the notch; one that left the Inbox (answered there) is dropped from the wait, and closes an
    /// offer that is showing it.
    func observe(_ items: [ChatFollowOfferItem], bank: String) {
        if bank != self.bank {
            self.bank = bank
            queue = []
            offeredThisRun = []
            if state != nil { close(.gone, record: false) }
        }
        let ids = Set(items.map(\.id))
        queue.removeAll { !ids.contains($0.id) }
        if let open = state, !ids.contains(open.item.id) { input(.gone) }
        for item in items where !isKnown(item) && !queue.contains(where: { $0.id == item.id }) {
            queue.append(item)
        }
        pump()
    }

    private func entry(_ item: ChatFollowOfferItem) -> String { ChatFollowOfferSeen.entry(bank: bank, item: item) }

    private func isKnown(_ item: ChatFollowOfferItem) -> Bool {
        offeredThisRun.contains(entry(item)) || seen.contains(entry(item)) || state?.item.id == item.id
    }

    // MARK: Showing

    /// Show the next waiting offer when the notch is free; otherwise look again soon, for as long as one waits.
    func pump() {
        guard state == nil, !queue.isEmpty else { stopLooking(); return }
        guard isReady(), !notchBusy() else { look(); return }
        stopLooking()
        showNext()
    }

    private func showNext() {
        guard state == nil, !queue.isEmpty else { return }
        let waiting = queue.removeFirst()
        offeredThisRun.insert(entry(waiting))
        seen.insert(entry(waiting))
        let next = waiting.shortened(to: firstName(waiting))
        avatar = nil
        state = ChatFollowOfferState(item: next, shownAt: uptime())
        findPicture(for: next)
        Self.logger.info("show")
        presenter?.show(self)
        ticking?.cancel()
        guard ticks else { return }
        ticking = Task { @MainActor [weak self] in
            while let self, self.state != nil, !Task.isCancelled {
                await self.wait(0.5)
                self.input(.tick)
            }
        }
    }

    /// The picture is looked for once, after the offer is up (the offer never waits for it): initials show until it comes.
    private func findPicture(for item: ChatFollowOfferItem) {
        let find = picture
        pictureTask?.cancel()
        pictureTask = Task { @MainActor [weak self] in
            let image = await find(item)
            guard let self, !Task.isCancelled, self.state?.item.id == item.id else { return }
            self.avatar = image
        }
    }

    private func look() {
        guard looking == nil else { return }
        looking = Task { @MainActor [weak self] in
            while let self, !Task.isCancelled, self.state == nil, !self.queue.isEmpty {
                await self.wait(ChatFollowOfferPolicy.lookEvery)
                if Task.isCancelled { return }
                if self.isReady(), !self.notchBusy() {
                    self.looking = nil
                    self.showNext()
                    return
                }
            }
            self?.looking = nil
        }
    }

    private func stopLooking() {
        looking?.cancel()
        looking = nil
    }

    // MARK: Answering

    func input(_ input: ChatFollowOfferState.Input) {
        guard var open = state else { return }
        let before = open.chosen
        let outcome = open.handle(input, at: uptime())
        state = open
        if before == nil, let key = open.chosen { begin(open.item.id, key: key, until: open.chosenUntil) }
        switch input {
        case .details, .step, .moveDay: presenter?.refit()
        default: break
        }
        if let outcome { close(outcome, record: true) }
    }

    /// The press: post the answer as the person's own, then say what it came to. The question's own row stays in the
    /// Inbox until the backend has it.
    private func begin(_ id: String, key: String, until: String?) {
        let post = answer
        let moved = answered
        answering.append(Task { @MainActor [weak self] in
            let ok = await post(id, key, until)
            // Done as soon as the backend holds it; what the answer moves is read again behind the check.
            self?.finished(id, went: ok)
            if ok { await moved(id, key) }
        })
    }

    private func finished(_ id: String, went: Bool) {
        Self.logger.info("answer \(went ? "went" : "refused", privacy: .public)")
        guard var open = state, open.item.id == id else { return }
        open.finish(went: went, at: uptime())
        state = open
    }

    /// Tests: wait for the answer's post to come back.
    func settle() async {
        for task in answering { await task.value }
        answering = []
    }

    private func close(_ outcome: ChatFollowOfferState.Outcome, record: Bool) {
        guard let open = state else { return }
        state = nil
        avatar = nil
        pictureTask?.cancel()
        pictureTask = nil
        ticking?.cancel()
        ticking = nil
        presenter?.hide()
        lastOutcome = outcome
        Self.logger.info("close \(Self.name(outcome), privacy: .public)")
        // The ask-why question took the notch before the person answered: nothing was offered to them, so it waits
        // for its turn (once-only is about being shown and let go, not about being cut off).
        if outcome == .superseded {
            seen.remove(entry(open.item))
            offeredThisRun.remove(entry(open.item))
            queue.insert(open.item, at: 0)
        }
        pump()
    }

    static func name(_ outcome: ChatFollowOfferState.Outcome) -> String {
        switch outcome {
        case .answered(let key): "answered_\(key)"
        case .failed: "failed"
        case .timedOut: "timed_out"
        case .superseded: "superseded"
        case .gone: "gone"
        }
    }
}
