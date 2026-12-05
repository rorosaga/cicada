import Foundation

// MARK: - Onboarding: meet the bookworm (owner 2026-10-23)

/// The menu-bar worm's words. Since D2 (owner 2026-12-03) Meet your bookworm is no longer a step: Done's worm carries its
/// one line. What the number counts is
/// `StatusSnapshot.waitingForSleep` — `GET /status` `episodes.readable`, the conversations Sleep itself would read —
/// the badge's own source (`deriveBookwormState`), said in the menu bar's words ("12 conversations waiting for Sleep").
/// Plain words, no jargon: Sleep is said as what Cicada does, not as a page name.
extension Copy {
    public enum MeetWorm {
        /// D2 (owner 2026-12-03): Done's worm says the step's one line, under it.
        public static let doneLine = "I live in your menu bar. My number counts what waits to be read."
        /// The big worm's VoiceOver name: what it is and what its number means, once.
        public static let imageLabel = "The menu-bar bookworm. Its number counts conversations waiting to become memory."
    }
}
