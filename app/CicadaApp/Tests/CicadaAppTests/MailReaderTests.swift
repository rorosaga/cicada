import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G155 — Mail's AppleScript, faked: the accounts it lists, the headers and words it holds, and what macOS answers. No
/// Automation prompt is ever raised and no real mail is read; every address, name and word here is invented.
final class FakeMailStore: MailStore, @unchecked Sendable {
    static let home = MailAccountInfo(id: "acc-home", name: "Home", addresses: ["me@example.com"], mailboxes: ["INBOX"])
    var accountList = [MailAccountInfo(id: "acc-uni", name: "University", addresses: ["me@uni.example.edu"],
                                       mailboxes: ["INBOX", "Sent Items", "Junk", "Archive"])]
    var failure: MailReadError?
    /// Headers by mailbox path; the same for every account.
    var headersByBox: [String: [MailHeaderRecord]] = [:]
    var bodiesById: [String: String] = [:]
    /// `over` answers per call, front first (a mailbox with more than the cap).
    var overAnswers: [Bool] = []
    private(set) var askedHeaders: [(account: String, mailbox: String, back: Int, cap: Int)] = []
    private(set) var askedBodies: [[String]] = []
    private(set) var accountReads = 0
    var holdAccounts = false
    private var held: CheckedContinuation<Void, Never>?

    func accounts() async throws -> [MailAccountInfo] {
        accountReads += 1
        if holdAccounts { await withCheckedContinuation { held = $0 } }
        if let failure { throw failure }
        return accountList
    }
    func headers(account: MailAccountInfo, mailbox: String, secondsBack: Int, cap: Int) async throws -> MailHeadersRead {
        askedHeaders.append((account.id, mailbox, secondsBack, cap))
        if let failure { throw failure }
        if !overAnswers.isEmpty, overAnswers.removeFirst() { return MailHeadersRead(records: [], total: 999, over: true) }
        let records = headersByBox[mailbox] ?? []
        return MailHeadersRead(records: records, total: records.count)
    }
    func bodies(account: MailAccountInfo, mailbox: String, ids: [String]) async throws -> [String: String] {
        askedBodies.append(ids)
        return bodiesById.filter { ids.contains($0.key) }
    }
    func release() { held?.resume(); held = nil }
    var isHolding: Bool { held != nil }
    func resetAsked() { askedHeaders = []; askedBodies = [] }
}

@MainActor
final class FakeMailAPI: MailSyncAPI {
    var keepKeys: ((MailRequest) -> [String])?
    private(set) var screens: [MailRequest] = []
    private(set) var syncs: [MailRequest] = []
    var syncError: (any Error)?
    nonisolated init() {}
    func screenMail(_ request: MailRequest) async throws -> MailScreenResult {
        screens.append(request)
        return MailScreenResult(keep: keepKeys?(request) ?? request.messages.map(\.key), seen: request.messages.count)
    }
    func syncMail(_ request: MailRequest) async throws -> MailSyncResult {
        syncs.append(request)
        if let syncError { throw syncError }
        return MailSyncResult(threads: request.messages.count, created: request.messages.count)
    }
}

@MainActor
final class MailReaderTests: XCTestCase {
    private var defaults: UserDefaults!
    private let utc = TimeZone(secondsFromGMT: 0)!

    override func setUp() {
        super.setUp()
        defaults = TestDefaults.suite("MailReader-\(UUID().uuidString)")
    }

    private func record(_ id: String, sender: String = "Ana Example <ana@example.org>", subject: String = "Lab",
                        flagged: Bool = false, headers: String = "Message-ID: <m\(Int.random(in: 0...9999))@example.org>\nTo: me@uni.example.edu\n")
        -> MailHeaderRecord {
        MailHeaderRecord(mailId: id, sender: sender, subject: subject, localISO: "2026-11-20T09:00:00", junk: false,
                         flagged: flagged, allHeaders: headers)
    }

    private func reader(_ store: FakeMailStore, _ api: FakeMailAPI, mailOpen: Bool = true) -> MailReader {
        MailReader(store: store, api: api, defaults: defaults, now: { Date(timeIntervalSince1970: 1_800_000_000) },
                   period: .seconds(3600), timeZone: utc, mailRunning: { mailOpen })
    }

    // MARK: Pure pieces

    func testClassifyReadsInboxSentAndArchiveOnly() {
        XCTAssertEqual(MailMapper.classify("INBOX"), .inbox)
        XCTAssertEqual(MailMapper.classify("Bandeja de entrada"), .inbox)
        XCTAssertEqual(MailMapper.classify("Sent Items"), .sent)
        XCTAssertEqual(MailMapper.classify("[Gmail]/Sent Mail"), .sent)
        XCTAssertEqual(MailMapper.classify("Elementos enviados"), .sent)
        XCTAssertEqual(MailMapper.classify("Archive"), .other)
        for skipped in ["Junk", "Spam", "Trash", "Deleted Items", "Drafts", "Outbox", "Notes", "Projects"] {
            XCTAssertNil(MailMapper.classify(skipped), skipped)
        }
    }

    func testReadableOrdersSentFirstAndSkipsJunk() {
        let account = MailAccountInfo(id: "a", name: "A", addresses: [], mailboxes: ["INBOX", "Junk", "Archive", "Sent Items"])
        XCTAssertEqual(MailMapper.readable(account).map(\.path), ["Sent Items", "INBOX", "Archive"])
    }

    func testUnfoldJoinsFoldedLinesKeepsTheFirstValueAndStopsAtTheBlankLine() {
        let block = "Received: from one\nReceived: from two\nTo: Ana <ana@example.org>,\n\tBob <bob@example.org>\nReferences: <a@x>\n <b@x>\n\nSubject: not a header"
        let h = MailMapper.unfold(block)
        XCTAssertEqual(h["received"], "from one")
        XCTAssertEqual(h["to"], "Ana <ana@example.org>, Bob <bob@example.org>")
        XCTAssertEqual(h["references"], "<a@x> <b@x>")
        XCTAssertNil(h["subject"])
    }

    func testWireKeepsOnlyTheRuleHeadersAndDatesWithTheMacsOffset() throws {
        let account = MailAccountInfo(id: "acc-uni", name: "University", addresses: [])
        let rec = record("42", headers: "Message-ID: <m1@example.org>\nIn-Reply-To: <m0@example.org>\nReferences: <m0@example.org>\n"
            + "List-Id: <l.example.org>\nX-Secret: nope\nTo: me@uni.example.edu\nCc: bob@example.org\n")
        let wire = try XCTUnwrap(MailMapper.wire(rec, account: account, mailbox: "INBOX", kind: .inbox, timeZone: utc))
        XCTAssertEqual(wire.key, "acc-uni|INBOX|42")
        XCTAssertEqual(wire.messageId, "<m1@example.org>")
        XCTAssertEqual(wire.inReplyTo, "<m0@example.org>")
        XCTAssertEqual(wire.headers, ["list-id": "<l.example.org>"])
        XCTAssertEqual(wire.to, ["me@uni.example.edu"])
        XCTAssertEqual(wire.cc, ["bob@example.org"])
        XCTAssertEqual(wire.date, "2026-11-20T09:00:00Z")
        XCTAssertNil(wire.body)
        let paris = try XCTUnwrap(MailMapper.wire(rec, account: account, mailbox: "INBOX", kind: .inbox,
                                                  timeZone: TimeZone(identifier: "Europe/Paris")!))
        XCTAssertEqual(paris.date, "2026-11-20T09:00:00+01:00")
        XCTAssertNil(MailMapper.wire(MailHeaderRecord(mailId: "1", sender: "", subject: "", localISO: "not a date",
                                                      junk: false, flagged: false, allHeaders: ""),
                                     account: account, mailbox: "INBOX", kind: .inbox))
    }

    func testTheWindowIsFourteenDaysFirstThenSinceTheLastReadWithAnOverlapAndNeverPastThirty() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        XCTAssertEqual(MailMapper.secondsBack(since: nil, now: now), 14 * 86_400)
        XCTAssertEqual(MailMapper.secondsBack(since: now.addingTimeInterval(-7200), now: now), 7200 + 3600)
        XCTAssertEqual(MailMapper.secondsBack(since: now.addingTimeInterval(-90 * 86_400), now: now), 30 * 86_400)
    }

    func testSentMailGoesFirstAndChunksKeepTheirOrder() {
        func msg(_ k: String, _ kind: String) -> MailWireMessage {
            MailWireMessage(key: k, account: "A", mailboxKind: kind, messageId: "", inReplyTo: "", references: "", sender: "",
                            to: [], cc: [], subject: "", date: "2026-11-20T09:00:00Z", junk: false, flagged: false, headers: [:])
        }
        let ordered = MailMapper.ordered([msg("r1", "inbox"), msg("s1", "sent"), msg("r2", "inbox"), msg("s2", "sent")])
        XCTAssertEqual(ordered.map(\.key), ["s1", "s2", "r1", "r2"])
        XCTAssertEqual(MailMapper.chunks([1, 2, 3, 4, 5], size: 2), [[1, 2], [3, 4], [5]])
        XCTAssertTrue(MailMapper.chunks([Int](), size: 2).isEmpty)
    }

    func testTheScriptsParseWhatTheyAreBuiltToEmit() {
        let FS = AppleMailReader.fieldSeparator, RS = AppleMailReader.recordSeparator, US = AppleMailReader.unitSeparator
        let accounts = AppleMailReader.parseAccounts("acc-1\(FS)University\(FS)me@uni.example.edu\(US)alias@uni.example.edu\(FS)INBOX\(US)Sent Items\(RS)\(FS)\(FS)\(FS)")
        XCTAssertEqual(accounts, [MailAccountInfo(id: "acc-1", name: "University",
                                                  addresses: ["me@uni.example.edu", "alias@uni.example.edu"],
                                                  mailboxes: ["INBOX", "Sent Items"])])
        let headers = AppleMailReader.parseHeaders("7\(FS)Ana <ana@example.org>\(FS)Lab\(FS)2026-11-20T09:00:00\(FS)false\(FS)true\(FS)To: x\nSubject: Lab\(RS)cicada-total\(FS)1")
        XCTAssertEqual(headers.records.count, 1)
        XCTAssertEqual(headers.records[0].mailId, "7")
        XCTAssertTrue(headers.records[0].flagged)
        XCTAssertFalse(headers.records[0].junk)
        XCTAssertEqual(headers.total, 1)
        let over = AppleMailReader.parseHeaders("cicada-over\(FS)900")
        XCTAssertTrue(over.over)
        XCTAssertEqual(over.total, 900)
        XCTAssertTrue(AppleMailReader.parseHeaders("cicada-changed\(FS)3").changed)
        XCTAssertEqual(AppleMailReader.parseBodies("7\(FS)Hello\nthere\(RS)8\(FS)Bye"), ["7": "Hello\nthere", "8": "Bye"])
    }

    func testAScriptNeverCarriesAnAccountOrAnIdInItsText() {
        for script in [AppleMailReader.accountsScript, AppleMailReader.headersScript, AppleMailReader.bodiesScript] {
            XCTAssertFalse(script.contains("@"), "no address in a script")
            XCTAssertFalse(script.contains("~/Library"), "never a path")
        }
        XCTAssertEqual(AppleMailReader.arguments(script: "s", ["a", "b"]), ["-e", "s", "a", "b"])
    }

    func testTheOutcomeMapsADeniedAndATimedOutRunToWords() {
        typealias O = AppleMailReader.Output
        XCTAssertEqual(AppleMailReader.outcome(O(status: 1, stdout: "", stderr: "execution error: Not authorized (-1743)", timedOut: false)),
                       .failure(.notAllowed))
        XCTAssertEqual(AppleMailReader.outcome(O(status: 0, stdout: "x", stderr: "", timedOut: true)), .failure(.timedOut))
        XCTAssertEqual(AppleMailReader.outcome(O(status: 1, stdout: "", stderr: "boom", timedOut: false)), .failure(.failed))
        XCTAssertEqual(try? AppleMailReader.outcome(O(status: 0, stdout: "dump\n", stderr: "", timedOut: false)).get(), "dump")
    }

    // MARK: The reader

    func testOneClickTicksEveryAccountAndReadsThem() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.accountList.append(FakeMailStore.home)
        let mail = reader(store, api)
        XCTAssertEqual(mail.status, .off)
        await mail.connect()
        XCTAssertTrue(mail.enabled)
        XCTAssertEqual(mail.available.map(\.name), ["Home", "University"])
        XCTAssertEqual(mail.ticked, ["acc-uni", "acc-home"])
        XCTAssertTrue(mail.isOn)
        XCTAssertEqual(Set(store.askedHeaders.map(\.account)), ["acc-uni", "acc-home"])
    }

    func testAnUntickedAccountStaysUntickedAndANewOneIsTickedOnce() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.accountList.append(FakeMailStore.home)
        let mail = reader(store, api)
        await mail.connect()
        await mail.setTicked("acc-home", false)
        store.resetAsked()
        await mail.refreshAccounts()
        await mail.syncNow()
        XCTAssertEqual(mail.ticked, ["acc-uni"], "a tick the person took off is not put back")
        XCTAssertTrue(store.askedHeaders.allSatisfy { $0.account == "acc-uni" })
        store.accountList.append(MailAccountInfo(id: "acc-new", name: "Newer", addresses: ["new@example.com"], mailboxes: ["INBOX"]))
        await mail.refreshAccounts()
        XCTAssertEqual(mail.ticked, ["acc-uni", "acc-new"])
    }

    func testMailWithNoAccountsPointsToInternetAccounts() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.accountList = []
        let mail = reader(store, api)
        await mail.connect()
        XCTAssertEqual(mail.status, .noneOnMac)
        XCTAssertTrue(mail.enabled)
        XCTAssertFalse(mail.isOn)
        XCTAssertTrue(api.screens.isEmpty)
        XCTAssertEqual(MailRowText.line(.noneOnMac, channel: nil, now: Date()), Copy.mailNoneFound)
        XCTAssertTrue(MailRow.accountsURL.absoluteString.contains("Internet-Accounts"))
    }

    func testGmailsImportantFolderMarksTheMessagesItHoldsAndIsNeverPosted() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.accountList = [MailAccountInfo(id: "acc-g", name: "Gmail", addresses: ["me@example.com"],
                                             mailboxes: ["INBOX", "[Gmail]", "[Gmail]/Sent Mail", "[Gmail]/Important", "[Gmail]/All Mail", "[Gmail]/Spam"])]
        store.headersByBox["INBOX"] = [record("1", headers: "Message-ID: <Boss@Example.org>\nTo: me@example.com\n"),
                                       record("2", headers: "Message-ID: <other@example.org>\nTo: me@example.com\n")]
        store.headersByBox["[Gmail]/Important"] = [record("77", headers: "Message-ID: <boss@example.org>\n")]
        let mail = reader(store, api)
        await mail.connect()
        XCTAssertEqual(store.askedHeaders.map(\.mailbox), ["[Gmail]/Sent Mail", "INBOX", "[Gmail]/Important"])   // never All Mail or Spam
        let posted = api.screens.flatMap(\.messages)
        XCTAssertEqual(posted.count, 2, "the Important folder's own messages are not posted")
        XCTAssertEqual(posted.first { $0.key.hasSuffix("|1") }?.important, true)
        XCTAssertEqual(posted.first { $0.key.hasSuffix("|2") }?.important, false)
    }

    func testClassifyKnowsGmailsFoldersAndOnlyGmailsImportant() {
        XCTAssertEqual(MailMapper.classify("[Gmail]/Important"), .important)
        XCTAssertEqual(MailMapper.classify("[Google Mail]/Important"), .important)
        XCTAssertNil(MailMapper.classify("Important"), "another account's folder of that name is no Gmail mark")
        XCTAssertNil(MailMapper.classify("[Gmail]/All Mail"))
        XCTAssertNil(MailMapper.classify("[Gmail]/Spam"))
        XCTAssertEqual(MailMapper.classify("[Gmail]/Sent Mail"), .sent)
    }

    func testADeniedConnectLeavesItOffAndSaysSo() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.failure = .notAllowed
        let mail = reader(store, api)
        await mail.connect()
        XCTAssertEqual(mail.status, .denied)
        XCTAssertFalse(mail.enabled)
        XCTAssertFalse(defaults.bool(forKey: MailReader.enabledKey))
    }

    func testTickingReadsHeadersThenTheWordsOfWhatTheBackendKeptOnly() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.headersByBox["INBOX"] = [record("1", flagged: true), record("2")]
        store.headersByBox["Sent Items"] = [record("9", sender: "Me <me@uni.example.edu>")]
        store.bodiesById = ["1": "Can we meet?", "2": "Newsletter words", "9": "Yes."]
        api.keepKeys = { req in req.messages.filter { $0.key.hasSuffix("|1") || $0.key.hasSuffix("|9") }.map(\.key) }
        let mail = reader(store, api)
        await mail.connect()
        XCTAssertEqual(store.askedHeaders.map(\.mailbox), ["Sent Items", "INBOX", "Archive"])   // Junk is never read
        XCTAssertEqual(api.screens.count, 1)
        XCTAssertEqual(api.screens[0].messages.map(\.mailboxKind).first, "sent")                  // sent mail goes first
        XCTAssertEqual(api.screens[0].accounts, [MailWireAccount(id: "acc-uni", name: "University", addresses: ["me@uni.example.edu"])])
        XCTAssertEqual(Set(store.askedBodies.flatMap { $0 }), ["1", "9"], "the unkept message's words are never asked for")
        let synced = api.syncs.flatMap(\.messages)
        XCTAssertEqual(Set(synced.compactMap(\.body)), ["Can we meet?", "Yes."])
        XCTAssertEqual(mail.status, .synced(at: Date(timeIntervalSince1970: 1_800_000_000), threads: 2))
        XCTAssertTrue(mail.isOn)
        XCTAssertEqual(defaults.stringArray(forKey: MailReader.accountsKey), ["acc-uni"])
    }

    func testTheSecondReadStartsWhereTheFirstBeganAndAnUntickedAccountIsNeverRead() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        let mail = reader(store, api)
        await mail.connect()
        XCTAssertEqual(store.askedHeaders.first?.back, 14 * 86_400)
        store.resetAsked()
        await mail.syncNow()
        XCTAssertEqual(store.askedHeaders.first?.back, 3600)                                       // the overlap only: "now" did not move
        XCTAssertTrue(store.askedHeaders.allSatisfy { $0.account == "acc-uni" })
        await mail.setTicked("acc-uni", false)
        XCTAssertEqual(mail.status, .noAccounts)
    }

    func testAMailboxOverTheCapIsReadAgainOverAHalvedWindow() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.overAnswers = [true, true]
        let mail = reader(store, api)
        await mail.connect()
        let firstBox = store.askedHeaders.prefix(3)
        XCTAssertEqual(firstBox.map(\.back), [14 * 86_400, 7 * 86_400, 3 * 86_400 + 43_200])
        XCTAssertTrue(firstBox.allSatisfy { $0.cap == MailReader.cap })
    }

    func testAMailboxStillOverAtADayTakesWhatMailHolds() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.overAnswers = Array(repeating: true, count: 12)
        let mail = reader(store, api)
        await mail.connect()
        XCTAssertTrue(store.askedHeaders.contains { $0.back == 86_400 && $0.cap == 1000 })
    }

    func testDisconnectDuringAReadNeverPostsAndNeverTurnsItBackOn() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.headersByBox["INBOX"] = [record("1", flagged: true)]
        defaults.set(true, forKey: MailReader.enabledKey)
        defaults.set(["acc-uni"], forKey: MailReader.accountsKey)
        let mail = reader(store, api)
        store.holdAccounts = true
        let reading = Task { await mail.syncNow() }
        while !store.isHolding { await Task.yield() }
        mail.disconnect()
        store.release()
        await reading.value
        XCTAssertTrue(api.screens.isEmpty)
        XCTAssertEqual(mail.status, .off)
        XCTAssertFalse(mail.enabled)
    }

    func testAnUnauthorisedReadMidwaySaysDeniedRatherThanFailed() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        let mail = reader(store, api)
        await mail.connect()
        store.failure = .notAllowed
        await mail.syncNow()
        XCTAssertEqual(mail.status, .denied)
    }

    func testABackendRefusalIsSaidInWords() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        store.headersByBox["INBOX"] = [record("1", flagged: true)]
        store.bodiesById = ["1": "Hello"]
        api.syncError = APIError.httpError(404, "not found")
        let mail = reader(store, api)
        await mail.connect()
        XCTAssertEqual(mail.status, .failed(Copy.mailNeedsUpdate))
    }

    func testTheLaunchReadWaitsForMailToBeOpen() async {
        let store = FakeMailStore(), api = FakeMailAPI()
        defaults.set(true, forKey: MailReader.enabledKey)
        defaults.set(["acc-uni"], forKey: MailReader.accountsKey)
        let closed = reader(store, api, mailOpen: false)
        closed.start()
        await Task.yield()
        XCTAssertEqual(store.accountReads, 0)
        XCTAssertEqual(closed.status, .idle)
        closed.disconnect()
    }

    func testTheRowLineSaysWhatMattersAndNothingElse() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        XCTAssertEqual(MailRowText.line(.off, channel: nil, now: now), "")
        XCTAssertEqual(MailRowText.line(.noAccounts, channel: nil, now: now), Copy.mailNoAccounts)
        XCTAssertEqual(MailRowText.line(.denied, channel: nil, now: now), Copy.mailDenied)
        XCTAssertTrue(MailRowText.isProblem(.failed("x"), channel: nil))
        XCTAssertFalse(MailRowText.isProblem(.synced(at: now, threads: 1), channel: nil))
        XCTAssertTrue(MailRowText.line(.synced(at: now, threads: 1), channel: nil, now: now,
                                       locale: Locale(identifier: "en_US")).hasSuffix("1 thread"))
    }
}
