import Foundation
import Observation
import CicadaUI

/// Owner 2026-12-01 — bring the memory another AI app holds, one provider at a time: copy a prompt tuned to that app,
/// open it, paste its answer, see what is new, add it. The backend owns the prompts, the reading of the answer and
/// the write (`api/services/memory_import.py`); this file is the wire and the flow's state. Not a Store domain: a
/// one-time act (ruling 58), fetched on demand, nothing cached between visits.
struct MemoryProvider: Codable, Identifiable, Equatable, Sendable {
    let id: String
    let name: String
    let chatURL: String?
    let memoryURL: String?
    let prompt: String

    enum CodingKeys: String, CodingKey {
        case id, name, prompt
        case chatURL = "chat_url"
        case memoryURL = "memory_url"
    }

    /// The bundled mark (`Resources/logos`); nil draws the neutral glyph.
    var logo: String? {
        switch id {
        case "claude": "claude"
        case "chatgpt": "openai"
        case "gemini": "gemini"
        case "perplexity": "perplexity"
        case "grok": "grok"
        case "copilot": "copilot"
        case "meta": "meta-infinity"
        default: nil
        }
    }

    var isOther: Bool { id == "other" }
}

struct MemoryImportItem: Codable, Equatable, Sendable, Hashable {
    let text: String
    let basis: String
    let date: String?
    let known: Bool

    var inferred: Bool { basis == "inferred" }
}

struct MemoryImportSection: Codable, Equatable, Sendable, Identifiable {
    let kind: String
    let title: String
    let page: String?
    let items: [MemoryImportItem]

    var id: String { "\(kind):\(title)" }
    var fresh: [MemoryImportItem] { items.filter { !$0.known } }
}

struct MemoryImportCounts: Codable, Equatable, Sendable {
    let facts: Int
    let new: Int
    let known: Int
    let inferred: Int
    let people: Int
    let projects: Int
    let topics: Int
}

struct MemoryImportPreview: Codable, Equatable, Sendable {
    let provider: String
    let sections: [MemoryImportSection]
    let counts: MemoryImportCounts
    let truncated: Bool
    let dropped: Int
}

struct MemoryImportAdded: Codable, Equatable, Sendable {
    let episodeId: String?
    let facts: Int
    let counts: MemoryImportCounts

    enum CodingKeys: String, CodingKey {
        case facts, counts
        case episodeId = "episode_id"
    }
}

struct MemoryImportUndone: Codable, Equatable, Sendable {
    let episodeId: String
    let was: String

    enum CodingKeys: String, CodingKey {
        case was
        case episodeId = "episode_id"
    }
}

/// On a protocol so the flow's tests fake it.
protocol MemoryImportAPI: Sendable {
    func fetchMemoryProviders() async throws -> [MemoryProvider]
    func previewMemoryImport(provider: String, answer: String) async throws -> MemoryImportPreview
    func addMemoryImport(provider: String, answer: String, includeInferred: Bool) async throws -> MemoryImportAdded
    func undoMemoryImport(episodeId: String) async throws -> MemoryImportUndone
}

/// The flow's state, shared by onboarding and the Sources page so the two can never differ. Each step has one
/// primary action (`step`), and only the current step's button is filled.
@MainActor
@Observable
final class MemoryImportModel {
    enum Step: Int, Comparable {
        case copy, open, paste
        static func < (a: Step, b: Step) -> Bool { a.rawValue < b.rawValue }
    }

    enum Phase: Equatable {
        case steps
        case reading
        case preview(MemoryImportPreview)
        case adding(MemoryImportPreview)
        case added(MemoryImportAdded)
        case undone(read: Bool)
        case failed(String)
    }

    private let api: MemoryImportAPI
    private(set) var providers: [MemoryProvider] = []
    private(set) var loadFailed = false
    var selected: MemoryProvider? {
        didSet { if selected?.id != oldValue?.id { reset() } }
    }
    private(set) var copied = false
    private(set) var opened = false
    var answer = "" {
        didSet { if case .failed = phase { phase = .steps } }
    }
    private(set) var phase: Phase = .steps
    /// Every import this model added and did not take back, across app switches (the phase resets on each): what
    /// onboarding's Done counts as brought in, so it offers the first read (2026-12-03 rehearsal: two imports, and Done
    /// still said "tonight").
    private(set) var addedEpisodes: Set<String> = []
    /// What the imports held, by section (a person, a project, a topic): what Home's first questions are about.
    private(set) var addedSections: [MemoryImportSection] = []
    var includeGuesses = true

    init(api: MemoryImportAPI = APIClient.shared) {
        self.api = api
    }

    /// The step whose button is the primary one: the first not yet done. Pasting an answer at any point jumps to it.
    var step: Step {
        if !answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return .paste }
        if !copied { return .copy }
        if !opened, selected?.chatURL != nil { return .open }
        return .paste
    }

    /// The flow is under way (an app chosen, nothing added yet): its own step button is the screen's one primary,
    /// so a host's Continue steps back to a quiet link meanwhile.
    var holdsPrimary: Bool {
        guard selected != nil else { return false }
        switch phase {
        case .added, .undone: return false
        default: return true
        }
    }

    var canPreview: Bool { !answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && phase == .steps }

    func load() async {
        guard providers.isEmpty else { return }
        do {
            providers = try await api.fetchMemoryProviders()
            loadFailed = false
        } catch {
            loadFailed = true
        }
    }

    func reset() {
        copied = false
        opened = false
        answer = ""
        includeGuesses = true
        phase = .steps
    }

    func copyPrompt() {
        guard let selected else { return }
        AppPasteboard.copy(selected.prompt)
        copied = true
    }

    /// The provider's chat, in the person's own browser. Copy comes first so the prompt is ready to paste there.
    func openProvider(using open: (URL) -> Void) {
        guard let selected, let raw = selected.chatURL, let url = URL(string: raw) else { return }
        if !copied { copyPrompt() }
        open(url)
        opened = true
    }

    func pasteFromClipboard() {
        guard let text = AppPasteboard.string(), !text.isEmpty else { return }
        answer = text
    }

    func preview() async {
        guard let selected, canPreview else { return }
        phase = .reading
        do {
            let result = try await api.previewMemoryImport(provider: selected.id, answer: answer)
            phase = result.sections.isEmpty ? .failed(Copy.MemoryImport.nothingRead(selected.name)) : .preview(result)
        } catch {
            phase = .failed(Copy.MemoryImport.couldNotRead)
        }
    }

    func backToSteps() { phase = .steps }

    func add() async {
        guard let selected, case .preview(let preview) = phase else { return }
        phase = .adding(preview)
        do {
            let added = try await api.addMemoryImport(provider: selected.id, answer: answer,
                                                      includeInferred: includeGuesses)
            if let id = added.episodeId { addedEpisodes.insert(id) }
            addedSections = preview.sections + addedSections
            phase = .added(added)
        } catch {
            phase = .failed(Copy.MemoryImport.couldNotAdd)
        }
    }

    func undo() async {
        guard case .added(let added) = phase, let id = added.episodeId else { return }
        do {
            let undone = try await api.undoMemoryImport(episodeId: id)
            addedEpisodes.remove(id)
            if addedEpisodes.isEmpty { addedSections = [] }
            phase = .undone(read: undone.was == "read")
        } catch {
            phase = .failed(Copy.MemoryImport.couldNotUndo)
        }
    }

    /// What Add will write, for its label: the new facts, less the guesses when they are left out.
    static func toAdd(_ preview: MemoryImportPreview, includeGuesses: Bool) -> Int {
        includeGuesses ? preview.counts.new : preview.counts.new - preview.counts.inferred
    }
}

extension APIClient: MemoryImportAPI {}
