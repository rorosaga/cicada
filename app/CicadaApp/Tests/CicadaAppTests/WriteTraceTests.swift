import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G118 slice 3, the app half: a belief's and a History row's trace decode from the wire (`TraceModel`), each status
/// has its own quiet mark, only the person's own words open the Reader, and a write with no trace draws nothing.
final class WriteTraceTests: XCTestCase {
    private func claim(_ trace: String?) throws -> Claim {
        let extra = trace.map { #", "trace": \#($0)"# } ?? ""
        let json = #"{"id": "clm_2026-12-07_001", "text": "Uses alpha-project", "subject": "bob-example", "authoredBy": "claude-code"\#(extra)}"#
        return try JSONDecoder().decode(Claim.self, from: Data(json.utf8))
    }

    private func row(_ trace: String?) throws -> EntityHistoryEntry {
        let extra = trace.map { #", "trace": \#($0)"# } ?? ""
        let json = #"{"date": "2026-12-07", "changeType": "updated", "description": "agent edit", "author": "claude-code", "sessions": ["ses_a"], "via": "agent", "bucket": "agents"\#(extra)}"#
        return try JSONDecoder().decode(EntityHistoryEntry.self, from: Data(json.utf8))
    }

    private let asked = #"{"status": "asked", "call": "toolu_01", "tool": "cicada_write_claim", "by": "typed", "episode": "ep_2026-12-07_004", "start": 120, "end": 168}"#

    func testAnAskedTraceDecodesOnABeliefAndOpensThePersonsWords() throws {
        let c = try claim(asked)
        XCTAssertEqual(c.trace?.status, .asked)
        XCTAssertEqual(c.trace?.call, "toolu_01")
        XCTAssertEqual(c.trace?.tool, "cicada_write_claim")
        XCTAssertEqual(TraceWords.label(c.trace), "You asked for this")
        let target = try XCTUnwrap(TraceWords.target(c.trace, subjectId: c.subject))
        XCTAssertEqual(target.episode, "ep_2026-12-07_004")
        XCTAssertEqual(target.focus, .span(start: 120, end: 168, hash: nil, derived: false))
        XCTAssertEqual(target.subjectId, "bob-example")
        XCTAssertEqual(TraceWords.help(c.trace!), Copy.WriteTrace.askedHelp)
    }

    func testAnAskedTraceDecodesOnAHistoryRowAndStepsShowInConversationAside() throws {
        let r = try row(asked)
        XCTAssertEqual(r.trace?.status, .asked)
        XCTAssertTrue(TraceWords.opensConversation(r.trace))
        XCTAssertNotNil(TraceWords.target(r.trace, subjectId: "bob-example"))
        // It survives the app's own encode (the History pager's cache round trip).
        let again = try JSONDecoder().decode(EntityHistoryEntry.self, from: JSONEncoder().encode(r))
        XCTAssertEqual(again.trace, r.trace)
    }

    func testAskedWithoutItsWordsIsAMarkThatOpensNothing() throws {
        let c = try claim(#"{"status": "asked", "call": "toolu_02", "by": "typed", "episode": "ep_2026-12-07_004"}"#)
        XCTAssertEqual(TraceWords.label(c.trace), "You asked for this")
        XCTAssertNil(TraceWords.target(c.trace, subjectId: c.subject))
        XCTAssertFalse(TraceWords.opensConversation(c.trace))
        XCTAssertEqual(TraceWords.help(c.trace!), Copy.WriteTrace.askedNoWordsHelp)
    }

    func testAnAgentOrScriptTraceNamesWhoAskedAndNeverOpensTheirWordsAsThePersons() throws {
        let peer = try claim(#"{"status": "agent", "call": "toolu_03", "by": "peer", "episode": "ep_x", "start": 0, "end": 40}"#)
        // An older backend sends no `asker`: the record does not say which agent (ruling 106).
        XCTAssertEqual(TraceWords.label(peer.trace), "An unknown agent asked")
        XCTAssertEqual(TraceWords.help(peer.trace!), "An unknown agent started the turn that wrote this, not you.")
        XCTAssertNil(TraceWords.target(peer.trace, subjectId: peer.subject))
        let named = try claim(#"{"status": "agent", "call": "toolu_09", "by": "peer", "asker": "another Claude Code session"}"#)
        XCTAssertEqual(named.trace?.asker, "another Claude Code session")
        XCTAssertEqual(TraceWords.label(named.trace), "Another Claude Code session asked")
        XCTAssertEqual(TraceWords.help(named.trace!), "Another Claude Code session started the turn that wrote this, not you.")
        let script = try row(#"{"status": "agent", "call": "toolu_04", "by": "headless", "episode": "ep_x", "start": 0, "end": 40}"#)
        XCTAssertEqual(TraceWords.label(script.trace), "A script asked")
        XCTAssertFalse(TraceWords.opensConversation(script.trace))
    }

    func testUnaskedAndPendingEachHaveTheirOwnQuietMark() throws {
        let unasked = try claim(#"{"status": "unasked", "call": "toolu_05", "by": "none", "episode": "ep_x"}"#)
        XCTAssertEqual(TraceWords.label(unasked.trace), "Done unasked")
        XCTAssertNil(TraceWords.target(unasked.trace, subjectId: nil))
        let pending = try row(#"{"status": "pending", "call": "toolu_06"}"#)
        XCTAssertEqual(TraceWords.label(pending.trace), "Not read yet")
        XCTAssertEqual(TraceWords.help(pending.trace!), Copy.WriteTrace.pendingHelp)
        XCTAssertFalse(TraceWords.opensConversation(pending.trace))
    }

    func testNoTraceDrawsNothing() throws {
        XCTAssertNil(try claim(nil).trace)
        XCTAssertNil(try claim("null").trace)
        XCTAssertNil(try row(nil).trace)
        XCTAssertNil(TraceWords.label(nil))
        XCTAssertNil(TraceWords.target(nil, subjectId: "bob-example"))
    }

    func testANewerStatusOrABadShapeNeverFailsTheBeliefAndDrawsNothing() throws {
        let newer = try claim(#"{"status": "delegated", "call": "toolu_07"}"#)
        XCTAssertEqual(newer.trace?.status, .unknown)
        XCTAssertNil(TraceWords.label(newer.trace))
        XCTAssertNil(try claim(#""asked""#).trace)
        let reversed = try claim(#"{"status": "asked", "call": "toolu_08", "episode": "ep_x", "start": 50, "end": 10}"#)
        XCTAssertNil(TraceWords.target(reversed.trace, subjectId: nil))
    }

    /// The marks' own words name no provider; the agent that asked is the server's words (ruling 106), not the copy's.
    func testTheMarksCopyHasNoEmDashAndNamesNoProvider() {
        let words = [Copy.WriteTrace.asked, Copy.WriteTrace.agent("An unknown agent"), Copy.WriteTrace.script,
                     Copy.WriteTrace.unasked, Copy.WriteTrace.pending, Copy.WriteTrace.askedHelp,
                     Copy.WriteTrace.askedNoWordsHelp, Copy.WriteTrace.agentHelp("A script"),
                     Copy.WriteTrace.unaskedHelp, Copy.WriteTrace.pendingHelp]
        for w in words {
            XCTAssertFalse(w.contains("\u{2014}"), w)
            for provider in ["Claude", "Codex", "ChatGPT", "Gemini", "Ollama", "OpenAI", "Anthropic"] {
                XCTAssertFalse(w.contains(provider), w)
            }
        }
    }
}
