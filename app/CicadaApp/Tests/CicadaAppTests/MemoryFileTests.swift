import CicadaUI
import XCTest
@testable import CicadaApp

/// G279 stage 2: a memory's file, from the sheet's side. What a person could get wrong here: a password that fails and
/// loses the file, a whole memory left waiting after Cancel, or a `.cicada` file read as a chat export.
@MainActor
final class MemoryFileTests: XCTestCase {
    private let look = MemoryFileLook(id: "0123456789abcdef", kind: "memory", sealed: true, made: "2026-12-24")
    private static func opened(_ can: MemoryFileOpened.Can, why: String? = nil) -> MemoryFileOpened {
        MemoryFileOpened(id: "0123456789abcdef", name: "work", made: "2026-12-24", pages: 214, conversations: 1024,
                         numbers: 3, recentlyDeleted: 2, unknown: [], can: can, why: why)
    }

    private final class Calls {
        var dropped: [String] = []
        var tried: [String] = []
    }

    private func model(_ calls: Calls, look: MemoryFileLook, answers: [Result<MemoryFileOpened, Error>]) -> MemoryFileModel {
        var left = answers
        return MemoryFileModel(url: URL(fileURLWithPath: "/tmp/cicada-work.cicada"), calls: MemoryFileCalls(
            send: { _ in look },
            open: { _, password in calls.tried.append(password); return try left.removeFirst().get() },
            drop: { calls.dropped.append($0) }))
    }

    func testAWrongPasswordAsksAgainAndIsNeverKept() async {
        let calls = Calls()
        let wrong = APIError.httpError(422, #"{"code": "wrong_password", "detail": "That password doesn't open this file."}"#)
        let m = model(calls, look: look, answers: [.failure(wrong), .success(Self.opened(.open))])
        await m.start()
        XCTAssertEqual(m.phase, .locked(look, problem: nil))
        await m.unlock()
        XCTAssertEqual(calls.tried, [], "an empty password is never sent")
        m.password = "first"
        await m.unlock()
        XCTAssertEqual(m.phase, .locked(look, problem: "That password doesn't open this file."))
        XCTAssertEqual(m.password, "")
        m.password = "second"
        await m.unlock()
        XCTAssertEqual(m.phase, .opened(Self.opened(.open)))
        XCTAssertEqual(m.password, "")
        XCTAssertEqual(calls.tried, ["first", "second"])
    }

    func testClosingDropsTheWaitingFileAndHandingItOnDoesNot() async {
        let calls = Calls()
        let first = model(calls, look: look, answers: [])
        await first.start()
        await first.close()
        XCTAssertEqual(calls.dropped, [look.id])
        let second = model(calls, look: look, answers: [.success(Self.opened(.bringIn))])
        await second.start()
        second.handOn()
        await second.close()
        XCTAssertEqual(calls.dropped, [look.id])
    }

    /// Seen in the real app: the sheet's task ran twice and sent the memory twice; the second copy stayed behind.
    func testTheFileIsSentOnceAndCancelWhileItIsSentLeavesNothing() async {
        let calls = Calls()
        var sent = 0
        var arrive: CheckedContinuation<Void, Never>?
        let look = look
        let center = MemoryFileCenter(calls: MemoryFileCalls(
            send: { _ in sent += 1; await withCheckedContinuation { arrive = $0 }; return look },
            open: { _, _ in throw CancellationError() }, drop: { calls.dropped.append($0) }))
        _ = center.take([URL(fileURLWithPath: "/tmp/a.cicada")])
        let m = center.request!.model
        _ = center.take([URL(fileURLWithPath: "/tmp/b.cicada")])
        XCTAssertTrue(center.request!.model === m, "the one on screen is finished first")
        let first = Task { await m.start() }
        while arrive == nil { await Task.yield() }
        await m.start()
        let closed = Task { await m.close() }
        await Task.yield()
        XCTAssertEqual(calls.dropped, [])
        arrive?.resume()
        await first.value
        await closed.value
        XCTAssertEqual(sent, 1)
        XCTAssertEqual(calls.dropped, [look.id])
    }

    func testAnOpenExportIsOpenedWithNoPasswordAndADamagedOneSaysSo() async {
        let calls = Calls()
        var plain = look
        plain.sealed = false
        let m = model(calls, look: plain, answers: [.failure(APIError.httpError(422, #"{"code": "damaged", "detail": "This file is damaged."}"#))])
        await m.start()
        XCTAssertEqual(calls.tried, [""])
        XCTAssertEqual(m.phase, .failed("This file is damaged."))
        XCTAssertEqual(MemoryFileModel.why(URLError(.cannotConnectToHost)), Copy.sourceBackendDown)
    }

    func testAMemorysFileNeverReachesTheChatImport() {
        let center = MemoryFileCenter()
        let zip = URL(fileURLWithPath: "/tmp/chats.zip"), mine = URL(fileURLWithPath: "/tmp/Cicada-Work.CICADA")
        XCTAssertEqual(center.take([zip, mine]), [zip])
        XCTAssertEqual(center.request?.url, mine)
        XCTAssertEqual(MemoryFileCenter().take([zip]), [zip])
        XCTAssertFalse(MemoryFileCenter.isMemory(URL(string: "https://example.com/a.cicada")!))
    }

    func testWhatTheSheetSaysFollowsWhatCanBeDone() throws {
        XCTAssertEqual(MemoryFileSheet.says(Self.opened(.open)), Copy.MemoryFile.willOpen)
        XCTAssertEqual(MemoryFileSheet.says(Self.opened(.bringIn)), Copy.MemoryFile.willBringIn)
        XCTAssertTrue(MemoryFileSheet.says(Self.opened(.beside, why: "Already here.")).hasPrefix("Already here. "))
        let body = Data(#"{"id":"a","name":"work","made":null,"pages":1,"conversations":2,"numbers":0,"recentlyDeleted":0,"unknown":["x"],"can":"bring_in","why":null}"#.utf8)
        XCTAssertEqual(try JSONDecoder().decode(MemoryFileOpened.self, from: body).can, .bringIn)
    }

    static let sent = try! JSONDecoder().decode(MemoryFileOpened.self, from: Data(#"""
    {"id": "0", "can": "receive", "name": "Alpha Project", "from": "Rob Example", "made": "2026-12-22", "why": null, "unknown": [],
     "pages": 2, "conversations": 0, "numbers": 0, "recentlyDeleted": 0,
     "people": [{"id": "bea-example", "name": "Bea Example"}, {"id": "rob-example", "name": "Rob Example"}], "likely": ["rob-example"],
     "sent": [{"name": "Alpha Project", "type": "project", "lines": [
        {"kind": "text", "text": "Alpha is an arm that sorts parts by weight.", "date": "2026-05-02", "quote": null},
        {"kind": "fact", "text": "The arm ships on Monday", "date": "2026-05-02", "quote": "it ships on monday"}]},
       {"name": "Gripper", "type": "concept", "lines": [{"kind": "fact", "text": "The gripper holds two kilos", "date": null, "quote": null}]}]}
    """#.utf8))

    func testSomebodysPagesSayWhatTheyHoldAndWhoIsThePersonsToSay() throws {
        XCTAssertEqual(Self.sent.can, .receive)
        XCTAssertEqual(Copy.Share.holds(Self.sent.sent ?? []), "2 pages, 1 paragraph, 2 facts")
        let rows = MemoryFileSheet.SentRow.rows(Self.sent.sent ?? [])
        XCTAssertEqual(rows.count, 5, "both pages' names and all three lines")
        XCTAssertEqual(Set(rows.map(\.id)).count, 5)
        XCTAssertEqual(PagesSender.page("rob-example").body as? [String: String], ["page": "rob-example"])
        XCTAssertEqual(PagesSender.name("Rob").body as? [String: String], ["name": "Rob"])
        XCTAssertNil(MemoryFileSheet(model: MemoryFileModel(url: URL(fileURLWithPath: "/tmp/a.cicada")), onUse: { _ in },
                                     onBringIn: { _, _ in }, onClose: {}).who, "the file's word picks nobody")
    }

    func testAReviewOfSomebodysPagesOffersTheEarlierFileToGoAndTicksNothing() throws {
        let review = try JSONDecoder().decode(BringInReview.self, from: Data(#"""
        {"mergeId": "m", "name": "Alpha Project, from Rob", "conversations": {"new": 1, "already": 0, "otherVersions": 0},
         "pairs": [{"b": "alpha-project", "a": "alpha-project", "ticked": false, "type": "project", "bName": "Alpha Project",
                    "aName": "Alpha Project", "aSays": ["Mine"], "bSays": ["Theirs"]}],
         "newPages": {"concept": 1}, "notCarried": {}, "deletes": {"deletedHere": 0, "deletedThereStillHere": 0},
         "received": {"from": "Rob", "earlier": {"mergeId": "old", "at": 1}}}
        """#.utf8))
        XCTAssertEqual(review.received?.earlier?.mergeId, "old")
        XCTAssertEqual(review.pairs.first?.bSays, ["Theirs"])
        XCTAssertTrue(review.pairs.filter(\.ticked).isEmpty)
        XCTAssertEqual(review.willBeNew([]), ["concept": 1, "project": 1], "one left apart is a new page too")
        XCTAssertEqual(review.willBeNew([review.pairs[0].id]), ["concept": 1])
        let row = try JSONDecoder().decode(BringInHistoryRow.self, from: Data(#"{"mergeId":"m","name":"Alpha, from Rob","state":"done","file":true,"received":true}"#.utf8))
        XCTAssertEqual(BringInHistoryRows.title(row), "Brought in \u{201C}Alpha, from Rob\u{201D}")
    }

    func testTheFilesNameSaysWhatItIs() {
        XCTAssertEqual(ExportAsk.myOtherMac(password: "x", numbers: true, recentlyDeleted: true).fileName("work"), "cicada-work.cicada")
        XCTAssertEqual(ExportAsk.copyToKeep(history: false, password: nil).fileName("work"), "cicada-work.zip")
        XCTAssertEqual(ExportAsk.copyToKeep(history: false, password: "x").fileName("work"), "cicada-work.zip.age")
    }

    func testAFilesBringInNamesNoOtherComputer() throws {
        let row = try JSONDecoder().decode(BringInHistoryRow.self, from: Data(#"{"mergeId":"m","name":"work","state":"done","undoUntil":99999999999,"file":true}"#.utf8))
        XCTAssertEqual(BringInHistoryRows.title(row), Copy.MemoryFile.row("work"))
        let old = try JSONDecoder().decode(BringInHistoryRow.self, from: Data(#"{"mergeId":"m","name":"Laptop","state":"undone"}"#.utf8))
        XCTAssertEqual(BringInHistoryRows.title(old), Copy.BringIn.rowUndone("Laptop"), "an older backend says nothing of files")
        XCTAssertEqual(BringInModel(file: "a", name: "work").title, Copy.MemoryFile.bringInTitle("work"))
    }
}
