import SwiftUI
import CicadaUI

/// G217 (owner 2026-10-22: "all logos the same size and style"): the one tile a third-party mark sits in wherever a
/// connection is listed — Settings → Sleep, the Agents page, Devices, You's profiles, and (UI-B) Sources.
///
/// One size per density, never a per-call number: `.regular` is a 26 pt mark in a 36 pt tile, `.dense` an 18 pt mark
/// in a 24 pt tile for long lists, and `.roomy` (ROR-118 round 3, onboarding's rows alone) a 36 pt mark in a 48 pt tile. The tile is the neutral elevated surface with the resting 1 pt ring (DR-9, never a
/// tint and never a shadow), and every size scales with `uiScale` (DR-70). The mark itself is never altered (DR-52): a
/// bare glyph (Claude, Gemini …) keeps its margin, and a vendor's own app icon (Chrome, Cursor, Grok …) fills the tile
/// to the same corner, in every density (`MarkOnTile`, 2026-12-22).
///
/// The lookup order is DR-52's: the app installed on this Mac (`bundleId` — Apple's apps are never bundled, R-L3),
/// then the bundled mark (`logo`, a slug in the shared set, resolved through `BrandMark` so `codex` draws OpenAI's
/// mark), then a monogram of `name` for an agent the set has no mark for (CLAUDE.md's picture precedence ends there),
/// or `systemFallback` when the caller named a glyph.
struct LogoTile: View {
    enum Density { case regular, dense, roomy }

    let logo: String?
    var name: String = ""
    var bundleId: String? = nil
    var density: Density = .regular
    /// The glyph when there is no mark. Left at its default, a named row draws its monogram instead; a caller that
    /// names a glyph (a device's laptop, a key, a link) gets the glyph.
    var systemFallback: String = LogoTile.monogramFallback
    static let monogramFallback = "app"
    /// A named glyph read at full strength and size (`textPrimary`, 0.78 of the mark) — a choice row's key or sparkle,
    /// which has no vendor mark to carry it (ROR-118 round 2). Left false, the glyph is the quiet one every list uses.
    var glyphProminent = false

    static func tileSide(_ density: Density) -> CGFloat {
        CicadaTheme.scaled(density == .roomy ? 48 : density == .regular ? 36 : 24)
    }

    static func markSide(_ density: Density) -> CGFloat {
        CicadaTheme.scaled(density == .roomy ? 36 : density == .regular ? 26 : 18)
    }

    private var tile: CGFloat { Self.tileSide(density) }
    private var mark: CGFloat { Self.markSide(density) }
    private var radius: CGFloat { tile * 0.25 }

    var body: some View {
        ZStack {
            CicadaTheme.shape(radius).fill(CicadaTheme.surfaceElevated)
            content
        }
        .frame(width: tile, height: tile)
        .ringed(in: CicadaTheme.shape(radius))
        .accessibilityHidden(true)
    }

    @ViewBuilder
    private var content: some View {
        if let picture = MarkPicture.mark(bundleId: bundleId, logo: logo, tile: tile) {
            MarkOnTile(picture: picture, tile: tile, radius: radius, mark: mark)
        } else if !name.isEmpty, systemFallback == Self.monogramFallback {
            Text(LogoImage.monogram(for: name))
                .font(CicadaTheme.font(size: mark * 0.5, weight: .semibold))
                .foregroundStyle(CicadaTheme.textSecondary)
                .minimumScaleFactor(0.6)
                .lineLimit(1)
        } else {
            Image(systemName: systemFallback)
                .font(CicadaTheme.font(size: mark * (glyphProminent ? 0.78 : 0.62), weight: .regular))
                .foregroundStyle(glyphProminent ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
        }
    }
}

/// The marks in the shared set (`app/assets/logo-set/manifest.json`, G217) that no origin, channel or agent pill
/// claims yet: the provider table's umbrellas (`GET /providers` names them by slug, drawn by the Agents page and
/// Settings → Sleep) and the source marks the Sources page (UI-B) and You's profiles draw. `LogoAssetTests`
/// reads this list so an orphaned file still fails.
enum LogoSet {
    static let umbrellaMarks: [String] = [
        "claude", "openai", "gemini", "grok", "muse", "cursor", "opencode", "hermes", "openclaw", "copilot", "zed",
        "devin", "warp", "amp", "instinct", "openrouter", "fireworks", "deepinfra", "together", "groq", "mistral",
        "t3",   // G228 follow-up (2026-10-29): T3 Code's own mark, from its repository at a pinned commit
    ]
    static let sourceMarks: [String] = [
        "x", "instagram", "youtube", "linkedin", "reddit", "tiktok", "github", "scholar", "telegram", "whatsapp",
        "spotify", "pinterest", "chrome", "firefox", "arc", "brave", "rss", "gmail", "google-calendar", "google-drive", "wispr",
        "notion", "linear", "clickup", "fireflies", "granola", "circleback", "read-ai", "otter", "readwise", "raindrop", "tailscale",
    ]
    static var all: [String] { umbrellaMarks + sourceMarks }
}
