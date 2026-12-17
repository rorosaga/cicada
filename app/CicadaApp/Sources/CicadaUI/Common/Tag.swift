import SwiftUI

/// DR-44 — the one pill: 11 medium `textSecondary` on a `bgSelected` capsule, 18 pt tall, tabular.
/// A colour variant adds a 6 pt dot INSIDE the pill and never tints the pill. Never a filter, never
/// mono. The option rows' ages are this (DR-42).
public struct Tag: View {
    public init(text: String, dot: Color? = nil) {
        self.text = text
        self.dot = dot
    }

    public static let height: CGFloat = 18
    public static let dotSize: CGFloat = 6

    public let text: String
    public var dot: Color? = nil

    public var body: some View {
        HStack(spacing: CicadaTheme.scaled(5)) {
            if let dot {
                Circle().fill(dot).frame(width: CicadaTheme.scaled(Self.dotSize), height: CicadaTheme.scaled(Self.dotSize))
            }
            Text(text).monospacedDigit()
        }
        .font(CicadaTheme.font(size: 11, weight: .medium))
        .foregroundStyle(CicadaTheme.textSecondary)
        .padding(.horizontal, CicadaTheme.scaled(7))
        .frame(height: CicadaTheme.scaled(Self.height))
        .background(Capsule().fill(CicadaTheme.bgSelected))
    }
}
