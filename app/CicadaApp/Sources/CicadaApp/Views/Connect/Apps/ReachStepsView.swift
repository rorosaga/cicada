import AppKit
import SwiftUI
import CicadaUI

/// Making this Mac reachable (owner 2026-12-01, kept on 2026-12-02): Tailscale on this Mac, then the public address,
/// one thing to press at a time (`RemoteConnectFlow`). *Turn on* runs exactly the command the backend shows (ruling
/// 59); a tailnet that has not allowed Funnel yet answers with Tailscale's own approve page, and the model finishes that
/// click once Tailscale says it is allowed. Drawn in the Connect sheet before an app's steps, and on the Public address
/// row when an address set up once is not answering.
struct ReachStepsView: View {
    let model: RemoteConnectModel

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            ForEach(model.reachSteps) { step in row(step) }
        }
    }

    private func row(_ step: RemoteConnectFlow.Step) -> some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            glyph(step)
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(step.title)
                        .font(CicadaTheme.rowFont)
                        .foregroundStyle(step.phase == .later ? CicadaTheme.textTertiary : CicadaTheme.textPrimary)
                    if let detail = step.detail, !detail.isEmpty {
                        Text(detail)
                            .font(step.phase == .done && step.id == 2 ? CicadaTheme.monoFont : CicadaTheme.captionFont)
                            .foregroundStyle(step.tone == .warning ? CicadaTheme.warning : CicadaTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                }
                .accessibilityElement(children: .combine)
                .accessibilityLabel(Copy.RemoteConnect.stepLabel(step.title, done: step.phase == .done))
                if step.id == 2, step.phase == .current { outcome }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            trailing(step)
        }
        .padding(.vertical, CicadaTheme.spacingXS)
    }

    private func glyph(_ step: RemoteConnectFlow.Step) -> some View {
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
    private func trailing(_ step: RemoteConnectFlow.Step) -> some View {
        if step.busy || (model.funnelRunning && step.id == 2) {
            ProgressView().controlSize(.small)
        } else if step.phase == .current, let action = step.action {
            switch action {
            case .getTailscale, .updateTailscale:
                PrimaryActionButton(title: action == .getTailscale ? Copy.RemoteConnect.getTailscale
                                                                   : Copy.RemoteConnect.updateTailscale) {
                    NSWorkspace.shared.open(Copy.RemoteConnect.tailscaleStore)
                }
            case .openTailscale:
                PrimaryActionButton(title: Copy.RemoteConnect.openTailscale) { model.openTailscale() }
            case .checkAgain:
                TextButton(title: Copy.RemoteConnect.checkAgain, inline: true) {
                    Task { await model.refresh(probe: true) }
                }
            case .turnOn(let command):
                PrimaryActionButton(title: Copy.RemoteConnect.turnOn) {
                    Task {
                        await model.runFunnel("on", shown: command)
                        await model.turnOnIfReachable()
                    }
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

    @ViewBuilder
    private var outcome: some View {
        if let failure = model.funnelFailure {
            Text(failure)
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.danger)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
        if let fix = model.funnelFix {
            SettingsHelpLink(url: fix, label: Copy.remoteFunnelFix)
                .font(CicadaTheme.captionFont)
        }
    }
}
