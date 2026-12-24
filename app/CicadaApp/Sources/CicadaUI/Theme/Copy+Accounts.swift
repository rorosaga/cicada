import Foundation

extension Copy {
    /// G291: several accounts of the person's own on one source.
    public enum Accounts {
        public static let all = "All"
        public static let label = "Your accounts"
        public static let savedFrom = "Saved from"
        public static func from(_ names: [String]) -> String { "from " + names.joined(separator: ", ") }
        public static func several(_ count: Int) -> String { "\(count) accounts" }
    }
}
