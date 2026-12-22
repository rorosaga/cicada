import CicadaUI
import XCTest
@testable import CicadaApp

/// G251 — the app's half of following a chat on the person's yes: the matcher, the words, the cursor read-back on a
/// synthetic WhatsApp store and a synthetic `chat.db`, and the model that finds each approved request's chat. Invented
/// names and placeholder handles only.
final class ChatFollowMatcherTests: XCTestCase {
    private func chat(_ id: String, _ name: String, group: Bool = false, own: Bool = false) -> ChatFollowCandidate {
        ChatFollowCandidate(id: id, name: name, shown: name.isEmpty ? "+15550000000" : name, isGroup: group, isSelf: own)
    }

    func testAnExactNameMatchesOneChat() {
        let chats = [chat("a", "Bob Example"), chat("b", "Carol Example")]
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob Example"], among: chats), .one(chats[0]))
    }

    func testAnAliasMatchesWhenTheTitleDoesNot() {
        let chats = [chat("a", "Bobby"), chat("b", "Carol Example")]
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob Example", "Bobby"], among: chats), .one(chats[0]))
    }

    func testCaseAndSpacingAreFoldedAndNothingElse() {
        let chats = [chat("a", "  bob   EXAMPLE ")]
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob Example"], among: chats), .one(chats[0]))
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob\u{00A0}Example"], among: chats), .one(chats[0]),
                       "a no-break space is a space")
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob Exampl"], among: chats), .none, "never fuzzy")
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Ana"], among: [chat("a", "Anna")]), .none)
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob"], among: chats), .none, "a first name is not the name")
    }

    func testAComposedAndADecomposedLetterAreTheSameName() {
        let composed = "Jos\u{00E9} Example", decomposed = "Jose\u{0301} Example"
        XCTAssertEqual(ChatFollowMatcher.match(names: [composed], among: [chat("a", decomposed)]),
                       .one(chat("a", decomposed)))
    }

    func testAGroupAndTheSelfChatAreNeverMatched() {
        let chats = [chat("g", "Bob Example", group: true), chat("s", "Bob Example", own: true)]
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob Example"], among: chats), .none)
    }

    func testAChatKnownOnlyByANumberIsNeverMatched() {
        XCTAssertEqual(ChatFollowMatcher.match(names: [""], among: [chat("a", "")]), .none)
        XCTAssertEqual(ChatFollowMatcher.match(names: ["+15550000000"], among: [chat("a", "")]), .none)
    }

    func testTwoChatsWithTheNameAreSeveralNeverOne() {
        let chats = [chat("a", "Bob Example"), chat("b", "bob example"), chat("c", "Carol Example")]
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob Example"], among: chats), .several([chats[0], chats[1]]))
    }

    func testOneChatNamedByTitleAndAliasIsOneNotSeveral() {
        let chats = [chat("a", "Bob Example")]
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Bob Example", "bob example"], among: chats), .one(chats[0]))
    }

    func testPickListIsTheMatchesWhenSeveralElseEveryOneToOneChat() {
        let chats = [chat("a", "Bob Example"), chat("b", "Bob Example"), chat("c", "Carol Example"),
                     chat("g", "Crew", group: true), chat("s", "Notes", own: true)]
        XCTAssertEqual(ChatFollowMatcher.pickList(names: ["Bob Example"], among: chats).map(\.id), ["a", "b"])
        XCTAssertEqual(ChatFollowMatcher.pickList(names: ["Dave Example"], among: chats).map(\.id), ["a", "b", "c"],
                       "none matched: the whole one-to-one list, never a group or the self chat")
    }

    func testTheStartCursorNeverMovesATickedChatAndNeverMovesBackwardsPastTheTarget() {
        XCTAssertNil(ChatFollowMatcher.startCursor(existing: 50, target: 10, tickedBefore: true))
        XCTAssertNil(ChatFollowMatcher.startCursor(existing: nil, target: 10, tickedBefore: true))
        XCTAssertEqual(ChatFollowMatcher.startCursor(existing: nil, target: 10, tickedBefore: false), 10)
        XCTAssertEqual(ChatFollowMatcher.startCursor(existing: 50, target: 10, tickedBefore: false), 10,
                       "a stale cursor from a past tick is brought back to the window")
        XCTAssertEqual(ChatFollowMatcher.startCursor(existing: 0, target: 10, tickedBefore: false), 0,
                       "one already further back stays")
    }
}

final class ChatFollowWordsTests: XCTestCase {
    private let now = Date(timeIntervalSince1970: 1_796_000_000)   // 2026-11-30
    private func row(_ state: String, why: String? = "said", reason: String? = nil, source: String = "whatsapp",
                     stoppedWhy: String? = nil) -> ChatFollowRow {
        ChatFollowRow(key: "\(source):bob-example", source: source, label: source == "whatsapp" ? "WhatsApp" : "Messages",
                      page: "bob-example", name: "Bob Example", state: state, why: why, reason: reason,
                      stoppedWhy: stoppedWhy)
    }

    func testTheWireShapeDecodesLeniently() throws {
        let json = """
        {"allowAll": {"whatsapp": true, "imessage": false}, "follows": [
          {"key": "whatsapp:bob-example", "source": "whatsapp", "label": "WhatsApp", "page": "bob-example",
           "name": "Bob Example", "names": ["Bob Example", "Bobby"], "state": "following", "why": "said",
           "episode": "ep_2026-11-30_001", "since": "2026-11-30T10:00:00+00:00", "readsFrom": "2026-11-16T10:00:00+00:00",
           "messages": 12, "lastMessageAt": "2026-12-01T09:30:00+00:00", "somethingNew": [1, 2]},
          {"key": "telegram:carol-example", "state": 7}]}
        """
        let answer = try JSONDecoder().decode(ChatFollowAnswer.self, from: Data(json.utf8))
        XCTAssertEqual(answer.allowAll, ["whatsapp": true, "imessage": false])
        XCTAssertEqual(answer.follows.count, 2)
        XCTAssertEqual(answer.follows[0].names, ["Bob Example", "Bobby"])
        XCTAssertEqual(answer.follows[0].messages, 12)
        XCTAssertEqual(answer.follows[1].state, "asked", "a field of the wrong type falls back, the list survives")
        XCTAssertNotNil(ChatFollowText.date(answer.follows[0].readsFrom))
    }

    func testEveryStateHasWords() {
        XCTAssertEqual(ChatFollowText.state(row("asked")), "Waiting for your answer")
        XCTAssertEqual(ChatFollowText.state(row("approved")), "Looking for the chat")
        XCTAssertEqual(ChatFollowText.state(row("approved"), unavailable: "Waiting: nothing readable"),
                       "Waiting: nothing readable")
        XCTAssertEqual(ChatFollowText.state(row("no_chat")), "Couldn't find one chat")
        XCTAssertEqual(ChatFollowText.state(row("following")), "Following")
        XCTAssertEqual(ChatFollowText.state(row("declined")), "Not now")
    }

    func testAStoppedRowSaysWhy() {
        XCTAssertEqual(ChatFollowText.state(row("stopped", stoppedWhy: "person")), "You stopped it")
        XCTAssertEqual(ChatFollowText.state(row("stopped", stoppedWhy: "ended")), "Ended")
        XCTAssertEqual(ChatFollowText.state(row("stopped", stoppedWhy: "quiet")), "Stopped", "an old bank's quiet stop")
        XCTAssertEqual(ChatFollowText.state(row("stopped", stoppedWhy: "unticked")), "Stopped: you unticked the chat")
        XCTAssertEqual(ChatFollowText.state(row("stopped")), "Stopped")
    }

    func testWhyNamesTheSourceAndNeverAProvider() {
        XCTAssertEqual(ChatFollowText.why(row("following", why: "said")), "You mentioned Bob Example on WhatsApp")
        XCTAssertEqual(ChatFollowText.why(row("following", why: "pasted", source: "imessage")),
                       "You pasted a Messages chat with Bob Example")
        XCTAssertEqual(ChatFollowText.why(row("asked", why: "agent", reason: " planning the trip ")),
                       "Your agent suggested it: planning the trip")
        XCTAssertEqual(ChatFollowText.why(row("asked", why: "agent")), "Your agent suggested it")
        XCTAssertNil(ChatFollowText.why(row("asked", why: nil)))
    }

    func testTheDetailLineSaysSinceWhenMessagesReadAndTheNewestOne() throws {
        var following = row("following")
        following.since = "2026-11-30T10:00:00+00:00"
        following.messages = 42
        following.lastMessageAt = "2026-11-29T09:30:00+00:00"
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(identifier: "UTC")!
        utc.locale = Locale(identifier: "en_US")
        let line = try XCTUnwrap(ChatFollowText.detail(following, now: now, calendar: utc))
        XCTAssertTrue(line.hasPrefix("Since "), line)
        XCTAssertTrue(line.contains("42 messages read"), line)
        XCTAssertTrue(line.contains("newest "), line)
        following.messages = 0
        following.lastMessageAt = nil
        XCTAssertTrue(try XCTUnwrap(ChatFollowText.detail(following, now: now, calendar: utc)).contains("nothing read yet"))
        following.messages = 1
        XCTAssertTrue(try XCTUnwrap(ChatFollowText.detail(following, now: now, calendar: utc)).contains("1 message read"))
        XCTAssertNil(ChatFollowText.detail(row("asked"), now: now, calendar: utc), "an unanswered request has no history")
    }

    func testStopAndPickAreOfferedOnlyWhereTheyApply() {
        XCTAssertTrue(ChatFollowText.canStop(row("following")))
        XCTAssertTrue(ChatFollowText.canStop(row("no_chat")))
        XCTAssertFalse(ChatFollowText.canStop(row("stopped")))
        XCTAssertFalse(ChatFollowText.canStop(row("declined")))
        XCTAssertTrue(ChatFollowText.canPick(row("no_chat")))
        XCTAssertFalse(ChatFollowText.canPick(row("approved")))
        XCTAssertFalse(ChatFollowText.canPick(row("following")))
    }

    func testTheListHoldsOneSourceLeavesNeverOutAndPutsWhatGoesOnFirst() {
        let rows = [row("stopped"), row("never"), row("following"), row("declined", source: "imessage"), row("asked")]
        let whatsapp = ChatFollowText.listed(rows, source: "whatsapp")
        XCTAssertEqual(whatsapp.map(\.state), ["following", "asked", "stopped"])
        XCTAssertEqual(ChatFollowText.listed(rows, source: "imessage").map(\.state), ["declined"])
        XCTAssertTrue(ChatFollowText.listed(rows, source: "telegram").isEmpty)
    }
}

// MARK: - The cursor read-back on the real stores' shapes

final class ChatFollowReadBackTests: XCTestCase {
    private var whatsApp: SyntheticWhatsAppStore!
    private var messages: SyntheticChatDB!
    private let friendJid = "15550000002@s.whatsapp.net"   // placeholder, never a real number
    private let base = 800_000_000.0

    override func setUpWithError() throws {
        ContactsTrap.install()
        whatsApp = try SyntheticWhatsAppStore()
        messages = try SyntheticChatDB()
    }
    override func tearDown() {
        whatsApp.close()
        messages.close()
    }

    private func day(_ n: Double) -> Double { base + n * 86_400 }
    private func reader() -> WhatsAppReader {
        var r = WhatsAppReader(store: whatsApp.url)
        r.now = { Date(timeIntervalSinceReferenceDate: 800_000_000 + 30 * 86_400) }
        return r
    }

    // WhatsApp

    func testWhatsAppsCursorSitsJustBeforeTheFirstRecentRow() throws {
        let friend = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(friend, "O1", at: day(1), text: "old one")       // pk 1
        whatsApp.message(friend, "O2", at: day(2), text: "old two")       // pk 2
        whatsApp.message(friend, "R1", at: day(20), text: "recent one")   // pk 3
        whatsApp.message(friend, "R2", at: day(25), text: "recent two")   // pk 4
        let chat = try XCTUnwrap(reader().chats().first)
        let cursor = try reader().cursor(before: Date(timeIntervalSinceReferenceDate: day(16)), in: chat)
        XCTAssertEqual(cursor, 2)
        let pass = try reader().read(chat, name: "Bob Example", memberNames: [:], since: cursor, recheck: false)
        let body = try XCTUnwrap(JSONSerialization.jsonObject(with: pass.json) as? [String: Any])
        let stanzas = ((body["messages"] as? [[String: Any]]) ?? []).compactMap { $0["stanza"] as? String }
        XCTAssertEqual(stanzas, ["R1", "R2"], "only the window's rows are read")
    }

    func testWhatsAppsFirstRecentRowIsTheLowestIdEvenWhenAnOlderRowArrivedLater() throws {
        let friend = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(friend, "R1", at: day(20), text: "recent one")   // pk 1
        whatsApp.message(friend, "O1", at: day(3), text: "old, synced in later")   // pk 2
        whatsApp.message(friend, "R2", at: day(25), text: "recent two")   // pk 3
        let chat = try XCTUnwrap(reader().chats().first)
        XCTAssertEqual(try reader().cursor(before: Date(timeIntervalSinceReferenceDate: day(16)), in: chat), 0,
                       "nothing recent can sit below it; the older row is read and the backend drops it")
    }

    func testWhatsAppsCursorIsTheNewestRowWhenNothingIsRecent() throws {
        let friend = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(friend, "O1", at: day(1), text: "old one")
        whatsApp.message(friend, "O2", at: day(2), text: "old two")
        let chat = try XCTUnwrap(reader().chats().first)
        XCTAssertEqual(try reader().cursor(before: Date(timeIntervalSinceReferenceDate: day(16)), in: chat), 2)
        let empty = whatsApp.session("15550000004@s.whatsapp.net", name: "Dave Example")
        _ = empty
        let dave = try XCTUnwrap(reader().chats().first { $0.partnerName == "Dave Example" })
        XCTAssertEqual(try reader().cursor(before: Date(timeIntervalSinceReferenceDate: day(16)), in: dave), 0)
    }

    @MainActor
    func testAFollowedWhatsAppChatReadsBackOnlyTheWindowAndATickedOneKeepsItsCursor() async throws {
        let friend = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(friend, "O1", at: day(1), text: "old one")
        whatsApp.message(friend, "R1", at: day(20), text: "recent one")
        whatsApp.message(friend, "R2", at: day(25), text: "recent two")
        let id = WhatsAppReader.chatId(jid: friendJid)
        let api = FakeChatSourcesAPI()
        api.ticked = [id]   // the backend ticked it for the follow
        let defaults = try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)"))
        let watcher = WhatsAppWatcher(api: api, reader: reader(), defaults: defaults, folder: whatsApp.dir,
                                      makeWatch: { _, _ in nil }, lookUpCards: { _ in [:] })
        await watcher.beginFollow(chatId: id, readsFrom: Date(timeIntervalSinceReferenceDate: day(16)), tickedBefore: false)
        XCTAssertEqual(watcher.cursor(bank: "default", id: id), 3, "after the last row it read")
        let stanzas = api.posts.flatMap { ($0["messages"] as? [[String: Any]]) ?? [] }.compactMap { $0["stanza"] as? String }
        XCTAssertEqual(stanzas, ["R1", "R2"])
        XCTAssertEqual(watcher.tickedIds, [id])

        // A chat the person had ticked keeps its own cursor: nothing older is read, nothing moves back.
        let again = WhatsAppWatcher(api: FakeChatSourcesAPI(), reader: reader(), defaults: defaults, folder: whatsApp.dir,
                                    makeWatch: { _, _ in nil }, lookUpCards: { _ in [:] })
        await again.beginFollow(chatId: id, readsFrom: Date(timeIntervalSinceReferenceDate: day(0)), tickedBefore: true)
        XCTAssertEqual(again.cursor(bank: "default", id: id), 3)
    }

    @MainActor
    func testWhatsAppsFollowCandidatesNameChatsByCardThenByTheirOwnNameNeverANumber() async throws {
        whatsApp.session(friendJid, name: "Bob Example", last: day(2))
        whatsApp.session("15550000005@s.whatsapp.net", name: "+15550000005", last: day(3))
        whatsApp.session("120363000000000000@g.us", name: "Weekend crew", last: day(4))
        let defaults = try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)"))
        let watcher = WhatsAppWatcher(api: FakeChatSourcesAPI(), reader: reader(), defaults: defaults, folder: whatsApp.dir,
                                      makeWatch: { _, _ in nil },
                                      lookUpCards: { handles in
                                          handles.contains("+15550000002") ? ["+15550000002": MessagesContactCard(name: "Robert Example")] : [:]
                                      },
                                      lookUpContactsAllowed: { true })
        let found = try await watcher.followCandidates()
        let byId = Dictionary(uniqueKeysWithValues: found.map { ($0.id, $0) })
        let friend = try XCTUnwrap(byId[WhatsAppReader.chatId(jid: friendJid)])
        XCTAssertEqual(friend.name, "Robert Example", "the Contacts card's name leads")
        XCTAssertTrue(friend.isPerson)
        let numbered = try XCTUnwrap(byId[WhatsAppReader.chatId(jid: "15550000005@s.whatsapp.net")])
        XCTAssertEqual(numbered.name, "", "a chat known only by its number has no name to match")
        let group = try XCTUnwrap(byId[WhatsAppReader.chatId(jid: "120363000000000000@g.us")])
        XCTAssertTrue(group.isGroup)
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Robert Example"], among: found), .one(friend))
        XCTAssertEqual(ChatFollowMatcher.match(names: ["Weekend crew"], among: found), .none)
    }

    @MainActor
    func testAnUnreadableWhatsAppStoreIsUnavailableInWords() async throws {
        let gone = WhatsAppReader(store: whatsApp.dir.appendingPathComponent("missing.sqlite"))
        let defaults = try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)"))
        let watcher = WhatsAppWatcher(api: FakeChatSourcesAPI(), reader: gone, defaults: defaults, folder: whatsApp.dir,
                                      makeWatch: { _, _ in nil }, lookUpCards: { _ in [:] })
        do {
            _ = try await watcher.followCandidates()
            XCTFail("a missing store has no chats")
        } catch let error as ChatFollowUnavailable {
            XCTAssertEqual(error.words, "Waiting: Cicada can't read WhatsApp on this Mac yet")
        }
    }

    // One person under two ids (21 Dec 2026)

    private let friendLid = "900000000000002@lid"   // placeholder linked id
    @MainActor
    private func stanzas(_ api: FakeChatSourcesAPI) -> [String] {
        api.posts.flatMap { ($0["messages"] as? [[String: Any]]) ?? [] }.compactMap { $0["stanza"] as? String }
    }
    @MainActor
    private func whatsAppWatcher(_ api: FakeChatSourcesAPI, _ defaults: UserDefaults) -> WhatsAppWatcher {
        WhatsAppWatcher(api: api, reader: reader(), defaults: defaults, folder: whatsApp.dir,
                        debounce: .milliseconds(20), minimumInterval: .zero, makeWatch: { _, _ in nil },
                        lookUpCards: { handles in
                            handles.contains("+15550000002") ? ["+15550000002": MessagesContactCard(name: "Bob Example")] : [:]
                        }, lookUpContactsAllowed: { true })
    }

    /// 21 Dec 2026 — found on a made-up store: WhatsApp keeps the same person's chat twice, an old session under the phone id
    /// and the live one under the linked id (`@lid`), whose name is not the Contacts card's. The follow matched the old
    /// one, whose newest row is weeks old, and never posted a message or said so.
    @MainActor
    func testAFollowReadsTheMessagesKeptUnderThePersonsLinkedId() async throws {
        let old = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(old, "O1", at: day(1), text: "old one")
        let live = whatsApp.session(friendLid, name: "bobby")
        whatsApp.message(live, "L0", at: day(10), text: "before the window")
        whatsApp.message(live, "L1", at: day(20), text: "recent one")
        whatsApp.message(live, "L2", at: day(25), text: "recent two")
        whatsApp.addressBook([(friendJid, friendLid)])
        let api = FakeChatSourcesAPI()
        let id = WhatsAppReader.chatId(jid: friendJid)
        let watcher = whatsAppWatcher(api, try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)")))
        let found = try await watcher.followCandidates()
        XCTAssertEqual(found.filter(\.isPerson).count, 1, "one person, one chat")
        guard case .one(let chat) = ChatFollowMatcher.match(names: ["Bob Example"], among: found) else {
            return XCTFail("the one chat is found by its Contacts name")
        }
        XCTAssertEqual(chat.id, id)
        api.ticked = [chat.id]   // the backend ticks it for the follow
        await watcher.beginFollow(chatId: chat.id, readsFrom: Date(timeIntervalSinceReferenceDate: day(16)), tickedBefore: false)
        XCTAssertEqual(stanzas(api), ["L1", "L2"])
        XCTAssertEqual(Set(api.posts.compactMap { ($0["conversation"] as? [String: Any])?["id"] as? String }), [id])
    }

    /// The same for a chat ticked before WhatsApp moved it: its session's id becomes the linked one, so the ticked id
    /// matched no session and the chat went silent.
    @MainActor
    func testATickedChatWhatsAppMovesToItsLinkedIdIsStillRead() async throws {
        let friend = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(friend, "O1", at: day(1), text: "old one")
        let api = FakeChatSourcesAPI()
        let watcher = whatsAppWatcher(api, try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)")))
        await watcher.loadList()
        try await watcher.setTicked(try XCTUnwrap(watcher.chats.first), true)
        whatsApp.exec("UPDATE ZWACHATSESSION SET ZCONTACTJID = ? WHERE Z_PK = ?", [friendLid, friend])
        whatsApp.addressBook([(friendJid, friendLid)])
        whatsApp.message(friend, "N1", at: day(29), text: "after the move")
        _ = try await watcher.syncNow()
        XCTAssertTrue(stanzas(api).contains("N1"))
    }

    /// Measured, not a budget: the store's half of the search over a made-up list of 3,000 chats and 300,000 messages, at
    /// the priority it had and the one it has. Run with `CHAT_LIST_BENCH=1`.
    func testChatListCostOnALargeStore() async throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["CHAT_LIST_BENCH"] == "1")
        whatsApp.exec("""
            WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 3000)
            INSERT INTO ZWACHATSESSION (ZCONTACTJID, ZPARTNERNAME, ZLASTMESSAGEDATE)
            SELECT (15550000000 + i) || '@s.whatsapp.net', 'Person ' || i, 800000000 FROM n
            """)
        whatsApp.exec("""
            WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 300000)
            INSERT INTO ZWAMESSAGE (ZCHATSESSION, ZISFROMME, ZMESSAGEDATE, ZTEXT, ZMESSAGETYPE, ZSTANZAID)
            SELECT i % 3000 + 1, 0, 800000000 + i, 'a made-up message', 0, 'S' || i FROM n
            """)
        whatsApp.exec("CREATE INDEX bench_session ON ZWAMESSAGE (ZCHATSESSION)")
        var wide = reader()
        wide.listLimit = 50_000
        let store = wide
        for (label, priority) in [("utility", TaskPriority.utility), ("userInitiated", .userInitiated)] {
            for _ in 0..<3 {
                let start = ContinuousClock.now
                let n = try await Task.detached(priority: priority) { try store.chats().count }.value
                print("BENCH chat list \(label): \(n) chats in \(ContinuousClock.now - start)")
            }
        }
    }

    /// The person's two ids only join when WhatsApp's address book ties them one to one, and never when both are ticked.
    func testTwoIdsJoinOnlyWhenTheAddressBookTiesThemOneToOne() throws {
        let old = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(old, "O1", at: day(1), text: "old one")
        let live = whatsApp.session(friendLid, name: "bobby")
        whatsApp.message(live, "L1", at: day(20), text: "recent one")
        XCTAssertEqual(try reader().chats().count, 2, "no address book: nothing ties them")
        whatsApp.addressBook([(friendJid, friendLid), ("15550000007@s.whatsapp.net", friendLid)])
        XCTAssertEqual(try reader().chats(lids: reader().lidAccounts()).count, 2, "two numbers claim the id: never guessed")
        let lids = ["15550000002": "900000000000002"]
        let one = try XCTUnwrap(try reader().chats(lids: lids).first)
        XCTAssertEqual(one.id, WhatsAppReader.chatId(jid: friendJid))
        XCTAssertEqual(one.sessions.map(\.pk), [live, old], "the most recent session first")
        XCTAssertEqual(one.lastActivity, Date(timeIntervalSinceReferenceDate: day(20)))
        XCTAssertEqual(one.partnerName, "Bob Example")
        let lidId = WhatsAppReader.chatId(jid: friendLid)
        XCTAssertEqual(try reader().chats(ids: [lidId], lids: lids).map(\.id), [lidId], "a tick under the linked id stands")
        let both = try reader().chats(ids: [one.id, lidId], lids: lids)
        XCTAssertEqual(Set(both.map(\.id)), [one.id, lidId])
        XCTAssertEqual(both.map(\.sessions.count), [1, 1], "both ticked: each reads its own, nothing twice")
    }

    /// Two people are never one chat: every shape in which the address book is not one number to one id joins nothing.
    func testTwoPeopleNeverJoinWhateverTheAddressBookHolds() throws {
        let other = "15550000007@s.whatsapp.net", otherLid = "900000000000007@lid"
        for jid in [friendJid, other, friendLid, otherLid] { whatsApp.session(jid, name: "Same Name") }
        let books: [([(String, String)], Int)] = [
            ([], 4),                                                                    // nothing ties them, not even a name
            ([(friendJid, friendLid), (other, friendLid)], 4),                           // two numbers, one id
            ([(friendJid, friendLid), (friendJid, otherLid)], 4),                        // one number, two ids
            ([(friendJid, friendLid), (other, friendLid), (other, otherLid)], 4),        // one id, and one of its numbers torn
            ([(friendJid, friendLid), (other, otherLid)], 2),                            // two people, each their own two ids
        ]
        for (rows, count) in books {
            try? FileManager.default.removeItem(at: whatsApp.dir.appendingPathComponent("ContactsV2.sqlite"))
            whatsApp.addressBook(rows)
            let chats = try reader().chats(lids: reader().lidAccounts())
            XCTAssertEqual(chats.count, count, "\(rows.count) rows")
            for chat in chats where chat.sessions.count > 1 {
                XCTAssertEqual(Set(chat.sessions.map { $0.jid.split(separator: "@")[0].suffix(1) }).count, 1)
            }
        }
    }

    /// A follow accepted while a pass runs joined that pass, which had already taken its list: the chat was not read
    /// until WhatsApp next wrote.
    @MainActor
    func testAFollowMadeWhileAPassRunsIsReadWhenThatPassEnds() async throws {
        let other = whatsApp.session("15550000004@s.whatsapp.net", name: "Dave Example")
        whatsApp.message(other, "D1", at: day(29), text: "hello")
        let friend = whatsApp.session(friendJid, name: "Bob Example")
        whatsApp.message(friend, "R1", at: day(20), text: "recent one")
        let api = FakeChatSourcesAPI()
        let id = WhatsAppReader.chatId(jid: friendJid)
        api.ticked = [WhatsAppReader.chatId(jid: "15550000004@s.whatsapp.net")]
        let watcher = whatsAppWatcher(api, try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)")))
        api.holdPost = true
        let first = Task { await watcher.bankChanged() }
        while api.postGate == nil { await Task.yield() }   // the pass has its list and is posting
        api.ticked.insert(id)
        let follow = Task {
            await watcher.beginFollow(chatId: id, readsFrom: Date(timeIntervalSinceReferenceDate: self.day(16)), tickedBefore: false)
        }
        while !watcher.isTicked(id) { try await Task.sleep(for: .milliseconds(5)) }
        api.holdPost = false
        api.postGate?.resume()
        await first.value
        await follow.value
        for _ in 0..<150 where !stanzas(api).contains("R1") { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertTrue(stanzas(api).contains("R1"))
    }

    /// One refused chat neither hides itself nor stops the others; a chat gone from the store says so.
    @MainActor
    func testEachChatSaysWhatItsLastReadDid() async throws {
        for (jid, name) in [(friendJid, "Bob Example"), ("15550000004@s.whatsapp.net", "Dave Example")] {
            whatsApp.message(whatsApp.session(jid, name: name), "M-\(name)", at: day(29), text: "hello")
        }
        let ids = [friendJid, "15550000004@s.whatsapp.net", "15550000009@s.whatsapp.net"].map(WhatsAppReader.chatId(jid:))
        let api = FakeChatSourcesAPI()
        api.ticked = Set(ids)
        api.refusePosts = 1
        let watcher = whatsAppWatcher(api, try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)")))
        await watcher.bankChanged()
        XCTAssertEqual(api.posts.count, 1, "the other chat is still read")
        XCTAssertEqual(ids.prefix(2).filter { if case .failed = watcher.chatRead($0) { true } else { false } }.count, 1)
        XCTAssertEqual(watcher.chatRead(ids[2]), .notFound)
        if case .failed = watcher.status {} else { XCTFail("the page says it too: \(watcher.status)") }
    }

    /// The backend restarting when the app asks which chats are ticked read as "none", for as long as the app ran.
    @MainActor
    func testTicksTheBackendCouldNotGiveAreAskedAgainOnTheNextBeat() async throws {
        whatsApp.message(whatsApp.session(friendJid, name: "Bob Example"), "R1", at: day(29), text: "hello")
        let api = FakeChatSourcesAPI()
        let id = WhatsAppReader.chatId(jid: friendJid)
        api.ticked = [id]
        api.refuseTicks = 1
        let watcher = whatsAppWatcher(api, try XCTUnwrap(TestDefaults.suite("whatsapp-follow-\(UUID().uuidString)")))
        await watcher.bankChanged()
        XCTAssertTrue(watcher.tickedIds.isEmpty)
        watcher.catchUp()
        for _ in 0..<150 where !stanzas(api).contains("R1") { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertEqual(stanzas(api), ["R1"])
    }

    func testAChatThatSentNothingSaysWhyInWords() {
        let from = Date(timeIntervalSinceReferenceDate: day(16)), now = Date(timeIntervalSinceReferenceDate: day(30))
        func note(_ read: ChatRead, messages: Int = 0) -> ChatReadNote? {
            ChatReadText.note(read, app: "WhatsApp", readsFrom: from, messages: messages, now: now)
        }
        let since = MessagesRowText.lastActivity(from, now: now)!
        let old = Date(timeIntervalSinceReferenceDate: day(1))
        XCTAssertEqual(note(.read(newest: old)), ChatReadNote(
            text: "Its newest message is from \(MessagesRowText.lastActivity(old, now: now)!). Cicada reads from \(since).",
            attention: false, earlier: true))
        XCTAssertEqual(note(.read(newest: nil))?.earlier, false, "nothing before the window to read")
        XCTAssertEqual(note(.read(newest: nil))?.text, "WhatsApp on this Mac has no messages in this chat")
        XCTAssertNil(note(.read(newest: Date(timeIntervalSinceReferenceDate: day(20)))))
        XCTAssertNil(note(.read(newest: old), messages: 3))
        XCTAssertEqual(note(.failed("why"), messages: 3), ChatReadNote(text: "why", attention: true))
        XCTAssertEqual(note(.notFound)?.text, "Cicada can't find this chat in WhatsApp on this Mac")
    }

    // Messages

    private func minute(_ n: Int) -> Date { Date(timeIntervalSinceReferenceDate: base + Double(n) * 60) }

    func testMessagesCursorSitsJustBeforeTheFirstRecentMessage() throws {
        let chat = messages.chat("+15550000001")
        for m in 0..<6 { messages.message(chat, minute: m, fromMe: m % 2 == 0, text: "line \(m)") }
        let reader = MessagesReader(database: messages.url)
        let conversation = try XCTUnwrap(try reader.conversations().first)
        XCTAssertEqual(try reader.cursor(before: minute(3), in: conversation), 3, "rows 4, 5, 6 are minutes 3, 4, 5")
        let pass = try reader.read(conversation, name: "Bob Example", since: MessagesCursor(rowid: 3))
        let rows = try XCTUnwrap((JSONSerialization.jsonObject(with: pass.json) as? [String: Any])?["messages"] as? [[String: Any]])
        XCTAssertEqual(rows.count, 3)
        XCTAssertEqual(try reader.cursor(before: minute(99), in: conversation), 6, "nothing recent: the newest row")
        XCTAssertEqual(try reader.cursor(before: minute(0), in: conversation), 0, "everything is recent: from the start")
    }

    func testMessagesDatesInSecondsOnAnOldDatabaseAreReadToo() throws {
        let chat = messages.chat("+15550000001")
        for m in 0..<4 { messages.message(chat, minute: m, fromMe: false, text: "line \(m)") }
        messages.exec("UPDATE message SET date = date / 1000000000")
        let reader = MessagesReader(database: messages.url)
        let conversation = try XCTUnwrap(try reader.conversations().first)
        XCTAssertEqual(try reader.cursor(before: minute(2), in: conversation), 2)
    }

    @MainActor
    func testAFollowedConversationReadsBackOnlyTheWindowAndATickedOneKeepsItsCursor() async throws {
        let chat = messages.chat("+15550000001")
        for m in 0..<6 { messages.message(chat, minute: m, fromMe: m % 2 == 0, text: "line \(m)") }
        let id = MessagesReader.conversationId(chatGuid: "iMessage;-;+15550000001")
        let api = FakeMessagesAPI()
        api.ticked = [id]
        let defaults = try XCTUnwrap(TestDefaults.suite("messages-follow-\(UUID().uuidString)"))
        func make(_ api: FakeMessagesAPI) -> MessagesWatcher {
            MessagesWatcher(api: api, reader: MessagesReader(database: messages.url), defaults: defaults,
                            folder: messages.dir, debounce: .milliseconds(10), minimumInterval: .zero,
                            makeWatch: { _, _ in nil }, lookUpCards: { _ in [:] }, lookUpContactsAllowed: { false })
        }
        let watcher = make(api)
        await watcher.beginFollow(chatId: id, readsFrom: minute(3), tickedBefore: false)
        let posted = api.posts.flatMap { ($0["messages"] as? [[String: Any]]) ?? [] }
        XCTAssertEqual(posted.count, 3, "only the window's three messages")
        XCTAssertEqual(watcher.cursor(bank: "default", id: id).rowid, 6)

        let again = make(FakeMessagesAPI())
        await again.beginFollow(chatId: id, readsFrom: minute(0), tickedBefore: true)
        XCTAssertEqual(again.cursor(bank: "default", id: id).rowid, 6, "a ticked conversation keeps its own cursor")
    }

    @MainActor
    func testATickedConversationSaysWhenItCannotBeSentOrIsGone() async throws {
        let chat = messages.chat("+15550000001")
        messages.message(chat, minute: 0, fromMe: true, text: "hello")
        let id = MessagesReader.conversationId(chatGuid: "iMessage;-;+15550000001")
        let gone = MessagesReader.conversationId(chatGuid: "iMessage;-;+15550000009")
        let api = FakeMessagesAPI()
        api.ticked = [id, gone]
        api.refuseSync = URLError(.cannotConnectToHost)
        let defaults = try XCTUnwrap(TestDefaults.suite("messages-follow-\(UUID().uuidString)"))
        let watcher = MessagesWatcher(api: api, reader: MessagesReader(database: messages.url), defaults: defaults,
                                      folder: messages.dir, debounce: .milliseconds(10), minimumInterval: .zero,
                                      makeWatch: { _, _ in nil }, lookUpCards: { _ in [:] }, lookUpContactsAllowed: { false })
        await watcher.bankChanged()
        XCTAssertEqual(watcher.chatRead(gone), .notFound)
        guard case .failed = watcher.chatRead(id) else { return XCTFail("\(String(describing: watcher.chatRead(id)))") }
        api.refuseSync = nil
        _ = try await watcher.syncNow()
        guard case .read = watcher.chatRead(id) else { return XCTFail("\(String(describing: watcher.chatRead(id)))") }
    }

    @MainActor
    func testMessagesFollowCandidatesNameOneToOneChatsByCardAndLeaveGroupsMarked() async throws {
        let one = messages.chat("+15550000001")
        messages.message(one, minute: 0, fromMe: true, text: "hello")
        let two = messages.chat("+15550000003")
        messages.message(two, minute: 1, fromMe: true, text: "hello")
        let crew = messages.group(["+15550000008", "+15550000009"], name: "Crew")
        messages.message(crew, minute: 2, fromMe: true, text: "hello")
        let defaults = try XCTUnwrap(TestDefaults.suite("messages-follow-\(UUID().uuidString)"))
        let watcher = MessagesWatcher(api: FakeMessagesAPI(), reader: MessagesReader(database: messages.url),
                                      defaults: defaults, folder: messages.dir, makeWatch: { _, _ in nil },
                                      lookUpCards: { handles in
                                          handles.contains("+15550000001") ? ["+15550000001": MessagesContactCard(name: "Bob Example")] : [:]
                                      },
                                      lookUpContactsAllowed: { true })
        let found = try await watcher.followCandidates()
        let bob = try XCTUnwrap(found.first { $0.name == "Bob Example" })
        XCTAssertEqual(ChatFollowMatcher.match(names: ["bob example"], among: found), .one(bob))
        XCTAssertEqual(found.filter(\.isGroup).count, 1)
        XCTAssertEqual(found.first { $0.shown == "+15550000003" }?.name, "", "an uncarded chat is shown by its handle in the app, never matched")
    }
}

// MARK: - The model

@MainActor
private final class FakeFollowAPI: ChatFollowAPI {
    var answer = ChatFollowAnswer()
    private(set) var calls: [String] = []
    var refuseChat: Error?
    let readsFrom = "2026-11-16T10:00:00+00:00"

    func fetchChatFollow() async throws -> ChatFollowAnswer { answer }

    func followChat(key: String, id: String, name: String?) async throws -> ChatFollowAnswer {
        if let refuseChat { throw refuseChat }
        calls.append("chat:\(key):\(id):\(name ?? "-")")
        change(key) { $0.state = "following"; $0.conversation = id; $0.readsFrom = self.readsFrom; $0.since = "2026-11-30T10:00:00+00:00" }
        return answer
    }

    func followUnmatched(key: String) async throws -> ChatFollowAnswer {
        calls.append("unmatched:\(key)")
        change(key) { $0.state = "no_chat" }
        return answer
    }

    func followLive(key: String, live: Bool) async throws -> ChatFollowAnswer {
        calls.append("live:\(key):\(live)")
        if let at = answer.noticed.firstIndex(where: { $0.key == key }) {
            var row = answer.noticed.remove(at: at)
            row.state = answer.allowAll[row.source] == true ? "approved" : "asked"
            if live { answer.follows.append(row) }
        } else if !live {
            answer.follows.removeAll { $0.key == key }
        }
        return answer
    }

    func followEarlier(key: String) async throws -> ChatFollowAnswer {
        if let refuseChat { throw refuseChat }
        calls.append("earlier:\(key)")
        change(key) { $0.readsFrom = "1970-01-01T00:00:00+00:00" }
        return answer
    }

    func stopFollow(key: String) async throws -> ChatFollowAnswer {
        calls.append("stop:\(key)")
        change(key) { $0.state = "stopped"; $0.stoppedWhy = "person" }
        return answer
    }

    func setFollowAllowAll(source: String, on: Bool) async throws -> ChatFollowAnswer {
        calls.append("allow:\(source):\(on)")
        answer.allowAll[source] = on
        return answer
    }

    var refuseAnswer: Error?
    func answerChatFollow(id: String, optionKey: String, until: String?) async throws {
        if let refuseAnswer { throw refuseAnswer }
        calls.append("answer:\(id):\(optionKey):\(until ?? "-")")
    }

    func extendFollow(key: String, length: String, until: String?) async throws -> ChatFollowAnswer {
        if let refuseAnswer { throw refuseAnswer }
        calls.append("extend:\(key):\(length):\(until ?? "-")")
        change(key) { $0.length = length; $0.until = until }
        return answer
    }

    private func change(_ key: String, _ edit: (inout ChatFollowRow) -> Void) {
        if let at = answer.follows.firstIndex(where: { $0.key == key }) { edit(&answer.follows[at]) }
    }
}

@MainActor
private final class FakeFollowSource: ChatFollowSource {
    var chats: [ChatFollowCandidate] = []
    var unavailable: ChatFollowUnavailable?
    var ticked: Set<String> = []
    private(set) var loads = 0
    /// Held while set: the list waits on `gate`, as a busy Mac's does.
    var hold = false
    var gate: CheckedContinuation<Void, Never>?
    private(set) var begun: [(id: String, readsFrom: Date, tickedBefore: Bool)] = []
    private(set) var ticksChangedCount = 0
    var photos: [String: Data] = [:]
    private(set) var photoAsks: [String] = []
    func followPicture(chatId: String) async -> Data? { photoAsks.append(chatId); return photos[chatId] }

    func followCandidates() async throws -> [ChatFollowCandidate] {
        loads += 1
        if hold { await withCheckedContinuation { gate = $0 } }
        if let unavailable { throw unavailable }
        return chats
    }
    func isTicked(_ chatId: String) -> Bool { ticked.contains(chatId) }
    func beginFollow(chatId: String, readsFrom: Date, tickedBefore: Bool) async { begun.append((chatId, readsFrom, tickedBefore)) }
    func ticksChanged() async { ticksChangedCount += 1 }
    private(set) var earlier: [String] = []
    func readEarlier(chatId: String) async { earlier.append(chatId) }
    var read: ChatRead?
    func chatRead(_ chatId: String) -> ChatRead? { read }
}

@MainActor
final class ChatFollowModelTests: XCTestCase {
    private func person(_ id: String, _ name: String, last: Date? = nil) -> ChatFollowCandidate {
        ChatFollowCandidate(id: id, name: name, shown: name, lastActivity: last)
    }

    /// Owner 2026-12-21: a sentence about something said once, long ago, offered to follow a silent chat. Only a chat
    /// with a message in the last two weeks is offered; a list that cannot be read says nothing either way.
    func testOnlyAChatWithARecentMessageIsOffered() async {
        let recent = Date().addingTimeInterval(-3 * 86_400), old = Date().addingTimeInterval(-15 * 86_400)
        let cases: [([ChatFollowCandidate], Bool)] = [
            ([person("c1", "Bob Example", last: recent)], true),
            ([person("c1", "Bob Example", last: old)], false),
            ([person("c1", "Bob Example")], false),
            ([person("c2", "Carol Example", last: recent)], false),                                     // no such chat
            ([person("c1", "Bob Example", last: old), person("c3", "Bobby", last: recent)], false),      // which one?
            ([person("c1", "Bob Example", last: recent), person("c3", "Bobby", last: recent)], true),    // either way
        ]
        for (chats, live) in cases {
            let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
            api.answer = ChatFollowAnswer(noticed: [request("noticed")])
            whatsApp.chats = chats
            let model = model(api, ["whatsapp": whatsApp])
            var offered = 0
            model.offered = { offered += 1 }
            await model.refresh(gap: .zero)
            XCTAssertEqual(api.calls, ["live:whatsapp:bob-example:\(live)"])
            XCTAssertEqual(model.follows.map(\.state), live ? ["asked"] : [])
            XCTAssertEqual(offered, 1, "the Inbox is read again")
            XCTAssertTrue(whatsApp.begun.isEmpty, "nothing is read before the person's yes")
        }
        let api = FakeFollowAPI(), closed = FakeFollowSource()
        api.answer = ChatFollowAnswer(noticed: [request("noticed")])
        closed.unavailable = ChatFollowUnavailable(words: "no access")
        await model(api, ["whatsapp": closed]).refresh(gap: .zero)
        XCTAssertEqual(api.calls, [])
    }

    /// An open question goes when its chat goes quiet, and its chat is looked at now and then, not on every pass. Under
    /// "allow all" a live chat is followed in the same pass and a quiet one never is.
    func testAnOpenQuestionGoesWithItsChatAndAllowAllFollowsOnlyALiveOne() async {
        let recent = Date().addingTimeInterval(-86_400)
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("asked")])
        whatsApp.chats = [person("c1", "Bob Example", last: recent)]
        let first = model(api, ["whatsapp": whatsApp])
        await first.refresh(gap: .zero)
        await first.refresh(gap: .zero)
        XCTAssertEqual(api.calls, [], "live: the question stands")
        XCTAssertEqual(whatsApp.loads, 1)
        whatsApp.chats = [person("c1", "Bob Example", last: .distantPast)]
        await model(api, ["whatsapp": whatsApp]).refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["live:whatsapp:bob-example:false"])
        XCTAssertEqual(api.answer.follows, [])

        let open = FakeFollowAPI(), chats = FakeFollowSource()
        open.answer = ChatFollowAnswer(allowAll: ["whatsapp": true], noticed: [request("noticed")])
        chats.chats = [person("c1", "Bob Example", last: recent)]
        await model(open, ["whatsapp": chats]).refresh(gap: .zero)
        XCTAssertEqual(chats.begun.map(\.id), ["c1"])
    }

    /// A followed chat with nothing in its window says when its newest message was and offers what came before; the ask
    /// opens it at the backend first, then reads from the start.
    func testAQuietFollowedChatOffersItsEarlierMessages() async throws {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        var row = request("following")
        row.conversation = "c1"
        row.messages = 0
        row.readsFrom = api.readsFrom
        api.answer = ChatFollowAnswer(follows: [row])
        whatsApp.read = .read(newest: ChatFollowText.date("2026-10-01T10:00:00+00:00"))
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        let shown = try XCTUnwrap(model.following("whatsapp", chat: "c1"))
        XCTAssertNil(model.following("imessage", chat: "c1"))
        XCTAssertEqual(model.readNote(for: shown)?.earlier, true)
        XCTAssertFalse(ChatFollowText.detail(shown, explained: true)?.contains(Copy.ChatFollow.nothingRead) ?? false)
        api.refuseChat = URLError(.cannotConnectToHost)
        await model.readEarlier(shown)
        XCTAssertEqual(whatsApp.earlier, [], "never read past the window before the backend opened it")
        XCTAssertNotNil(model.errors[shown.key])
        api.refuseChat = nil
        await model.readEarlier(shown)
        XCTAssertEqual(api.calls, ["earlier:whatsapp:bob-example"])
        XCTAssertEqual(whatsApp.earlier, ["c1"])
        XCTAssertNil(model.readNote(for: try XCTUnwrap(model.follows.first)), "the window is the whole chat now")
    }
    private func request(_ state: String, source: String = "whatsapp", page: String = "bob-example",
                         names: [String] = ["Bob Example", "Bobby"]) -> ChatFollowRow {
        ChatFollowRow(key: "\(source):\(page)", source: source, label: "WhatsApp", page: page, name: "Bob Example",
                      names: names, state: state, why: "said")
    }
    private func model(_ api: FakeFollowAPI, _ sources: [String: FakeFollowSource], retry: Duration = .seconds(1800))
        -> ChatFollowModel {
        ChatFollowModel(api: api, sources: sources, minimumInterval: .zero, retryNoChat: retry)
    }

    /// The card and the notch answer through the model: posted as the person's, and a Yes goes straight to finding the
    /// chat (the list is read again at once, so the approved request is matched in the same breath).
    func testAnAnswerIsPostedAndAYesGoesStraightToFindingTheChat() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example")]
        let model = model(api, ["whatsapp": whatsApp])
        let took = await model.answerQuestion(id: "inbox-9", optionKey: "yes")
        XCTAssertTrue(took)
        await model.settle()
        XCTAssertEqual(api.calls, ["answer:inbox-9:yes:-", "chat:whatsapp:bob-example:c1:Bob Example"])
        XCTAssertEqual(whatsApp.begun.first?.id, "c1")
    }

    /// 21 Dec 2026 — a slow chat list held the notch on "Saving your answer…" for a minute. On the real notch window: the
    /// answer is in, the check shows and the panel leaves while the list is still being read; the chat is then followed.
    func testASlowChatListNeverHoldsTheNotch() async throws {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example")]
        whatsApp.hold = true
        let model = model(api, ["whatsapp": whatsApp])
        let center = ChatFollowOfferCenter(defaults: try XCTUnwrap(TestDefaults.suite("offer-\(UUID().uuidString)")))
        let controller = ChatFollowOfferPanelController()
        center.attach(presenter: controller)
        center.isReady = { true }
        center.answer = { id, key, until in await model.answerQuestion(id: id, optionKey: key, until: until) }
        // A slow Inbox refresh does not hold it either.
        center.answered = { _, _ in try? await Task.sleep(for: .seconds(30)) }
        center.observe([ChatFollowOfferItem(id: "inbox-9", title: "Follow your chat with Bob Example?", question: "…",
                                            answers: [.init(key: "yes", label: "Yes")], marker: "bob-example|2026-12-21",
                                            entityId: "bob-example", name: "Bob Example")], bank: "default")
        XCTAssertNotNil(controller.window)
        try await Task.sleep(for: .seconds(ChatFollowOfferPolicy.armDelay + 0.1))
        let pressed = ContinuousClock.now
        center.input(.answer("yes"))
        while center.state?.went == nil, ContinuousClock.now - pressed < .seconds(5) { try await Task.sleep(for: .milliseconds(5)) }
        XCTAssertEqual(center.state?.went, true)
        XCTAssertLessThan(ContinuousClock.now - pressed, .seconds(1))
        while whatsApp.gate == nil { await Task.yield() }
        while controller.window != nil, ContinuousClock.now - pressed < .seconds(10) { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertNil(controller.window, "the panel left while the list was still being read")
        XCTAssertEqual(center.lastOutcome, .answered("yes"))
        XCTAssertEqual(api.calls, ["answer:inbox-9:yes:-"], "nothing found yet")
        whatsApp.hold = false
        whatsApp.gate?.resume()
        await model.settle()
        XCTAssertEqual(whatsApp.begun.map(\.id), ["c1"])
    }

    /// The app quit, or the source failed, before the chat was found: the request is still `approved` on the backend, the
    /// row says why, and the next look finds it.
    func testAFollowThatFailedBehindTheAnswerSaysSoAndIsFoundLater() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        api.refuseChat = URLError(.cannotConnectToHost)
        whatsApp.chats = [person("c1", "Bob Example")]
        let first = model(api, ["whatsapp": whatsApp])
        let took = await first.answerQuestion(id: "inbox-9", optionKey: "yes")
        XCTAssertTrue(took)
        await first.settle()
        XCTAssertNotNil(first.errors["whatsapp:bob-example"])
        XCTAssertTrue(whatsApp.begun.isEmpty)
        api.refuseChat = nil
        await model(api, ["whatsapp": whatsApp]).refresh(gap: .zero)   // the next launch
        XCTAssertEqual(whatsApp.begun.map(\.id), ["c1"])
    }

    /// The list the offer's picture read serves the answer that follows it; one that lacks the name is read again before
    /// the backend is told no chat was found.
    func testTheAnswerReusesTheListThePictureReadAndReadsAgainOnlyForAMissingName() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example")]
        let reused = model(api, ["whatsapp": whatsApp])
        _ = await reused.chatPicture(forKey: "whatsapp:bob-example")
        await reused.refresh(gap: .zero)
        XCTAssertEqual(whatsApp.loads, 1)
        XCTAssertEqual(whatsApp.begun.map(\.id), ["c1"])

        api.answer = ChatFollowAnswer(follows: [request("approved")])
        let late = FakeFollowSource()
        late.chats = [person("c2", "Carol Example")]
        let again = model(api, ["whatsapp": late])
        _ = await again.chatPicture(forKey: "whatsapp:bob-example")
        late.chats = [person("c1", "Bob Example")]
        await again.refresh(gap: .zero)
        XCTAssertEqual(late.loads, 2)
        XCTAssertEqual(late.begun.map(\.id), ["c1"])
    }

    func testTheOfferFindsTheOneChatsPictureFromTheChatListAndNeverAsksForAnotherOrReadsAMessage() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("asked")])
        whatsApp.chats = [person("c1", "Bob Example"), person("c2", "Carol Example")]
        whatsApp.photos = ["c1": Data([1, 2, 3]), "c2": Data([9])]
        let model = model(api, ["whatsapp": whatsApp])
        let photo = await model.chatPicture(forKey: "whatsapp:bob-example")
        XCTAssertEqual(photo, Data([1, 2, 3]))
        XCTAssertEqual(whatsApp.photoAsks, ["c1"])
        _ = await model.chatPicture(forKey: "whatsapp:bob-example")
        XCTAssertEqual(whatsApp.photoAsks, ["c1"], "asked once per request per run")
        XCTAssertTrue(api.calls.isEmpty, "finding a picture ticks nothing and tells the backend nothing")
        XCTAssertTrue(whatsApp.begun.isEmpty)
    }

    func testNoSingleMatchMeansNoChatPicture() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("asked")])
        whatsApp.chats = [person("c1", "Bob Example"), person("c4", "bob example")]
        whatsApp.photos = ["c1": Data([1]), "c4": Data([2])]
        let none = await model(api, ["whatsapp": whatsApp]).chatPicture(forKey: "whatsapp:bob-example")
        XCTAssertNil(none, "two chats with the name: neither one's picture is the person's")
        XCTAssertTrue(whatsApp.photoAsks.isEmpty)
        let unread = FakeFollowSource()
        unread.unavailable = ChatFollowUnavailable(words: "no")
        let model2 = ChatFollowModel(api: api, sources: ["whatsapp": unread], minimumInterval: .zero)
        let nothing = await model2.chatPicture(forKey: "whatsapp:bob-example")
        XCTAssertNil(nothing)
    }

    func testALengthAndItsEndGoWithTheAnswer() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example")]
        let took = await model(api, ["whatsapp": whatsApp]).answerQuestion(
            id: "inbox-9", optionKey: "today", until: "2026-11-30T23:59:59+01:00")
        XCTAssertTrue(took)
        XCTAssertEqual(api.calls.first, "answer:inbox-9:today:2026-11-30T23:59:59+01:00")
    }

    func testExtendSendsTheLengthAndTodaysEndAndKeepsTheNewEnd() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        var following = request("following")
        following.conversation = "c1"
        api.answer = ChatFollowAnswer(follows: [following])
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        await model.extend(following, .month)
        XCTAssertEqual(api.calls.last, "extend:whatsapp:bob-example:month:-", "a month is the backend's to count")
        XCTAssertEqual(model.rows(for: "whatsapp").first?.length, "month")
        let picked = Date(timeIntervalSince1970: 1_797_000_000)
        await model.extend(following, .until, picked: picked)
        XCTAssertTrue(api.calls.last?.hasPrefix("extend:whatsapp:bob-example:until:20") == true, api.calls.last ?? "")
        await model.extend(following, .always)
        XCTAssertNil(model.rows(for: "whatsapp").first?.until)
    }

    func testARefusedExtendSaysSoInTheRow() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        let following = request("following")
        api.answer = ChatFollowAnswer(follows: [following])
        api.refuseAnswer = URLError(.notConnectedToInternet)
        let model = model(api, ["whatsapp": whatsApp])
        await model.extend(following, .week)
        XCTAssertNotNil(model.errors[following.key])
    }

    func testARefusedAnswerSaysSoAndFindsNothing() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example")]
        api.refuseAnswer = URLError(.notConnectedToInternet)
        let took = await model(api, ["whatsapp": whatsApp]).answerQuestion(id: "inbox-9", optionKey: "yes")
        XCTAssertFalse(took)
        XCTAssertTrue(api.calls.isEmpty)
        XCTAssertTrue(whatsApp.begun.isEmpty)
    }

    func testOneMatchTicksTheChatAndStartsTheReadBackFromTheDayTheBackendNames() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example"), person("c2", "Carol Example")]
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["chat:whatsapp:bob-example:c1:Bob Example"])
        let begun = try? XCTUnwrap(whatsApp.begun.first)
        XCTAssertEqual(begun?.id, "c1")
        XCTAssertEqual(begun?.tickedBefore, false)
        XCTAssertEqual(begun?.readsFrom, ChatFollowText.date(api.readsFrom))
        XCTAssertEqual(model.rows(for: "whatsapp").first?.state, "following")
    }

    func testAChatThePersonAlreadyTickedIsSaidSoToTheReader() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example")]
        whatsApp.ticked = ["c1"]
        await model(api, ["whatsapp": whatsApp]).refresh(gap: .zero)
        XCTAssertEqual(whatsApp.begun.first?.tickedBefore, true)
    }

    func testNoMatchTellsTheBackendOnceAndTheListOffersThePick() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c2", "Carol Example"), person("c3", "Dave Example")]
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["unmatched:whatsapp:bob-example"])
        XCTAssertTrue(whatsApp.begun.isEmpty)
        let row = model.rows(for: "whatsapp")[0]
        XCTAssertTrue(ChatFollowText.canPick(row))
        guard case .success(let offered) = await model.pickList(for: row) else { return XCTFail("the list was readable") }
        XCTAssertEqual(offered.map(\.id), ["c2", "c3"], "no chat has the name: the whole one-to-one list")
        await model.pick(row, offered[1])
        XCTAssertEqual(api.calls.last, "chat:whatsapp:bob-example:c3:Dave Example")
        XCTAssertEqual(whatsApp.begun.first?.id, "c3")
    }

    func testSeveralMatchesAreUnmatchedAndThePickOffersJustThose() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [person("c1", "Bob Example"), person("c4", "bob example"), person("c2", "Carol Example")]
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["unmatched:whatsapp:bob-example"])
        guard case .success(let offered) = await model.pickList(for: model.rows(for: "whatsapp")[0]) else {
            return XCTFail("the list was readable")
        }
        XCTAssertEqual(offered.map(\.id), ["c1", "c4"])
    }

    func testAGroupIsNeverFollowedEvenWithTheNameExactly() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.chats = [ChatFollowCandidate(id: "g", name: "Bob Example", shown: "Bob Example", isGroup: true)]
        await model(api, ["whatsapp": whatsApp]).refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["unmatched:whatsapp:bob-example"])
        XCTAssertTrue(whatsApp.begun.isEmpty)
    }

    func testAnUnreadableSourceTellsTheBackendNothingAndTheRowSaysWhy() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.unavailable = ChatFollowUnavailable(words: "Waiting: Cicada can't read WhatsApp on this Mac yet")
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        XCTAssertTrue(api.calls.isEmpty, "no chat list, no claim that none was found")
        XCTAssertEqual(model.unavailable["whatsapp"], "Waiting: Cicada can't read WhatsApp on this Mac yet")
        XCTAssertEqual(ChatFollowText.state(model.rows(for: "whatsapp")[0], unavailable: model.unavailable["whatsapp"]),
                       "Waiting: Cicada can't read WhatsApp on this Mac yet")
        // The source comes back: the same request is found on the next look.
        whatsApp.unavailable = nil
        whatsApp.chats = [person("c1", "Bobby")]
        await model.refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["chat:whatsapp:bob-example:c1:Bobby"], "an alias is a name")
        XCTAssertNil(model.unavailable["whatsapp"])
    }

    func testARequestWithNoChatIsTriedAgainOnlyAfterTheRetryWaitAndNeverTellsTheBackendTwice() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("no_chat")])
        let waiting = model(api, ["whatsapp": whatsApp])
        await waiting.refresh(gap: .zero)   // the first look this session
        XCTAssertEqual(whatsApp.loads, 1)
        await waiting.refresh(gap: .zero)
        XCTAssertEqual(whatsApp.loads, 1, "not again within the wait")
        XCTAssertTrue(api.calls.isEmpty, "a request already without a chat is not reported again")

        let eager = model(api, ["whatsapp": whatsApp], retry: .zero)
        whatsApp.chats = [person("c1", "Bob Example")]
        await eager.refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["chat:whatsapp:bob-example:c1:Bob Example"], "the chat has appeared")
    }

    func testOnlyApprovedAndUnmatchedRequestsLookForAChat() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("following", page: "b-two"), request("declined", page: "c-three"),
                                                request("never", page: "d-four"), request("stopped", page: "e-five")])
        await model(api, ["whatsapp": whatsApp]).refresh(gap: .zero)
        XCTAssertEqual(whatsApp.loads, 0)
        XCTAssertTrue(api.calls.isEmpty)

        // An open question reads the list only to see whether its chat is still going on; nobody said yes yet.
        api.answer = ChatFollowAnswer(follows: [request("asked")])
        whatsApp.chats = [person("c1", "Bob Example", last: Date())]
        await model(api, ["whatsapp": whatsApp]).refresh(gap: .zero)
        XCTAssertEqual(whatsApp.loads, 1)
        XCTAssertTrue(api.calls.isEmpty)
        XCTAssertTrue(whatsApp.begun.isEmpty)
    }

    func testEachSourceIsFoundInItsOwnList() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource(), messages = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved", source: "imessage", page: "carol-example",
                                                         names: ["Carol Example"])])
        whatsApp.chats = [person("w1", "Carol Example")]
        messages.chats = [person("m1", "Carol Example")]
        await model(api, ["whatsapp": whatsApp, "imessage": messages]).refresh(gap: .zero)
        XCTAssertEqual(api.calls, ["chat:imessage:carol-example:m1:Carol Example"])
        XCTAssertEqual(whatsApp.loads, 0)
        XCTAssertEqual(messages.begun.first?.id, "m1")
    }

    func testTheListIsReadOncePerSourceInAPassWhateverTheNumberOfRequests() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [
            request("approved", page: "bob-example"),
            request("approved", page: "carol-example", names: ["Carol Example"]),
        ])
        whatsApp.chats = [person("c1", "Bob Example"), person("c2", "Carol Example")]
        await model(api, ["whatsapp": whatsApp]).refresh(gap: .zero)
        XCTAssertEqual(whatsApp.loads, 1)
        XCTAssertEqual(api.calls.count, 2)
    }

    func testStopEndsTheFollowAndTheReaderLooksAtItsTicksAgain() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("following")])
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        await model.stop(model.rows(for: "whatsapp")[0])
        XCTAssertEqual(api.calls, ["stop:whatsapp:bob-example"])
        XCTAssertEqual(model.rows(for: "whatsapp")[0].state, "stopped")
        XCTAssertEqual(ChatFollowText.state(model.rows(for: "whatsapp")[0]), "You stopped it")
        XCTAssertEqual(whatsApp.ticksChangedCount, 1)
    }

    func testAFollowTheBackendEndedWhileAwayMakesTheReaderLookAgain() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("following")])
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        XCTAssertEqual(whatsApp.ticksChangedCount, 0)
        var ended = request("following")
        ended.state = "stopped"
        ended.stoppedWhy = "ended"
        api.answer = ChatFollowAnswer(follows: [ended])
        await model.refresh(gap: .zero)
        XCTAssertEqual(whatsApp.ticksChangedCount, 1, "its time ran out: unticked at the backend, so the reader must know")
        await model.refresh(gap: .zero)
        XCTAssertEqual(whatsApp.ticksChangedCount, 1, "once")
    }

    func testARefusalIsShownOnItsRowInTheBackendsWords() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        api.refuseChat = APIError.httpError(409, #"{"detail": "This chat hasn't been allowed."}"#)
        whatsApp.chats = [person("c1", "Bob Example")]
        let model = model(api, ["whatsapp": whatsApp])
        await model.refresh(gap: .zero)
        XCTAssertEqual(model.errors["whatsapp:bob-example"], "This chat hasn't been allowed.")
        XCTAssertTrue(whatsApp.begun.isEmpty, "no read-back for a chat the backend did not tick")
    }

    func testTheAllowAllSwitchIsTheBackendsAndOffByDefault() async {
        let api = FakeFollowAPI()
        let model = model(api, [:])
        await model.refresh(gap: .zero)
        XCTAssertFalse(model.isOn("whatsapp"))
        await model.setAllowAll(source: "whatsapp", on: true)
        XCTAssertTrue(model.isOn("whatsapp"))
        XCTAssertFalse(model.isOn("imessage"))
        await model.setAllowAll(source: "whatsapp", on: false)
        XCTAssertFalse(model.isOn("whatsapp"))
        XCTAssertEqual(api.calls, ["allow:whatsapp:true", "allow:whatsapp:false"])
    }

    func testAnotherMemoryStartsFromNothing() async {
        let api = FakeFollowAPI()
        api.answer = ChatFollowAnswer(allowAll: ["whatsapp": true], follows: [request("following")])
        let model = model(api, [:])
        await model.refresh(gap: .zero)
        XCTAssertEqual(model.rows(for: "whatsapp").count, 1)
        api.answer = ChatFollowAnswer()
        await model.bankChanged()
        XCTAssertTrue(model.rows(for: "whatsapp").isEmpty)
        XCTAssertFalse(model.isOn("whatsapp"))
    }

    func testTheGapKeepsTheLooksApart() async {
        let api = FakeFollowAPI(), whatsApp = FakeFollowSource()
        api.answer = ChatFollowAnswer(follows: [request("approved")])
        whatsApp.unavailable = ChatFollowUnavailable(words: "Waiting")
        let model = ChatFollowModel(api: api, sources: ["whatsapp": whatsApp], minimumInterval: .seconds(3600))
        await model.refresh(gap: .zero)
        await model.refresh()
        await model.refresh()
        XCTAssertEqual(whatsApp.loads, 1, "the periodic look waits its interval")
        await model.refresh(gap: .zero)
        XCTAssertEqual(whatsApp.loads, 2, "an inbox change or a launch looks at once")
    }
}
