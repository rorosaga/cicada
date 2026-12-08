import XCTest
@testable import CicadaApp

/// Ruling 106 (owner 2026-12-08): a past conversation or write names the agent it came from, with its model when known;
/// a record that names none says "an unknown agent". The app's half of `api/services/agent_name.py`.
final class AgentNameTests: XCTestCase {
    func testAKnownHarnessIsNamedWithItsModel() {
        XCTAssertEqual(AgentName.name(harness: "claude-code"), "Claude Code")
        XCTAssertEqual(AgentName.name(harness: "claude-code", model: "claude-opus-5-5"), "Claude Code (Opus)")
        XCTAssertEqual(AgentName.name(harness: "codex", model: "gpt-5.5-codex"), "Codex (GPT-5.5)")
        XCTAssertEqual(AgentName.name(harness: "gemini-web", model: "gemini-2.5-pro"), "Gemini (2.5 Pro)")
        XCTAssertEqual(AgentName.name(harness: "chatgpt"), "ChatGPT")
        XCTAssertEqual(AgentName.name(harness: "cursor", model: ""), "Cursor")
    }

    func testANameAlreadyWordedIsKeptAndCicadaStaysCicada() {
        XCTAssertEqual(AgentName.name(harness: "Claude Code"), "Claude Code")
        XCTAssertEqual(AgentName.name(harness: "cicada"), "Cicada")
        XCTAssertEqual(AgentName.name(harness: "sleep"), "Cicada")
    }

    func testARecordThatNamesNoAgentSaysSo() {
        for id in [nil, "", "  ", "unknown", "agent", "an agent", "mcp", "other", "Unknown"] {
            XCTAssertEqual(AgentName.name(harness: id), "an unknown agent", id ?? "nil")
            XCTAssertFalse(AgentName.known(id))
        }
        // A model alone does not say where it ran.
        XCTAssertEqual(AgentName.name(harness: "unknown", model: "claude-opus-5-5"), "an unknown agent")
    }

    func testModelShortFollowsTheBackendsRule() {
        XCTAssertEqual(AgentName.modelShort("claude-sonnet-4-5-20250929"), "Sonnet")
        XCTAssertEqual(AgentName.modelShort("anthropic/claude-haiku-4-5"), "Haiku")
        XCTAssertEqual(AgentName.modelShort("o3"), "o3")
        XCTAssertEqual(AgentName.modelShort("gpt-4o-mini"), "GPT-4")
        XCTAssertEqual(AgentName.modelShort("kimi-k3"), "kimi-k3")
        XCTAssertNil(AgentName.modelShort(nil))
        XCTAssertNil(AgentName.modelShort(" "))
    }

    func testCapAndPossessive() {
        XCTAssertEqual(AgentName.cap("an unknown agent"), "An unknown agent")
        XCTAssertEqual(AgentName.cap("another Claude Code session"), "Another Claude Code session")
        XCTAssertEqual(AgentName.cap("a script"), "A script")
        XCTAssertEqual(AgentName.cap("claude.ai"), "claude.ai")
        XCTAssertEqual(AgentName.cap("Codex"), "Codex")
        XCTAssertEqual(AgentName.possessive("Claude Code"), "Claude Code's")
        XCTAssertEqual(AgentName.possessive("an unknown agent"), "an unknown agent's")
        XCTAssertEqual(AgentName.possessive("Claude Code (Opus)"), "Claude Code (Opus)'s")
        XCTAssertEqual(AgentName.possessive("Agents"), "Agents'")
    }

    func testAnAddedByModelIdIsNotNamedAsAnAgent() {
        XCTAssertEqual(AgentName.addedByLabel("claude-code"), "Claude Code")
        XCTAssertEqual(AgentName.addedByLabel("cicada"), "Cicada")
        XCTAssertNil(AgentName.addedByLabel("gpt-5.4-mini"))
        XCTAssertNil(AgentName.addedByLabel("unknown"))
    }
}
