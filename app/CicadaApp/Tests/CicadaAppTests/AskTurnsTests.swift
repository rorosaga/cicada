import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-21: Ask reads as a conversation, and an answer says once what it rests on. Placeholders only; every
/// answer is made up here and nothing is asked of a backend.
@MainActor
final class AskTurnsTests: XCTestCase {
    private func store() -> Store {
        Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)),
              api: FakeSyncAPI())
    }

    private func citation(_ id: String, _ episodes: [String]) -> AskCitation {
        AskCitation(entityId: id, entityName: id.capitalized, filePath: "", snippet: "", sourceEpisodes: episodes)
    }

    func testAQuestionStandsAtOnceAndItsAnswerLandsUnderIt() async {
        let asked = Asked()
        let vm = AskViewModel(store: store(), send: { query, _ in asked.queries.append(query); return AskResponse(answer: "Yes.", confidence: 0.7) })
        vm.question = "  First?  "
        await vm.ask()
        vm.question = "Second?"
        await vm.ask()
        XCTAssertEqual(vm.turns.map(\.question), ["First?", "Second?"], "earlier questions stay above")
        XCTAssertEqual(asked.queries, ["First?", "Second?"], "each is sent alone, with nothing of the one before")
        XCTAssertEqual(vm.question, "", "the field is free")
        XCTAssertFalse(vm.isAsking)
        vm.question = "   "
        await vm.ask()
        XCTAssertEqual(vm.turns.count, 2)
    }

    func testAFailedQuestionStaysWithItsReasonAndCanBeAskedAgain() async {
        let asked = Asked()
        let vm = AskViewModel(store: store(), send: { query, _ in
            asked.queries.append(query)
            if asked.queries.count == 1 { throw URLError(.timedOut) }
            return AskResponse(answer: "Here.", confidence: 0.9)
        })
        vm.question = "Where?"
        await vm.ask()
        XCTAssertEqual(vm.turns.first?.failure, Copy.AskWords.timedOut)
        XCTAssertTrue(vm.history.isEmpty, "a failure is no answer to come back to")
        vm.question = "typed meanwhile"
        await vm.askAgain(vm.turns[0])
        XCTAssertEqual(vm.turns.count, 1, "answered in its own place")
        XCTAssertEqual(vm.turns[0].answer?.answer, "Here.")
        XCTAssertEqual(vm.question, "typed meanwhile")
        await vm.askAgain(vm.turns[0])
        XCTAssertEqual(asked.queries.count, 2, "an answered question is not asked again")
    }

    func testAnEngineThatCouldNotAnswerIsAFailureInItsOwnWords() {
        let turn = AskTurn(question: "Q", state: .answered(AskResponse(answer: "Try later.", confidence: 0, failure: "timeout")))
        XCTAssertEqual(turn.failure, "Try later.")
        XCTAssertNil(AskTurn(question: "Q", state: .answered(AskResponse(answer: "A", confidence: 0))).failure)
    }

    func testAnotherMemorysTurnsNeverShowAndALateAnswerIsNotKeptThere() async {
        let store = store()
        store.bank = "alpha"
        let vm = AskViewModel(store: store, send: { _, _ in
            await MainActor.run { store.bank = "beta" }
            return AskResponse(answer: "From alpha.", confidence: 0.9)
        })
        vm.question = "Q"
        await vm.ask()
        XCTAssertTrue(vm.turns.isEmpty, "the switch happened while it was asking")
        XCTAssertNil(vm.answer)
        XCTAssertTrue(vm.history.isEmpty)
    }

    func testAPageIsNamedOnceWithOneDayPerConversationAndConversationsFollow() {
        let answer = AskResponse(answer: "A", confidence: 0.7,
                                 citations: [citation("alpha", ["ep_2026-10-01_001", "ep_2026-10-02_001"]),
                                             citation("beta", []), citation("alpha", ["ep_2026-10-02_001", "ep_2026-10-03_001"])],
                                 conversations: [AskConversation(episodeId: "ep_2026-10-04_001", title: "Talk", day: "2026-10-04")])
        XCTAssertEqual(answer.pageSources.map(\.id), ["alpha", "beta"])
        XCTAssertEqual(answer.pageSources[0].chips.map(\.episode), ["ep_2026-10-01_001", "ep_2026-10-02_001", "ep_2026-10-03_001"])
        XCTAssertEqual(answer.sourceRows.map(\.id), ["page:alpha", "page:beta", "conversation:ep_2026-10-04_001"])
        XCTAssertTrue(AskResponse(answer: "Nothing.", confidence: 0, gaps: ["Alpha"]).sourceRows.isEmpty,
                      "nothing known: no list and no line about how sure")
    }

    func testTheLineOverTheSourcesSaysHowSureAndWhatItRestsOn() {
        XCTAssertEqual(Copy.AskWords.basis(confidence: "fairly confident", pages: 3, conversations: 1),
                       "Fairly confident, from 3 pages and 1 conversation")
        XCTAssertEqual(Copy.AskWords.basis(confidence: "unsure", pages: 1, conversations: 0), "Unsure, from 1 page")
        XCTAssertEqual(Copy.AskWords.basis(confidence: "doubtful", pages: 0, conversations: 0), "Doubtful")
        XCTAssertFalse(Copy.AskWords.askAnother.lowercased().contains("follow"), "each question is sent alone")
    }

    func testASourcesHoverIsItsWordsNeverItsMarkdown() {
        XCTAssertEqual(AskSourceWords.about("## Summary Alpha is a plan. ## Facts - [x] y"), "Alpha is a plan.")
        XCTAssertNil(AskSourceWords.about("```yaml"))
    }

    private func span(_ json: String) throws -> EpisodeSpan {
        try JSONDecoder().decode(EpisodeSpan.self, from: Data(json.utf8))
    }

    /// The rows say "7 Nov", so the answer over them says the day in words too.
    func testAnAnswersDaysReadInWords() throws {
        let now = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-22T12:00:00Z"))
        func read(_ text: String, _ region: String = "GB") -> String {
            DayWords.inText(text, now: now, locale: Locale(identifier: "en_\(region)"))
        }
        XCTAssertEqual(read("The arm was assembled on 2026-11-07, and the demo is due (2027-01-02)."),
                       "The arm was assembled on November 7th, and the demo is due (January 2nd, 2027).")
        XCTAssertEqual(read("The arm was assembled on **2026-11-07**.", "US"), "The arm was assembled on **November 7th**.")
        XCTAssertEqual(read("The arm was tested from 2026-11-07 to 2026-11-09."),
                       "The arm was tested from November 7th to November 9th.")
        XCTAssertEqual(read("El brazo quedó montado el 2026-11-07 y la cámara se movió después.", "ES"),
                       "El brazo quedó montado el 7 de noviembre y la cámara se movió después.")
        for kept in ["The plan says \u{201C}assembled by 2026-11-09\u{201D}.", "See https://example.com/2026-11-07 for it.",
                     "The file is `notes 2026-11-07.md` there.", "It is ep_2026-11-07_001 in the record.",
                     "It ran at 2026-11-07T10:00 that day.", "There is no 2026-02-30 at all.", "[here](x/2026-11-07)",
                     "Dijo \u{AB}listo el 2026-11-09\u{BB}.", "> ship on 2026-11-09"] {
            XCTAssertEqual(read(kept), kept)
        }
    }

    /// Owner 2026-12-21: under a source, its sentence, who said it and when.
    func testAQuoteSaysTheStoredWordsAndWhoReallySaidThem() throws {
        let lead = EvidenceChipModel(source: .stored(Evidence(episode: "ep_2026-10-01_001", start: 0, end: 9, kind: .user)))
        let mine = try XCTUnwrap(AskQuote.of(lead, span(#"{"episode":"ep_2026-10-01_001","text":"the plan ","kind":"user","harness":"claude-code"}"#)))
        XCTAssertEqual(mine.words, "the plan")
        XCTAssertEqual(mine.said, Copy.Provenance.youSaid)
        XCTAssertEqual(mine.chip.episode, "ep_2026-10-01_001", "its day leaves the row's end: said once")
        let feed = try XCTUnwrap(AskQuote.of(lead, span(#"{"text":"a post","kind":"user","origin":"rss"}"#)))
        XCTAssertEqual(feed.said, EvidenceSpeaker.sourceSpeaker("rss") ?? Copy.Provenance.youSaid)
        let agent = try XCTUnwrap(AskQuote.of(lead, span(#"{"text":"done","kind":"assistant","harness":"claude-code"}"#)))
        XCTAssertEqual(agent.said, "Claude Code replied")
        let typed = try XCTUnwrap(AskQuote.of(lead, span(#"{"text":"please review","kind":"assistant","harness":"claude-code","typedByAgent":true}"#)))
        XCTAssertEqual(typed.said, "From another agent", "the app that received it did not say it")
        XCTAssertNil(typed.meta.harness, "nor does it lend its mark")
    }

    /// Only words that support this answer are quoted: the claim nearest the question is a day, never the quote.
    func testOnlyWordsThatSupportTheAnswerMayBeQuoted() throws {
        let nearest = Evidence(episode: "ep_2026-10-19_001", start: 0, end: 9, kind: .user)
        let says = Evidence(episode: "ep_2026-10-20_001", start: 4, end: 20, kind: .user)
        func source(_ support: [Evidence]) throws -> AskSource {
            try XCTUnwrap(AskResponse(answer: "A", confidence: 1, citations: [
                AskCitation(entityId: "alpha", entityName: "Alpha", filePath: "", snippet: "",
                            sourceEpisodes: [nearest.episode], claimId: "clm_1", evidence: [nearest], support: support),
            ]).pageSources.first)
        }
        XCTAssertEqual(try source([says]).support.map(\.episode), [says.episode])
        XCTAssertEqual(try source([says]).chips.map(\.episode), [says.episode, nearest.episode])
        XCTAssertTrue(try source([]).support.isEmpty, "days alone")
        XCTAssertEqual(try source([]).chips.map(\.episode), [nearest.episode])
        let older = try JSONDecoder().decode(AskCitation.self, from: Data(#"{"entityId":"alpha","evidence":[]}"#.utf8))
        XCTAssertTrue(older.support.isEmpty, "a backend from before says nothing, so nothing is quoted")
    }

    func testAConversationBringsItsOwnWordsAndAnOlderBackendNone() throws {
        let json = #"{"episodeId":"ep_2026-10-19_001","title":"The plan","day":"2026-10-19","support":[{"episode":"ep_2026-10-19_001","start":6,"end":40,"kind":"user","hash":"abc"}]}"#
        let said = try JSONDecoder().decode(AskConversation.self, from: Data(json.utf8))
        XCTAssertEqual(said.support.map(\.start), [6])
        let older = try JSONDecoder().decode(AskConversation.self, from: Data(#"{"episodeId":"ep_2026-10-19_001"}"#.utf8))
        XCTAssertTrue(older.support.isEmpty)
    }

    func testHeldMovedOrEmptyWordsAreNeverQuoted() throws {
        let lead = EvidenceChipModel(source: .stored(Evidence(episode: "ep_2026-10-01_001", start: 0, end: 9, kind: .user)))
        XCTAssertNil(AskQuote.of(lead, try span(#"{"text":"secret","held":true}"#)))
        XCTAssertNil(AskQuote.of(lead, try span(#"{"text":"other words","stale":true}"#)))
        XCTAssertNil(AskQuote.of(lead, try span(#"{"text":"  "}"#)))
        let mention = EvidenceChipModel(source: .mention(episode: "ep_2026-10-01_001", subjectId: "alpha"))
        XCTAssertNil(AskQuote.of(mention, try span(#"{"text":"words"}"#)), "a page only mentioned there has no words of its own")
    }

    /// A deleted or held-back conversation's words leave the screen: every forget asks for them again.
    func testForgettingTheSpansMovesTheRevisionTheRowsReadFrom() {
        let cache = ProvenanceCache()
        let before = cache.spansRevision
        cache.forgetSpans()
        XCTAssertNotEqual(cache.spansRevision, before)
        let after = cache.spansRevision
        cache.reset()
        XCTAssertNotEqual(cache.spansRevision, after)
    }

    /// The field goes to the foot of the page for a conversation and stays the same view (a layout, never an `if`).
    func testOnlyHomesAskWithATurnIsAConversation() async {
        let vm = AskViewModel(store: store(), send: { _, _ in AskResponse(answer: "A", confidence: 1) })
        let model = FindPaletteModel(store: store(), ask: vm, keepsRecents: false)
        model.setMode(.ask)
        XCTAssertFalse(FindPanelBody.isConversation(placement: .page, model: model))
        vm.question = "Q"
        await vm.ask()
        XCTAssertTrue(FindPanelBody.isConversation(placement: .page, model: model))
        XCTAssertFalse(FindPanelBody.isConversation(placement: .palette, model: model))
        model.setMode(.find)
        XCTAssertFalse(FindPanelBody.isConversation(placement: .page, model: model))
    }

    private final class Asked { var queries: [String] = [] }
}
