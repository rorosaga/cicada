import XCTest
@testable import CicadaApp

/// Owner 2026-12-01 — bringing another AI app's memory in: one primary button per step, a preview before anything is
/// written, Undo after. Made-up data only.
@MainActor
final class MemoryImportTests: XCTestCase {
    final class FakeAPI: MemoryImportAPI, @unchecked Sendable {
        var added: [(String, String, Bool)] = []
        var undone: [String] = []
        let preview: MemoryImportPreview

        init(preview: MemoryImportPreview) { self.preview = preview }

        func fetchMemoryProviders() async throws -> [MemoryProvider] {
            [MemoryProvider(id: "chatgpt", name: "ChatGPT", chatURL: "https://chatgpt.com/", memoryURL: nil, prompt: "P"),
             MemoryProvider(id: "other", name: "Another app", chatURL: nil, memoryURL: nil, prompt: "P2")]
        }

        func previewMemoryImport(provider: String, answer: String) async throws -> MemoryImportPreview { preview }

        func addMemoryImport(provider: String, answer: String, includeInferred: Bool) async throws -> MemoryImportAdded {
            added.append((provider, answer, includeInferred))
            return MemoryImportAdded(episodeId: "ep_2026-12-01_001", facts: includeInferred ? 3 : 2,
                                     counts: preview.counts)
        }

        func undoMemoryImport(episodeId: String) async throws -> MemoryImportUndone {
            undone.append(episodeId)
            return MemoryImportUndone(episodeId: episodeId, was: "unread")
        }
    }

    static let counts = MemoryImportCounts(facts: 4, new: 3, known: 1, inferred: 1, people: 1, projects: 1, topics: 0)
    static let preview = MemoryImportPreview(
        provider: "chatgpt",
        sections: [MemoryImportSection(kind: "person", title: "Bob Example", page: nil,
                                       items: [MemoryImportItem(text: "Runs a bakery", basis: "stated", date: "2024",
                                                                known: false)])],
        counts: counts, truncated: false, dropped: 0)

    func testEachStepHasOnePrimaryAndPastingJumpsToTheLast() async {
        let model = MemoryImportModel(api: FakeAPI(preview: Self.preview))
        await model.load()
        model.selected = model.providers[0]
        XCTAssertEqual(model.step, .copy)
        model.copyPrompt()
        XCTAssertEqual(AppPasteboard.string(), "P")
        XCTAssertEqual(model.step, .open)
        var opened: URL?
        model.openProvider { opened = $0 }
        XCTAssertEqual(opened?.absoluteString, "https://chatgpt.com/")
        XCTAssertEqual(model.step, .paste)
        XCTAssertFalse(model.canPreview)

        model.selected = model.providers[1]
        XCTAssertEqual(model.step, .copy, "a new app starts over")
        model.answer = "## topic: X\n- a"
        XCTAssertEqual(model.step, .paste, "an answer already pasted needs no earlier step")
        XCTAssertTrue(model.canPreview)
    }

    func testAnOtherAppHasNoOpenStep() async {
        let model = MemoryImportModel(api: FakeAPI(preview: Self.preview))
        await model.load()
        model.selected = model.providers[1]
        model.copyPrompt()
        XCTAssertEqual(model.step, .paste)
    }

    func testPreviewThenAddThenUndo() async {
        let api = FakeAPI(preview: Self.preview)
        let model = MemoryImportModel(api: api)
        await model.load()
        model.selected = model.providers[0]
        model.answer = "## person: Bob Example\n- [stated] Runs a bakery (2024)"
        await model.preview()
        XCTAssertEqual(model.phase, .preview(Self.preview))
        XCTAssertTrue(api.added.isEmpty, "a preview writes nothing")
        XCTAssertEqual(MemoryImportModel.toAdd(Self.preview, includeGuesses: true), 3)
        XCTAssertEqual(MemoryImportModel.toAdd(Self.preview, includeGuesses: false), 2)
        model.includeGuesses = false
        await model.add()
        XCTAssertEqual(api.added.first?.2, false)
        guard case .added(let added) = model.phase else { return XCTFail("added") }
        XCTAssertEqual(added.facts, 2)
        XCTAssertEqual(model.addedEpisodes, ["ep_2026-12-01_001"], "onboarding's Done counts it as brought in")
        await model.undo()
        XCTAssertEqual(api.undone, ["ep_2026-12-01_001"])
        XCTAssertEqual(model.phase, .undone(read: false))
        XCTAssertTrue(model.addedEpisodes.isEmpty, "taken back, it is no longer brought in")
    }

    func testTheHeadlineSaysWhatIsNewOnce() {
        XCTAssertEqual(MemoryImportFlow.headline(Self.counts), "3 facts · 1 person · 1 project")
    }

    func testProvidersDecodeFromTheWire() throws {
        let json = #"[{"id":"claude","name":"Claude","chat_url":"https://claude.ai/new","memory_url":null,"prompt":"x"}]"#
        let providers = try JSONDecoder().decode([MemoryProvider].self, from: Data(json.utf8))
        XCTAssertEqual(providers.first?.chatURL, "https://claude.ai/new")
        XCTAssertEqual(providers.first?.logo, "claude")
    }
}
