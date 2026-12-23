import AppKit
import SwiftUI
import CicadaUI

/// The live presenter of the connector flow: the notch's own window (`NotchPanelHost`), as the offer's, except that it
/// takes the keyboard once the person clicks inside it (`SaveWhyNSPanel`), for the code the approval needs. It never
/// activates Cicada: the browser stays the active app, and closing gives the keyboard back to it.
@MainActor
final class ConnectorFlowPanelController: ConnectorFlowPresenting {
    private let host = NotchPanelHost(makePanel: {
        SaveWhyNSPanel(contentRect: .zero, styleMask: [.nonactivatingPanel, .borderless], backing: .buffered,
                       defer: false)
    })
    /// The app in front when the flow showed (the provider's browser): it gets the keyboard back on close.
    private var returnTo: pid_t?

    func show(_ center: ConnectorFlowCenter) {
        let front = NSWorkspace.shared.frontmostApplication
        returnTo = front?.processIdentifier == ProcessInfo.processInfo.processIdentifier ? nil : front?.processIdentifier
        host.show { ConnectorFlowView(center: center, notch: $0) }
        (host.window as? SaveWhyNSPanel)?.onEscape = { [weak center] in center?.close() }
    }

    func refit() {
        // Next turn, once SwiftUI has laid the new step out.
        DispatchQueue.main.async { [host] in host.refit() }
    }

    func hide() {
        if host.window?.isKeyWindow == true, let pid = returnTo, let app = NSRunningApplication(processIdentifier: pid) {
            NSApp.yieldActivation(to: app)
            app.activate(from: .current, options: [])
        }
        returnTo = nil
        host.hide()
    }
}

/// The flow, drawn: the bookworm beside the provider's own mark, one title, one line, at most one button that matters,
/// and the shared approval once a sign-in waits. Notch-black in both appearances (`CicadaTheme.Notch`), the notch's
/// shape growing on its spring and only fading under Reduce Motion (DR-66). No countdown: this is the person's task.
struct ConnectorFlowView: View {
    let center: ConnectorFlowCenter
    let notch: SaveWhyNotchModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        if let provider = center.provider {
            let progress: CGFloat = reduceMotion || notch.grown ? 1 : 0
            let shape = SaveWhyNotchShape(progress: progress, collapsed: notch.collapsed)
            card(provider)
                .padding(.top, notch.band)
                .padding(.horizontal, SaveWhyNotch.ear)
                .opacity(notch.grown ? 1 : 0)
                .background(CicadaTheme.Notch.surface)
                .clipShape(shape)
                .overlay {
                    shape.stroke(CicadaTheme.Notch.edge, lineWidth: 1)
                        .mask(LinearGradient(stops: [.init(color: .clear, location: 0),
                                                     .init(color: .black, location: 0.45)],
                                             startPoint: .top, endPoint: .bottom))
                        .opacity(notch.grown ? 1 : 0)
                }
                .animation(notch.grown ? CicadaMotion.notchGrow(reduceMotion: reduceMotion)
                                       : CicadaMotion.notchShrink(reduceMotion: reduceMotion), value: notch.grown)
                .accessibilityElement(children: .contain)
                .accessibilityLabel(Copy.ConnectorOffer.connecting(provider.name))
        }
    }

    private func card(_ provider: ConnectProvider) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            header(provider)
            switch center.step {
            case .approve, .connected:
                // No Cancel of its own: the notch's × is the one way out.
                SignInApprovalPanel(expected: provider.app, style: .notch, onApproved: { _ in center.approved() })
            case .needsAddress:
                actions { primary(Copy.ConnectorOffer.openSettings) { center.finishInSettings() } }
            case .addIt(let address):
                addIt(provider, address: address)
            case .checking, .noBackend:
                EmptyView()
            }
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.top, CicadaTheme.spacingSM)
        .padding(.bottom, CicadaTheme.spacingMD)
        .frame(width: SaveWhyPanelView.width, alignment: .leading)
        .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { _ in
            // The approval changes height inside itself (the code found, the app shown): the window follows.
            center.refit()
        }
    }

    private func header(_ provider: ConnectProvider) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingSM) {
            WormFace(mood: center.step == .connected ? .pleased : .asking, size: SaveWhyPanelView.headPoints)
                .accessibilityHidden(true)
            if let name = provider.app.logoName, let mark = LogoImage.bundledImageNow(for: name) {
                Image(nsImage: mark)
                    .resizable()
                    .interpolation(.high)
                    .aspectRatio(contentMode: .fit)
                    .frame(width: CicadaTheme.scaled(ConnectSuggestPanelView.iconPoints),
                           height: CicadaTheme.scaled(ConnectSuggestPanelView.iconPoints))
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(Self.title(center.step, provider))
                    .font(CicadaTheme.font(size: 13, weight: .semibold))
                    .foregroundStyle(CicadaTheme.Notch.textPrimary)
                    .lineLimit(1)
                if let line = Self.line(center.step, provider) {
                    Text(line)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.Notch.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 0)
            Button { center.close() } label: {
                Image(systemName: "xmark")
                    .font(CicadaTheme.font(size: 11, weight: .semibold))
                    .foregroundStyle(CicadaTheme.Notch.textTertiary)
                    .frame(width: CicadaTheme.scaled(22), height: CicadaTheme.scaled(22))
                    .contentShape(Circle())
            }
            .buttonStyle(.cicadaPlain)
            .accessibilityLabel(Copy.ConnectorOffer.close)
        }
    }

    private func addIt(_ provider: ConnectProvider, address: String) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Text(provider.copyText(serverURL: address))
                    .font(CicadaTheme.monoFont)
                    .foregroundStyle(CicadaTheme.Notch.textSecondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .textSelection(.enabled)
                Spacer(minLength: 0)
                Button(center.copied ? Copy.ConnectorOffer.copied : Copy.ConnectorOffer.copy) { center.copyAgain() }
                    .buttonStyle(.cicadaPlain)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.Notch.textSecondary)
            }
            .padding(.horizontal, CicadaTheme.scaled(10))
            .padding(.vertical, CicadaTheme.scaled(7))
            .background(CicadaTheme.shape(CicadaTheme.scaled(8)).strokeBorder(CicadaTheme.Notch.chipRing, lineWidth: 1))
            actions {
                HStack(spacing: CicadaTheme.scaled(6)) {
                    ProgressView().controlSize(.small).tint(CicadaTheme.Notch.textTertiary)
                    Text(Copy.ConnectorOffer.waiting(provider.name))
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.Notch.textTertiary)
                        .lineLimit(1)
                }
                Spacer()
                if provider.openURL(serverURL: address) != nil {
                    primary(Copy.ConnectorOffer.open(provider.name)) { center.openProvider() }
                }
            }
        }
    }

    private func actions<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Spacer(minLength: 0)
            content()
        }
    }

    /// The one filled answer, as the offer's Yes is drawn (`ConnectSuggestPanelView.answer`).
    private func primary(_ title: String, action: @escaping () -> Void) -> some View {
        let insets = ConnectSuggestPanelView.answerInsets
        return Button(action: action) {
            Text(title)
                .font(CicadaTheme.font(size: ConnectSuggestPanelView.answerFont, weight: .semibold))
                .foregroundStyle(CicadaTheme.Notch.textPrimary)
                .lineLimit(1)
                .fixedSize()
                .padding(.vertical, CicadaTheme.scaled(insets.top))
                .padding(.horizontal, CicadaTheme.scaled(insets.leading + 4))
                .background(Capsule().fill(CicadaTheme.Notch.chipSelected))
                .overlay(Capsule().strokeBorder(CicadaTheme.Notch.chipSelectedRing, lineWidth: 1))
                .contentShape(Capsule())
        }
        .buttonStyle(.cicadaPlain)
    }

    static func title(_ step: ConnectorFlow.Step, _ provider: ConnectProvider) -> String {
        switch step {
        case .addIt: Copy.ConnectorOffer.addTitle(provider.name)
        default: Copy.ConnectorOffer.connecting(provider.name)
        }
    }

    static func line(_ step: ConnectorFlow.Step, _ provider: ConnectProvider) -> String? {
        switch step {
        case .checking: Copy.ConnectorOffer.checking
        case .noBackend: Copy.ConnectorOffer.noBackend
        case .needsAddress: Copy.ConnectorOffer.needsAddress
        case .addIt: Copy.ConnectorOffer.addHow(provider)
        case .approve, .connected: nil
        }
    }
}
