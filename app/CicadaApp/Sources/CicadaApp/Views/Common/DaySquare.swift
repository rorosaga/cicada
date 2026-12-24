import SwiftUI
import CicadaUI

/// One day as a small square, wherever the app draws days in a row: a project's strip (ruling 119) and the Sleep page's
/// year. Greener the more happened (`CicadaTheme.workDay`); a dot in it says Sleep ran, so the shape says it without the
/// colour. The dot is one ink in a ring of the page's ground, so the same mark reads on the palest and the deepest green.
struct DaySquare: View {
    var level = 0
    var slept = false
    let side: CGFloat

    static let corner: CGFloat = 0.27

    var body: some View {
        CicadaTheme.shape(side * Self.corner)
            .fill(CicadaTheme.workDay(level))
            .overlay {
                if slept {
                    Circle().fill(CicadaTheme.textSecondary)
                        .frame(width: side * 0.28, height: side * 0.28)
                        .padding(side * 0.08)
                        .background(Circle().fill(CicadaTheme.bgBase))
                }
            }
            .frame(width: side, height: side)
            .accessibilityHidden(true)
    }
}
