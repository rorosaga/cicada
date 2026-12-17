import SwiftUI

/// R-AG8, amended 2026-12-02 (owner, via the coordinator): Claude Code wears the official Claude mark, plain. The
/// `>_` badge the app used to draw over its corner read as noise on the phone, and one rule holds for both apps: the
/// row's name already says which Claude it is. The mark file is never edited or recoloured (DR-52). A logical name
/// still maps to the file it draws from here, in `LogoImage`, the one place every bundled mark is drawn, so every
/// caller keeps passing the name it passes today.
///
/// The two byte-identical legacy rasters `claude-code.png` and `claude-desktop.png` stay deleted: the logical names
/// resolve to `claude.png` here.
public enum BrandMark {
    public struct Composition: Equatable {
        public init(file: String) {
            self.file = file
        }

        /// The bundled file (without `.png`) the mark is drawn from.
        public let file: String
    }

    public static func composition(for name: String) -> Composition {
        switch name {
        case "claude-code", "claude-desktop": Composition(file: "claude")
        // G217 (owner 2026-10-22): one mark per provider umbrella. Codex and ChatGPT are OpenAI's products and draw
        // its mark; Gemini CLI draws Gemini's. The logical names stay, so no caller changes.
        case "codex", "chatgpt": Composition(file: "openai")
        case "gemini-cli": Composition(file: "gemini")
        // G228 follow-up (2026-10-29): T3 Code's way draws its umbrella's mark (the vendor's own, `t3`).
        case "t3code": Composition(file: "t3")
        default: Composition(file: name)
        }
    }
}
