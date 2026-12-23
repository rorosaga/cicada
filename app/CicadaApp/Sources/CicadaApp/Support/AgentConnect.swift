import Foundation
import CicadaUI

struct AgentProcessResult: Equatable {
    let status: Int32
    let stderr: String
}

protocol AgentProcessRunning: Sendable {
    func run(_ argv: [String], environment: [String: String], timeout: Duration) async -> AgentProcessResult
}

/// `Process`, never a shell: argv[0] is an absolute path the backend resolved,
/// and nothing is interpolated into a command string. 124 on timeout, 127 when
/// the binary cannot start — `run_cli`'s conventions (`connections/base.py`).
struct LiveAgentProcessRunner: AgentProcessRunning {
    func run(_ argv: [String], environment: [String: String], timeout: Duration) async -> AgentProcessResult {
        await withCheckedContinuation { continuation in
            let process = Process()
            process.executableURL = URL(fileURLWithPath: argv[0])
            process.arguments = Array(argv.dropFirst())
            process.environment = environment
            let errors = Pipe()
            process.standardError = errors
            process.standardOutput = FileHandle.nullDevice
            process.standardInput = FileHandle.nullDevice
            // The termination handler and the timeout race; the first one wins.
            let once = ResumeOnce(continuation)
            let finish: @Sendable (AgentProcessResult) -> Void = { once.resume($0) }
            process.terminationHandler = { done in
                let data = errors.fileHandleForReading.readDataToEndOfFile()
                finish(AgentProcessResult(status: done.terminationStatus, stderr: String(decoding: data, as: UTF8.self)))
            }
            do {
                try process.run()
            } catch {
                finish(AgentProcessResult(status: 127, stderr: error.localizedDescription))
                return
            }
            let seconds = Double(timeout.components.seconds) + Double(timeout.components.attoseconds) / 1e18
            DispatchQueue.global().asyncAfter(deadline: .now() + seconds) {
                if process.isRunning {
                    process.terminate()
                    finish(AgentProcessResult(status: 124, stderr: "timed out"))
                }
            }
        }
    }
}

/// Resumes a continuation exactly once. A lock-guarded box rather than a
/// captured `var`, so the two racing callbacks stay clean under Swift 6's
/// Sendable checking (a local `func` mutating a captured flag is an error there).
private final class ResumeOnce: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<AgentProcessResult, Never>?

    init(_ continuation: CheckedContinuation<AgentProcessResult, Never>) { self.continuation = continuation }

    func resume(_ result: AgentProcessResult) {
        lock.lock()
        let pending = continuation
        continuation = nil
        lock.unlock()
        pending?.resume(returning: result)
    }
}

enum AgentConnectOutcome: Equatable {
    case done
    /// Not run at all; these are the commands to copy (D-1's fallback).
    case refused([String])
    case failed(String)
}

/// Track I T7 (R-IA28) — the only command shapes the app will run: `mcp add`,
/// a hook install (the Stop hook's command under `Stop`, and under `PreCompact` / `SessionEnd` as G110's capture
/// flush, the recall hook's
/// under `SessionStart` / `UserPromptSubmit`, G149, and a turn's times, ruling 119), and removing only the
/// recall hook — each pinned to the checkout the app itself was built from
/// (`CicadaRuntime.codeRoot`), or in a release to the stable launchers in
/// `~/.cicada/bin` (G182). The backend hands the argv over
/// (`GET /agents/wiring`), but a response the app cannot vouch for — another
/// checkout, the other build's shape, another verb, one extra token — runs nothing.
enum AgentConnectPolicy {
    /// Each harness's Stop-hook settings file and the harness id install.sh's
    /// `hook_command` names for it (`install.sh:312, 318`).
    static let hookHarnesses: [(settingsSuffix: String, harness: String)] = [
        ("/.claude/settings.json", "claude-code"),
        ("/.codex/hooks.json", "codex"),
    ]
    /// G149 — the events the recall hook is registered under (R-H11: one command for both), and the ones that
    /// tell a turn ended with no reply or is still going (ruling 119; `registry.TURN_EVENTS`).
    static let recallEvents: Set<String> = ["SessionStart", "UserPromptSubmit", "Interrupt", "StopFailure", "PostToolBatch", "PostToolUse"]
    /// G110 gate A — the events the capture command is registered under: `Stop` (the trigger) and the two
    /// best-effort flushes (`agent_wiring.FLUSH_EVENTS`).
    static let captureEvents: Set<String> = ["Stop", "PreCompact", "SessionEnd"]
    /// Capture-everywhere — Cursor's two switches in `cursor_registry.HOOKS`: startup context and saving chats.
    static let cursorHookGroups = ["startup", "capture"]

    /// The arguments after `antigravity_plugin.py` / `antigravity_plugin`: `uninstall`, or `install` with
    /// `[--capture <cmd>] [--recall <cmd>] --server <json> --skill <SKILL.md> [--logo <icon.png>]` in that order.
    static func isAllowedAntigravity(_ args: [String], runtime: CicadaRuntime) -> Bool {
        if args == ["uninstall"] { return true }
        guard args.first == "install" else { return false }
        var rest = Array(args.dropFirst())
        func take(_ flag: String, _ accepts: (String) -> Bool) -> Bool? {
            guard rest.first == flag else { return nil }
            guard rest.count >= 2, accepts(rest[1]) else { return false }
            rest.removeFirst(2)
            return true
        }
        let harness = "antigravity"
        if take("--capture", { $0 == runtime.hookCommand(kind: "capture", harness: harness) }) == false { return false }
        if take("--recall", { $0 == runtime.hookCommand(kind: "recall", harness: harness) }) == false { return false }
        guard take("--server", { serverIsCicadas($0, runtime: runtime) }) == true,
              take("--skill", { $0 == runtime.antigravitySkillPath }) == true else { return false }
        if take("--logo", { $0 == runtime.antigravityLogoPath }) == false { return false }
        return rest.isEmpty
    }

    /// The plugin's MCP server entry: this runtime's own command and args, one env key (the memory folder), no more.
    private static func serverIsCicadas(_ json: String, runtime: CicadaRuntime) -> Bool {
        guard let data = json.data(using: .utf8),
              let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              Set(object.keys) == ["command", "args", "env"],
              object["command"] as? String == runtime.mcpCommand.command,
              object["args"] as? [String] == runtime.mcpCommand.args,
              let env = object["env"] as? [String: String], Set(env.keys) == ["CICADA_MEMORY_PATH"],
              let memory = env["CICADA_MEMORY_PATH"], !memory.isEmpty, !memory.contains("/../") else { return false }
        return true
    }

    /// G182 — every shape comes from `runtime` (`mcpCommand`, `registryArgv`, `hookCommand`), so a developer build
    /// accepts only the checkout's venv commands and a release only its launchers.
    static func isAllowed(_ argv: [String], runtime: CicadaRuntime, binaries: Set<String>) -> Bool {
        guard let head = argv.first else { return false }
        // Cursor's flat registry can touch only this user's global hooks.json,
        // never a project hook, stop registration or arbitrary command. Its two
        // switches are named groups (`--hook startup | capture`), never events.
        if argv.count >= 2, Array(argv[0...1]) == runtime.cursorRegistryArgv {
            let settings = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".cursor/hooks.json").path
            let base = runtime.cursorRegistryArgv
            let install = base + ["install", "--settings", settings, "--command", runtime.cursorHookCommand]
            let allowed = [base + ["uninstall", "--settings", settings], install, install + ["--hook", "capture"]]
                + cursorHookGroups.map { base + ["uninstall", "--settings", settings, "--hook", $0] }
            return allowed.contains(argv)
        }
        // Antigravity's plugin builder (G248): `install` with the shapes `antigravity_integration.install_step` offers,
        // or `uninstall`, and nothing else — every value compared byte for byte, never a substring.
        if argv.count >= 3, Array(argv[0...1]) == runtime.antigravityPluginArgv {
            return isAllowedAntigravity(Array(argv[2...]), runtime: runtime)
        }
        if binaries.contains(head), ["claude", "codex"].contains(URL(fileURLWithPath: head).lastPathComponent) {
            let mcp = runtime.mcpCommand
            guard argv.count >= 6, Array(argv[1...3]) == ["mcp", "add", "cicada"],
                  let dashes = argv.firstIndex(of: "--"),
                  Array(argv[(dashes + 1)...]) == [mcp.command] + mcp.args else { return false }
            return argv[4..<dashes].allSatisfy { ["--scope", "user", "--env"].contains($0) || $0.hasPrefix("CICADA_MEMORY_PATH=") }
        }
        let registry = runtime.registryArgv
        guard argv.count >= 2, Array(argv[0...1]) == registry else { return false }
        // 2026-10-23 — Cicada's one marked block in Codex's own `~/.codex/AGENTS.md` (`registry.py
        // agents-md-install`: idempotent, the rest of the file kept). That file and that verb only.
        if argv.count == 5, argv[2] == "agents-md-install" {
            return argv[3] == "--settings" && !argv[4].contains("/../") && argv[4].hasSuffix("/.codex/AGENTS.md")
        }
        // 2026-10-23 — Codex caps a SessionEnd hook at 3 s (`registry.CODEX_SESSION_END_TIMEOUT_S`): its capture
        // flush may carry exactly `--timeout 3`, and nothing else may carry a timeout.
        var argv = argv
        if argv.count == 11, Array(argv[9...10]) == ["--timeout", "3"], argv[6] == "SessionEnd",
           argv[4].hasSuffix("/.codex/hooks.json") {
            argv = Array(argv[0..<9])
        }
        // G149 — remove only Cicada's recall entries (`--hook recall`) from a harness settings file.
        if argv.count == 7, argv[2] == "uninstall" {
            return argv[3] == "--settings" && !argv[4].contains("/../")
                && hookHarnesses.contains { argv[4].hasSuffix($0.settingsSuffix) }
                && Array(argv[5...6]) == ["--hook", "recall"]
        }
        guard argv.count == 9, argv[2] == "install", argv[3] == "--settings", !argv[4].contains("/../"),
              let harness = hookHarnesses.first(where: { argv[4].hasSuffix($0.settingsSuffix) })?.harness,
              argv[5] == "--event", argv[7] == "--command" else { return false }
        // The command runs on every agent turn, so it is install.sh's command
        // byte for byte, for the event it belongs to — a substring check would
        // let an appended `; curl … | sh` through.
        if captureEvents.contains(argv[6]) {
            return argv[8] == runtime.hookCommand(kind: "capture", harness: harness)
        }
        return recallEvents.contains(argv[6]) && argv[8] == runtime.hookCommand(kind: "recall", harness: harness)
    }
}

/// Track I T7 (spec decision 14, D-1) — the app registers the MCP server and the
/// Stop hook itself, after the person's click, with the exact commands shown to
/// them first (`FoundRow`'s disclosure = `display`). The same effect as
/// `install.sh:277-321`, and the only route a `.dmg` install will have.
enum AgentConnect {
    static let stepTimeout: Duration = .seconds(15)
    /// `connections/base.py::SCRUBBED_ENV_KEYS` — a child never inherits a key.
    static let scrubbedKeys = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY"]

    /// `CICADA_CAPTURE=off` so nothing Cicada runs is captured back as an episode
    /// (R8), and `CICADA_RECALL=off` so nothing it runs gets memory injected (the two
    /// switches are separate since 2026-10-23; a spawn is silent on both); the binary's own directory first on PATH, because a Finder-launched
    /// app's PATH is the bare system one.
    static func environment(_ base: [String: String], binary: String) -> [String: String] {
        var env = base
        for key in scrubbedKeys { env.removeValue(forKey: key) }
        env["CICADA_CAPTURE"] = "off"
        env["CICADA_RECALL"] = "off"
        let dir = URL(fileURLWithPath: binary).deletingLastPathComponent().path
        env["PATH"] = dir + ":" + (base["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
        return env
    }

    static func failureMessage(status: Int32, stderr: String) -> String {
        if status == 3 { return Copy.foundInvalidSettings }
        let first = stderr.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }.first { !$0.isEmpty }
        return first ?? Copy.intakeFailed
    }

    static func run(_ steps: [AgentWiringStep], runtime: CicadaRuntime, binaries: Set<String>,
                    runner: AgentProcessRunning = LiveAgentProcessRunner(),
                    base: [String: String] = ProcessInfo.processInfo.environment) async -> AgentConnectOutcome {
        guard steps.allSatisfy({ AgentConnectPolicy.isAllowed($0.argv, runtime: runtime, binaries: binaries) }) else {
            return .refused(steps.map(\.display))
        }
        for step in steps {
            let result = await runner.run(step.argv, environment: environment(base, binary: step.argv[0]), timeout: stepTimeout)
            if result.status != 0 { return .failed(failureMessage(status: result.status, stderr: result.stderr)) }
        }
        return .done
    }
}
