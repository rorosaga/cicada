import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 98 (owner 2026-12-04) — Delete's two choices and Recently Deleted: the wire decodes (snake_case keys), the list
/// orders requests first then deletions newest first, the dry-run line is one short sentence, the shared confirm calls
/// the right route for the right choice, and the sidebar's foot cell is no page of the rail. Invented values only.
@MainActor
final class RecentlyDeletedTests: XCTestCase {
    override func tearDown() {
        MockURLProtocol.handler = nil
        super.tearDown()
    }

    // MARK: The wire

    static let listJSON = """
    {"entries": [
      {"id": "rd_a1", "kind": "delete", "state": "requested", "title": "Plan the alpha launch", "day": "2026-12-01",
       "at": "2026-12-04T09:00:00+00:00", "by": "alpha-agent", "counts": {}, "conversations": 1, "days_left": null},
      {"id": "rd_b2", "kind": "forget", "state": "deleted", "title": "Old notes", "day": "2026-11-20",
       "at": "2026-12-03T10:00:00+00:00", "by": "person", "counts": {"pages_removed": 1, "claims_removed": 3},
       "conversations": 2, "days_left": 29},
      {"id": "rd_c3", "kind": "delete", "state": "deleted", "title": "", "day": "2026-11-28",
       "at": "2026-12-04T08:00:00+00:00", "by": "person", "counts": {}, "conversations": 1, "days_left": 30}
    ], "days": 30, "emptying": {"step": "prune", "entries": 2, "running": true}, "problem": null}
    """

    func testTheListDecodesItsSnakeCaseKeys() throws {
        let list = try JSONDecoder().decode(RecentlyDeletedList.self, from: Data(Self.listJSON.utf8))
        XCTAssertEqual(list.entries.map(\.id), ["rd_a1", "rd_b2", "rd_c3"])
        XCTAssertEqual(list.days, 30)
        XCTAssertEqual(list.entries[1].daysLeft, 29)
        XCTAssertNil(list.entries[0].daysLeft)
        XCTAssertEqual(list.entries[1].counts["claims_removed"], 3)
        XCTAssertEqual(list.entries[1].conversations, 2)
        XCTAssertTrue(list.entries[0].isRequest)
        XCTAssertTrue(list.entries[1].isForget)
        XCTAssertEqual(list.emptying, RecentlyDeletedEmptying(step: "prune", entries: 2, running: true))
        XCTAssertNil(list.problem)
    }

    func testAnOlderBackendsSmallerAnswerStillDecodes() throws {
        let list = try JSONDecoder().decode(RecentlyDeletedList.self, from: Data(#"{"entries":[{"id":"rd_x"}]}"#.utf8))
        XCTAssertEqual(list.entries.count, 1)
        XCTAssertEqual(list.entries[0].kind, "delete")
        XCTAssertEqual(list.entries[0].conversations, 1)
        XCTAssertEqual(list.days, 30)
        XCTAssertNil(list.emptying)
    }

    func testTheDryRunDecodesItsSnakeCaseKeys() throws {
        let json = #"{"pages_removed":1,"pages_kept":2,"claims_removed":3,"claims_trimmed":4,"lines_removed":5,"edges_removed":6,"hub_entries_removed":7,"held_names_changed":8,"questions_removed":9,"files_changed":10,"kept_because":["named_elsewhere"]}"#
        let p = try JSONDecoder().decode(ForgetPreview.self, from: Data(json.utf8))
        XCTAssertEqual([p.pagesRemoved, p.pagesKept, p.claimsRemoved, p.claimsTrimmed, p.linesRemoved, p.edgesRemoved,
                        p.hubEntriesRemoved, p.heldNamesChanged, p.questionsRemoved, p.filesChanged],
                       [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        XCTAssertEqual(p.keptBecause, ["named_elsewhere"])
        XCTAssertEqual(try JSONDecoder().decode(ForgetPreview.self, from: Data("{}".utf8)), ForgetPreview())
    }

    // MARK: The list's order

    func testRequestsComeFirstThenDeletionsNewestFirst() throws {
        let list = try JSONDecoder().decode(RecentlyDeletedList.self, from: Data(Self.listJSON.utf8))
        // Hand it in scrambled: the order never rests on the wire.
        let scrambled = [list.entries[2], list.entries[0], list.entries[1]]
        let ordered = RecentlyDeletedModel.ordered(scrambled)
        XCTAssertEqual(ordered.requests.map(\.id), ["rd_a1"])
        XCTAssertEqual(ordered.deletions.map(\.id), ["rd_c3", "rd_b2"], "Dec 4 08:00 before Dec 3 10:00")
    }

    func testTwoRequestsAndAnUndatedEntryKeepASteadyOrder() {
        let a = RecentlyDeletedEntry(id: "a", state: "requested", at: "2026-12-04T09:00:00+00:00")
        let b = RecentlyDeletedEntry(id: "b", state: "requested", at: "2026-12-04T10:00:00+00:00")
        let c = RecentlyDeletedEntry(id: "c", at: nil)
        let d = RecentlyDeletedEntry(id: "d", at: "2026-12-01T10:00:00+00:00")
        let ordered = RecentlyDeletedModel.ordered([a, c, d, b])
        XCTAssertEqual(ordered.requests.map(\.id), ["b", "a"])
        XCTAssertEqual(ordered.deletions.map(\.id), ["d", "c"], "a dated entry before an undated one")
    }

    // MARK: Rows

    func testARowsWordsAreItsTitleAndOneQuietLine() throws {
        let list = try JSONDecoder().decode(RecentlyDeletedList.self, from: Data(Self.listJSON.utf8))
        let today = ISODay("2026-12-04")!
        let en = Locale(identifier: "en_US")
        XCTAssertEqual(RecentlyDeletedRowText.title(list.entries[1]), "Old notes")
        XCTAssertEqual(RecentlyDeletedRowText.title(list.entries[2]), Copy.RecentlyDeleted.untitled)
        XCTAssertEqual(RecentlyDeletedRowText.meta(list.entries[1], today: today, locale: en),
                       "Deleted and forgotten · 2 conversations · from Nov 20th")
        XCTAssertEqual(RecentlyDeletedRowText.meta(list.entries[2], today: today, locale: en), "Deleted · from Nov 28th")
        XCTAssertEqual(RecentlyDeletedRowText.meta(list.entries[0], today: today, locale: en),
                       "alpha-agent asked to delete this · from Dec 1st")
    }

    func testADeletedBankIsARowWithItsSizeAndNoRestore() throws {
        let json = """
        {"entries":[{"id":"bank_alpha-20261101T100000Z","kind":"bank","state":"deleted","title":"alpha","day":"2026-11-01","at":"2026-11-01T10:00:00+00:00","by":"person","counts":{"bytes":2048000},"conversations":0,"days_left":21}],"days":30}
        """
        let entry = try JSONDecoder().decode(RecentlyDeletedList.self, from: Data(json.utf8)).entries[0]
        XCTAssertTrue(entry.isBank)
        XCTAssertEqual(RecentlyDeletedRowText.title(entry), "alpha")
        let meta = RecentlyDeletedRowText.meta(entry, today: ISODay("2026-11-10")!, locale: Locale(identifier: "en_US"))
        XCTAssertTrue(meta.hasPrefix("Deleted bank · "), meta)
        XCTAssertTrue(meta.hasSuffix("Nov 1st"), meta)
        XCTAssertEqual(Copy.RecentlyDeleted.daysLeft(entry.daysLeft), "21 days")
    }

    func testDaysLeftReadsAsPhotosShowsIt() {
        XCTAssertEqual(Copy.RecentlyDeleted.daysLeft(30), "30 days")
        XCTAssertEqual(Copy.RecentlyDeleted.daysLeft(1), "1 day")
        XCTAssertEqual(Copy.RecentlyDeleted.daysLeft(0), "Today")
        XCTAssertNil(Copy.RecentlyDeleted.daysLeft(nil))
    }

    func testTheFootnoteSaysWhatCicadaCannotReachAndNamesNoProvider() {
        let note = Copy.RecentlyDeleted.footnote
        XCTAssertTrue(note.contains("original export or chat app"))
        XCTAssertTrue(note.contains("Time Machine"))
        XCTAssertTrue(note.contains("model provider"))
        for name in ["Claude", "ChatGPT", "OpenAI", "Anthropic", "Gemini"] {
            XCTAssertFalse(note.contains(name), "provider-neutral copy never names \(name)")
        }
    }

    // MARK: The dry-run line

    private func preview(pages: Int = 0, claims: Int = 0, edges: Int = 0, questions: Int = 0, kept: Int = 0) -> ForgetPreview {
        var p = ForgetPreview()
        p.pagesRemoved = pages
        p.claimsRemoved = claims
        p.edgesRemoved = edges
        p.questionsRemoved = questions
        p.pagesKept = kept
        return p
    }

    func testTheLineSaysWhatTheSecondChoiceAlsoRemoves() {
        XCTAssertEqual(ForgetLine.text(preview(pages: 1, claims: 3)), "Also removes 1 page and 3 facts only it taught.")
        XCTAssertEqual(ForgetLine.text(preview(pages: 2)), "Also removes 2 pages only it taught.")
        XCTAssertEqual(ForgetLine.text(preview(claims: 1)), "Also removes 1 fact only it taught.")
    }

    func testTheLineNamesAtMostTwoKindsInTheOrderAPersonReadsThem() {
        XCTAssertEqual(ForgetLine.text(preview(pages: 1, claims: 3, edges: 4, questions: 2)),
                       "Also removes 1 page and 3 facts only it taught.")
        XCTAssertEqual(ForgetLine.text(preview(edges: 4, questions: 2)), "Also removes 4 links and 2 questions only it taught.")
    }

    func testWhenNothingRestsOnItAloneTheLineSaysSo() {
        XCTAssertEqual(ForgetLine.candidates(preview()), [Copy.RecentlyDeleted.nothingMore])
    }

    func testWhatOtherConversationsKeepIsDroppedWhenTheLineWouldWrap() {
        // Short: the clause fits, and the base sentence follows it as the fallback.
        let short = ForgetLine.candidates(preview(claims: 3, kept: 2))
        XCTAssertEqual(short, ["Also removes 3 facts only it taught. Other conversations keep 2 pages.",
                               "Also removes 3 facts only it taught."])
        // Long: the clause would wrap, so only the base sentence is offered.
        let long = ForgetLine.candidates(preview(pages: 12, claims: 340, kept: 5))
        XCTAssertEqual(long, ["Also removes 12 pages and 340 facts only it taught."])
    }

    func testNoCandidateIsLongerThanOneLine() {
        for pages in [0, 1, 2, 12, 1_234] {
            for claims in [0, 1, 3, 340, 12_345] {
                for kept in [0, 1, 7] {
                    let p = preview(pages: pages, claims: claims, edges: 9, questions: 9, kept: kept)
                    let candidates = ForgetLine.candidates(p)
                    XCTAssertTrue(candidates.allSatisfy { $0.hasSuffix(".") && !$0.contains("\n") })
                    // The base sentence is the last candidate and always fits; a longer one fits `maxLength`.
                    XCTAssertTrue(candidates.dropLast().allSatisfy { $0.count <= ForgetLine.maxLength })
                    XCTAssertLessThanOrEqual(candidates.last!.count, ForgetLine.maxLength, "\(candidates)")
                }
            }
        }
    }

    // MARK: Which ids a surface may offer

    func testOnlyConversationsAreOfferedOnceEach() {
        XCTAssertEqual(ConversationDeleteRequest.deletable(["ep_2026-12-01_001", nil, "alpha-project", "ep_2026-12-01_001",
                                                           "ep_2026-12-02_004", ""]),
                       ["ep_2026-12-01_001", "ep_2026-12-02_004"])
    }

    func testAReferenceRowCarriesTheConversationsItCitesOnceEach() throws {
        let json = #"""
        {"markers":[],"refs":[
          {"n":1,"kind":"conversation","title":"Plan","origin":"chatgpt-export","first":"2026-12-01","episodeId":"ep_2026-12-01_001"},
          {"n":2,"kind":"conversation","title":"Plan","origin":"chatgpt-export","first":"2026-12-01","episodeId":"ep_2026-12-01_002"},
          {"n":3,"kind":"web","title":"A page","episodeId":"ep_2026-12-01_009"},
          {"n":4,"kind":"page","title":"Alpha","episodeId":"alpha-project"}]}
        """#
        let c = try JSONDecoder().decode(PageBlocks.Citations.self, from: Data(json.utf8))
        let rows = PageWords.referenceRows(c.refs, today: ISODay("2026-12-04")!, locale: Locale(identifier: "en_US"))
        XCTAssertEqual(rows.count, 3, "the same source cited twice is one row")
        XCTAssertEqual(rows[0].episodeIds, ["ep_2026-12-01_001", "ep_2026-12-01_002"])
        XCTAssertEqual(rows[1].episodeIds, [], "a looked-up page is no conversation")
        XCTAssertEqual(rows[2].episodeIds, [], "another page of the bank is no conversation")
    }

    func testAHistoryRowOffersTheConversationsInThisBank() {
        let map = ["s1": "ep_2026-12-01_001", "s2": "ep_2026-12-01_001", "s3": "ep_2026-12-02_002"]
        XCTAssertEqual(HistoryConversation.episodes(sessions: ["s1", "s2", "s3", "gone"], openEpisode: map),
                       ["ep_2026-12-01_001", "ep_2026-12-02_002"])
        XCTAssertEqual(HistoryConversation.episodes(sessions: [], openEpisode: map), [])
    }

    // MARK: The shared confirm

    private func request(preview: @escaping @MainActor () async throws -> ForgetPreview = { ForgetPreview() },
                         perform: @escaping @MainActor (Bool) async throws -> Void) -> ConversationDeleteRequest {
        ConversationDeleteRequest(title: "Delete this conversation?", preview: preview, perform: perform)
    }

    func testThePlainChoiceDeletesWithoutForgetting() async {
        var asked: [Bool] = []
        var done = 0
        var r = request { asked.append($0) }
        r.done = { done += 1 }
        let model = ConversationDeleteModel(r)
        let went = await model.choose(forget: false)
        XCTAssertTrue(went)
        XCTAssertEqual(asked, [false])
        XCTAssertEqual(done, 1)
    }

    func testTheSecondChoiceForgetsWhatOnlyItTaught() async {
        var asked: [Bool] = []
        let model = ConversationDeleteModel(request { asked.append($0) })
        let went = await model.choose(forget: true)
        XCTAssertTrue(went)
        XCTAssertEqual(asked, [true])
    }

    func testARefusalWhileSleepWritesKeepsTheSheetOpenWithItsSentence() async {
        var done = 0
        var r = request { _ in
            throw APIError.httpError(409, #"{"detail":"Sleep is reading the memory; try again in a minute."}"#)
        }
        r.done = { done += 1 }
        let model = ConversationDeleteModel(r)
        let went = await model.choose(forget: true)
        XCTAssertFalse(went)
        XCTAssertEqual(model.problem, "Sleep is reading the memory; try again in a minute.")
        XCTAssertEqual(done, 0, "nothing is read again for a delete that did not happen")
        XCTAssertFalse(model.working)
    }

    func testAnyOtherFailureIsThePlainSentence() async {
        let model = ConversationDeleteModel(request { _ in throw APIError.serverUnreachable })
        _ = await model.choose(forget: false)
        XCTAssertEqual(model.problem, Copy.RecentlyDeleted.failed)
    }

    func testTheDryRunIsCountedOnceWhenTheSheetOpens() async {
        var counted = 0
        let model = ConversationDeleteModel(request(preview: {
            counted += 1
            return ForgetPreview(from: ["pages_removed": 1, "claims_removed": 3])
        }, perform: { _ in }))
        XCTAssertEqual(model.forgetLines, [Copy.RecentlyDeleted.counting])
        await model.loadPreview()
        await model.loadPreview()
        XCTAssertEqual(counted, 1)
        XCTAssertEqual(model.forgetLines, ["Also removes 1 page and 3 facts only it taught."])
    }

    func testAFailedCountSaysSoAndStillOffersTheChoice() async {
        let model = ConversationDeleteModel(request(preview: { throw APIError.serverUnreachable }, perform: { _ in }))
        await model.loadPreview()
        XCTAssertEqual(model.count, .failed)
        XCTAssertEqual(model.forgetLines, [Copy.RecentlyDeleted.countFailed])
    }

    // MARK: The routes

    private static func body(_ request: URLRequest) -> [String: Any] {
        let data = request.httpBodyStream.map { stream -> Data in
            stream.open()
            defer { stream.close() }
            var data = Data()
            var buffer = [UInt8](repeating: 0, count: 1024)
            while stream.hasBytesAvailable {
                let read = stream.read(&buffer, maxLength: buffer.count)
                if read <= 0 { break }
                data.append(buffer, count: read)
            }
            return data
        } ?? request.httpBody ?? Data()
        return (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
    }

    private func reply(_ request: URLRequest, _ json: String, status: Int = 200) -> (HTTPURLResponse, Data) {
        (HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!, Data(json.utf8))
    }

    func testDeleteFromAnywherePostsTheEpisodesAndTheChoice() async throws {
        var seen: [(String, String, [String: Any])] = []
        MockURLProtocol.handler = { request in
            seen.append((request.httpMethod ?? "", request.url?.path ?? "", Self.body(request)))
            return self.reply(request, #"{"deleted":1,"entry":"rd_x"}"#)
        }
        let api = APIClient(session: MockURLProtocol.makeSession())
        try await api.deleteConversations(episodes: ["ep_2026-12-01_001"], forget: true)
        XCTAssertEqual(seen.count, 1)
        XCTAssertEqual(seen[0].0, "POST")
        XCTAssertEqual(seen[0].1, "/recently-deleted")
        XCTAssertEqual(seen[0].2["episodes"] as? [String], ["ep_2026-12-01_001"])
        XCTAssertEqual(seen[0].2["forget"] as? Bool, true)
    }

    func testThePreviewPostsTheEpisodesAndNothingIsWritten() async throws {
        MockURLProtocol.handler = { request in
            XCTAssertEqual(request.httpMethod, "POST")
            XCTAssertEqual(request.url?.path, "/recently-deleted/preview")
            XCTAssertEqual(Self.body(request)["episodes"] as? [String], ["ep_2026-12-01_001"])
            return self.reply(request, #"{"pages_removed":1,"claims_removed":3,"pages_kept":0,"kept_because":[]}"#)
        }
        let p = try await APIClient(session: MockURLProtocol.makeSession()).forgetPreview(episodes: ["ep_2026-12-01_001"])
        XCTAssertEqual(ForgetLine.text(p), "Also removes 1 page and 3 facts only it taught.")
    }

    func testChatsAndSleepsRowsAskTheirOwnRoutes() async throws {
        var seen: [String] = []
        MockURLProtocol.handler = { request in
            seen.append("\(request.httpMethod ?? "") \(request.url?.path ?? "")\(request.url?.query.map { "?\($0)" } ?? "")")
            return self.reply(request, #"{}"#)
        }
        let api = APIClient(session: MockURLProtocol.makeSession())
        _ = try await api.forgetPreview(chat: "alpha-chat")
        _ = try await api.forgetPreview(waitingEpisode: "ep_2026-12-01_001")
        try await api.deleteChat(id: "alpha-chat", forget: true)
        try await api.deleteChat(id: "alpha-chat")
        try await api.deleteWaitingEpisode(id: "ep_2026-12-01_001", forget: true)
        XCTAssertEqual(seen, ["GET /chats/alpha-chat/forget",
                              "GET /sleep/episodes/ep_2026-12-01_001/forget",
                              "DELETE /chats/alpha-chat?forget=true",
                              "DELETE /chats/alpha-chat",
                              "DELETE /sleep/episodes/ep_2026-12-01_001?forget=true"])
    }

    func testTheListsMovesAreTheBackendsRoutes() async throws {
        var seen: [String] = []
        MockURLProtocol.handler = { request in
            seen.append("\(request.httpMethod ?? "") \(request.url?.path ?? "")")
            return self.reply(request, request.httpMethod == "GET" ? Self.listJSON : #"{}"#,
                              status: request.url?.path.hasSuffix("delete-now") == true ? 202 : 200)
        }
        let api = APIClient(session: MockURLProtocol.makeSession())
        let list = try await api.recentlyDeleted()
        XCTAssertEqual(list.entries.count, 3)
        try await api.restoreDeleted(id: "rd_b2")
        try await api.confirmDeletion(id: "rd_a1")
        try await api.dismissDeletion(id: "rd_a1")
        try await api.deleteNow(id: "rd_b2")
        try await api.emptyRecentlyDeleted()
        XCTAssertEqual(seen, ["GET /recently-deleted", "POST /recently-deleted/rd_b2/restore",
                              "POST /recently-deleted/rd_a1/confirm", "POST /recently-deleted/rd_a1/dismiss",
                              "POST /recently-deleted/rd_b2/delete-now", "POST /recently-deleted/empty"])
    }

    func testARestoreThatCannotMergeShowsTheBackendsSentence() async {
        MockURLProtocol.handler = { request in
            self.reply(request, #"{"detail":"A page changed since, so it can't be put back."}"#, status: 409)
        }
        let model = RecentlyDeletedModel(api: APIClient(session: MockURLProtocol.makeSession()))
        await model.restore(RecentlyDeletedEntry(id: "rd_b2"))
        XCTAssertEqual(model.toast, "A page changed since, so it can't be put back.")
    }

    func testDeleteNowReadsAgainUntilTheBackendsWorkBehindItsAcceptedHasFinished() async {
        let was = RecentlyDeletedModel.pollInterval
        RecentlyDeletedModel.pollInterval = 0.01
        defer { RecentlyDeletedModel.pollInterval = was }
        var gets = 0
        MockURLProtocol.handler = { request in
            if request.httpMethod == "GET" {
                gets += 1
                // The first read after the 202 still lists the entry with no emptying flag up; the third does not.
                return self.reply(request, gets < 3 ? #"{"entries":[{"id":"rd_b2","state":"deleted"}],"days":30}"#
                                                   : #"{"entries":[],"days":30}"#)
            }
            return self.reply(request, "{}", status: 202)
        }
        let model = RecentlyDeletedModel(api: APIClient(session: MockURLProtocol.makeSession()))
        await model.deleteNow(RecentlyDeletedEntry(id: "rd_b2"))
        XCTAssertTrue(model.isEmpty)
        XCTAssertEqual(gets, 3)
    }

    // MARK: The sidebar's foot

    func testRecentlyDeletedIsTheSidebarsFootNotAPageOfTheRail() {
        XCTAssertFalse(AppTab.recentlyDeleted.onRail)
        XCTAssertFalse(AppTab.shown(tracesPage: true, chatsPage: true).contains(.recentlyDeleted))
        XCTAssertFalse(ShellMetrics.navGroups(AppTab.shown(tracesPage: true, chatsPage: true)).joined().contains(.recentlyDeleted))
        XCTAssertNil(RailItem.key(for: .recentlyDeleted), "no ⌘ digit, and none moved")
        XCTAssertEqual(AppTab.recentlyDeleted.railCell, .recentlyDeleted, "it keeps its own cell, never Home's")
        XCTAssertEqual(AppTab.recentlyDeleted.landing(tracesPage: false), .recentlyDeleted)
        XCTAssertEqual(AppTab.restored(from: "Recently Deleted"), .recentlyDeleted)
    }

    func testChatsStaysHiddenAndNothingLinksIntoIt() {
        XCTAssertFalse(PageSwitches.chatsPage)
        XCTAssertEqual(AppTab.chats.landing(tracesPage: true), .home)
    }
}

private extension ForgetPreview {
    /// A test's way to build a dry run from the wire's own keys.
    init(from json: [String: Int]) {
        let data = try! JSONSerialization.data(withJSONObject: json)
        self = try! JSONDecoder().decode(ForgetPreview.self, from: data)
    }
}
