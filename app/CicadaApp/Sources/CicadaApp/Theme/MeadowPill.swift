import SwiftUI

/// Track I T4 (design §7, R-IA16) — the one meadow pill: the intake panel's
/// Import and the done card's Read now (part b adds the Welcome's Start).
/// Everywhere else the primary action stays `accent` (`PrimaryActionButton`).
/// A system button (D5): no lift of its own.
struct MeadowPill: View {
    let title: String
    var systemImage: String? = nil
    var isBusy = false
    let action: () -> Void

    @Environment(\.controlActiveState) private var activeState
    @Environment(\.isEnabled) private var isEnabled

    /// Disabled, the plate is the system's neutral one, so the ink is too (as `PrimaryActionInk`, 2026-12-04).
    private var ink: Color {
        !isEnabled ? CicadaTheme.textSecondary
            : LiquidGlass.meadowInkIsOnMeadow(activeState) ? CicadaTheme.onMeadow : CicadaTheme.textPrimary
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: CicadaTheme.spacingXS) {
                if isBusy {
                    ProgressView().controlSize(.small)
                } else if let systemImage {
                    Image(systemName: systemImage)
                }
                Text(title)
            }
            .foregroundStyle(ink)
        }
        .meadowPillStyle()
        .disabled(isBusy)
        .accessibilityLabel(title)
    }
}
