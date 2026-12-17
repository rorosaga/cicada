import Foundation
import CicadaUI

/// 2026-12-01 (owner: the machine popover was "a disaster of repetition") — what the popover says in a few lines, and
/// how the Details sheet groups the rest so each thing is listed once. Pure, so the words are unit tests
/// (`MachineSummaryTests`). Built on the same `/devices/status` row as before; nothing is dropped, only moved.
extension MachinesStrip {
    /// A plan's sign-in is a setup item; an API key's card is one too (`engine:byok-<provider>`), and the keys list
    /// already says each key, so a key card is never listed beside it.
    static func isKeyCard(_ item: MachineSetupItem) -> Bool { item.id.hasPrefix("engine:byok-") }

    /// The popover's one status line: "Online · Up to date", "Online · Update available", "Offline · last seen 2 h ago",
    /// "Reconnecting". The light's reasons, in order, each once.
    static func statusLine(_ machine: MachineStatus, in machines: [MachineStatus], now: Date = Date()) -> String {
        switch light(machine) {
        case .reconnecting:
            return Copy.Machines.statusReconnecting
        case .quiet:
            if machine.revoked { return Copy.Machines.statusRemoved }
            if machine.isPhone {
                guard let seen = machine.lastSeenAt.flatMap({ InboxAge.date($0) }) else { return Copy.Machines.statusNeverSent }
                return Copy.Machines.statusLastSent(SleepEyebrow.ago(seen, now: now))
            }
            if let seen = machine.lastSeenAt.flatMap({ InboxAge.date($0) }) {
                return Copy.Machines.statusOfflineSeen(SleepEyebrow.ago(seen, now: now))
            }
            return Copy.Machines.statusOffline
        case .ok, .attention:
            var parts = [Copy.Machines.statusOnline]
            if !machine.isPhone {
                switch machine.updateState {
                case .behind: parts.append(Copy.Machines.statusUpdateAvailable)
                case .current: parts.append(Copy.Machines.statusUpToDate)
                case .ahead: parts.append(Copy.Machines.statusNewer)
                case .unknown: break
                }
            }
            if machine.catchUp?.isReading == true { parts.append(Copy.Machines.syncing.capitalizedFirst) }
            if let behind = machine.behind, behind > 0 { parts.append(Copy.Machines.changesBehind(behind).capitalizedFirst) }
            if let unsent = machine.unsent, unsent > 0 { parts.append(Copy.Machines.notSentYet(unsent).capitalizedFirst) }
            if relayReconnecting(machine) { parts.append(Copy.Machines.relayReconnecting.capitalizedFirst) }
            return parts.joined(separator: " · ")
        }
    }

    /// Caffeinate's line on the main machine, only while it holds or plans a hold, or cannot keep the Mac awake.
    /// Off says nothing (it used to print "Off").
    static func awakeLine(_ machine: MachineStatus, in machines: [MachineStatus]) -> String? {
        guard isHome(machine, in: machines), let awake = machine.awake,
              awake.on || awake.isWarning, let words = awake.words, !words.isEmpty else { return nil }
        return words
    }

    /// "Claude plan, ChatGPT plan · 4 API keys · GitHub": what works on the machine, said once. Nil when nothing does.
    static func setupSummary(_ machine: MachineStatus) -> String? {
        let items = machine.setup?.items ?? []
        func works(_ item: MachineSetupItem) -> Bool { [.ok, .throughMain].contains(setupState(item)) }
        var parts: [String] = []
        let plans = items.filter { $0.kind == "engine" && !isKeyCard($0) && works($0) }.map(\.label)
        if !plans.isEmpty { parts.append(plans.joined(separator: ", ")) }
        let keys = machine.keys?.items.count ?? items.filter { isKeyCard($0) && works($0) }.count
        if keys > 0 { parts.append(Copy.Machines.apiKeysCount(keys)) }
        parts += items.filter { $0.kind != "engine" && $0.kind != "agent" && works($0) }.map(\.label)
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// One thing that is not set up, as the popover says it: "3 agent apps not set up", "ChatGPT plan not connected",
    /// "GitHub not connected". `commands` are the distinct lines that fix it (each shown once); `opensGitHub` when the
    /// fix is the main machine's GitHub pane.
    struct SetupProblem: Equatable, Identifiable {
        var id: String
        var text: String
        var commands: [String]
        var opensGitHub: Bool
    }

    static func setupProblems(_ machine: MachineStatus) -> [SetupProblem] {
        let broken = (machine.setup?.items ?? []).filter { ![.ok, .throughMain].contains(setupState($0)) }
        let commands = distinctCommands
        var out: [SetupProblem] = []
        let plans = broken.filter { $0.kind == "engine" }
        if !plans.isEmpty {
            let text = plans.count == 1 ? Copy.Machines.problemOne(plans[0].label, setupState(plans[0]))
                : Copy.Machines.plansNotConnected(plans.count)
            out.append(SetupProblem(id: "engine", text: text, commands: commands(plans), opensGitHub: false))
        }
        let agents = broken.filter { $0.kind == "agent" }
        if !agents.isEmpty {
            let text = agents.count == 1 ? Copy.Machines.problemOne(agents[0].label, setupState(agents[0]))
                : Copy.Machines.agentsNotSetUp(agents.count)
            out.append(SetupProblem(id: "agent", text: text, commands: commands(agents), opensGitHub: false))
        }
        for item in broken where item.kind != "engine" && item.kind != "agent" {
            out.append(SetupProblem(id: item.id, text: Copy.Machines.problemOne(item.label, setupState(item)),
                                    commands: commands([item]),
                                    opensGitHub: item.fix?.kind == "open" && item.fix?.target == "settings.github"))
        }
        return out
    }

    /// The lines that fix these items, each once and only for an item that is not set up ("cicada setup" for five
    /// agents is one line).
    static func distinctCommands(_ items: [MachineSetupItem]) -> [String] {
        var seen: [String] = []
        for item in items where ![.ok, .throughMain].contains(setupState(item)) {
            if item.fix?.kind == "command", let c = item.fix?.command, !c.isEmpty, !seen.contains(c) { seen.append(c) }
        }
        return seen
    }

    /// The Details sheet's groups, each item once: Plans (sign-ins, never a key card while the keys list is there),
    /// Agents and GitHub. A key card stays under Plans only on an older backend that sends no keys list.
    static func detailGroups(_ machine: MachineStatus) -> [(title: String, items: [MachineSetupItem])] {
        guard let setup = machine.setup else { return [] }
        let hasKeys = machine.keys != nil
        return [(Copy.Machines.setupPlans, setup.items.filter { $0.kind == "engine" && !(hasKeys && isKeyCard($0)) }),
                (Copy.Machines.setupAgents, setup.items.filter { $0.kind == "agent" }),
                (Copy.Machines.setupGitHub, setup.items.filter { $0.kind != "engine" && $0.kind != "agent" })]
            .filter { !$0.items.isEmpty }
    }

    /// The sheet's comparison for a computer behind: "The main machine runs 0.8.2", the version alone (the commit ids
    /// are the sheet's one quiet Commit line). Nil otherwise: `detail`'s own words stand.
    static func compareLine(_ machine: MachineStatus, in machines: [MachineStatus]) -> String? {
        guard !machine.isPhone, !isHome(machine, in: machines), machine.updateState == .behind,
              let version = machines.first(where: { isHome($0, in: machines) })?.build?.version else { return nil }
        return Copy.Machines.mainRuns(version, commit: nil)
    }

    /// The commit id the sheet shows, short (seven characters, as git prints it).
    static func shortCommit(_ commit: String?) -> String? {
        guard let commit, !commit.isEmpty else { return nil }
        return String(commit.prefix(7))
    }
}

