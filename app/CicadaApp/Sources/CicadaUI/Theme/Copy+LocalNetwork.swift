import Foundation

/// G132 ruling 51f — the first-share step, the routes in words and Devices' Advanced fold. DR-59: sentence case, short,
/// said once; no address, port or variable is ever shown. "Tailscale" is the person's own overlay named as their
/// route (a choice they made), never as the one doing Cicada's job.
extension Copy {
    public enum LocalNetwork {
        // The first-share step (owner D4): the act the person clicked is its title, so nothing above repeats the row.
        public static let name = "Local network"
        public static let unlocks = "Your devices find each other on this network"
        public static let firewall = "If macOS asks about incoming connections, choose Allow."
        public static let continueTitle = "Continue"

        // A route as one word (never an address or a port)
        public static let sameNetwork = "Same network"
        public static let tailscale = "Tailscale"
        public static let yourAddress = "Your address"
        public static let relay = "Relay"
        public static let queued = "Queued"
        public static func reached(_ date: Date, now: Date = Date()) -> String {
            // A minute timeline's `now` is the minute's start: within a minute is "just now", never "in 24 seconds".
            if now.timeIntervalSince(date) < 60 { return "reached just now" }
            return "reached \(RelativeDateTimeFormatter().localizedString(for: date, relativeTo: now))"
        }
        public static let full = "Queue full: nothing waiting was lost, but new changes aren't kept until the home answers."

        // Devices' last fold (owner D9: the relay is never a default)
        public static let advanced = "Advanced"
        public static let relayOn = "Relay on"

        public static var labels: [String] {
            [name, unlocks, firewall, continueTitle, sameNetwork, tailscale, yourAddress, relay, queued, full, advanced,
             relayOn]
        }
    }
}
