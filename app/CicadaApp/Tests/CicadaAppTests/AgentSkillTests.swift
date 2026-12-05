import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G76 (2026-12-05): the Agents page's Agent skill row reads `cicada skill status --json` and says it in words.
final class AgentSkillTests: XCTestCase {
    private func output(_ json: String, status: Int32 = 0) -> ChildProcess.Output {
        ChildProcess.Output(status: status, stdout: json + "\n", stderr: "")
    }

    private let envelope = """
    {"schema": "cicada.cli/1", "command": "skill status", "ok": true, "code": null, "bank": null, "data": {"agents": [\
    {"id": "claude-code", "label": "Claude Code", "found": true, "skill": {"state": "plugin", "path": null}, \
    "hooks": {"state": "plugin", "path": null}}, \
    {"id": "codex", "label": "Codex", "found": true, "skill": {"state": "missing", "path": "/x/.agents/skills/cicada"}, \
    "hooks": {"state": "on", "path": "/x/.codex/hooks.json"}}, \
    {"id": "cursor", "label": "Cursor", "found": true, "skill": {"state": "conflict", "path": "/x"}, \
    "hooks": {"state": "off", "path": null}}, \
    {"id": "hermes", "label": "Hermes", "found": false}], \
    "write": [], "remove": [], "conflicts": ["/x"], "dry_run": false}, "text": "", "warnings": [], "version": "1"}
    """

    func testTheReportReadsAsWordsAndOffersSetUpOnlyWhenItWouldChangeSomething() {
        guard case .report(let report) = AgentSkill.parse(output(envelope)) else { return XCTFail("no report") }
        XCTAssertEqual(report.have.map(\.id), ["claude-code"])
        XCTAssertEqual(report.missing.map(\.id), ["codex"])
        XCTAssertTrue(report.canSetUp)
        XCTAssertEqual(Copy.agentSkillDetail(.report(report)),
                       "In Claude Code. Updates with Cicada. Not set up in Codex. Cursor already has another skill "
                       + "named cicada; Cicada left it alone.")
        XCTAssertFalse(Copy.agentSkillDetail(.report(report)).contains("\u{2014}"))
    }

    func testARefusalOrNoAnswerIsSaidNotHidden() {
        let refused = #"{"ok": false, "code": "person_only", "data": null, "text": "acts as the person"}"#
        XCTAssertEqual(AgentSkill.parse(output(refused, status: 1)), .failed("acts as the person"))
        XCTAssertEqual(AgentSkill.parse(output("not json")), .failed(Copy.agentSkillNoAnswer))
    }

    func testTheAppRunsTheCommandAsThePersonNotAsAnAgentsShell() {
        let env = AgentSkill.environment(["PATH": "/usr/bin", "CLAUDE_CODE_SESSION_ID": "s", "CODEX_THREAD_ID": "t",
                                          "CLAUDE_CONFIG_DIR": "/c"])
        XCTAssertEqual(env, ["PATH": "/usr/bin", "CLAUDE_CONFIG_DIR": "/c"])
    }
}
