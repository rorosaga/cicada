import Foundation
import CicadaUI

/// G76 (2026-12-05): Cicada's own agent skill in this Mac's agents, as `cicada skill status --json` reports it.
/// The app runs its own launcher (the target the Command-line tool row links), never a shell, with the agent-session
/// variables taken out: the app acts for the person, and `skill setup` refuses an agent's shell.
struct AgentSkillReport: Equatable, Decodable {
    struct Agent: Equatable, Decodable {
        struct State: Equatable, Decodable { let state: String }
        let id: String
        let label: String
        let found: Bool
        let skill: State?
    }

    let agents: [Agent]
    let conflicts: [String]

    var found: [Agent] { agents.filter(\.found) }
    /// Agents that have it: a current copy, or the Claude Code plugin (with a copy beside it Set up takes out).
    var have: [Agent] { found.filter { ["current", "plugin", "duplicate"].contains($0.skill?.state) } }
    /// Agents with no copy, or an older one.
    var missing: [Agent] { found.filter { ["missing", "outdated"].contains($0.skill?.state) } }
    var conflicted: [Agent] { found.filter { $0.skill?.state == "conflict" } }
    /// A Set up click would change something.
    var canSetUp: Bool { !missing.isEmpty || found.contains { $0.skill?.state == "duplicate" } }
}

enum AgentSkillState: Equatable {
    case loading
    case report(AgentSkillReport)
    case unavailable(String)
    case failed(String)
}

enum AgentSkill {
    static let timeout: TimeInterval = 30
    /// What makes a shell an agent's to the `cicada` command (`session_identity`, `cli_app.AGENT_SHELL_ENV`).
    static let agentSessionKeys = ["CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR", "CICADA_SESSION_ID",
                                   "CICADA_SESSION_HARNESS", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX"]

    static func environment(_ base: [String: String]) -> [String: String] {
        var env = base
        for key in agentSessionKeys { env.removeValue(forKey: key) }
        return env
    }

    /// The envelope's `data`, or why there is none.
    static func parse(_ output: ChildProcess.Output) -> AgentSkillState {
        struct Envelope: Decodable {
            let ok: Bool
            let text: String?
            let data: AgentSkillReport?
        }
        guard let line = output.stdout.split(separator: "\n").last,
              let envelope = try? JSONDecoder().decode(Envelope.self, from: Data(line.utf8)) else {
            return .failed(output.timedOut ? Copy.agentSkillTimedOut : Copy.agentSkillNoAnswer)
        }
        guard envelope.ok, let data = envelope.data else { return .failed(envelope.text ?? Copy.agentSkillNoAnswer) }
        return .report(data)
    }

    static func run(_ verb: String, runtime: CicadaRuntime = .current,
                    base: [String: String] = ProcessInfo.processInfo.environment) async -> AgentSkillState {
        guard case .available(let launcher) = CommandLineTool.target(runtime: runtime) else {
            if case .unavailable(let why) = CommandLineTool.target(runtime: runtime) { return .unavailable(why) }
            return .unavailable(Copy.agentSkillNoAnswer)
        }
        let output = await ChildProcess.run(launcher, arguments: ["skill", verb, "--json"],
                                            environment: environment(base), timeout: timeout)
        return parse(output)
    }
}
