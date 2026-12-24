import Foundation
import CicadaUI

// Onboarding v3 (2026-10-24, after HeyClicky's onboarding) — the new decisions, pure, so the views stay renderers and
// the rules are tested without a window (`OnboardingV3Tests`).

// MARK: The worm's ways out

/// Every way out of onboarding, and how the menu-bar worm arrives for each (owner 2026-10-23: the worm shows on every
/// exit). Since v3 the flight is Done's closing beat: Open Cicada by pointer flies it from Done; every other exit shows
/// it with no flight (a key never animates, DR-60), and Reduce Motion fades it (DR-66).
enum OnboardingExit: CaseIterable {
    case openCicadaByPointer, openCicadaByKey, setUpLater, closeRerun, tryDemo, quitMidway

    func reveal(from frame: CGRect?, reduceMotion: Bool) -> MenuBarReveal {
        switch self {
        case .openCicadaByPointer:
            return (frame.map { MenuBarReveal.fly(from: $0) } ?? .instant).resolved(reduceMotion: reduceMotion)
        case .openCicadaByKey, .setUpLater, .closeRerun, .tryDemo, .quitMidway:
            return .instant
        }
    }
}

// MARK: Words

/// The bar onboarding v3 holds every step to (HeyClicky: 4–7-word titles, 1–2 sentences): a title of at most seven
/// words and a body of at most twenty-five — the step's own sentences, not its buttons, its frame or a name the
/// person typed. Measured on each step's longest variant (`OnboardingV3Tests`).
enum OnboardingWords {
    static let titleCap = 7
    static let bodyCap = 25

    struct Step: Equatable {
        let name: String
        let title: String
        let body: [String]
    }

    /// A word has a letter: "—", "·" and "3:00" are not words.
    static func count(_ parts: [String]) -> Int {
        parts.joined(separator: " ").split { $0.isWhitespace }.filter { $0.contains { $0.isLetter } }.count
    }

    /// Each step's title and its longest body.
    static var steps: [Step] {
        [
            Step(name: "welcome", title: Copy.welcomeHello("Verify"), body: [Copy.welcomeLine]),
            Step(name: "welcome, a memory here already", title: Copy.welcomeHello("Verify"),
                 body: [Copy.FirstMinutes.foundLine, Copy.FirstMinutes.usedBy(["Claude Code", "Codex"]),
                        Copy.FirstMinutes.holds(conversations: 12, pages: 5)]),
            Step(name: "agents", title: Copy.agentsTitle,
                 body: [Copy.FirstMinutes.agentsSubline, Copy.FirstMinutes.planReads("ChatGPT plan"), "Tonight at 3:00 AM"]),
            Step(name: "agents, nobody reads", title: Copy.agentsTitle,
                 body: [Copy.FirstMinutes.agentsSubline, Copy.FirstMinutes.nobodyReads, Copy.FirstMinutes.nobodyReadsDetail]),
            Step(name: "notch", title: Copy.FirstMinutes.notchTitle, body: [Copy.FirstMinutes.notchSubline]),
            Step(name: "notch, no notch", title: Copy.FirstMinutes.topTitle, body: [Copy.FirstMinutes.notchSubline]),
        ]
    }
}
