import Foundation
import CicadaUI

extension Copy {
    static func versionLine(_ version: AppVersion) -> String {
        guard let short = version.short else { return "Development build" }
        return version.build.map { "Version \(short) (\($0))" } ?? "Version \(short)"
    }

    /// What the row says under the version: the mismatch when there is one, a match only once the backend answered.
    static func versionDetail(_ version: AppVersion, backend: String?) -> String {
        if version.differs(fromBackend: backend), let backend { return versionMismatch(backend: backend) }
        if version.short != nil, backend == version.short { return "The app and your memory service match." }
        return "The version to quote when you report a problem."
    }

    /// R-FA9 — "On" means launchd holds the agent (loaded, KeepAlive on), which is exactly what the sentence says.
    static func backgroundDetail(_ state: BackendAgentState) -> String {
        switch state {
        // R-HO16 — what keeps going is the backend's work; the Calendar read is app-side (D2) and stops on quit.
        case .running: "On: Sleep's schedule and your agents' saves keep going after you quit."
        case .stopped: "Installed, but not running. Install again to restart it."
        case .missing: "Off: memory only updates while Cicada is open."
        case .checking: "Checking…"
        case .installing: "Installing…"
        case .unknown: "Couldn't check the background service."
        case .failed(let why): why
        }
    }

    static func agentSkillDetail(_ state: AgentSkillState) -> String {
        switch state {
        case .loading:
            return "Teaches your agents how to use your memory, from this version of Cicada."
        case .unavailable(let why), .failed(let why):
            return why
        case .report(let report):
            if report.found.isEmpty { return "No agents found on this Mac." }
            var parts: [String] = []
            if !report.have.isEmpty { parts.append("In \(names(report.have)). Updates with Cicada.") }
            if !report.missing.isEmpty { parts.append("Not set up in \(names(report.missing)).") }
            if !report.conflicted.isEmpty {
                parts.append("\(names(report.conflicted)) already \(report.conflicted.count == 1 ? "has" : "have") "
                    + "another skill named cicada; Cicada left it alone.")
            }
            return parts.joined(separator: " ")
        }
    }

    private static func names(_ agents: [AgentSkillReport.Agent]) -> String {
        let all = agents.map(\.label)
        guard all.count > 1 else { return all.first ?? "" }
        return all.dropLast().joined(separator: ", ") + " and " + all[all.count - 1]
    }

    static func cliToolDetail(_ state: CommandLineToolState) -> String {
        switch state {
        case .notInstalled:
            "Lets agents that run shell commands use your memory as cicada. Adds one link, ~/.local/bin/cicada."
        case .installed(onPath: true):
            "Installed at ~/.local/bin/cicada. Agents can run cicada in a new terminal."
        case .installed(onPath: false):
            "Installed at ~/.local/bin/cicada, but your shell doesn't seem to look there. Add this line to your shell "
                + "profile, then open a new terminal:"
        case .elsewhere(let path): "~/.local/bin/cicada already points to \(path). Cicada left it alone."
        case .blocked: "Something else is already at ~/.local/bin/cicada. Cicada left it alone."
        case .unavailable(let why): why
        case .failed(let why): "Couldn't add the link: \(why)"
        }
    }

    static func calendarIncludes(_ groups: [CalendarAccountGroup], locale: Locale = .autoupdatingCurrent) -> String {
        "Includes " + groups.map { group in
            let count = group.calendars == 1 ? "1 calendar"
                : "\(UsageFormat.count(group.calendars, locale: locale)) calendars"
            return "\(group.name) (\(count))"
        }.joined(separator: " · ")
    }
}
