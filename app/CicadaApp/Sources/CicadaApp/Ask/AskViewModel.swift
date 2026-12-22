import Foundation
import Observation
import CicadaUI

/// One question and what came of it.
struct AskTurn: Identifiable, Equatable {
    enum State: Equatable {
        case asking
        case answered(AskResponse)
        /// The request itself did not complete: a sentence for the person, never an answer.
        case failed(String)
    }

    let id = UUID()
    let question: String
    var state: State = .asking
    /// The answer to the open question under this one (ruling 120), kept so its line and Undo stay where they were tapped.
    var noted: Noted?
    /// *Not now*: it leaves this conversation. Nothing is sent and the question stays open.
    var passed = false

    struct Noted: Equatable {
        let item: InboxItem
        let label: String
        var at = Date()

        static func == (a: Noted, b: Noted) -> Bool { a.item.id == b.item.id && a.label == b.label && a.at == b.at }
    }

    /// The open question to draw under the answer, among those still open. Nil is the usual case.
    func openQuestion(in open: [InboxItem]) -> InboxItem? {
        guard !passed, let id = answer?.question?.id else { return nil }
        return open.first { $0.id == id && HomeQuestions.askable($0) }
    }

    /// What was noted. An answer that was undone or not saved puts its question back among the open ones, and then
    /// nothing is noted.
    func noted(in open: [InboxItem]) -> Noted? {
        noted.flatMap { n in open.contains { $0.id == n.item.id } ? nil : n }
    }

    var answer: AskResponse? { if case .answered(let answer) = state { answer } else { nil } }

    /// What went wrong, in words, whether the request failed or the engine could not answer.
    var failure: String? {
        switch state {
        case .asking: nil
        case .answered(let answer): answer.isEngineFailure ? answer.answer : nil
        case .failed(let message): message
        }
    }
}

/// Backs the ⌘K Ask panel (G52, spec §5.9). `POST /ask` returns a grounded
/// answer with wikilink-style citations and an explicit gap list — this VM
/// owns the request lifecycle plus a small per-bank history ring buffer
/// persisted through `Store.cache` under the `.askHistory` domain (which the
/// Store's own refresh/version-vector plumbing deliberately ignores — see
/// `Sync/Store.swift`).
@Observable
@MainActor
final class AskViewModel {
    private let store: Store

    var question: String = ""
    /// Owner 2026-12-21 — what was asked and answered since the app opened, oldest first, so Ask reads as a conversation.
    /// Each question still goes to the backend on its own: an earlier turn is shown, never sent. Another memory's turns
    /// are never on screen.
    var turns: [AskTurn] { turnsBank == store.bank ? held : [] }
    private var held: [AskTurn] = []
    private var turnsBank: String?
    var isAsking: Bool { turns.contains { $0.state == .asking } }
    /// The last question's answer, once it has one.
    var answer: AskResponse? { turns.last?.answer }
    var history: [AskHistoryEntry] = []

    /// The question, and the open questions this conversation has shown, which do not come up in it again.
    typealias Send = @MainActor (_ question: String, _ shown: [String]) async throws -> AskResponse
    @ObservationIgnored private let send: Send

    /// `send` is injected so a test asks nobody (`APIClient.shared` on a dev machine is the owner's live backend).
    init(store: Store, send: @escaping Send = { try await APIClient.shared.ask(query: $0, shown: $1) }) {
        self.store = store
        self.send = send
    }

    /// Load persisted history for the currently active bank. Called by
    /// `AskPanel.onAppear` — cheap (one disk read) and keeps the VM itself
    /// free of a bootstrap step every caller has to remember to run.
    func loadHistory() async {
        let hit = await store.cache.load(.askHistory, bank: store.bank, as: [AskHistoryEntry].self)
        history = hit?.value ?? []
    }

    /// Submit `question` to `POST /ask`. No-op on a blank/whitespace-only
    /// question. The question joins the conversation at once and its answer, or why there is none, lands under it.
    func ask() async {
        let trimmed = question.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, !isAsking else { return }
        question = ""
        let turn = AskTurn(question: trimmed)
        append(turn)
        await run(turn)
    }

    /// A question that got no answer, asked once more in its own place.
    func askAgain(_ turn: AskTurn) async {
        guard !isAsking, turn.failure != nil, turns.contains(where: { $0.id == turn.id }) else { return }
        set(.asking, on: turn)
        await run(turn)
    }

    private func run(_ turn: AskTurn) async {
        let bank = store.bank
        do {
            let response = try await send(turn.question, turns.compactMap { $0.answer?.question?.id })
            set(.answered(response), on: turn)
            // A failure is no answer to come back to: it would sit in Recent and show the same wall tomorrow. An answer
            // that lands after a switch belongs to the memory it was asked in, never to the one on screen.
            guard !response.isEngineFailure, store.bank == bank else { return }
            history = AskHistory.push(AskHistoryEntry(question: turn.question, askedAt: Date(), answer: response), into: history)
            await store.cache.save(history, etag: nil, domain: .askHistory, bank: bank)
        } catch {
            set(.failed(Self.describe(error)), on: turn)
        }
    }

    /// The open question under `turn`, answered with one tap or passed over.
    func note(_ item: InboxItem, as label: String, on turn: AskTurn) {
        guard let at = held.firstIndex(where: { $0.id == turn.id }) else { return }
        held[at].noted = AskTurn.Noted(item: item, label: label)
    }

    func passOver(_ turn: AskTurn) {
        guard let at = held.firstIndex(where: { $0.id == turn.id }) else { return }
        held[at].passed = true
    }

    private func append(_ turn: AskTurn) {
        if turnsBank != store.bank {
            turnsBank = store.bank
            held = []
        }
        held.append(turn)
    }

    private func set(_ state: AskTurn.State, on turn: AskTurn) {
        guard let at = held.firstIndex(where: { $0.id == turn.id }) else { return }
        held[at].state = state
    }

    /// A question asked before, from Recent or a search row: its kept answer joins the conversation; with none kept, the
    /// question goes to the field.
    func select(_ entry: AskHistoryEntry) {
        guard let answer = entry.answer else { question = entry.question; return }
        question = ""
        if let last = turns.last, last.question == entry.question, last.answer == answer { return }
        append(AskTurn(question: entry.question, state: .answered(answer)))
    }

    /// What the person reads when the request itself failed: a sentence and what to do, never a status code, a raw
    /// body or the system's wording (G199 for the app: the cause is in the log).
    nonisolated static func describe(_ error: Error) -> String {
        if let apiError = error as? APIError {
            switch apiError {
            case .serverUnreachable: return Copy.AskWords.unreachable
            case .httpError(let code, let body): return httpMessage(code: code, body: body)
            case .decodingError: return Copy.AskWords.unreadableAnswer
            }
        }
        if let url = error as? URLError {
            switch url.code {
            case .timedOut: return Copy.AskWords.timedOut
            case .cancelled: return Copy.AskWords.cancelled
            default: return Copy.AskWords.unreachable
            }
        }
        return Copy.AskWords.failed
    }

    /// A refusal the backend wrote for the person (a 4xx with a sentence in `detail`) is shown as written; anything
    /// else, a 5xx above all, is the generic line.
    nonisolated static func httpMessage(code: Int, body: String) -> String {
        guard (400..<500).contains(code),
              let data = body.data(using: .utf8),
              let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let detail = json["detail"] as? String,
              !detail.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              detail.count <= 240 else { return Copy.AskWords.failed }
        return detail
    }
}
