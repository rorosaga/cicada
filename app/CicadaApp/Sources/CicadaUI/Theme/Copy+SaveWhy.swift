import Foundation

/// G191 — the "What made you save this?" panel and its Settings switch. The reason labels themselves come from the
/// backend (`GET /sources/saved-why/options`), so the words the panel shows are the words the record keeps.
extension Copy {
}

// MARK: - G191 v3: the bookmark history and the bookmark's page
extension Copy {
}

// MARK: - The menu-bar badge (2026-10-14)
extension Copy {
    /// What the bookworm's badge counts, in words: the inbox's questions (owner 2026-10-14 read "99" as a
    /// consolidation count). The header line, the inbox line and the status item's tooltip all say it.
    public static func questionsWaiting(_ n: Int) -> String {
        "\(UsageFormat.count(n)) question\(n == 1 ? "" : "s") waiting"
    }
    /// The menu-bar badge's words (owner 2026-10-19): "3 conversations waiting for Sleep".
    public static func waitingForSleep(_ n: Int) -> String {
        "\(UsageFormat.count(n)) conversation\(n == 1 ? "" : "s") waiting for Sleep"
    }
}
