import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G251 — the `chat_follow` question in the Inbox and the notch: the kind decodes and is drawn as a card, the answer is
/// the person's own, and the notch offers each question once, in its turn, by the owner's rules for a notch panel
/// (2026-11-25). Invented names only.
final class ChatFollowAskDecodingTests: XCTestCase {
    private func decode(_ json: String) throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(json.utf8))
    }

    static let json = """
    {"id": "inbox-12", "kind": "chat_follow", "requiredInput": "choice", "status": "pending", "entityId": "bob-example",
     "entityName": "Bob Example", "title": "Follow your chat with Bob Example?",
     "question": "Last 2 weeks, then live", "chatSource": "whatsapp",
     "details": "Cicada reads the last two weeks and new messages, for as long as you choose.", "yesLabel": "Follow",
     "createdDate": "2026-11-30",
     "options": [{"key": "today", "label": "Today"}, {"key": "week", "label": "1 week"},
                 {"key": "month", "label": "1 month"}, {"key": "always", "label": "Always"},
                 {"key": "until", "label": "Until a date"}, {"key": "not_now", "label": "Not now"},
                 {"key": "never", "label": "Never"}]}
    """

    func testTheKindDecodesAndNeverWearsTheUpdateLabel() throws {
        let item = try decode(Self.json)
        XCTAssertEqual(item.kind, .chatFollow)
        XCTAssertEqual(item.kind.label, "Follow a chat")
        XCTAssertEqual(item.kind.groupTitle, "Chats to follow")
        XCTAssertNotEqual(item.kind.label, InboxKind.unknown.label)
        XCTAssertEqual(item.options.map(\.key), ["today", "week", "month", "always", "until", "not_now", "never"])
        XCTAssertEqual(item.options.map(\.label).suffix(2), ["Not now", "Never"])
        XCTAssertEqual(item.yesLabel, "Follow")
        XCTAssertEqual(item.chatSource, "whatsapp")
        XCTAssertTrue(try XCTUnwrap(item.details).hasPrefix("Cicada reads the last two weeks"))
    }

    func testItIsACardAboveTheQuestionsNeverAQuestionRow() throws {
        XCTAssertTrue(try decode(Self.json).isTopCard)
    }

    func testAKindThisBuildDoesNotKnowStillDecodesAsUnknown() throws {
        let item = try decode(#"{"id": "inbox-1", "kind": "something_new", "requiredInput": "none", "title": "x"}"#)
        XCTAssertEqual(item.kind, .unknown)
    }

    func testTheAnswerIsTheOptionsKeyAndNothingThatMarksAnAgent() {
        XCTAssertEqual(ChatFollowAnswerBody.make(optionKey: "week"), ["action": "resolve", "optionKey": "week"])
        XCTAssertEqual(Set(ChatFollowAnswerBody.make(optionKey: "never").keys), ["action", "optionKey"],
                       "no via, no quote, no relayedBy, no session: those read as an agent's answer (403)")
    }

    func testTodayAndUntilCarryTheirEndAsTheAnswer() {
        let end = "2026-11-30T23:59:59+01:00"
        XCTAssertEqual(ChatFollowAnswerBody.make(optionKey: "today", until: end),
                       ["action": "resolve", "optionKey": "today", "answer": end])
        XCTAssertEqual(Set(ChatFollowAnswerBody.make(optionKey: "until", until: end).keys),
                       ["action", "optionKey", "answer"], "still nothing that marks an agent")
        XCTAssertNil(ChatFollowAnswerBody.make(optionKey: "week", until: "")["answer"])
    }

    func testTheCardsFollowIsOneButtonWhoseOptionsAreTheLengthsAndTheRestStayBeside() throws {
        let item = try decode(Self.json)
        XCTAssertTrue(ChatFollowCard.hasLengths(item))
        XCTAssertEqual(ChatFollowCard.others(item).map(\.key), ["not_now", "never"])
        let old = try decode(#"{"id": "i", "kind": "chat_follow", "requiredInput": "choice", "title": "t", "options": [{"key": "never", "label": "Never"}, {"key": "yes", "label": "Yes"}, {"key": "not_now", "label": "Not now"}]}"#)
        XCTAssertFalse(ChatFollowCard.hasLengths(old), "a question from before the lengths keeps its own options")
        XCTAssertEqual(ChatFollowCard.others(old).map(\.key), ["yes", "never", "not_now"])
    }

    func testOnlyAnOpenQuestionWithOptionsIsOffered() throws {
        XCTAssertNotNil(ChatFollowOfferItem(try decode(Self.json)))
        let answered = Self.json.replacingOccurrences(of: #""status": "pending""#, with: #""status": "resolved""#)
        XCTAssertNil(ChatFollowOfferItem(try decode(answered)))
        let other = Self.json.replacingOccurrences(of: "chat_follow", with: "clarification")
        XCTAssertNil(ChatFollowOfferItem(try decode(other)))
        let bare = #"{"id": "inbox-1", "kind": "chat_follow", "requiredInput": "choice", "title": "x"}"#
        XCTAssertNil(ChatFollowOfferItem(try decode(bare)))
    }

    func testTheNotchShowsTheStoredWordsAndTheServersOptionsWithTheYesLast() throws {
        let item = try XCTUnwrap(ChatFollowOfferItem(try decode(Self.json)))
        XCTAssertEqual(item.title, "Follow your chat with Bob Example?")
        XCTAssertEqual(item.question, "Last 2 weeks, then live")
        XCTAssertTrue(item.details.hasPrefix("Cicada reads"))
        XCTAssertEqual(item.yesLabel, "Follow")
        XCTAssertEqual(item.lengths, [.today, .week, .month, .always, .until])
        XCTAssertEqual(item.immediate.map(\.key), ["not_now", "never"])
        XCTAssertEqual(item.followKey, "whatsapp:bob-example")
        XCTAssertEqual(item.origin, "whatsapp")
    }

    func testTheNoticeNamesTheServiceBySourceAndTelegramsMarkIsItsChatsOne() {
        func item(_ source: String) -> ChatFollowOfferItem {
            ChatFollowOfferItem(id: "i", title: "t", question: "q", answers: [.init(key: "week", label: "1 week")],
                                marker: "m", source: source, entityId: "bob-example")
        }
        XCTAssertEqual(item("whatsapp").origin, "whatsapp")
        XCTAssertEqual(item("imessage").origin, "imessage")
        XCTAssertEqual(item("telegram").origin, "telegram-chats")
        XCTAssertEqual(item("telegram").followKey, "telegram:bob-example")
    }

    func testTheTitleSaysTheFirstNameOnlyWhenNoOtherPageSharesIt() throws {
        let item = try XCTUnwrap(ChatFollowOfferItem(try decode(Self.json)))
        XCTAssertEqual(ChatFollowOfferItem.uniqueFirstName("Bob Example", others: ["Bob Example", "Carol Example"]), "Bob")
        XCTAssertNil(ChatFollowOfferItem.uniqueFirstName("Bob Example", others: ["Bob Example", "Bob Stone"]),
                     "two people called Bob: the whole name")
        XCTAssertNil(ChatFollowOfferItem.uniqueFirstName("Bob Example", others: ["bob"]), "a page called just Bob too")
        XCTAssertNil(ChatFollowOfferItem.uniqueFirstName("Cher", others: []), "one word has nothing to shorten")
        XCTAssertEqual(item.shortened(to: "Bob").title, "Follow your chat with Bob?")
        XCTAssertEqual(item.shortened(to: nil).title, item.title)
        XCTAssertEqual(item.shortened(to: "Bob").answers, item.answers, "only the title moves")
    }
}

final class ChatFollowOfferStateTests: XCTestCase {
    private let item = ChatFollowOfferItem(
        id: "inbox-1", title: "Read your WhatsApp chat with Bob Example?", question: "…",
        answers: [.init(key: "yes", label: "Yes, follow it"), .init(key: "not_now", label: "Not now"),
                  .init(key: "never", label: "Never for Bob Example")], marker: "bob-example|2026-11-30")

    private func state(at t: TimeInterval = 100) -> ChatFollowOfferState { ChatFollowOfferState(item: item, shownAt: t) }

    private let withLengths = ChatFollowOfferItem(
        id: "inbox-1", title: "Follow your chat with Bob?", question: "Last 2 weeks, then live",
        answers: [.init(key: "today", label: "Today"), .init(key: "week", label: "1 week"),
                  .init(key: "month", label: "1 month"), .init(key: "always", label: "Always"),
                  .init(key: "until", label: "Until a date"), .init(key: "not_now", label: "Not now"),
                  .init(key: "never", label: "Never")], marker: "m", yesLabel: "Follow")
    private let day0 = Date(timeIntervalSince1970: 1_796_040_000)   // 2026-11-30, midday UTC
    private var utc: Calendar { var c = Calendar(identifier: .gregorian); c.timeZone = TimeZone(identifier: "UTC")!; return c }

    func testFollowOpensTheLengthsAndTheTimerWaitsWhileTheyShow() {
        var s = ChatFollowOfferState(item: withLengths, shownAt: 100, now: day0, calendar: utc)
        XCTAssertNil(s.handle(.step(.lengths), at: 100 + ChatFollowOfferPolicy.armDelay - 0.01))
        XCTAssertEqual(s.step, .question, "a press inside the arm delay was aimed at what lay beneath")
        _ = s.handle(.step(.lengths), at: 101)
        XCTAssertEqual(s.step, .lengths)
        XCTAssertNil(s.countdownFrom, "no bar while the person is choosing")
        XCTAssertNil(s.handle(.tick, at: 100 + ChatFollowOfferPolicy.timeout * 5))
        _ = s.handle(.step(.question), at: 400)
        XCTAssertEqual(s.countdownFrom, 400, "Back starts the patience again from empty")
    }

    func testALengthIsTheAnswerAndTodayCarriesItsEnd() {
        var s = ChatFollowOfferState(item: withLengths, shownAt: 100, now: day0, calendar: utc)
        _ = s.handle(.step(.lengths), at: 101)
        let end = ChatFollowLength.today.endTime(now: day0, calendar: utc)
        XCTAssertEqual(end, "2026-11-30T23:59:59Z")
        _ = s.handle(.answer("today", until: end), at: 102)
        XCTAssertEqual(s.chosen, "today")
        XCTAssertEqual(s.chosenUntil, end)
    }

    func testTheUntilStepStartsAWeekOnNeverGoesBeforeTomorrowAndNeedsADay() {
        var s = ChatFollowOfferState(item: withLengths, shownAt: 100, now: day0, calendar: utc)
        _ = s.handle(.step(.lengths), at: 101)
        XCTAssertNil(s.handle(.moveDay(1), at: 101), "the day only moves on the date step")
        _ = s.handle(.step(.date), at: 102)
        XCTAssertEqual(utc.dateComponents([.month, .day], from: s.day).day, 7)   // Dec 7, a week from Nov 30
        for _ in 0..<20 { _ = s.handle(.moveDay(-1), at: 103) }
        XCTAssertEqual(utc.dateComponents([.month, .day], from: s.day).month, 12)
        XCTAssertEqual(utc.dateComponents([.month, .day], from: s.day).day, 1, "never before tomorrow")
        XCTAssertNil(s.handle(.answer("until"), at: 104))
        XCTAssertNil(s.chosen, "an end is never missing from an until")
        let end = ChatFollowLength.until.endTime(picked: s.day, now: day0, calendar: utc)
        XCTAssertEqual(end, "2026-12-01T23:59:59Z")
        _ = s.handle(.answer("until", until: end), at: 105)
        XCTAssertEqual(s.chosen, "until")
    }

    func testAQuestionFromBeforeTheLengthsAnswersItsOwnYes() {
        var s = ChatFollowOfferState(item: ChatFollowOfferItem(
            id: "i", title: "t", question: "q", answers: [.init(key: "yes", label: "Yes"), .init(key: "never", label: "Never")],
            marker: "m"), shownAt: 100)
        XCTAssertNil(s.handle(.step(.lengths), at: 101))
        XCTAssertEqual(s.step, .question, "there are no lengths to open")
        _ = s.handle(.answer("yes"), at: 101)
        XCTAssertEqual(s.chosen, "yes")
    }

    func testTheQuestionMarkHoldsTheTimerWhileItIsOpenAndStartsItAgainWhenClosed() {
        var s = state()
        _ = s.handle(.details(true), at: 105)
        XCTAssertTrue(s.detailsOpen)
        XCTAssertNil(s.countdownFrom, "no bar while what is behind the question shows")
        XCTAssertNil(s.handle(.tick, at: 100 + ChatFollowOfferPolicy.timeout * 4))
        _ = s.handle(.details(false), at: 300)
        XCTAssertEqual(s.countdownFrom, 300)
        XCTAssertNil(s.handle(.tick, at: 300 + ChatFollowOfferPolicy.timeout - 1))
        XCTAssertEqual(s.handle(.tick, at: 300 + ChatFollowOfferPolicy.timeout), .timedOut)
    }

    func testAnUntouchedOfferLeavesWhenItsBarIsFullAndNotBefore() {
        var s = state()
        XCTAssertNil(s.handle(.tick, at: 100 + ChatFollowOfferPolicy.timeout - 0.1))
        XCTAssertEqual(s.handle(.tick, at: 100 + ChatFollowOfferPolicy.timeout), .timedOut)
    }

    func testTheBarRunsFromTheShowingAndTheOwnersRulesHold() {
        var s = state()
        XCTAssertEqual(s.countdownFrom, 100, "a bar fills left to right over the timer")
        _ = s.handle(.hover(true), at: 105)
        XCTAssertNil(s.countdownFrom, "the pointer resting on the card stops the timer, and the bar goes")
        XCTAssertNil(s.handle(.tick, at: 100 + ChatFollowOfferPolicy.timeout * 3), "a held offer never leaves")
        _ = s.handle(.hover(false), at: 200)
        XCTAssertEqual(s.countdownFrom, 200, "leaving starts the bar again from empty")
        XCTAssertNil(s.handle(.tick, at: 200 + ChatFollowOfferPolicy.timeout - 1))
        XCTAssertEqual(s.handle(.tick, at: 200 + ChatFollowOfferPolicy.timeout), .timedOut)
    }

    func testAPressInsideTheArmDelayWasAimedAtWhatLayBeneath() {
        var s = state()
        XCTAssertNil(s.handle(.answer("yes"), at: 100 + ChatFollowOfferPolicy.armDelay - 0.01))
        XCTAssertNil(s.chosen)
        XCTAssertNil(s.handle(.answer("yes"), at: 100 + ChatFollowOfferPolicy.armDelay))
        XCTAssertEqual(s.chosen, "yes")
    }

    func testAnOptionTheServerDidNotOfferCannotBeAnswered() {
        var s = state()
        XCTAssertNil(s.handle(.answer("delete_everything"), at: 110))
        XCTAssertNil(s.chosen)
    }

    func testAfterAnAnswerTheCheckShowsBrieflyThenItGoes() {
        var s = state()
        _ = s.handle(.answer("not_now"), at: 101)
        XCTAssertFalse(s.hasButtons)
        XCTAssertNil(s.countdownFrom, "no timer of the person's runs once they answered")
        XCTAssertNil(s.handle(.tick, at: 102), "waiting for the backend")
        s.finish(went: true, at: 102)
        XCTAssertNil(s.handle(.tick, at: 102 + ChatFollowOfferPolicy.confirmShow - 0.1))
        XCTAssertEqual(s.handle(.tick, at: 102.01 + ChatFollowOfferPolicy.confirmShow), .answered("not_now"))
    }

    func testARefusedAnswerSaysSoForLongerAndAHeldNoteStays() {
        var s = state()
        _ = s.handle(.answer("yes"), at: 101)
        s.finish(went: false, at: 102)
        _ = s.handle(.hover(true), at: 103)
        XCTAssertNil(s.handle(.tick, at: 102 + ChatFollowOfferPolicy.noteShow + 5), "the pointer holds the note")
        _ = s.handle(.hover(false), at: 120)
        XCTAssertEqual(s.handle(.tick, at: 121), .failed)
    }

    func testAnAnswerThatNeverComesBackEndsTheOffer() {
        var s = state()
        _ = s.handle(.answer("yes"), at: 101)
        XCTAssertNil(s.handle(.tick, at: 101 + ChatFollowOfferPolicy.answerBound - 1))
        XCTAssertEqual(s.handle(.tick, at: 101 + ChatFollowOfferPolicy.answerBound), .failed)
    }

    func testTheAskWhyQuestionSendsAnUnansweredOfferBackToWaitAndNeverCutsAnAnswer() {
        var s = state()
        XCTAssertEqual(s.handle(.superseded, at: 105), .superseded)
        var answered = state()
        _ = answered.handle(.answer("yes"), at: 101)
        XCTAssertNil(answered.handle(.superseded, at: 102), "the answer is on its way and stands")
    }

    func testAnswerElsewhereClosesAnOfferNobodyAnsweredAndLeavesAnAnsweredOne() {
        var s = state()
        XCTAssertEqual(s.handle(.gone, at: 105), .gone)
        var answered = state()
        _ = answered.handle(.answer("yes"), at: 101)
        XCTAssertNil(answered.handle(.gone, at: 102))
    }
}

/// The center, end to end against a fake presenter, a fake clock and fake neighbours.
@MainActor
final class ChatFollowOfferCenterTests: XCTestCase {
    private final class Presenter: ChatFollowOfferPresenting {
        var shows = 0, hides = 0
        func show(_ center: ChatFollowOfferCenter) { shows += 1 }
        func hide() { hides += 1 }
        func refit() {}
    }

    private final class Clock { var now: TimeInterval = 1000 }

    private func item(_ n: Int, page: String = "bob-example", day: String = "2026-11-30") -> ChatFollowOfferItem {
        ChatFollowOfferItem(id: "inbox-\(n)", title: "Read your WhatsApp chat with Bob Example?", question: "…",
                            answers: [.init(key: "yes", label: "Yes, follow it"), .init(key: "not_now", label: "Not now"),
                                      .init(key: "never", label: "Never")], marker: "\(page)|\(day)",
                            entityId: page, name: "Bob Example")
    }

    private func suite() -> UserDefaults { TestDefaults.suite("ChatFollowAskTests.\(UUID().uuidString)")! }

    private func center(_ defaults: UserDefaults, _ clock: Clock, _ presenter: Presenter, ready: Bool = true,
                        busy: @escaping () -> Bool = { false }) -> ChatFollowOfferCenter {
        let center = ChatFollowOfferCenter(defaults: defaults, uptime: { clock.now }, wait: { _ in }, ticks: false)
        center.attach(presenter: presenter)
        center.isReady = { ready }
        center.notchBusy = busy
        center.answer = { _, _, _ in true }
        return center
    }

    func testANewQuestionIsOfferedOnceThenNeverByItself() {
        let clock = Clock(), presenter = Presenter(), defaults = suite()
        let center = center(defaults, clock, presenter)
        center.observe([item(1)], bank: "default")
        XCTAssertEqual(presenter.shows, 1)
        XCTAssertEqual(center.state?.item.id, "inbox-1")
        // It times out, untouched, and the same question is seen again (an inbox delta for something else).
        clock.now += ChatFollowOfferPolicy.timeout
        center.input(.tick)
        XCTAssertEqual(center.lastOutcome, .timedOut)
        XCTAssertEqual(presenter.hides, 1)
        center.observe([item(1)], bank: "default")
        center.observe([item(1), item(2)], bank: "default")
        XCTAssertEqual(presenter.shows, 2, "only the new question showed; the dismissed one stays in the Inbox")
        XCTAssertEqual(center.state?.item.id, "inbox-2")
    }

    func testWhatWasOfferedIsRememberedOnDiskAcrossARelaunch() {
        let clock = Clock(), defaults = suite()
        let first = Presenter()
        center(defaults, clock, first).observe([item(1)], bank: "default")
        XCTAssertEqual(first.shows, 1)
        let second = Presenter()
        center(defaults, clock, second).observe([item(1)], bank: "default")
        XCTAssertEqual(second.shows, 0, "a relaunched app does not offer it again")
    }

    func testAnIdReusedByANewQuestionIsANewQuestion() {
        let clock = Clock(), presenter = Presenter(), defaults = suite()
        let center = center(defaults, clock, presenter)
        center.observe([item(1, day: "2026-11-30")], bank: "default")
        clock.now += ChatFollowOfferPolicy.timeout
        center.input(.tick)
        center.observe([], bank: "default")
        center.observe([item(1, day: "2026-12-08")], bank: "default")
        XCTAssertEqual(presenter.shows, 2, "the backend numbers by the highest file: a week later the id can come back")
    }

    func testAnotherMemorysQuestionWithTheSameIdIsItsOwn() {
        let clock = Clock(), presenter = Presenter(), defaults = suite()
        let center = center(defaults, clock, presenter)
        center.observe([item(1)], bank: "alpha")
        clock.now += ChatFollowOfferPolicy.timeout
        center.input(.tick)
        center.observe([item(1)], bank: "beta")
        XCTAssertEqual(presenter.shows, 2)
    }

    func testItWaitsItsTurnBehindAShowingSavePromptAndNeverCutsIn() async {
        let clock = Clock(), presenter = Presenter()
        var busy = true
        let center = center(suite(), clock, presenter, busy: { busy })
        center.observe([item(1)], bank: "default")
        XCTAssertEqual(presenter.shows, 0)
        XCTAssertEqual(center.queue.map(\.id), ["inbox-1"], "it waits")
        busy = false
        center.pump()
        XCTAssertEqual(presenter.shows, 1)
        XCTAssertTrue(center.queue.isEmpty)
    }

    func testItWaitsForTheMemoryToBeReady() {
        let clock = Clock(), presenter = Presenter()
        let center = center(suite(), clock, presenter, ready: false)
        center.observe([item(1)], bank: "default")
        XCTAssertEqual(presenter.shows, 0)
        center.isReady = { true }
        center.pump()
        XCTAssertEqual(presenter.shows, 1)
    }

    func testTheSavePromptTakingTheNotchSendsTheOfferBackToWaitAndItComesBack() {
        let clock = Clock(), presenter = Presenter(), defaults = suite()
        var busy = false
        let center = center(defaults, clock, presenter, busy: { busy })
        center.observe([item(1)], bank: "default")
        XCTAssertEqual(presenter.shows, 1)
        busy = true
        center.input(.superseded)   // what `SaveWhyCenter.willShow` calls
        XCTAssertNil(center.state)
        XCTAssertEqual(center.queue.map(\.id), ["inbox-1"], "nothing was offered to the person: it waits")
        XCTAssertEqual(presenter.shows, 1)
        busy = false
        center.pump()
        XCTAssertEqual(presenter.shows, 2)
    }

    func testTwoWaitingQuestionsComeOneAtATimeInTheOrderTheyArrived() {
        let clock = Clock(), presenter = Presenter()
        let center = center(suite(), clock, presenter)
        center.observe([item(1), item(2, page: "carol-example")], bank: "default")
        XCTAssertEqual(center.state?.item.id, "inbox-1")
        XCTAssertEqual(center.queue.map(\.id), ["inbox-2"])
        clock.now += ChatFollowOfferPolicy.timeout
        center.input(.tick)
        XCTAssertEqual(center.state?.item.id, "inbox-2", "the next one shows when the first has gone")
    }

    func testAQuestionAnsweredInTheInboxLeavesTheWaitAndClosesTheOffer() {
        let clock = Clock(), presenter = Presenter()
        var busy = true
        let center = center(suite(), clock, presenter, busy: { busy })
        center.observe([item(1)], bank: "default")
        center.observe([], bank: "default")
        busy = false
        center.pump()
        XCTAssertEqual(presenter.shows, 0, "answered in the Inbox while it waited: never offered")
        // Offered, then answered in the Inbox while showing.
        center.observe([item(2)], bank: "default")
        XCTAssertEqual(presenter.shows, 1)
        center.observe([], bank: "default")
        XCTAssertNil(center.state)
        XCTAssertEqual(center.lastOutcome, .gone)
    }

    func testAnAnswerIsPostedAsTheirsThenTheCheckShowsThenItGoes() async {
        let clock = Clock(), presenter = Presenter()
        let center = center(suite(), clock, presenter)
        var posted: [String] = [], moved = 0
        center.answer = { id, key, until in posted.append("\(id):\(key):\(until ?? "-")"); return true }
        center.answered = { _, _ in moved += 1 }
        center.observe([item(7)], bank: "default")
        clock.now += 1
        center.input(.answer("yes"))
        await center.settle()
        XCTAssertEqual(posted, ["inbox-7:yes:-"])
        XCTAssertEqual(moved, 1, "the Inbox and the chat finder are told")
        XCTAssertEqual(center.state?.went, true)
        XCTAssertNotNil(center.state, "the check shows first")
        clock.now += ChatFollowOfferPolicy.confirmShow
        center.input(.tick)
        XCTAssertNil(center.state)
        XCTAssertEqual(center.lastOutcome, .answered("yes"))
        XCTAssertEqual(presenter.hides, 1)
    }

    func testARefusedAnswerSaysSoAndTheInboxIsNotToldItMoved() async {
        let clock = Clock(), presenter = Presenter()
        let center = center(suite(), clock, presenter)
        var moved = 0
        center.answer = { _, _, _ in false }
        center.answered = { _, _ in moved += 1 }
        center.observe([item(7)], bank: "default")
        clock.now += 1
        center.input(.answer("never"))
        await center.settle()
        XCTAssertEqual(center.state?.went, false)
        XCTAssertEqual(moved, 0)
    }

    func testThePictureIsLookedForAfterTheOfferIsUpAndInitialsShowUntilItComes() async {
        let clock = Clock(), presenter = Presenter()
        let center = center(suite(), clock, presenter)
        let image = NSImage(size: NSSize(width: 4, height: 4))
        var asked: [String] = []
        center.picture = { item in asked.append(item.followKey); return image }
        center.observe([item(1)], bank: "default")
        XCTAssertEqual(center.state?.item.id, "inbox-1", "the offer never waits for a picture")
        for _ in 0..<50 where center.avatar == nil { await Task.yield() }
        XCTAssertTrue(center.avatar === image)
        XCTAssertEqual(asked, ["whatsapp:bob-example"])
        clock.now += ChatFollowOfferPolicy.timeout
        center.input(.tick)
        XCTAssertNil(center.avatar, "the picture goes with the offer")
    }

    func testAPersonWithNoPictureWearsInitialsNeverAGlyph() {
        XCTAssertEqual(ChatFollowAvatar.initials("Bob Example"), "BE")
        XCTAssertEqual(ChatFollowAvatar.initials("Cher"), "C")
    }

    func testTheQuestionMarkRefitsTheWindowAndTheTitleUsesTheFirstNameWhenAsked() {
        final class Refits: ChatFollowOfferPresenting {
            var refits = 0
            func show(_ center: ChatFollowOfferCenter) {}
            func hide() {}
            func refit() { refits += 1 }
        }
        let clock = Clock(), presenter = Refits()
        let center = ChatFollowOfferCenter(defaults: suite(), uptime: { clock.now }, wait: { _ in }, ticks: false)
        center.attach(presenter: presenter)
        center.isReady = { true }
        center.firstName = { ChatFollowOfferItem.firstName($0.name) }
        center.observe([ChatFollowOfferItem(id: "inbox-1", title: "Follow your chat with Bob Example?", question: "q",
                                            details: "d", answers: [.init(key: "yes", label: "Follow")], marker: "m",
                                            entityId: "bob-example", name: "Bob Example")], bank: "default")
        XCTAssertEqual(center.state?.item.title, "Follow your chat with Bob?")
        center.input(.details(true))
        XCTAssertEqual(presenter.refits, 1)
        XCTAssertEqual(center.state?.detailsOpen, true)
    }

    func testANewMemoryForgetsTheWaitAndClosesTheOffer() {
        let clock = Clock(), presenter = Presenter()
        let center = center(suite(), clock, presenter)
        center.observe([item(1)], bank: "alpha")
        center.observe([], bank: "beta")
        XCTAssertNil(center.state)
        XCTAssertTrue(center.queue.isEmpty)
    }

    func testTheSeenListIsCappedAndForgetsTheOldest() {
        let seen = ChatFollowOfferSeen(defaults: suite())
        for n in 0..<(ChatFollowOfferPolicy.seenMax + 5) { seen.insert("e\(n)") }
        XCTAssertFalse(seen.contains("e0"))
        XCTAssertTrue(seen.contains("e\(ChatFollowOfferPolicy.seenMax + 4)"))
    }

    // MARK: Source guards

    /// The owner's rule (2026-11-25): a click elsewhere never closes a notch panel. Nothing here listens for one, and
    /// the panel never takes the keyboard.
    func testTheOfferListensForNoClickElsewhereAndNeverTakesTheKeyboard() throws {
        let sources = try ThemeTokenTests.swiftSources().filter {
            $0.path.hasSuffix("Services/Chats/ChatFollowOffer.swift") || $0.path.hasSuffix("Services/Chats/ChatFollowOfferPanel.swift")
        }
        XCTAssertEqual(sources.count, 2)
        let text = try sources.map { try String(contentsOf: $0, encoding: .utf8) }.joined()
        for forbidden in ["addGlobalMonitorForEvents", "addLocalMonitorForEvents", "makeKey", "activate(ignoringOtherApps",
                          "resignKey", "didResignActive", "resignActive"] {
            XCTAssertFalse(text.contains(forbidden), forbidden)
        }
        XCTAssertTrue(text.contains("NotchCountdownBar"), "the timer is the bar filling left to right")
        XCTAssertTrue(text.contains(".onHover { center.input(.hover($0)) }"), "hovering holds the timer")
    }

    func testTheSharedWindowHostNeverTakesTheKeyboardEither() throws {
        let panel = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("ConnectSuggest/ConnectSuggestPanel.swift") })
        let text = try String(contentsOf: panel, encoding: .utf8)
        XCTAssertTrue(text.contains("override var canBecomeKey: Bool { false }"))
        XCTAssertTrue(text.contains("AppScreen.orderFront("))
    }
}
