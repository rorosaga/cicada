import Foundation

/// G245 (ruling 79 (b), owner 2026-11-24, "Should the accounts you follow be read?" "2. yes") — the words of X's Following
/// stream and its list. Few words, no provider named but the site itself (the site's own name is the page's), the AI the
/// person uses is "your AI app" (provider-neutral copy, owner 2026-09-30).
extension Copy.Streams {
    /// A following stream's purpose, when its name does not say.
    public static let followingFor = "Kept outside memory; only added to pages you already have"
    public static let followingLabel = "Following"
    public static func followingSearch(_ total: Int?) -> String {
        total.map { "Search \(UsageFormat.count($0)) account\($0 == 1 ? "" : "s")" } ?? "Search accounts"
    }
    public static let followingOff = "Following is off. Turn it on above and your AI app reads who you follow."
    public static let followingWaiting = "Nothing read yet. Your AI app reads it on its next visit."
    public static let followingFailed = "Couldn't read the kept accounts. Try again in a moment."
    public static let followingLoading = "Reading the accounts you follow"
    public static let followingPageChip = "Their page"
    public static let followingMaybePageChip = "Maybe their page"
    public static let followingMatchHelp = "Open this page in your memory"
    public static let followingMaybeHelp = "Matched by name alone; it is only a suggestion until you take its link"
    public static func followingSince(_ when: String) -> String { "since \(when)" }
    public static func followingSinceHelp(_ day: String) -> String { "First seen in your following list on \(day)." }
    public static func followingOpenProfile(_ name: String) -> String { "Open \(name) on X" }
    public static let followingForget = "Forget kept accounts"
    public static func followingForgotten(_ n: Int) -> String {
        n == 0 ? "No accounts were kept for this memory."
            : "Forgot \(n) kept account\(n == 1 ? "" : "s"). Pages that already gained a link keep it."
    }
    public static let followingForgetHelp = "Pages that already gained a link keep it."
}
