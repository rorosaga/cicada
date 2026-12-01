import AppKit
import SwiftUI

/// Settings → Devices → Claude and ChatGPT (G135, R-R7; owner 2026-12-01: "the simplest UI for the user to do it").
///
/// One card, three steps, one thing to press at a time (`RemoteConnectFlow`): Tailscale on this Mac, a public address
/// (*Turn on* runs exactly the command the backend shows, ruling 59; a tailnet that has not allowed Funnel yet answers
/// with Tailscale's own approve page, and the page finishes that click once Tailscale says it is allowed), then the
/// address to paste into Claude or ChatGPT and the code their sign-in shows (ruling 32: typed, never clicked). The apps
/// that signed in, and any link connector, are listed below it. A token is shown once, in the New connector sheet or
/// after a Rotate. Not a sync domain (R-R33): it fetches on appear, after every change, and every 30 s while on —
/// sign-ins waiting for a code every 3 s, since an app's sign-in page is waiting on them.
struct RemoteAccessView: View {
    @State private var status: RemoteStatus?
    @State private var connectors: [RemoteConnector] = []
    @State private var signIns: [RemoteSignInWaiting] = []
    @State private var problem: String?
    @State private var switching = false
    @State private var customURL = ""
    @State private var showOwnAddress = false
    @State private var showNewConnector = false
    @State private var rotated: RemoteConnectorCreated?
    @State private var pendingRevoke: RemoteConnector?
    /// Ruling 59: nil for an older backend without the route.
    @State private var funnel: RemoteFunnel?
    @State private var funnelRunning = false
    @State private var funnelFailure: String?
    @State private var funnelFix: URL?
    @State private var confirmFunnelOff = false
    @State private var confirmTurnOff = false
    /// Tailscale's approve page, as the last *Turn on* got it back; cleared once Tailscale says Funnel is allowed. Held
    /// outside the view, so leaving Settings → Devices while the person is on Tailscale's page doesn't forget the click.
    @State private var pending = RemoteConnectPending.shared
    private var approveURL: URL? {
        get { pending.approveURL }
        nonmutating set { pending.approveURL = newValue }
    }
    @State private var copied = false
    /// What became of the public address when the connector was turned off.
    @State private var switchNote: String?
    /// Hyrum audit B1 review: the group is the last one on Devices & access, so the public-address check (up to 3 s, a
    /// request to the person's own tunnel) waits until the group is on screen, instead of running on every visit.
    @Environment(\.settingsViewportHeight) private var viewportHeight
    @State private var onScreen = false
    @State private var probedOnScreen = false

    /// Drawn inside Settings → Devices's one scroll view (Hyrum audit B1), so it has none of its own.
    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            connectCard
            if needsExposureCard { exposureCard }
            ForEach([switchNote, problem].compactMap { $0 }, id: \.self) { note in
                Text(note)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(note == problem ? CicadaTheme.danger : CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !connectors.isEmpty { connectorsCard }
        }
        .task { await refresh(probe: false); await probeIfShown() }
        .onGeometryChange(for: Bool.self) { proxy in
            let frame = proxy.frame(in: .named(SettingsScrollSpace.viewport))
            return viewportHeight > 0 && frame.minY < viewportHeight && frame.maxY > 0
        } action: { shown in
            onScreen = shown
            Task { await probeIfShown() }
        }
        .task(id: status?.enabled ?? false) { await pollWhileOn() }
        .task(id: approveURL) { await finishWhenAllowed() }
        .sheet(isPresented: $showNewConnector) {
            NewConnectorSheet {
                showNewConnector = false
                Task { await refreshConnectors() }
            }
        }
        .sheet(item: $rotated) { created in
            ShownOnceView(created: created) { rotated = nil }
                .frame(width: CicadaTheme.scaled(560), height: CicadaTheme.scaled(600))
                .background(CicadaTheme.background)
        }
        .confirmationDialog(Copy.remoteFunnelOffTitle, isPresented: $confirmFunnelOff, titleVisibility: .visible) {
            Button(Copy.remoteFunnelOff, role: .destructive) { Task { await runFunnel("off", shown: nil) } }
        } message: {
            Text(Copy.remoteFunnelWillRun(funnel?.stopCommand ?? ""))
        }
        .confirmationDialog(Copy.RemoteConnect.turnOffTitle, isPresented: $confirmTurnOff, titleVisibility: .visible) {
            Button(Copy.RemoteConnect.turnOff, role: .destructive) { Task { await setEnabled(false) } }
        } message: {
            Text(Copy.RemoteConnect.turnOffMessage)
        }
        .confirmationDialog(
            "Revoke \(pendingRevoke?.label ?? "this connector")?",
            isPresented: Binding(get: { pendingRevoke != nil }, set: { if !$0 { pendingRevoke = nil } }),
            titleVisibility: .visible
        ) {
            Button("Revoke", role: .destructive) {
                if let target = pendingRevoke { Task { await revoke(target) } }
                pendingRevoke = nil
            }
            Button("Cancel", role: .cancel) { pendingRevoke = nil }
        } message: {
            Text("Apps using it stop reaching your memory right away. What they already saved stays, with its source.")
        }
    }

    // MARK: The card

    private var steps: [RemoteConnectFlow.Step] {
        RemoteConnectFlow.steps(status: status, funnel: funnel, approveURL: approveURL,
                                connected: RemoteConnectFlow.connectedApps(connectors))
    }

    private var serverURL: String? { RemoteConnectFlow.serverURL(status: status, funnel: funnel) }

    /// Owner 2026-12-01: one card, three steps, one thing to press at a time.
    private var connectCard: some View {
        let ready = RemoteConnectFlow.ready(status: status, funnel: funnel)
        let shown = steps
        return SettingsGroupCard {
            HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
                HStack(spacing: CicadaTheme.scaled(4)) {
                    RemoteAppMark(app: .claude, size: CicadaTheme.scaled(22))
                    RemoteAppMark(app: .chatgpt, size: CicadaTheme.scaled(22))
                }
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(Copy.RemoteConnect.title)
                        .font(CicadaTheme.font(size: 15, weight: .medium))
                        .foregroundStyle(CicadaTheme.textPrimary)
                    Text(Copy.RemoteConnect.subtitle)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: CicadaTheme.spacingMD)
                StatusDot(word: RemoteConnectFlow.statusWord(status: status, funnel: funnel,
                                                             connected: RemoteConnectFlow.connectedApps(connectors)),
                          on: ready)
            }
            .padding(CicadaTheme.spacingMD)
            ForEach(shown) { step in
                SettingsDivider()
                stepRow(step)
            }
            SettingsDivider()
            footer
        }
    }

    private func stepRow(_ step: RemoteConnectFlow.Step) -> some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            stepGlyph(step)
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    Text(step.title)
                    .font(CicadaTheme.rowFont)
                        .foregroundStyle(step.phase == .later ? CicadaTheme.textTertiary : CicadaTheme.textPrimary)
                    stepDetail(step)
                }
                .accessibilityElement(children: .combine)
                .accessibilityLabel(Copy.RemoteConnect.stepLabel(step.title, done: step.phase == .done))
                if step.id == 2, step.phase == .current { funnelOutcome }
                if step.id == 3, step.phase != .later { appsBlock(step) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            stepTrailing(step)
        }
        .padding(.vertical, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
        .padding(.horizontal, CicadaTheme.spacingMD)
    }

    private func stepGlyph(_ step: RemoteConnectFlow.Step) -> some View {
        let (symbol, tint): (String, Color) = switch (step.phase, step.tone) {
        case (.done, _): ("checkmark.circle.fill", CicadaTheme.success)
        case (.current, .warning): ("exclamationmark.circle.fill", CicadaTheme.warning)
        case (.current, .normal): ("\(step.id).circle", CicadaTheme.textPrimary)
        case (.later, _): ("\(step.id).circle", CicadaTheme.textTertiary)
        }
        return Image(systemName: symbol)
            .font(CicadaTheme.font(size: 15))
            .foregroundStyle(tint)
            .frame(width: CicadaTheme.scaled(18))
            .accessibilityHidden(true)
    }

    @ViewBuilder
    private func stepDetail(_ step: RemoteConnectFlow.Step) -> some View {
        if step.id == 2, step.phase == .done, let url = serverURL {
            Text(url)
                .font(CicadaTheme.monoFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .textSelection(.enabled)
                .lineLimit(1)
                .truncationMode(.middle)
        } else if let detail = step.detail, !detail.isEmpty {
            Text(detail)
                .font(CicadaTheme.captionFont)
                .foregroundStyle(step.tone == .warning ? CicadaTheme.warning : CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
    }

    @ViewBuilder
    private func stepTrailing(_ step: RemoteConnectFlow.Step) -> some View {
        if step.busy || (funnelRunning && step.id == 2) {
            ProgressView().controlSize(.small)
        } else if step.id == 2, step.phase == .done, let url = serverURL {
            NeutralButton(title: copied ? Copy.RemoteConnect.copied : Copy.RemoteConnect.copy, size: .compact) {
                copy(url)
            }
            .accessibilityIdentifier("remote.connect.copy")
        } else if step.phase == .current, let action = step.action {
            switch action {
            case .getTailscale:
                PrimaryActionButton(title: Copy.RemoteConnect.getTailscale) {
                    NSWorkspace.shared.open(Copy.RemoteConnect.tailscaleStore)
                }
            case .openTailscale:
                PrimaryActionButton(title: Copy.RemoteConnect.openTailscale) { openTailscale() }
            case .updateTailscale:
                PrimaryActionButton(title: Copy.RemoteConnect.updateTailscale) {
                    NSWorkspace.shared.open(Copy.RemoteConnect.tailscaleStore)
                }
            case .checkAgain:
                TextButton(title: Copy.RemoteConnect.checkAgain, inline: true) { Task { await refresh(probe: true) } }
            case .turnOn(let command):
                PrimaryActionButton(title: Copy.RemoteConnect.turnOn) {
                    Task { await runFunnel("on", shown: command) }
                }
                .accessibilityIdentifier("remote.funnel.on")
            case .approve(let url):
                PrimaryActionButton(title: Copy.RemoteConnect.approveButton) { NSWorkspace.shared.open(url) }
                    .accessibilityIdentifier("remote.funnel.approve")
            case .openApps:
                EmptyView()
            }
        }
    }

    /// Step 3: where to paste the address, then the code its sign-in shows (ruling 32: typed here, never clicked).
    @ViewBuilder
    private func appsBlock(_ step: RemoteConnectFlow.Step) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if step.phase == .done {
                // Done: still one click to add the other app, but quiet.
                TextButton(title: Copy.RemoteConnect.openClaude, inline: true) {
                    NSWorkspace.shared.open(Copy.RemoteConnect.claudeConnectors)
                }
                TextButton(title: Copy.RemoteConnect.openChatGPT, inline: true) {
                    NSWorkspace.shared.open(Copy.RemoteConnect.chatGPTPlugins)
                }
            } else {
                NeutralButton(title: Copy.RemoteConnect.openClaude, size: .compact) {
                    NSWorkspace.shared.open(Copy.RemoteConnect.claudeConnectors)
                }
                NeutralButton(title: Copy.RemoteConnect.openChatGPT, size: .compact) {
                    NSWorkspace.shared.open(Copy.RemoteConnect.chatGPTPlugins)
                }
            }
        }
        .padding(.top, CicadaTheme.spacingXS)
        if !signIns.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                HStack {
                    Text(Copy.RemoteConnect.codeTitle)
                        .font(CicadaTheme.rowFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                    Spacer()
                    TextButton(title: Copy.RemoteConnect.denyAll, inline: true) { Task { await denyAll() } }
                }
                RemoteSignInApproval { Task { await refreshConnectors() } }
            }
            .padding(CicadaTheme.spacingMD)
            .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(CicadaTheme.bgSelected))
            .padding(.top, CicadaTheme.spacingSM)
        }
    }

    private var footer: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.spacingMD) {
                TextButton(title: Copy.RemoteConnect.ownAddress, inline: true) { showOwnAddress.toggle() }
                    .accessibilityIdentifier("remote.ownAddress")
                if serverURL != nil {
                    TextButton(title: Copy.RemoteConnect.newLink, inline: true) { showNewConnector = true }
                        .accessibilityIdentifier("remote.newConnector")
                }
                Spacer()
                if status?.enabled == true {
                    TextButton(title: Copy.RemoteConnect.turnOff, inline: true) { confirmTurnOff = true }
                        .disabled(switching)
                        .accessibilityIdentifier("remote.turnOff")
                }
            }
            if showOwnAddress {
                HStack(spacing: CicadaTheme.spacingSM) {
                    TextField("https://…", text: $customURL)
                        .textFieldStyle(.roundedBorder)
                        .font(CicadaTheme.monoFont)
                    NeutralButton(title: "Save", size: .compact) { Task { await saveCustomURL(customURL) } }
                        .disabled(customURL.trimmingCharacters(in: .whitespaces).isEmpty)
                    if status?.publicBaseUrl != nil {
                        TextButton(title: "Clear", inline: true) { Task { await saveCustomURL("") } }
                    }
                }
            }
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.vertical, CicadaTheme.spacingSM)
    }

    /// What outlives the connector, or answers on its address while it is down: in sight with its off (review of #607).
    private var exposureCard: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            if funnel?.otherProgram == true || status?.enabled != true,
               funnel?.isOpen == true || funnel?.step == "terminal" {
                line(funnel?.message ?? Copy.remoteFunnelLine, symbol: "exclamationmark.circle.fill",
                     tint: funnel?.otherProgram == true ? CicadaTheme.danger : CicadaTheme.warning)
                if funnel?.stopCommand != nil { funnelOffButton }
            }
            if status?.enabled != true { funnelOutcome }
            funnelOthers
        }
        .padding(CicadaTheme.spacingMD)
        .frame(maxWidth: .infinity, alignment: .leading)
        .settingsCardSurface()
    }

    private var needsExposureCard: Bool {
        guard let funnel else { return false }
        let ownOpen = (funnel.isOpen || funnel.step == "terminal")
            && (funnel.otherProgram == true || status?.enabled != true)
        return ownOpen || !(funnel.others ?? []).isEmpty
    }

    /// Every other public mapping on this machine: what it reaches, and the off to copy. Cicada can't prove it made one, so
    /// it never runs that off itself.
    @ViewBuilder
    private var funnelOthers: some View {
        ForEach(funnel?.others ?? []) { other in
            line(other.message, symbol: "exclamationmark.circle.fill",
                 tint: other.kind == "api" ? CicadaTheme.danger : CicadaTheme.warning)
            if let command = other.command { CommandBox(command: command) }
        }
    }

    private var funnelOffButton: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            TextButton(title: Copy.remoteFunnelOff, inline: true) { confirmFunnelOff = true }
                .disabled(funnelRunning)
                .accessibilityIdentifier("remote.funnel.off")
            if funnelRunning { ProgressView().controlSize(.small) }
        }
    }

    @ViewBuilder
    private var funnelOutcome: some View {
        if let funnelFailure {
            Text(funnelFailure)
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.danger)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
        if let funnelFix {
            SettingsHelpLink(url: funnelFix, label: Copy.remoteFunnelFix)
                .font(CicadaTheme.captionFont)
        }
    }

    private func line(_ text: String, symbol: String, tint: Color) -> some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
            Image(systemName: symbol).foregroundStyle(tint)
            Text(text)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
    }

    /// The apps that signed in, and any link connector. Only drawn with one to show.
    private var connectorsCard: some View {
        let active = connectors.filter(\.isActive)
        let past = connectors.filter { !$0.isActive }
        return SettingsGroupCard(header: Copy.RemoteConnect.connectedHeader) {
            ForEach(Array(active.enumerated()), id: \.element.id) { index, connector in
                if index > 0 { SettingsDivider() }
                RemoteConnectorRow(connector: connector,
                                   canRotate: serverURL != nil,
                                   // A signed-in app renews its own access: there is no link to rotate.
                                   onRotate: connector.signedIn ? nil : { Task { await rotate(connector) } },
                                   onRevoke: { pendingRevoke = connector })
                    .padding(.horizontal, CicadaTheme.spacingMD)
                    .padding(.vertical, CicadaTheme.spacingSM)
            }
            if !past.isEmpty {
                if !active.isEmpty { SettingsDivider() }
                DisclosureGroup(Copy.RemoteConnect.past(past.count)) {
                    ForEach(past) { connector in RemoteConnectorRow(connector: connector) }
                }
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .padding(CicadaTheme.spacingMD)
            }
        }
    }


    // MARK: Actions

    private func refreshSignIns() async {
        if let list = try? await APIClient.shared.fetchRemoteSignIns() { signIns = list }
    }

    private func deny(_ request: RemoteSignInWaiting) async {
        do {
            try await APIClient.shared.denyRemoteSignIn(ref: request.ref)
        } catch {
            problem = "Couldn't deny that sign-in: \(error.localizedDescription)"
        }
        await refreshSignIns()
    }

    private func denyAll() async {
        do {
            try await APIClient.shared.denyAllRemoteSignIns()
        } catch {
            problem = "Couldn't deny those sign-ins: \(error.localizedDescription)"
        }
        await refreshSignIns()
    }

    /// Once per visit, while the switch is on and the group can be seen. Turning it on probes on its own.
    private func probeIfShown() async {
        guard onScreen, !probedOnScreen, status?.enabled == true else { return }
        probedOnScreen = true
        await refresh(probe: true)
    }

    /// Ruling 59: the click, then what Tailscale says now. The page turns on the listener's state with the fresh status.
    private func runFunnel(_ action: String, shown: String?) async {
        funnelRunning = true
        funnelFailure = nil
        funnelFix = nil
        defer { funnelRunning = false }
        do {
            let answer = try await APIClient.shared.runRemoteFunnel(action: action, shown: shown)
            funnel = answer.funnel
            if answer.ok {
                approveURL = nil
            } else if action == "on", answer.funnel.allowed == false, let link = RemoteFunnel.fixLink(answer.fixUrl) {
                // Funnel not yet allowed on the tailnet: Tailscale's own approve page is the next step, and the page
                // finishes this click once Tailscale says it is allowed (`finishWhenAllowed`).
                approveURL = link
            } else {
                approveURL = nil
                // A state the page already says in its own line is not said twice.
                let message = answer.message ?? Copy.remoteFunnelFailed
                funnelFailure = message == answer.funnel.message ? nil : message
                funnelFix = RemoteFunnel.fixLink(answer.fixUrl)
            }
            status = (try? await APIClient.shared.fetchRemoteStatus(probe: false)) ?? status
        } catch {
            funnelFailure = RemoteFunnel.refusal(ConnectionModelText.detail(error)?.text,
                                                 stopCommand: action == "off" ? funnel?.stopCommand : nil)
        }
    }

    /// After the approve page opened: Tailscale's own read every 3 s, for at most ten minutes. Once it says Funnel is
    /// allowed, the click the person already made runs again, exactly the command shown now (ruling 59).
    private func finishWhenAllowed() async {
        guard approveURL != nil else { return }
        let until = Date().addingTimeInterval(600)
        while !Task.isCancelled, Date() < until {
            try? await Task.sleep(for: .seconds(3))
            if Task.isCancelled { return }
            await refreshFunnel(check: false)
            guard let now = funnel else { continue }
            // Unstructured: clearing `approveURL` restarts this task, which must not cancel the request it starts.
            if now.isOpen {
                Task { approveURL = nil; await refresh(probe: true) }
                return
            }
            if now.step == "off", now.allowed == true, let command = now.command {
                Task { await runFunnel("on", shown: command) }
                return
            }
        }
    }

    private func openTailscale() {
        let ids = ["io.tailscale.ipn.macos", "io.tailscale.ipn.macsys"]
        if let app = ids.lazy.compactMap({ NSWorkspace.shared.urlForApplication(withBundleIdentifier: $0) }).first {
            NSWorkspace.shared.openApplication(at: app, configuration: NSWorkspace.OpenConfiguration())
        } else {
            NSWorkspace.shared.open(Copy.RemoteConnect.tailscaleStore)
        }
        Task {
            // Signing in happens in Tailscale's window: look again a few times while the person is there.
            for _ in 0..<20 {
                try? await Task.sleep(for: .seconds(3))
                await refreshFunnel(check: false)
                if funnel?.step == "off" || funnel?.isOpen == true { return }
            }
        }
    }

    private func copy(_ text: String) {
        AppPasteboard.copy(text)
        copied = true
        Task {
            try? await Task.sleep(for: .seconds(2))
            copied = false
        }
    }

    private func refreshFunnel(check: Bool) async {
        do {
            let fresh = try await APIClient.shared.fetchRemoteFunnel(check: check)
            funnel = fresh.keepingAnswer(of: funnel)
        } catch {
            if let detail = ConnectionModelText.detail(error), detail.code == 404 { funnel = nil }
        }
    }

    private func refresh(probe: Bool) async {
        await refreshFunnel(check: probe)
        do {
            let fresh = try await APIClient.shared.fetchRemoteStatus(probe: probe)
            var merged = fresh
            // A plain poll must not flip a known answer back to "Checking…".
            if !probe, fresh.reachable == nil, let old = status, old.effectiveUrl == fresh.effectiveUrl {
                merged.reachable = old.reachable
            }
            status = merged
            if customURL.isEmpty, let own = merged.publicBaseUrl { customURL = own }
            problem = nil
        } catch {
            problem = "Couldn't reach Cicada's backend. Is it running?"
        }
        await refreshConnectors()
    }

    private func refreshConnectors() async {
        if let list = try? await APIClient.shared.fetchRemoteConnectors() { connectors = list }
        await refreshSignIns()
    }

    private func pollWhileOn() async {
        guard status?.enabled == true else { return }
        var ticks = 0
        while !Task.isCancelled {
            try? await Task.sleep(for: .seconds(3))
            if Task.isCancelled { return }
            ticks += 1
            if ticks % 10 == 0 { await refresh(probe: false) } else { await refreshSignIns() }
        }
    }

    private func setEnabled(_ on: Bool) async {
        switching = true
        defer { switching = false }
        do {
            let fresh = try await APIClient.shared.updateRemoteSettings(enabled: on)
            status = fresh
            switchNote = fresh.funnelNote
            if on { await refresh(probe: true) } else { await refreshFunnel(check: false) }
        } catch {
            problem = "Couldn't change that: \(error.localizedDescription)"
        }
    }

    private func saveCustomURL(_ value: String) async {
        do {
            let own = value.trimmingCharacters(in: .whitespaces)
            status = try await APIClient.shared.updateRemoteSettings(publicBaseURL: own)
            // Saving their own address is the person's way in: the connector answers on it from now.
            if !own.isEmpty, status?.enabled != true { status = try await APIClient.shared.updateRemoteSettings(enabled: true) }
            await refresh(probe: true)
        } catch {
            problem = "That address didn't work. Use the https:// address your tunnel gave you, with nothing after the host."
        }
    }

    private func rotate(_ connector: RemoteConnector) async {
        do {
            rotated = try await APIClient.shared.rotateRemoteConnector(id: connector.id)
            await refreshConnectors()
        } catch {
            problem = "Couldn't rotate \(connector.label): \(error.localizedDescription)"
        }
    }

    private func revoke(_ connector: RemoteConnector) async {
        do {
            _ = try await APIClient.shared.revokeRemoteConnector(id: connector.id)
            await refreshConnectors()
        } catch {
            problem = "Couldn't revoke \(connector.label): \(error.localizedDescription)"
        }
    }
}

/// One connector: mark · label · scope chips · expiry · last use · Rotate · Revoke (R-R35).
struct RemoteConnectorRow: View {
    let connector: RemoteConnector
    /// False while there is no public address (G135 final review): a rotate
    /// kills the old secret, and with nowhere to point the new one there would
    /// be nothing usable to show. Gated like New connector, and the backend
    /// refuses it with a 409 too.
    var canRotate = true
    var onRotate: (() -> Void)? = nil
    var onRevoke: (() -> Void)? = nil

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            RemoteAppMark(app: connector.remoteApp, size: CicadaTheme.scaled(32))
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Text(connector.label)
                        .font(CicadaTheme.bodyFont.weight(.semibold))
                        .foregroundStyle(CicadaTheme.textPrimary)
                    Text(connector.remoteApp.name)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
                HStack(spacing: CicadaTheme.spacingXS) {
                    ForEach(connector.grantedScopes) { scope in
                        Text(scope.title)
                            .font(CicadaTheme.captionFont)
                            .padding(.horizontal, CicadaTheme.spacingSM)
                            .padding(.vertical, CicadaTheme.scaled(2))
                            .background(Capsule().fill(CicadaTheme.surfaceElevated))
                            .foregroundStyle(CicadaTheme.textSecondary)
                    }
                }
                Text("\(RemoteConnectorText.expiry(connector)) · \(RemoteConnectorText.lastUsed(connector))")
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            Spacer(minLength: 0)
            if connector.isActive {
                if let onRotate {
                    Button("Rotate", action: onRotate)
                        .buttonStyle(.cicadaPlain)
                        .foregroundStyle(canRotate ? CicadaTheme.accent : CicadaTheme.textTertiary)
                        .disabled(!canRotate)
                        .help(canRotate ? "Make a new link — the old one stops working"
                                        : "Set up a way to reach this Mac first")
                }
                if let onRevoke {
                    Button("Revoke", role: .destructive, action: onRevoke)
                        .buttonStyle(.cicadaPlain)
                        .foregroundStyle(CicadaTheme.danger)
                }
            }
        }
        .padding(.vertical, CicadaTheme.spacingXS)
        .opacity(connector.isActive ? 1 : 0.6)
    }
}

/// Type the code from your own sign-in page → see who it is and where it returns → choose what it may do → Approve.
/// The only way a sign-in is approved: no list of codes, no click-to-approve.
struct RemoteSignInApproval: View {
    let onApproved: () -> Void
    @State private var typed = ""
    @State private var match: RemoteSignInMatch?
    @State private var scopes: Set<RemoteScope> = RemoteScope.defaults
    @State private var expiry: RemoteExpiry = .thirtyDays
    @State private var problem: String?
    @State private var busy = false

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text("Only type a code shown in a browser you opened just now. Didn't start a sign-in? Deny it — nothing connects without the code.")
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: CicadaTheme.spacingSM) {
                TextField("ABCD-EFGH", text: $typed)
                    .textFieldStyle(.roundedBorder)
                    .font(CicadaTheme.monoFont)
                    .frame(maxWidth: CicadaTheme.scaled(160))
                    .onSubmit { Task { await find() } }
                NeutralButton(title: "Find", size: .compact) { Task { await find() } }
                    .disabled(RemoteSignInText.normalizedCode(typed) == nil || busy)
            }
            if let match { details(match) }
            if let problem {
                Text(problem)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
            }
        }
    }

    @ViewBuilder
    private func details(_ match: RemoteSignInMatch) -> some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            RemoteAppMark(app: match.remoteApp, size: CicadaTheme.scaled(32))
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                Text(match.title())
                    .font(CicadaTheme.bodyFont.weight(.semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                Text(match.detail)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                if match.loopback {
                    Text("Any program on that device could have started this. Approve only if it was you.")
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.warning)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        HStack(spacing: CicadaTheme.spacingSM) {
            ForEach(RemoteScope.allCases) { scope in
                Toggle(scope.title, isOn: Binding(get: { scopes.contains(scope) },
                                                  set: { on in if on { scopes.insert(scope) } else { scopes.remove(scope) } }))
                    .toggleStyle(.checkbox)
                    .font(CicadaTheme.captionFont)
                    .help(scope.detail)
            }
        }
        HStack(spacing: CicadaTheme.spacingSM) {
            Picker("Expires", selection: $expiry) {
                ForEach(RemoteExpiry.allCases) { Text($0.title).tag($0) }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .frame(maxWidth: CicadaTheme.scaled(240))
            Spacer(minLength: 0)
            TextButton(title: "Cancel", inline: true) { reset() }
            PrimaryActionButton(title: "Approve") { Task { await approve() } }
                .disabled(scopes.isEmpty || busy)
        }
        Text(RemoteScope.summary(scopes))
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.textTertiary)
    }

    private func reset() {
        typed = ""
        match = nil
        problem = nil
    }

    private func find() async {
        guard let code = RemoteSignInText.normalizedCode(typed) else { return }
        busy = true
        defer { busy = false }
        do {
            let found = try await APIClient.shared.matchRemoteSignIn(code: code)
            match = found
            scopes = found.initialScopes
            problem = nil
        } catch {
            match = nil
            problem = "No sign-in is waiting with that code. Check it against the page, or start again from the app."
        }
    }

    private func approve() async {
        guard let code = RemoteSignInText.normalizedCode(typed) else { return }
        busy = true
        defer { busy = false }
        do {
            _ = try await APIClient.shared.approveRemoteSignIn(
                code: code, scopes: RemoteScope.allCases.filter(scopes.contains).map(\.rawValue),
                expiresInDays: expiry.days)
            reset()
            onApproved()
        } catch {
            problem = "Couldn't approve that sign-in: \(error.localizedDescription)"
        }
    }
}

/// An app's real mark (bundled PNG, clipped — three of them are opaque plates,
/// `LogoAssetTests.opaquePlate`) or its SF Symbol when no mark ships (R-R34).
struct RemoteAppMark: View {
    let app: RemoteApp
    var size: CGFloat = 28

    var body: some View {
        Group {
            if let logo = app.logoName, LogoImage.exists(name: logo) {
                LogoImage(name: logo, size: size)
                    .clipShape(CicadaTheme.shape(size * 0.22))
            } else {
                Image(systemName: app.symbol)
                    .font(CicadaTheme.font(size: size * 0.5))
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .frame(width: size, height: size)
                    .background(CicadaTheme.shape(size * 0.22).fill(CicadaTheme.surfaceElevated))
            }
        }
        .frame(width: size, height: size)
        .accessibilityLabel(app.name)
    }
}

/// The one click waiting on Tailscale's approve page, kept for the app's life (never stored): the page that resumes it
/// may be a later visit to Settings → Devices.
@MainActor @Observable
final class RemoteConnectPending {
    static let shared = RemoteConnectPending()
    var approveURL: URL?
}
