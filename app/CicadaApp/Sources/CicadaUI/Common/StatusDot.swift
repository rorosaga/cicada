import SwiftUI

/// A dot and, when it adds something, one word. The dot says on or off by itself (owner 2026-12-01: "remove
/// repetitive texts that repeat what is implied in icons/components"), so a plain on/off word ("Connected", "Not
/// connected", "On", "Off", "Active") is the hover and the accessibility label, never printed beside it. A word that
/// says more than the dot ("Paired", "Waiting", "Offline · seen 5 min ago") stays on screen.
public struct StatusDot: View {
    public init(word: String, on: Bool, ring: Bool = false) {
        self.word = word
        self.on = on
        self.ring = ring
    }

    public let word: String
    public var on: Bool
    /// A hollow dot: on, but not right now (a device heard from within days). Shape as well as colour, so the three
    /// states read apart without it (DR-7: no new hue).
    public var ring = false

    /// The words the dot's colour already says.
    public static let saidByTheDot: Set<String> = [
        Copy.Status.connected, Copy.Status.notConnected, Copy.Status.on, Copy.Status.off, Copy.Status.active,
        Copy.gateOn, Copy.gateOff, Copy.bankActive,
        Copy.DevicesPage.connectedNow, Copy.DevicesPage.seenRecently, Copy.DevicesPage.notSeenForDays,
        Copy.DevicesPage.neverSeen,
    ]

    public static func printsWord(_ word: String) -> Bool { !saidByTheDot.contains(word) }

    public var body: some View {
        HStack(spacing: CicadaTheme.scaled(5)) {
            Group {
                if ring {
                    Circle().strokeBorder(CicadaTheme.success, lineWidth: CicadaTheme.scaled(1.5))
                } else {
                    Circle().fill(on ? CicadaTheme.success : CicadaTheme.textTertiary.opacity(0.6))
                }
            }
            .frame(width: CicadaTheme.scaled(7), height: CicadaTheme.scaled(7))
            if Self.printsWord(word) {
                Text(word)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(on ? CicadaTheme.textSecondary : CicadaTheme.textTertiary)
                    .lineLimit(1)
            }
        }
        .fixedSize()
        .contentShape(Rectangle())
        .help(Self.printsWord(word) ? "" : word)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(word)
    }
}
