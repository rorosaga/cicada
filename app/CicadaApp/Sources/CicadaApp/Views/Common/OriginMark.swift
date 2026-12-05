import AppKit
import SwiftUI
import CicadaUI

/// One origin, one mark, at any size: the installed app's icon → a bundled
/// PNG → the origin's SF Symbol in its colour (R-L1). The Sleep queue rows,
/// the study desk, the consolidation history and the Sources grid all use it,
/// so an episode reads the same everywhere and the same as its tile in the
/// import catalog.
///
/// The drawn-glyph rung that used to sit between the PNG and the symbol is
/// gone: `ChromeGlyph` was wrong on four independent axes (pre-2015 palette,
/// ~90° rotation, an undersized centre disc, flat fills instead of gradients)
/// and `SafariGlyph` was Apple's compass tinted an invented blue. A
/// wrong-coloured mark that appears only when an asset is missing looks like a
/// logo and isn't — worse than the honest SF Symbol.
struct OriginMark: View {
    let origin: String
    var size: CGFloat = 14

    /// The service's own mark exists — its app is actually installed here (Launch Services hands back an icon) or a
    /// logo is bundled — never the SF Symbol stand-in. A known bundle id alone is not enough: Brave, Dia, Obsidian or
    /// Wispr Flow may be absent. `appIcon` is the installed-icon lookup, injectable for tests.
    @MainActor
    static func hasRealMark(_ origin: String,
                            appIcon: @MainActor (String) -> Bool = { InstalledAppIcon.image(bundleId: $0, size: 16) != nil }) -> Bool {
        if origin == OriginIconography.cicada { return true }
        if let bundleId = OriginIconography.appBundleId(for: origin), appIcon(bundleId) { return true }
        guard let name = OriginIconography.logoName(for: origin) else { return false }
        return LogoImage.exists(name: name)
    }

    var body: some View {
        Group {
            if origin == OriginIconography.cicada {
                Image(nsImage: NSApplication.shared.applicationIconImage).resizable().interpolation(.high).scaledToFit()
            } else if let bundleId = OriginIconography.appBundleId(for: origin),
               let icon = InstalledAppIcon.image(bundleId: bundleId, size: size) {
                Image(nsImage: icon).resizable().interpolation(.high).scaledToFit()
            } else if let name = OriginIconography.logoName(for: origin), LogoImage.exists(name: name) {
                LogoImage(name: name, size: size)
            } else {
                Image(systemName: OriginIconography.symbol(for: origin))
                    .font(CicadaTheme.font(size: size * 0.8, weight: .medium))
                    .foregroundStyle(OriginIconography.color(for: origin))
            }
        }
        .frame(width: size, height: size)
        .accessibilityLabel(OriginIconography.label(for: origin))
    }
}
