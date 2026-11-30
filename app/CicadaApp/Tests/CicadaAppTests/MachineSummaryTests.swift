import XCTest
@testable import CicadaApp

/// 2026-12-01 — the machine popover in a few lines, each thing once (owner: "a disaster of repetition").
final class MachineSummaryTests: XCTestCase {
    private let now = ISO8601DateFormatter().date(from: "2026-12-01T12:00:00Z")!

    private func machine(_ id: String?, role: String = "device", home: Bool = false, linkState: String? = "connected",
                         lastSeenAt: String? = nil, update: String? = nil, awake: MachineAwake? = nil,
                         setup: MachineSetup? = nil, keys: MachineKeys? = nil, kind: String? = "full") -> MachineStatus {
        MachineStatus(deviceId: id, name: id ?? "home-example", role: role, connected: linkState == "connected",
                      how: nil, lastSeenAt: lastSeenAt, queue: 0, current: false, catchUp: nil, home: home,
                      keepsCopy: false, behind: nil, unsent: nil, revoked: false, kind: kind, build: nil, update: update,
                      updateRequestedAt: nil, syncedAt: nil, awake: awake, linkState: linkState, relay: nil,
                      setup: setup, keys: keys)
    }

    private func item(_ id: String, _ kind: String, _ label: String, _ state: String, command: String? = nil,
                      open: String? = nil) -> MachineSetupItem {
        let fix: MachineSetupItem.Fix? = command.map { .init(kind: "command", command: $0) }
            ?? open.map { .init(kind: "open", target: $0) }
        return MachineSetupItem(id: id, kind: kind, label: label, state: state, fix: fix)
    }

    /// The owner's screenshot, in made-up form: two plans, four keys (each also a plan card), five agents not set up.
    private var messy: MachineStatus {
        let agents = ["codex", "opencode", "hermes", "cursor", "antigravity"].map {
            item("agent:\($0)", "agent", $0.capitalized, "not_connected", command: "cicada setup")
        }
        let setup = MachineSetup(items: [
            item("engine:claude-plan", "engine", "Claude plan", "ok"),
            item("engine:chatgpt-plan", "engine", "ChatGPT plan", "ok"),
            item("engine:byok-openai", "engine", "OpenAI API key", "ok"),
            item("engine:byok-anthropic", "engine", "Anthropic API key", "ok"),
            item("agent:claude-code", "agent", "Claude Code", "ok"),
            item("integration:github", "integration", "GitHub", "ok"),
        ] + agents)
        let keys = MachineKeys(items: ["openai", "anthropic", "openrouter", "gemini"].map {
            MachineKeyItem(provider: $0, label: $0.capitalized, hint: "AbC1")
        })
        return machine(nil, role: "server", home: true, update: "current", setup: setup, keys: keys)
    }

    func testOneSummaryLineSaysWhatWorksOnce() {
        XCTAssertEqual(MachinesStrip.setupSummary(messy),
                       "Claude plan, ChatGPT plan · 4 API keys · GitHub")
        XCTAssertNil(MachinesStrip.setupSummary(machine("p", kind: "capture")))
        let behind = machine("c", update: "behind")
        var main = messy
        main.build = MachineBuild(version: "0.8.2", commit: "6bea8c54af34")
        XCTAssertEqual(MachinesStrip.compareLine(behind, in: [main, behind]), "The main machine runs 0.8.2")
        XCTAssertNil(MachinesStrip.compareLine(main, in: [main, behind]))
    }

    func testFiveAgentsNotSetUpAreOneLineWithOneCommand() {
        let problems = MachinesStrip.setupProblems(messy)
        XCTAssertEqual(problems.map(\.text), ["5 agent apps not set up"])
        XCTAssertEqual(problems.first?.commands, ["cicada setup"])
    }

    func testEachProblemKindSaysItsOwnWords() {
        let m = machine("c", setup: MachineSetup(items: [
            item("engine:chatgpt-plan", "engine", "ChatGPT plan", "not_connected", command: "codex login --device-auth"),
            item("agent:codex", "agent", "Codex", "not_connected", command: "cicada setup"),
            item("integration:github", "integration", "GitHub", "not_connected", open: "settings.github"),
        ]))
        let problems = MachinesStrip.setupProblems(m)
        XCTAssertEqual(problems.map(\.text), ["ChatGPT plan not connected", "Codex not set up", "GitHub not connected"])
        XCTAssertEqual(problems.map(\.commands), [["codex login --device-auth"], ["cicada setup"], []])
        XCTAssertEqual(problems.map(\.opensGitHub), [false, false, true])
    }

    func testTheSheetNeverListsAKeyTwice() {
        let plans = MachinesStrip.detailGroups(messy).first { $0.title == "Plans" }?.items.map(\.label)
        XCTAssertEqual(plans, ["Claude plan", "ChatGPT plan"])
        // An older backend with no keys list keeps the key cards under Plans, so nothing is lost.
        var older = messy
        older.keys = nil
        XCTAssertEqual(MachinesStrip.detailGroups(older).first?.items.count, 4)
        XCTAssertEqual(MachinesStrip.distinctCommands(messy.setup!.items), ["cicada setup"])
    }

    func testTheStatusLineIsOneLine() {
        XCTAssertEqual(MachinesStrip.statusLine(messy, in: [messy], now: now), "Online · Up to date")
        let behind = machine("c", update: "behind")
        XCTAssertEqual(MachinesStrip.statusLine(behind, in: [messy, behind], now: now), "Online · Update available")
        let away = machine("c", linkState: "offline", lastSeenAt: "2026-12-01T10:00:00Z")
        XCTAssertTrue(MachinesStrip.statusLine(away, in: [messy, away], now: now).hasPrefix("Offline · last seen "))
    }

    func testTheAwakeLineShowsOnlyWhenItMatters() {
        let off = machine(nil, role: "server", home: true, awake: MachineAwake(on: false, state: "off", words: "Off"))
        XCTAssertNil(MachinesStrip.awakeLine(off, in: [off]))
        let planned = machine(nil, role: "server", home: true,
                              awake: MachineAwake(on: true, state: "planned", words: "Stays awake from 02:50 until Sleep finishes"))
        XCTAssertEqual(MachinesStrip.awakeLine(planned, in: [planned]), "Stays awake from 02:50 until Sleep finishes")
        let copy = machine("c", awake: MachineAwake(on: true, words: "Holding"))
        XCTAssertNil(MachinesStrip.awakeLine(copy, in: [planned, copy]))
    }
}
