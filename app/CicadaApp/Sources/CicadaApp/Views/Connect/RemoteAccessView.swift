import AppKit
import SwiftUI
import CicadaUI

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
                        .help(canRotate ? "Make a new link. The old one stops working"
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
