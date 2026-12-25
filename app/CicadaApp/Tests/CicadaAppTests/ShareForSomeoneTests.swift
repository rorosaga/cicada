import CicadaUI
import XCTest
@testable import CicadaApp

/// G279 stage 3: the file holds what is ticked on the screen, and nothing the person was not shown.
@MainActor
final class ShareForSomeoneTests: XCTestCase {
    static let look = try! JSONDecoder().decode(ShareLook.self, from: Data(#"""
    {"title": "Alpha Project", "morePages": 0, "password": "maple-orbit-tin-river-lamp", "pages": [
     {"id": "alpha-project", "name": "Alpha Project", "type": "project", "ticked": true, "more": 0, "lines": [
      {"id": "a1", "kind": "text", "text": "Alpha Project is a small arm that sorts parts by weight.", "date": "2026-05-01", "state": "go", "why": null},
      {"id": "a2", "kind": "fact", "text": "The arm has six joints", "date": "2026-05-01", "state": "go", "why": null},
      {"id": "a3", "kind": "fact", "text": "The motor is a bad pick", "date": "2026-05-02", "state": "others", "why": null},
      {"id": "a4", "kind": "text", "text": "Buy bolts before Friday.", "date": null, "state": "unsourced", "why": null},
      {"id": "a5", "kind": "fact", "text": "It has six joints now", "date": "2026-05-01", "state": "never", "why": "said"},
      {"id": "a6", "kind": "text", "text": "The first arm fell off the desk and nobody saw it.", "date": "2026-05-02", "state": "never", "why": "said"},
      {"id": "", "kind": "fact", "text": "", "date": null, "state": "never", "why": "password"},
      {"id": "", "kind": "fact", "text": "", "date": null, "state": "never", "why": "number"},
      {"id": "", "kind": "fact", "text": "", "date": null, "state": "never", "why": "number"}]},
     {"id": "gripper-part", "name": "Gripper", "type": "concept", "ticked": true, "more": 0, "lines": [
      {"id": "g1", "kind": "fact", "text": "The gripper holds two kilos", "date": "2026-05-03", "state": "go", "why": null}]},
     {"id": "bob-example", "name": "Bob Example", "type": "person", "ticked": false, "more": 0, "lines": [
      {"id": "b1", "kind": "fact", "text": "Bob works in the lab", "date": "2026-05-03", "state": "go", "why": null}]}]}
    """#.utf8))

    private func model(export: @escaping (String, [String], [String: [String]], String?) async throws -> URL = { _, _, _, _ in throw URLError(.unknown) },
                       destination: URL? = nil, confirm: Bool = true) -> ShareModel {
        ShareModel(pages: ["alpha-project"], calls: ShareCalls(look: { _ in Self.look }, export: export,
                                                               destination: { _ in destination }, confirm: { confirm }))
    }

    func testOnlyWhatIsThePersonsIsTickedAndAPersonsPageIsOnlyAName() async {
        let m = model()
        await m.read()
        XCTAssertEqual(m.picks, ["alpha-project": ["a1", "a2"], "gripper-part": ["g1"]])
        XCTAssertEqual(Copy.Share.left(others: m.left(.others), unsourced: m.left(.unsourced), kept: m.kept),
                       "1 line others told you, 1 line with no conversation behind it, 2 lines that repeat a conversation, 1 password, 2 phone numbers")
        XCTAssertFalse(m.ready, "it isn't for anyone yet")
    }

    func testATickAddsALineAndNothingTicksWhatNeverGoes() async {
        let m = model()
        await m.read()
        let page = Self.look.pages[0]
        m.set(page.lines[2], in: page, true)
        XCTAssertTrue(page.lines[4].staysShown)
        m.set(page.lines[4], in: page, true)
        m.set(page.lines[0], in: page, false)
        XCTAssertEqual(m.picks["alpha-project"], ["a2", "a3"])
        m.set(page, false)
        XCTAssertNil(m.picks["alpha-project"], "a page that isn't ticked gives nothing, whatever its lines say")
        XCTAssertEqual(m.left(.unsourced), 0)
        XCTAssertTrue(m.kept.isEmpty)
    }

    func testTheFileIsAskedForWithWhatIsTickedAndItsPasswordIsStillThereAfterwards() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let made = folder.appendingPathComponent("made"), target = folder.appendingPathComponent("Alpha.cicada")
        try Data("file".utf8).write(to: made)
        var sent: (String, [String], [String: [String]], String?)?
        let m = model(export: { sent = ($0, $1, $2, $3); return made }, destination: target)
        await m.read()
        m.to = " Sam "
        await m.export()
        XCTAssertEqual(sent?.0, "Sam")
        XCTAssertEqual(sent?.1, ["alpha-project"], "what was asked for names the file")
        XCTAssertEqual(sent?.2, ["alpha-project": ["a1", "a2"], "gripper-part": ["g1"]])
        XCTAssertEqual(sent?.3, "maple-orbit-tin-river-lamp")
        XCTAssertEqual(m.phase, .saved(target))
        XCTAssertEqual(m.password, "maple-orbit-tin-river-lamp")
        XCTAssertEqual(try Data(contentsOf: target), Data("file".utf8))
    }

    func testChangingYourMindMakesNoFileAndAFailureSaysWhy() async {
        var asked = 0
        let kept = model(export: { _, _, _, _ in asked += 1; throw URLError(.unknown) }, destination: nil)
        await kept.read()
        kept.to = "Sam"
        await kept.export()
        let locked = model(export: { _, _, _, _ in asked += 1; throw URLError(.unknown) },
                           destination: URL(fileURLWithPath: "/tmp/no.cicada"), confirm: false)
        await locked.read()
        locked.to = "Sam"
        await locked.export()
        XCTAssertEqual(asked, 0)
        XCTAssertEqual(locked.phase, .ready)
        let changed = model(export: { _, _, _, _ in throw APIError.httpError(409, #"{"detail": "Something in these pages changed since you looked. Look again, then export."}"#) },
                            destination: URL(fileURLWithPath: "/tmp/no.cicada"))
        await changed.read()
        changed.to = "Sam"
        changed.hasPassword = false
        XCTAssertNil(changed.password)
        await changed.export()
        XCTAssertEqual(changed.phase, .ready)
        XCTAssertEqual(changed.problem, "Something in these pages changed since you looked. Look again, then export.")
    }

    /// The sentence is one a person would say; the exact rule is `said_words`'. What never goes is counted by why.
    func testTheSheetSaysWhatOfAConversationStaysAndWhatElseTheFileHas() async throws {
        let m = model()
        await m.read()
        XCTAssertEqual(m.kept, ["said": 2, "password": 1, "number": 2])
        XCTAssertEqual(m.secret, ["password": 1, "number": 2], "the others are listed, with why")
        XCTAssertEqual(Copy.Share.stays("said"), "Repeats a conversation")
        XCTAssertNil(Copy.Share.stays("password"))
        XCTAssertEqual(Copy.Share.conversations, "Your conversations aren't in the file, and lines that repeat one stay out.")
        XCTAssertEqual(Copy.Share.neverGo(["said": 1, "received": 2, "gone": 1]),
                       "1 line that repeats a conversation, 2 lines somebody sent you, 1 line from a conversation that's gone: never in this file.")
        XCTAssertEqual(Copy.Share.alsoThere("Sam"),
                       "The file also has your name, the day, what kind each page is and which facts link two of them. Sam's name isn't in it.")
        let named = try JSONDecoder().decode(ShareLook.Page.self, from: Data(
            #"{"id": "a", "name": "A", "type": "concept", "ticked": true, "nameStays": true, "more": 0, "lines": []}"#.utf8))
        XCTAssertEqual(named.nameStays, true)
    }

    func testTheFilesNameIsTheProjectsAndCanNameNoFolder() {
        XCTAssertEqual(ShareModel.fileName("Alpha Project"), "Alpha Project.cicada")
        XCTAssertEqual(ShareModel.fileName("../a/b:c"), "a b c.cicada")
        XCTAssertEqual(ShareModel.fileName(" . "), "cicada.cicada")
    }

    func testADeletePreviewSaysWhoHasACopy() throws {
        let preview = try JSONDecoder().decode(ForgetPreview.self, from: Data(#"{"given": [{"to": "Sam", "on": "2026-12-22"}]}"#.utf8))
        XCTAssertEqual(preview.given, [.init(to: "Sam", on: "2026-12-22")])
        XCTAssertEqual(Copy.Share.gave("Sam", "December 22nd"), "You gave something from it to Sam on December 22nd. Sam's copy stays.")
        XCTAssertTrue(try JSONDecoder().decode(ForgetPreview.self, from: Data("{}".utf8)).given.isEmpty)
    }
}
