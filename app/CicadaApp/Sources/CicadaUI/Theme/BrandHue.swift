import SwiftUI

/// The hues that belong to someone else: a source's, an agent's, Chrome's tab groups (G261, DR-83). They are
/// identity, so they never change with a theme or an appearance, and they live here, inside `Theme/`, where the
/// colour-literal lint (`ColorLiteralLintTests`) allows a literal. A view asks for one by name and never writes a hex.
public enum BrandHue {
    // MARK: Agents on Connect (each its maker's own mark colour)
    public static let claudeCode = Color(hex: 0xD97757)
    public static let cursor = Color(hex: 0x5C6AC4)
    public static let openclaw = Color(hex: 0xE0623D)
    public static let codex = Color(hex: 0x10A37F)
    public static let claudeDesktop = Color(hex: 0xC96442)
    public static let hermes = Color(hex: 0xB8A88F)
    public static let geminiCLI = Color(hex: 0x4796E3)

    /// A source origin's hue, as `OriginIconography` draws it; nil when the origin has none of its own.
    public static func origin(_ origin: String) -> Color? {
        switch origin {
        case "cursor": return Color(hex: 0x6E56CF)
        case "codex": return Color(hex: 0x10A37F)
        case "chrome-bookmark": return Color(hex: 0x4285F4)
        case "safari-bookmark", "safari-tab": return Color(hex: 0x00A2E8)
        case "telegram", "telegram-chats": return Color(hex: 0x26A5E4)
        case "whatsapp": return Color(hex: 0x25D366)
        case "rss": return Color(hex: 0xEE802F)
        case "calendar", "calendar-local": return Color(hex: 0xFF3B30)
        case "google-calendar": return Color(hex: 0x4285F4)
        case "apple-notes": return Color(hex: 0xFFCC00)
        case "share-sheet": return Color(hex: 0x8896FF)
        case "instagram-saved": return Color(hex: 0xE1306C)
        case "youtube-playlist", "youtube-history": return Color(hex: 0xFF0000)
        case "pinterest": return Color(hex: 0xE60023)
        case "reddit-saved", "reddit": return Color(hex: 0xFF4500)
        case "x-bookmarks", "x-likes", "x-reposts", "x": return Color(hex: 0x14171A)
        case "linkedin-saved": return Color(hex: 0x0A66C2)
        case "tiktok-saved", "tiktok-history": return Color(hex: 0xFE2C55)
        case "spotify-saved", "spotify-history": return Color(hex: 0x1DB954)
        case "substack-saved", "substack-history": return Color(hex: 0xFF6719)
        // Google blue, the same swatch the Chrome row carries — same vendor,
        // and this tint is only ever seen when the bundled mark is missing.
        case "gemini-export": return Color(hex: 0x4285F4)
        // Matches `ConnectedChannelRow.tint(for: "files")`: `saved-link` is
        // that row's origin, and R-L4's whole point is that one source is one
        // picture wherever it is drawn.
        case "saved-link": return Color(hex: 0x8896FF)
        case "saved-image": return Color(hex: 0x8896FF)
        // ROR-118 round 5 - a folder wears the system folder's blue, so the Waiting list never mixes a grey glyph with full-colour marks.
        case "folder", "hex": return Color(hex: 0x3B9AF2)
        // Antigravity's own blue, only seen when the bundled mark is missing.
        case "antigravity": return Color(hex: 0x3186FF)
        default: return nil
        }
    }

    /// A Sources row's tint (R4: one row per browser, tinted like its `OriginIconography` origin); nil when none.
    public static func channel(_ id: String) -> Color? {
        switch id {
        case "rss": return Color(hex: 0xEE802F)
        case "calendar": return Color(hex: 0xFF3B30)
        // R4 — one row per browser, tinted like its `OriginIconography` origin.
        case "chrome-bookmarks": return Color(hex: 0x4285F4)
        case "safari-bookmarks", "safari-tabs": return Color(hex: 0x00A2E8)
        case "notes": return Color(hex: 0xFFCC00)
        case "telegram": return Color(hex: 0x26A5E4)
        case "files": return Color(hex: 0x8896FF)
        case "pinterest": return Color(hex: 0xE60023)
        case "reddit": return Color(hex: 0xFF4500)
        default: return nil
        }
    }

    /// Chrome's tab-group swatch for its colour word.
    public static func chromeTabGroup(_ word: String) -> Color {
        switch word {
        case "blue": return Color(hex: 0x1A73E8)
        case "red": return Color(hex: 0xD93025)
        case "yellow": return Color(hex: 0xF9AB00)
        case "green": return Color(hex: 0x188038)
        case "pink": return Color(hex: 0xD01884)
        case "purple": return Color(hex: 0xA142F4)
        case "cyan": return Color(hex: 0x007B83)
        case "orange": return Color(hex: 0xFA903E)
        default: return Color(hex: 0x5F6368)
        }
    }
}
