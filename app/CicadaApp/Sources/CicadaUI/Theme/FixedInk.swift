import AppKit
import SwiftUI

/// The few colours that must NOT follow a theme or an appearance (G261, DR-83). Each is named for why it is fixed, so a
/// view reads a name here and the colour-literal lint (`ColorLiteralLintTests`) keeps every literal inside `Theme/`.
extension CicadaTheme {
    /// Over a photo, a camera feed or a video frame the picture decides the ground, so the ink is white on a black
    /// shade in every theme.
    public enum OverMedia {
        public static let ink = Color.white
        public static let shade = Color.black
    }

    /// A QR code's ground: white in every theme, so any camera finds the modules.
    public static let qrGround = Color.white
    public static let qrGroundCI = CIColor(red: 1, green: 1, blue: 1)

    /// A mask's ink: only its alpha counts, it is never seen.
    public static let maskInk = Color.black

    /// What a dim over the window is made of: black in every theme (the Settings backdrop).
    public static let dimInk = Color.black

    /// A map still's labels, drawn into the image for the appearance it was made for (`PlaceMap`): MapKit's own
    /// light and dark tiles are the ground, not a theme's surface.
    public static func mapLabelInk(dark: Bool) -> NSColor { dark ? .white : NSColor(white: 0.08, alpha: 1) }
    public static func mapLabelPaper(dark: Bool) -> NSColor { dark ? NSColor(white: 0.12, alpha: 0.92) : NSColor(white: 1, alpha: 0.92) }
}
