import Foundation

/// Say it once (owner 2026-12-01, DESIGN_RULES §9): a labelled control's tooltip adds something its label does not,
/// or there is none. "Use this" never hovers "Use this", "‹ Back to Ana" never hovers "Back to Ana (⌘[)", and a
/// labelled button's tooltip never prints its key: keys live in the menu bar and the `?` sheet. An icon-only control
/// is the exception — `IconButton` names its action, and a glyph that says it by itself (✕) shows nothing.
public enum Tooltip {
    /// The tooltip a control labelled `label` shows: `help` without its key, or nil when that is only the label again.
    /// `""` is how a caller passes "none" to `.help`, which AppKit draws as no tooltip.
    public static func extra(_ help: String?, label: String) -> String? {
        guard let help else { return nil }
        let text = withoutKeys(help)
        guard !text.isEmpty, !repeats(text, label: label) else { return nil }
        return text
    }

    /// True when `help` says what `label` already says on screen: the same words, ignoring case, punctuation, a
    /// leading "‹", a trailing "…" and any key in brackets.
    public static func repeats(_ help: String, label: String) -> Bool {
        let words = normalized(label)
        return !words.isEmpty && normalized(help) == words
    }

    /// `help` with every bracketed key taken out — "(⌘[)", "(Esc)", "(M)", "(⏎)", "(⌘Z)" — and the space before it.
    public static func withoutKeys(_ help: String) -> String {
        help.replacingOccurrences(of: keyPattern, with: "", options: [.regularExpression])
            .trimmingCharacters(in: .whitespaces)
    }

    /// A key in brackets: modifier glyphs then a key, a named key, or one letter or digit alone.
    public static let keyPattern = #"\s*\((?:[⌘⌥⇧⌃]+\s?\S{1,6}|[Ee]sc|⏎|↩|[A-Z0-9]|Space|Tab|Return|Left arrow|Right arrow)\)"#

    public static func normalized(_ text: String) -> String {
        let stripped = withoutKeys(text).lowercased()
            .replacingOccurrences(of: "‹", with: "")
            .replacingOccurrences(of: "›", with: "")
            .replacingOccurrences(of: "…", with: "")
        let kept = stripped.unicodeScalars.map { CharacterSet.alphanumerics.contains($0) ? Character($0) : " " }
        return String(kept).split(separator: " ").joined(separator: " ")
    }
}
