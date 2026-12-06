import AppKit
import SwiftUI
import CicadaUI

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
