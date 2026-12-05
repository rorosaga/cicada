import Foundation

/// ROR-114 (owner: "just saying these get read through your browser should be fine … if I'm logged out Cicada should
/// detect this") — the words of a source the person's own agent reads in their browser. One line each, no paragraph;
/// a service is named only as the source itself.
extension Copy {
    public enum Browser {
        /// The healthy state, in its own colour next to a connection's green.
        public static let through = "Through your browser"
        public static let notReadYet = "Not read yet"
        public static let signedOut = "Signed out"
        public static let couldntRead = "Couldn't read"
        public static func lastRead(_ ago: String) -> String { "last read \(ago)" }
        public static let signedOutDetail = "sign in, then try again"
        public static let couldntReadDetail = "try again"
        /// The attention line under a signed-out source's head, with its one action.
        public static func signIn(_ site: String) -> String { "Sign in to \(site) in your browser, then try again." }
        public static let tryAgain = "Try again"
        /// A link, in link ink with the chevron every link in the app wears (`SettingsInlineLink`).
        public static let openProfile = "Open profile ›"
        public static func profileHelp(_ site: String) -> String { "Open your \(site) profile in your browser" }
    }
}
