import SwiftUI
import CicadaUI

/// Who consolidates the memory, drawn as parts of Settings → Sleep (ruling 36 D1/D6, G50, G217; folded into Sleep by
/// the owner 2026-12-05, option A). One list from `GET /providers` joined to `/connections`: the person's plans, their
/// own agent tools, then the pay-per-use API rows (keys, the `ant` sign-in) — a local model only as a quiet last row,
/// never pitched (D1) — and one *Reads with* row on top. It replaced Engines and Plans & keys; their anchors, and the
/// retired Intelligence page's, land on Sleep (`SettingsSection.retired`). The scheduled-plan switch (ruling 4c) sits in
/// *When*, beside Runs, worded as the ruling words it.
///
/// `SettingsSleepView` lays the parts out in order: `.readsWith`, then its own *When* card (with `.scheduledRows`
/// inside), then `.plans`, `.ownTools` and `.api`. Only `.readsWith` loads, so a page draws the data once.
///
/// A key is pasted, checked with its provider (`PUT /connections/{id}/key`: 422 refused, nothing saved; 503 provider
/// unreachable — *Save without checking*), and then shown only as its last four, where it lives and when it was
/// checked, with the provider's own terms note (the Gemini free tier, Together's retention).
struct IntelligenceView: View {
    enum Part { case readsWith, scheduledRows, plans, ownTools, api, labs }

    let part: Part

    @Environment(Store.self) private var store
    @Environment(ConnectionsViewModel.self) private var connectionsVM
    @Environment(SleepEngineViewModel.self) private var engineVM
    @Environment(SleepViewModel.self) private var sleepVM
    @State private var directory = ProviderDirectory.shared

    var body: some View {
        switch part {
        case .readsWith:
            SettingsGroupCard(header: Copy.Intelligence.readsWith) {
                inUse.settingsRow(.engineChoice)
            }
            .task {
                await directory.load()
                if engineVM.response == nil { await engineVM.load() }
                if sleepVM.runOptions == nil { await sleepVM.loadRunOptions() }
            }
            .refreshesMissingTools()
        case .scheduledRows:
            scheduledRows
        case .plans:
            group(Copy.Intelligence.plans, kind: "plan").settingsRow(.plansAndKeys)
        case .ownTools:
            ownTools
        case .api:
            group(Copy.Intelligence.apiGroup, kind: "api")
            // D1: a model on this machine is never pitched, and it is not pay per use: a quiet card of its own.
            group("", kind: "local")
        case .labs:
            labs
        }
    }

    /// G237 (owner 2026-12-22): a switch still being tried out, drawn only for a run charged on a Claude API key. What
    /// it costs in time and retention is said on the row, before it is turned on.
    @ViewBuilder
    private var labs: some View {
        if let status = engineVM.response?.batchApi, status.available {
            SettingsGroupCard(header: Copy.Intelligence.labs) {
                SettingsRow(.halfPriceSleep, title: Copy.Intelligence.halfPriceTitle,
                            detail: Copy.Intelligence.halfPriceDetail) {
                    Toggle(Copy.Intelligence.halfPriceTitle,
                           isOn: Binding(get: { status.on }, set: { setHalfPrice($0) }))
                        .labelsHidden()
                        .toggleStyle(.switch)
                        .disabled(status.locked)
                        .help(status.locked ? Copy.Intelligence.pinned : "")
                }
            }
        }
    }

    private func setHalfPrice(_ on: Bool) {
        store.bankTask {
            guard await sleepVM.updateRunOptions(.batchApi(on)) else { return }
            await engineVM.load()
        }
    }

    /// The rows under Runs in *When*: the scheduled-plan switch and the two that follow it.
    @ViewBuilder
    private var scheduledRows: some View {
        SettingsRow(.sleepUsePlan, title: Copy.ServerPlan.usePlanTitle) {
            Toggle(Copy.ServerPlan.usePlanTitle, isOn: Binding(get: { usePlan }, set: { setUsePlan($0) }))
                .labelsHidden()
                .toggleStyle(.switch)
        }
        // R-E13 (Engines' switch, kept reachable): only where a plan is in use, off by default.
        if let response = engineVM.response, EngineOption.showsOverageToggle(selectedMode: response.selected) {
            SettingsDivider()
            SettingsRow(.engineOverage, title: Copy.keepGoingOnExtraUsage) {
                Toggle(Copy.keepGoingOnExtraUsage, isOn: Binding(get: { response.allowOverage }, set: { on in
                    Task { await engineVM.set(mode: response.mode, model: nil, disambiguationModel: nil,
                                              allowOverage: on) }
                }))
                .labelsHidden()
                .toggleStyle(.switch)
            }
        }
        // G139's "Use my Claude plan when I start" — only under an API key, where it does something.
        if engineVM.response?.mode == "byok", let plan = claudePlan, plan.showsSleepEngineToggle {
            SettingsDivider()
            SettingsRow(.engineAutoClaude, title: Copy.useClaudePlanWhenIStart) {
                Toggle(Copy.useClaudePlanWhenIStart, isOn: Binding(get: { plan.useForSleep }, set: { on in
                    Task {
                        await connectionsVM.setUseForSleep(plan.id, on: on)
                        await engineVM.load()
                    }
                }))
                .labelsHidden()
                .toggleStyle(.switch)
            }
        }
    }

    private var claudePlan: ConnectionStatus? {
        (store.connections.value ?? []).first { $0.id == "claude-plan" }
    }

    /// The chosen card's models, when it offers a choice (the plan's model, a key's model).
    private var modelChoice: (candidate: SleepEngineCandidate, models: [String])? {
        guard let response = engineVM.response, response.selected != "auto", !response.isPinnedByEnvironment,
              let candidate = response.candidates.first(where: { $0.id == response.selected }),
              candidate.models.count > 1 else { return nil }
        return (candidate, candidate.models)
    }

    // MARK: In use

    private var inUse: some View {
        let response = engineVM.response
        let preview = response?.preview?.manual
        let cards = response?.candidates ?? []
        let name = preview.map { EngineOption.previewName(engine: $0.engine, model: $0.model, candidates: cards) }
            ?? Copy.Intelligence.auto
        let mark = preview.flatMap { EngineOption.previewMark(engine: $0.engine, model: $0.model, candidates: cards) }
            ?? response.flatMap { Self.connection(forCard: $0.selected, provider: $0.provider) }
                .flatMap { ConnectionMark.logoName(connectionId: $0) }
        let isAuto = response?.selected == "auto"
        // Ruling 36 D1's one-time step, recorded rather than silent: one line while the kept choice stands.
        let kept = response?.autoLocalKeptOn.map(Copy.EngineHeadline.keptLocal)
        return ConnectionLine(logo: mark, name: name, systemFallback: "cpu",
                              detail: response?.isPinnedByEnvironment == true ? Copy.Intelligence.pinned
                                  : (kept ?? (isAuto ? Copy.Intelligence.auto : Copy.Intelligence.sleepAndAsk))) {
            if let choice = modelChoice, let response {
                Menu(response.model.isEmpty ? Copy.Intelligence.inUse : response.model) {
                    ForEach(choice.models, id: \.self) { model in
                        Button(model) {
                            guard let write = EngineWrite.model(model, mode: EngineWrite.mode(of: choice.candidate),
                                                                current: response.model) else { return }
                            Task { await engineVM.apply(write) }
                        }
                    }
                }
                .fixedSize()
            } else {
                Text(Copy.Intelligence.inUse)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            if !isAuto, response?.isPinnedByEnvironment == false {
                TextButton(title: Copy.Intelligence.useAuto, help: Copy.Intelligence.useHelp, inline: true) {
                    choose(card: "auto")
                }
            }
        }
    }

    // MARK: Groups

    @ViewBuilder
    private func group(_ header: String, kind: String) -> some View {
        // Plans bill against a subscription; the API group is what is paid per use (keys, the `ant` sign-in); a local
        // model is its own quiet card, last.
        let items = directory.intelligence.filter { pair in
            switch kind {
            case "plan": pair.item.kind == "plan"
            case "local": pair.item.kind == "local"
            default: pair.item.kind != "plan" && pair.item.kind != "local"
            }
        }
        if !items.isEmpty {
            SettingsGroupCard(header: header.isEmpty ? nil : header) {
                ForEach(Array(items.enumerated()), id: \.element.item.id) { index, pair in
                    if index > 0 { SettingsDivider() }
                    IntelligenceRow(umbrella: pair.umbrella, item: pair.item,
                                    connection: connection(for: pair.item),
                                    inUse: inUseConnection == ProviderDirectory.connectionId(pair.item.connection),
                                    canChoose: engineVM.response?.isPinnedByEnvironment == false,
                                    onUse: { use(pair.item) })
                        .settingsRow(.connection(ProviderDirectory.connectionId(pair.item.connection)))
                }
            }
        }
    }

    /// G49/G50 — the person's own Cursor, OpenCode or Grok, straight from `GET /sleep/engine`'s cards: its mark, how
    /// it is paid for, *Use* once it is signed in, and — signed out — the one command they run in their own terminal
    /// (Cicada never signs in for them). Never on Auto's ladder, so only ever chosen here or in the Sleep page's menu.
    @ViewBuilder
    private var ownTools: some View {
        let response = engineVM.response
        let tools = (response?.candidates ?? []).filter(EngineOption.isOwnTool)
        if let response, !tools.isEmpty {
            SettingsGroupCard(header: Copy.Intelligence.ownTools) {
                ForEach(Array(tools.enumerated()), id: \.element.id) { index, tool in
                    if index > 0 { SettingsDivider() }
                    OwnToolRow(tool: tool, inUse: response.selected == tool.id,
                               canChoose: !response.isPinnedByEnvironment) { choose(card: tool.id) }
                }
            }
        }
    }

    private func connection(for item: ProviderIntelligence) -> ConnectionStatus? {
        let id = ProviderDirectory.connectionId(item.connection)
        return (store.connections.value ?? []).first { $0.id == id }
    }

    /// The connection the chosen card reads through, when one is chosen (nil under Auto).
    private var inUseConnection: String? {
        guard let response = engineVM.response, response.selected != "auto" else { return nil }
        return Self.connection(forCard: response.selected, provider: response.provider,
                               anthropicCredential: response.anthropicCredential)
    }

    /// The Anthropic API is one engine with two credentials (2026-12-05, G237): the row in use is the one chosen.
    static func connection(forCard card: String, provider: String?, anthropicCredential: String = "key") -> String? {
        if card == "byok" {
            if provider == "anthropic", anthropicCredential == "signin" { return "anthropic-signin" }
            return provider.map { "byok-\($0)" }
        }
        return EngineOption.connectionId(for: card)
    }

    /// The credential a row's *Use* chooses for the Anthropic API engine, or nil for every other row.
    static func anthropicCredential(using item: ProviderIntelligence) -> String? {
        switch ProviderDirectory.connectionId(item.connection) {
        case "anthropic-signin": "signin"
        case "byok-anthropic": "key"
        default: nil
        }
    }

    // MARK: Choosing

    private func use(_ item: ProviderIntelligence) {
        guard let response = engineVM.response else { return }
        let write = Self.write(using: item, response: response)
        if let credential = Self.anthropicCredential(using: item) {
            // The credential first, so the engine never runs a moment on the one not chosen.
            Task {
                guard await connectionsVM.setAnthropicCredential(credential) else { return }
                if let write { await engineVM.apply(write) } else { await engineVM.load() }
            }
            return
        }
        guard let write else { return }
        Task { await engineVM.apply(write) }
    }

    private func choose(card: String) {
        guard let response = engineVM.response, let write = Self.write(card: card, response: response) else { return }
        Task { await engineVM.apply(write) }
    }

    /// The one write a row's *Use* sends — shared with onboarding's Intelligence step, so both choose alike.
    static func write(using item: ProviderIntelligence, response: SleepEngineResponse) -> EngineWrite? {
        let id = ProviderDirectory.connectionId(item.connection)
        switch id {
        case "claude-plan": return write(card: "agent", response: response)
        case "chatgpt-plan": return write(card: "codex", response: response)
        case "byok-openrouter": return write(card: "openrouter", response: response)
        case "anthropic-signin":   // the same engine as the Anthropic key, on the person's sign-in
            guard let provider = response.providers.first(where: { $0.connectionId == "byok-anthropic" }) else { return nil }
            return EngineOption.providerWrite(provider, selectedCard: response.selected, currentModel: response.model)
        case "ollama-local": return write(card: "local", response: response)
        default:
            guard let provider = response.providers.first(where: { $0.connectionId == id }) else { return nil }
            return EngineOption.providerWrite(provider, selectedCard: response.selected, currentModel: response.model)
        }
    }

    static func write(card: String, response: SleepEngineResponse) -> EngineWrite? {
        guard let candidate = response.candidates.first(where: { $0.id == card }) else { return nil }
        return EngineWrite.choosing(candidate, current: response.selected)
    }

    // MARK: The scheduled-plan switch (ruling 4c)

    private var usePlan: Bool { sleepVM.runOptions?.scheduledUsePlan ?? SleepRunOptions().scheduledUsePlan }

    private func setUsePlan(_ on: Bool) {
        store.bankTask {
            guard await sleepVM.updateRunOptions(.scheduledUsePlan(on)) else { return }
            await sleepVM.load()
            await engineVM.load()
        }
    }
}

/// G49/G50 — one of the person's own agent tools as a Sleep engine: the line Plans draw, from the engine card alone.
struct OwnToolRow: View {
    let tool: SleepEngineCandidate
    let inUse: Bool
    let canChoose: Bool
    let onUse: () -> Void

    var body: some View {
        ConnectionLine(logo: tool.mark, name: tool.label, systemFallback: "terminal",
                       detail: tool.connected ? (tool.modelNote ?? tool.billingNote)
                                              : Self.detail(tool.detail, beside: tool.stepCommand, name: tool.label),
                       status: (tool.connected ? Copy.Status.connected
                                    : tool.available ? Copy.Status.notConnected
                                    : tool.notReady ? Copy.Intelligence.notReady : Copy.Intelligence.notInstalled,
                                tool.connected)) {
            if inUse {
                Text(Copy.Intelligence.inUse)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            } else if tool.connected, canChoose {
                TextButton(title: Copy.Intelligence.use, help: Copy.Intelligence.useHelp, inline: true, action: onUse)
            } else if let command = Self.oneClickSignIn(tool) {
                // Owner 2026-12-01 ("one click connect"): the tool's own sign-in, in a terminal, on one click — the
                // tool signs the person in through its own page; Cicada never sees or holds the credential.
                // Settings polish (2026-12-04): every Sign in is the same bordered compact button as a plan's and
                // Add key; Sign out and Remove stay quiet text, so what adds and what takes away read differently.
                NeutralButton(title: Copy.Intelligence.signIn, size: .compact) {
                    TerminalLauncher.launch(command: command, cwd: nil)
                }
            }
        } below: {
            if let command = tool.stepCommand, Self.oneClickSignIn(tool) == nil {
                CommandBox(command: command)
            }
        }
    }

    /// The detail without the command the box under it already shows: "Cursor is signed out — run `agent login`."
    /// above an `agent login` box reads "Cursor is signed out." (say it once, 2026-12-01).
    static func detail(_ detail: String?, beside command: String?, name: String? = nil) -> String? {
        guard var detail else { return nil }
        // The row's title is the tool's name, so the line never opens with it again ("Cursor is signed out.").
        if let name, detail.hasPrefix("\(name) is signed out") {
            detail = "Signed out" + detail.dropFirst("\(name) is signed out".count)
        }
        // "Not installed" is the row's status, so the line starts at what to do about it.
        if let name, detail.hasPrefix("\(name) isn't installed. ") {
            detail = String(detail.dropFirst("\(name) isn't installed. ".count))
        }
        if let name, detail.hasPrefix("\(name) is here, but its ") {
            detail = "Its " + detail.dropFirst("\(name) is here, but its ".count)
        }
        guard let command, !command.isEmpty else { return detail }
        let pattern = #"\s*(?:\x{2014}|-|,|\.)?\s*(?:then\s+)?run\s+`"# + NSRegularExpression.escapedPattern(for: command) + "`"
        let cut = detail.replacingOccurrences(of: pattern, with: "", options: [.regularExpression, .caseInsensitive])
        guard cut != detail else { return detail }
        let trimmed = cut.trimmingCharacters(in: .whitespaces)
        return trimmed.hasSuffix(".") || trimmed.isEmpty ? trimmed : trimmed + "."
    }

    /// The sign-in line a click may run: only a signed-out, installed tool's own sign-in, and only a line the
    /// launcher's gate passes (an install line, with its pipe, stays a line to paste).
    static func oneClickSignIn(_ tool: SleepEngineCandidate) -> String? {
        guard tool.available, !tool.connected, tool.nextCommand == nil, let command = tool.signIn,
              TerminalLauncher.isSafeCommand(command) else { return nil }
        return command
    }
}

/// One plan or key: its umbrella's mark, its name, a dot and one word, and its one action. A key row opens in place
/// to take a key. Onboarding's Intelligence step draws the same row (one sign-in and one paste → Verify, never two).
struct IntelligenceRow: View {
    let umbrella: ProviderUmbrella
    let item: ProviderIntelligence
    let connection: ConnectionStatus?
    let inUse: Bool
    let canChoose: Bool
    let onUse: () -> Void

    @Environment(ConnectionsViewModel.self) private var connectionsVM
    @Environment(Store.self) private var store
    @State private var editing = false
    @State private var key = ""
    @State private var checking = false
    @State private var problem: String?
    @State private var offerUnchecked = false

    private var connected: Bool { connection?.connected ?? false }
    private var isKey: Bool { item.kind == "key" }
    private var isLocal: Bool { item.kind == "local" }
    private var isSignIn: Bool { connection?.login?.mode == "oauth" }
    /// 2026-12-05 (G237): the Anthropic API on the person's own `ant` sign-in; one click installs and signs in.
    private var isAnt: Bool { connection?.login?.mode == "ant" }
    /// Named by id, so the row wears its words before `/connections` has loaded.
    private var isAntRow: Bool { ProviderDirectory.connectionId(item.connection) == "anthropic-signin" }
    private var antWorking: Bool { isAnt && connectionsVM.antStep != nil }
    /// A plan whose tool isn't on this Mac: its words and the line to paste, in place of a button that can't work.
    private var installLine: String? { Self.installLine(for: connection, isKey: isKey, isLocal: isLocal) }

    /// The line to paste when this row's tool isn't on the Mac — a plan only (a key or a local model has no tool to
    /// install here). Pure, so every state is tested without a view.
    static func installLine(for connection: ConnectionStatus?, isKey: Bool, isLocal: Bool) -> String? {
        guard let connection, connection.needsInstall, !isKey, !isLocal else { return nil }
        return connection.nextCommand
    }

    var body: some View {
        ConnectionLine(logo: isLocal ? nil : umbrella.logo,
                       name: isLocal ? Copy.Intelligence.local : (isAntRow ? Copy.Intelligence.antName : item.label),
                       systemFallback: isLocal ? "desktopcomputer" : "key",
                       detail: detail,
                       status: isLocal ? nil : (connected ? (isKey ? Copy.Status.saved : Copy.Status.connected)
                                                          : (installLine != nil ? Copy.Intelligence.notInstalled
                                                                                : Copy.Status.notConnected), connected),
                       quiet: isLocal) {
            actions
        } below: {
            if let installLine { CommandBox(command: installLine) }
            if editing { keyEntry }
            if let pending = connectionsVM.pendingLogin, pending.connectionId == connection?.id {
                DeviceCodePanel(session: pending, onRetry: signIn)
            }
            if isAnt, let line = Self.antLine(step: connectionsVM.antStep, problem: connectionsVM.antProblem) {
                Text(CodeSpans.attributed(line))
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, LogoTile.tileSide(.regular) + CicadaTheme.spacingMD)
            }
        }
    }

    /// What the Anthropic sign-in row says while its click works, or why it stopped. Pure, so each state is tested.
    static func antLine(step: ConnectionsViewModel.AntStep?, problem: String?) -> String? {
        switch step {
        case .installing: Copy.Intelligence.antInstalling
        case .browser: Copy.Intelligence.antBrowser
        case nil: problem
        }
    }

    private var detail: String? {
        if installLine != nil { return [connection?.detail, Copy.Intelligence.pasteInTerminal].compactMap { $0 }.joined(separator: " ") }
        if isKey, connected {
            let line = Copy.Intelligence.keyLine(hint: connection?.keyHint, store: connection?.keyStore,
                                                 verifiedAt: connection?.verifiedAt)
            return [line, item.note ?? connection?.termsNote].compactMap { $0 }.joined(separator: "\n")
        }
        if connection?.keyStore == "unopened" { return Copy.ConnectionLine.keyUnopened }
        // The terms note shows before a key is pasted (the Gemini free tier, Together's retention) — and only then.
        if isKey, editing { return item.note ?? connection?.termsNote }
        // The sign-in row says how it bills once signed in, and what the click does before.
        // Owner 2026-12-05: it is the API on his Console account, not his Claude plan, so the row itself says how it bills.
        if isAntRow {
            return [Copy.Intelligence.antBilling, antWorking ? nil : (connected ? connection?.how : connection?.detail)]
                .compactMap { $0 }.joined(separator: "\n")
        }
        return nil
    }

    @ViewBuilder private var actions: some View {
        if inUse {
            EmptyView()
        } else if connected, canChoose {
            TextButton(title: Copy.Intelligence.use, help: Copy.Intelligence.useHelp, inline: true, action: onUse)
        }
        if isLocal {
            EmptyView()
        } else if isKey && !isSignIn {
            if connected {
                TextButton(title: Copy.Intelligence.remove, inline: true) {
                    guard let id = connection?.id else { return }
                    Task { await connectionsVM.removeKey(id) }
                }
            } else if !editing {
                NeutralButton(title: Copy.Intelligence.addKey, size: .compact) { editing = true }
            }
        } else if connected {
            TextButton(title: Copy.Intelligence.signOut, inline: true) {
                guard let id = connection?.id else { return }
                Task { await connectionsVM.logout(id) }
            }
        } else if connection?.available ?? false || isSignIn {
            NeutralButton(title: Copy.Intelligence.signIn, size: .compact, isDisabled: antWorking, action: signIn)
        }
    }

    private var keyEntry: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            HStack(spacing: CicadaTheme.spacingSM) {
                SecureField(Copy.Intelligence.pasteKey, text: $key)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit { save(check: true) }
                    .disabled(checking)
                if checking { ProgressView().controlSize(.small) }
                NeutralButton(title: Copy.Intelligence.verify, size: .compact,
                              isDisabled: checking || key.trimmingCharacters(in: .whitespaces).isEmpty) {
                    save(check: true)
                }
                TextButton(title: Copy.Intelligence.cancel, inline: true) { reset() }
            }
            if let problem {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Text(problem)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if offerUnchecked {
                        TextButton(title: Copy.Intelligence.saveUnchecked, inline: true) { save(check: false) }
                    }
                }
            }
        }
        .padding(.leading, LogoTile.tileSide(.regular) + CicadaTheme.spacingMD)
    }

    private func signIn() {
        guard let id = connection?.id ?? Optional(ProviderDirectory.connectionId(item.connection)) else { return }
        Task { _ = await connectionsVM.beginLogin(id) }
    }

    private func save(check: Bool) {
        let value = key.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return }
        let id = ProviderDirectory.connectionId(item.connection)
        checking = true
        problem = nil
        offerUnchecked = false
        Task { @MainActor in
            defer { checking = false }
            do {
                _ = try await APIClient.shared.saveKey(id, key: value, check: check)
                reset()
                await connectionsVM.load(fresh: true)
            } catch {
                let answer = ConnectionModelText.detail(error)
                problem = answer?.text ?? error.localizedDescription
                offerUnchecked = answer?.code == 503
            }
        }
    }

    private func reset() {
        key = ""
        editing = false
        problem = nil
        offerUnchecked = false
    }
}
