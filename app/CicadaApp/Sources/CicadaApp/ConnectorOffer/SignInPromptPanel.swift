import AppKit
import SwiftUI
import CicadaUI

/// The live presenter of the waiting sign-in's box: the notch's own window, as the connector flow's. By itself it never
/// takes the keyboard; opened by the person it does, so the copied code can be pasted at once.
@MainActor
final class SignInPromptPanelController: SignInPromptPresenting {
    private let host = NotchPanelHost(makePanel: {
        SaveWhyNSPanel(contentRect: .zero, styleMask: [.nonactivatingPanel, .borderless], backing: .buffered,
                       defer: false)
    })

    /// The window up now, for the tests that drive the real one.
    var window: NSWindow? { host.window }

    func show(_ center: SignInPromptCenter, keyboard: Bool) {
        host.show { SignInPromptView(center: center, notch: $0) }
        guard let panel = host.window as? SaveWhyNSPanel else { return }
        panel.onEscape = { [weak center] in center?.close() }
        if keyboard { panel.takeKeyboard() }
    }

    func refit() {
        DispatchQueue.main.async { [host] in host.refit() }
    }

    func hide() { host.hide() }
}

struct SignInPromptView: View {
    let center: SignInPromptCenter
    let notch: SaveWhyNotchModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let progress: CGFloat = reduceMotion || notch.grown ? 1 : 0
        let shape = SaveWhyNotchShape(progress: progress, collapsed: notch.collapsed)
        card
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
            .accessibilityLabel(Self.title(center.expected))
    }

    private var card: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(alignment: .center, spacing: CicadaTheme.spacingSM) {
                WormFace(mood: .asking, size: SaveWhyPanelView.headPoints)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(Self.title(center.expected))
                        .font(CicadaTheme.font(size: 13, weight: .semibold))
                        .foregroundStyle(CicadaTheme.Notch.textPrimary)
                        .lineLimit(1)
                    Text(Copy.ConnectorOffer.notYou)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.Notch.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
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
            SignInApprovalPanel(expected: center.expected?.app, style: .notch) { center.approved($0) }
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.top, CicadaTheme.spacingSM)
        .padding(.bottom, CicadaTheme.spacingMD)
        .frame(width: SaveWhyPanelView.width, alignment: .leading)
        .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { _ in center.refit() }
    }

    static func title(_ expected: ConnectProvider?) -> String {
        expected.map { Copy.ConnectorOffer.connecting($0.name) } ?? Copy.ConnectorOffer.someoneAsks
    }
}
