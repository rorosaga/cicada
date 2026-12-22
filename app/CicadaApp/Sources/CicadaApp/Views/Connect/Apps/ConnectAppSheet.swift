import AppKit
import SwiftUI
import CicadaUI

/// Connect one app (owner 2026-12-02): pick the provider, make this Mac reachable if it is not yet, open the provider's
/// page with the address already copied, follow its steps (with the floating guide pointing at them when the person
/// asks), then type the code its sign-in shows. The code panel is `SignInApprovalPanel` (connect_page's, shared with
/// the notch), mounted for the whole visit so its green check plays out. Ruling 32 holds: a sign-in is approved only by
/// the code typed here.
struct ConnectAppSheet: View {
    @State var provider: ConnectProvider
    let onClose: () -> Void

    @State private var model = RemoteConnectModel.shared
    @State private var opened = false
    @State private var copied = false
    @State private var approved: RemoteConnector?
    @State private var guide = ConnectGuideController.shared
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                    picker
                    ConnectHero(provider: provider, connected: approved != nil)
                        .frame(maxWidth: .infinity)
                    if let approved {
                        success(approved)
                    } else if !model.ready {
                        reach
                    } else {
                        steps
                    }
                }
                .padding(CicadaTheme.spacingLG)
            }
            SettingsDivider().padding(.leading, -CicadaTheme.spacingMD)
            HStack {
                if !model.signIns.isEmpty, approved == nil {
                    TextButton(title: Copy.ConnectApps.denyAll, inline: true) { Task { await model.denyAll() } }
                }
                Spacer()
                if approved != nil {
                    PrimaryActionButton(title: Copy.ConnectApps.done) { close() }
                } else {
                    NeutralButton(title: Copy.ConnectApps.done, size: .compact) { close() }
                        .keyboardShortcut(.cancelAction)
                }
            }
            .pillButtons()   // DR-85: a primary's action row
            .padding(.horizontal, CicadaTheme.spacingLG)
            .padding(.vertical, CicadaTheme.spacingMD)
        }
        .frame(width: CicadaTheme.scaled(600), height: CicadaTheme.scaled(640))
        .background(CicadaTheme.background)
        .task { await model.refresh(probe: model.status?.enabled == true) }
        .task { await model.poll(fast: true) }
        .onChange(of: provider) { _, _ in
            opened = false
            guide.stop()
        }
        .onChange(of: model.signIns.isEmpty) { _, empty in
            // The provider's part is done once its sign-in waits: the guide steps back, the code is typed here.
            if !empty { guide.stop() }
        }
        .onChange(of: model.approvedInNotch) { _, connector in
            if let connector, approved == nil { approved = connector }
        }
        .onDisappear {
            model.approvedInNotch = nil
            guide.stop()
        }
    }

    // MARK: Parts

    /// The dynamic menu: every provider, the one being connected selected, a connected one marked.
    private var picker: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ForEach(ConnectProvider.allCases) { candidate in
                let selected = candidate == provider
                let isConnected = candidate != .custom && candidate.isConnected(in: model.connectors)
                Button {
                    Instant.run { provider = candidate }
                } label: {
                    VStack(spacing: CicadaTheme.spacingXS) {
                        RemoteAppMark(app: candidate.app, size: CicadaTheme.scaled(28))
                        HStack(spacing: CicadaTheme.scaled(4)) {
                            Text(candidate == .custom ? Copy.ConnectApps.another : candidate.name)
                                .font(CicadaTheme.captionFont)
                                .foregroundStyle(selected ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                                .lineLimit(1)
                            if isConnected {
                                Image(systemName: "checkmark.circle.fill")
                                    .font(CicadaTheme.icon(.badge))
                                    .foregroundStyle(CicadaTheme.success)
                                    .accessibilityHidden(true)
                            }
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, CicadaTheme.spacingSM)
                    .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                        .fill(selected ? CicadaTheme.bgSelected : Color.clear))
                    .ringedUnless(!selected, in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.cicadaPlain)
                .accessibilityLabel(isConnected ? Copy.ConnectApps.connected(candidate.name) : candidate.name)
                .accessibilityAddTraits(selected ? .isSelected : [])
                .accessibilityIdentifier("connect.pick.\(candidate.rawValue)")
            }
        }
    }

    private var reach: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text(Copy.ConnectApps.reachTitle)
                .font(CicadaTheme.font(size: 15, weight: .medium))
                .foregroundStyle(CicadaTheme.textPrimary)
            Text(Copy.ConnectApps.reachDetail)
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ReachStepsView(model: model)
                .padding(.top, CicadaTheme.spacingXS)
            if let problem = model.problem {
                Text(problem).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
            }
        }
    }

    private var steps: some View {
        let all = ConnectGuide.steps(for: provider)
        let current = ConnectGuide.current(for: provider, opened: opened, waiting: !model.signIns.isEmpty,
                                           pageStep: guide.provider == provider ? guide.stepID : nil)
        return VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            if provider == .gemini {
                Text(Copy.ConnectApps.geminiWhere)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            ForEach(all) { step in
                stepRow(step, index: all.firstIndex(of: step)! + 1, current: current)
            }
        }
    }

    private func stepRow(_ step: ConnectGuideStep, index: Int, current: Int) -> some View {
        let done = step.id < current
        let isCurrent = step.id == current
        return HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            Image(systemName: done ? "checkmark.circle.fill" : "\(index).circle")
                .font(CicadaTheme.font(size: 15))
                .foregroundStyle(done ? CicadaTheme.success : isCurrent ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                .frame(width: CicadaTheme.scaled(18))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                Text(step.text)
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(isCurrent || done ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
                if step.kind == .open || (provider == .custom && step.id == 1) { addressLine(primary: isCurrent) }
                if step.kind == .onPage, isCurrent, provider != .custom { showMe }
                if step.kind == .code { codePanel }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .contain)
    }

    /// The address, with the one click that copies it and opens the provider's page.
    private func addressLine(primary: Bool) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if let url = model.serverURL {
                Text(provider.copyText(serverURL: url))
                    .font(CicadaTheme.monoFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .textSelection(.enabled)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .padding(.horizontal, CicadaTheme.spacingSM)
                    .frame(height: CicadaTheme.scaled(28))
                    .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(CicadaTheme.bgSelected))
                NeutralButton(title: copied ? Copy.ConnectApps.copied : Copy.ConnectApps.copyAddress, size: .compact,
                              quiet: provider != .custom) { copyAddress() }
            }
            Spacer(minLength: 0)
            if let page = provider.openURL(serverURL: model.serverURL) {
                if primary {
                    PrimaryActionButton(title: Copy.ConnectApps.open(provider.name)) { open(page) }
                        .accessibilityIdentifier("connect.open")
                } else {
                    NeutralButton(title: Copy.ConnectApps.open(provider.name), size: .compact) { open(page) }
                        .pillButtons()   // DR-85
                }
            }
        }
    }

    private var showMe: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if guide.running, guide.provider == provider, !GuideTargetFinder.allowed {
                // Without Accessibility the bubble alone follows the steps; with it, the cursor points too.
                Text(Copy.ConnectApps.Guide.needsAccessibility)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                TextButton(title: Copy.ConnectApps.Guide.allow, inline: true) {
                    NSWorkspace.shared.open(MacPermission.accessibility.settingsURL())
                }
            } else if guide.running, guide.provider == provider {
                ProgressView().controlSize(.small)
                Text(guide.note ?? Copy.ConnectApps.Guide.lookingFor)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            } else {
                NeutralButton(title: Copy.ConnectApps.showMe, systemImage: "cursorarrow.rays", size: .compact) {
                    guide.start(provider)
                }
                .accessibilityIdentifier("connect.showMe")
            }
        }
    }

    private var codePanel: some View {
        SignInApprovalPanel(expected: provider == .custom ? nil : provider.app) { connector in
            approved = connector
            Task { await model.refreshConnectors() }
        }
        .padding(CicadaTheme.spacingMD)
        .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(CicadaTheme.settingsCardFill))
        .ringed(.resting, in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
    }

    private func success(_ connector: RemoteConnector) -> some View {
        VStack(spacing: CicadaTheme.spacingSM) {
            Text(Copy.ConnectApps.connected(ConnectProvider.provider(for: connector.remoteApp) == .custom
                                                ? connector.label : provider.name))
                .font(CicadaTheme.displayFont(size: 22))
                .tracking(CicadaTheme.displayTracking(size: 22))
                .foregroundStyle(CicadaTheme.textPrimary)
            Text(RemoteScope.summary(Set(connector.grantedScopes)))
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textSecondary)
        }
        .frame(maxWidth: .infinity)
        .multilineTextAlignment(.center)
    }

    // MARK: Actions

    private func open(_ page: URL) {
        copyAddress()
        // A verify copy pointed at a mock page never opens the real site (`GuideTargetFinder.verifyHost`).
        if GuideTargetFinder.verifyHost == nil { NSWorkspace.shared.open(page) }
        opened = true
        SignInPromptCenter.shared.expect(provider)
        guide.start(provider, afterOpening: true)
    }

    private func copyAddress() {
        guard let url = model.serverURL else { return }
        AppPasteboard.copy(provider.copyText(serverURL: url))
        copied = true
        Task {
            try? await Task.sleep(for: .seconds(2))
            copied = false
        }
    }

    private func close() {
        guide.stop()
        onClose()
    }
}

/// Cicada, the app's mark, and the connection between them: dots travelling while it is being made, a green check once
/// it is (owner 2026-12-02: "animated arrows like a connection, and a green checkmark when approved"). Under Reduce
/// Motion the dots stand still.
struct ConnectHero: View {
    let provider: ConnectProvider
    let connected: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            OriginMark(origin: OriginIconography.cicada, size: CicadaTheme.scaled(44))
            ZStack {
                if connected {
                    Image(systemName: "checkmark.circle.fill")
                        .font(CicadaTheme.font(size: 26))
                        .foregroundStyle(CicadaTheme.success)
                        .transition(reduceMotion ? .opacity : .scale(scale: 0.95).combined(with: .opacity))
                } else {
                    flow
                }
            }
            .frame(width: CicadaTheme.scaled(96), height: CicadaTheme.scaled(32))
            .animation(CicadaMotion.success(reduceMotion: reduceMotion), value: connected)
            RemoteAppMark(app: provider.app, size: CicadaTheme.scaled(44))
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(connected ? Copy.ConnectApps.connected(provider.name) : provider.name)
    }

    /// Five dots, each brightening in turn from left to right: a connection under way.
    private var flow: some View {
        TimelineView(.animation(minimumInterval: CicadaMotion.ambientFrameInterval, paused: reduceMotion)) { context in
            let phase = reduceMotion ? 0
                : context.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: CicadaMotion.connectFlowPeriod)
                    / CicadaMotion.connectFlowPeriod
            HStack(spacing: CicadaTheme.scaled(7)) {
                ForEach(0..<5) { i in
                    let lit = reduceMotion ? 0.55 : Self.brightness(dot: i, of: 5, phase: phase)
                    Circle()
                        .fill(CicadaTheme.textSecondary.opacity(lit))
                        .frame(width: CicadaTheme.scaled(5), height: CicadaTheme.scaled(5))
                }
                Image(systemName: "chevron.right")
                    .font(CicadaTheme.icon(.badge))
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
        }
    }

    /// A soft pulse travelling along the row: brightest where `phase` is, fading over a third of the row.
    static func brightness(dot i: Int, of n: Int, phase: Double) -> Double {
        let at = Double(i) / Double(max(n - 1, 1))
        let distance = abs(at - phase)
        return 0.25 + 0.75 * max(0, 1 - distance * 3)
    }
}
