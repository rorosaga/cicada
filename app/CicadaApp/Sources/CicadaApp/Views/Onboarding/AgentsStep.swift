import AppKit
import SwiftUI
import CicadaUI

/// The one working step (ruling 124, on G217 and ruling 36 D3): the agents found on this Mac, one row each,
/// *Connect* at one click through Settings' own paths (`AgentConnect.run`, the Claude app's config merge, Cursor's link,
/// else the setup prompt), and under them one line for who reads what comes in. A row turns green when that agent is
/// connected (`AgentLiveProbe`, every 3 s while the step shows). Everything else about agents is the Agents page's.
/// DR-5, DR-39, DR-40, DR-48, DR-52.
struct AgentsStep: View {
    let live: AgentLiveProbe

    @State private var model = AgentsSetupModel()
    @State private var choosing = false
    @State private var running: String?
    @State private var started: Set<String> = []
    @State private var outcome: [String: String] = [:]
    @State private var copied: String?
    private let runtime = CicadaRuntime.current

    private var claudeAppInstalled: Bool {
        NSWorkspace.shared.urlForApplication(withBundleIdentifier: LocalInventory.claudeDesktopBundleId) != nil
    }

    /// One row per agent found here, by its own name (owner 2026-12-08: never "an agent").
    private var rows: [AgentStepRow] {
        AgentStepRows.rows(wiring: model.wiring, live: live.rows, setups: model.setups,
                           claudeAppInstalled: claudeAppInstalled)
    }

    /// Rows whose Connect changes something on this Mac, which the disclosure under them spells out.
    private var connectable: [AgentStepRow] {
        rows.filter { row in
            switch row.action {
            case .connect, .setUpClaude: !started.contains(row.id)
            default: false
            }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            OnboardingHeadline(title: Copy.agentsTitle, subline: Copy.FirstMinutes.agentsSubline)
            // Choosing who reads takes the list's place: under a long one it opened out of sight.
            if !choosing {
                VStack(alignment: .leading, spacing: 0) {
                    if rows.isEmpty, model.wiring != nil { anotherAgent }
                    ForEach(Array(rows.enumerated()), id: \.element.id) { index, row in
                        if index > 0 { SettingsDivider() }
                        agentRow(row)
                    }
                }
                .settingsCardSurface()
                if !connectable.isEmpty { whatConnectRuns }
            }
            WhoReadsRow(open: $choosing)
        }
        .task { await live.run() }
        .task {
            await model.load()
            noteClaudeSetUp()
            for entry in AgentCatalog.all { await model.select(entry) }
        }
    }

    // MARK: An agent

    private func agentRow(_ row: AgentStepRow) -> some View {
        let status = AgentStepRows.status(row, started: started.contains(row.id))
        return OnboardingRowLine(logo: AgentStepRows.umbrellaLogo(row.id), name: row.name, systemFallback: "sparkles",
                                 detail: outcome[row.id],
                                 status: status.word == Copy.Status.notConnected ? nil : status, detailLines: 2, minHeight: 56) {
            if !started.contains(row.id) { action(row) }
        }
    }

    @ViewBuilder
    private func action(_ row: AgentStepRow) -> some View {
        switch row.action {
        case .none, .preparing:
            EmptyView()
        case .connect(let steps):
            OnboardingRowAction(title: running == row.id ? Copy.agentConnecting : Copy.agentsConnect) { run(row, steps) }
                .disabled(running != nil)
        case .setUpClaude:
            OnboardingRowAction(title: Copy.agentsConnect) { setUpClaude(row) }
        case .openCursor:
            OnboardingRowAction(title: Copy.agentOpenInCursor) { openCursor(row) }
        case .copy(let text):
            OnboardingRowAction(title: copied == row.id ? Copy.agentCopied : Copy.agentCopyPrompt) { copy(text, id: row.id) }
        }
    }

    /// Connect runs at one click, so what it runs is readable before it (spec decision 14; DR-39: collapsed).
    private var whatConnectRuns: some View {
        DisclosureGroup(Copy.FirstMinutes.whatConnectRuns) {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                ForEach(connectable) { row in
                    Text(row.name).font(CicadaTheme.metaMediumFont)
                    if case .connect(let steps) = row.action {
                        ForEach(steps, id: \.self) { CommandBox(command: $0.display) }
                    } else {
                        CommandBox(command: ClaudeDesktopConfig.configURL().path)
                    }
                }
            }
            .padding(.top, CicadaTheme.spacingXS)
        }
        .font(CicadaTheme.captionFont)
        .foregroundStyle(CicadaTheme.textSecondary)
        .privacySensitive()
    }

    private var anotherAgent: some View {
        let other = AgentCatalog.entry(for: "other")
        let prompt = model.setups["other"].flatMap { $0.kind == "prompt" ? $0.prompt : nil }
        return OnboardingRowLine(logo: nil, name: Copy.agentsAnother, systemFallback: other?.symbol ?? "ellipsis") {
            if let prompt, !prompt.isEmpty {
                NeutralButton(title: copied == "other" ? Copy.agentCopied : Copy.agentCopyPrompt,
                              systemImage: copied == "other" ? "checkmark" : "doc.on.doc", size: .compact) {
                    copy(prompt, id: "other")
                }
            }
        }
    }

    // MARK: What the buttons do — Settings' own paths

    private func run(_ row: AgentStepRow, _ steps: [AgentWiringStep]) {
        running = row.id
        let binaries = Set(model.wiring?.agents.compactMap(\.binary) ?? [])
        Task { @MainActor in
            let result = await AgentConnect.run(steps, runtime: runtime, binaries: binaries)
            running = nil
            switch result {
            case .done:
                started.insert(row.id)
                outcome[row.id] = nil
                await model.refreshWiring()
            case .refused: outcome[row.id] = Copy.agentRefused
            case .failed(let why): outcome[row.id] = why
            }
        }
    }

    private var claudeServer: [String: Any] {
        let memory = model.memoryRoot.flatMap { $0.isEmpty ? nil : $0 } ?? runtime.memoryRootDefault
        return ClaudeDesktopConfig.server(command: runtime.mcpCommand.command, args: runtime.mcpCommand.args, memory: memory)
    }

    /// The Claude app has no probe until it calls, so its file says whether Connect was pressed: a Back or a relaunch
    /// offered it again.
    private func noteClaudeSetUp() {
        guard claudeAppInstalled, ClaudeDesktopConfig.isSetUp(server: claudeServer, at: ClaudeDesktopConfig.configURL())
        else { return }
        started.insert("claude")
        outcome["claude"] = AgentQuickSetup.caption(.alreadySetUp)
    }

    private func setUpClaude(_ row: AgentStepRow) {
        let result = ClaudeDesktopConfig.apply(server: claudeServer, at: ClaudeDesktopConfig.configURL())
        switch result {
        case .done, .alreadySetUp: started.insert(row.id); outcome[row.id] = AgentQuickSetup.caption(result)
        case .claudeNotSetUp, .leftUntouched, .failed: outcome[row.id] = AgentQuickSetup.caption(result)
        }
    }

    private func openCursor(_ row: AgentStepRow) {
        guard let url = AgentSetupCatalog.all(runtime: runtime, memoryRoot: model.memoryRoot)
            .first(where: { $0.id == "cursor" })?.deeplink?.url else { return }
        NSWorkspace.shared.open(url)
        started.insert(row.id)
    }

    private func copy(_ text: String, id: String) {
        AppPasteboard.copy(text)
        copied = id
        started.insert(id)
        Task { @MainActor in
            try? await Task.sleep(for: .seconds(CicadaTiming.copiedConfirmation))
            if copied == id { copied = nil }
        }
    }
}

/// Who reads what comes in, as one line instead of a step of its own: what will run and when, and *Change*, which opens the
/// same equal choices Settings has (`IntelligenceStep`). With nothing signed in it says so and waits: a conversation is
/// kept either way, and Home asks again only when there is something to answer from.
struct WhoReadsRow: View {
    @Binding var open: Bool
    @Environment(Store.self) private var store
    @Environment(SleepEngineViewModel.self) private var engineVM
    @Environment(SleepViewModel.self) private var sleepVM

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            row.settingsCardSurface()
            if open { IntelligenceStep() }
        }
        .task { if engineVM.response == nil { await engineVM.load() } }
    }

    @ViewBuilder private var row: some View {
        switch IntelligenceStepState.of(engineVM.response) {
        case let .plan(_, runs, mark):
            line(mark, Copy.FirstMinutes.planReads(mark == "claude" ? "Claude plan" : "ChatGPT plan"), when ?? runs, Copy.FirstMinutes.change)
        case let .chosen(title, detail, mark):
            line(mark, title, when ?? detail, Copy.FirstMinutes.change)
        case .nothing:
            // Nothing is said before the engine answered: "nobody" is a fact, never a guess.
            if engineVM.response != nil {
                line(nil, Copy.FirstMinutes.nobodyReads, Copy.FirstMinutes.nobodyReadsDetail, Copy.FirstMinutes.choose)
            }
        }
    }

    private func line(_ logo: String?, _ title: String, _ detail: String, _ button: String) -> some View {
        OnboardingRowLine(logo: logo, name: title, systemFallback: "moon", prominentGlyph: logo == nil, detail: detail,
                          detailLines: 2, minHeight: 64) {
            OnboardingRowAction(title: open ? Copy.agentsDone : button) { open.toggle() }
        }
    }

    /// "Tonight at 3:00", only when the schedule is known and can really read (`ScheduleHonesty`).
    private var when: String? {
        let honesty = HonestyInputs.from(schedule: sleepVM.schedule, response: engineVM.response,
                                         connections: store.connections.value ?? [])
        guard sleepVM.scheduleLoaded, ScheduleHonesty.scheduledCanRead(honesty) else { return nil }
        return ScheduleHonesty.whenPhrase(sleepVM.schedule).map(Copy.FirstMinutes.when)
    }
}
