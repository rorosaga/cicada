import CoreGraphics
import SwiftUI

/// Onboarding v2 (G217, G92, ruling 36 D1/D6; 2026-10-22) — seven steps, one verb each, a visible Skip on the working
/// steps: Welcome · Intelligence · Agents · Permissions · Sources · Saved lists · Meet your bookworm · Done.
/// *Permissions* (owner 2026-11-03) asks for every macOS permission in one place, before the Sources it unlocks
/// (`PermissionsStep`); a new stored name, so no saved step moves. *Saved lists* (owner
/// 2026-10-26, ruling 39's dated line) asks once, pre-ticked, whether the person's own agent keeps their saved lists
/// current; its answer is the consent (`SavedListsStep`). *See how* is a sheet over Sources,
/// never a step. *Meet your bookworm* (owner 2026-10-23) explains the menu-bar worm's number before the worm appears:
/// it comes after Sources, because what Sources brings in is what the number counts, and right before Done, so the
/// worm lands in the menu bar as setup closes (`MenuBarIntro`).
/// It replaced the seven-step flow (Import, Agents, Skills, Who reads, Keep it running); `init(stored:)` maps every
/// name either flow could have stored, so a person who quit mid-way on any build resumes on the nearest step.
enum OnboardingPage: Int, CaseIterable, Comparable {
    case welcome, intelligence, agents, permissions, sources, memory, savedLists, menuBar, done

    static let stepCount = allCases.count
    static func < (a: OnboardingPage, b: OnboardingPage) -> Bool { a.rawValue < b.rawValue }

    var step: Int { rawValue + 1 }
    var next: OnboardingPage? { OnboardingPage(rawValue: rawValue + 1) }
    var previous: OnboardingPage? { OnboardingPage(rawValue: rawValue - 1) }
    /// Welcome and Done are the room over a card, and *Meet your bookworm* the big menu-bar worm over a card; the
    /// working steps are the split frame, the room in its pane.
    var isSplit: Bool { self != .welcome && self != .done && self != .menuBar }
    /// The working steps carry a visible Skip (design-refs pattern 12): nothing on them is required. The worm's step
    /// too — skipping it still puts the worm in the menu bar, without the flight.
    var skippable: Bool { isSplit || self == .menuBar }

    /// The name a step is stored under (`OnboardingState.savedStep`) — a word, never the raw value, so a reorder
    /// never moves a stored step.
    var storedName: String {
        switch self {
        case .welcome: "welcome"
        case .intelligence: "intelligence"
        case .agents: "agents"
        case .permissions: "permissions"
        case .sources: "sources"
        case .memory: "memory"
        case .savedLists: "savedLists"
        case .menuBar: "menuBar"
        case .done: "done"
        }
    }

    /// Hyrum mode B: every step name a build could have stored, mapped to the step that now holds its job. The
    /// seven-step flow's Import became Sources, Who reads became Intelligence, and Skills and Keep it running (gone
    /// from onboarding; both live on in the Skills page and Settings → General) land on the step after them.
    init?(stored: String) {
        switch stored {
        case "welcome": self = .welcome
        case "intelligence", "whoReads": self = .intelligence
        case "agents": self = .agents
        case "permissions": self = .permissions
        case "sources", "import", "skills": self = .sources
        case "memory": self = .memory
        case "savedLists": self = .savedLists
        case "menuBar": self = .menuBar
        case "done", "ready", "keepRunning": self = .done
        default: return nil
        }
    }

    /// The worm's mood in onboarding's room (owner 2026-10-16: the study room is onboarding's one illustration,
    /// DR-13): awake to say hello, reading for who reads and what comes in, happy to meet the agents and when set.
    var roomMood: BookwormState {
        switch self {
        case .welcome: .awake
        case .intelligence, .permissions, .sources, .memory, .savedLists: .reading
        case .agents, .done: .happy
        // No room on this step — the menu-bar worm itself is the picture; its mood is the illustration's.
        case .menuBar: .happy
        }
    }
}

enum OnboardingInput { case pointer, keyboard }

enum OnboardingNav {
    /// R-OB3 — DR-60: a key never animates; the pointer path narrows on the drawer curve (DR-61's column row),
    /// and Reduce Motion drops the movement (`CicadaMotion.columns`).
    static func animation(_ input: OnboardingInput, reduceMotion: Bool) -> Animation? {
        input == .keyboard ? nil : CicadaMotion.columns(reduceMotion: reduceMotion)
    }

    /// A topbar segment links to any page already reached — never past Get started before the owner is saved (R-OB2).
    static func canJump(to page: OnboardingPage, furthest: OnboardingPage, ownerSaved: Bool) -> Bool {
        page <= furthest && (page == .welcome || ownerSaved)
    }
}

/// R-OB1 — the frame's geometry (F-02's board: pane 540, column padding 64, topbar 52, foot 36 from the bottom).
enum OnboardingLayout {
    /// The pane is the room whole, floor to wall, edge to edge (ROR-118): 560 pt at 1x is 112 lattice columns at
    /// 5 pt (`OnboardingRoomLayout`), so the room is never a strip floating in a wide ground.
    static let pane: CGFloat = 560
    /// The step's headline sits this far under the topbar on every step, and the foot on the same line at the bottom,
    /// so nothing moves between steps (ROR-118 round 2).
    static let stepTop: CGFloat = 44
    static let minColumn: CGFloat = 620
    static let minPane: CGFloat = 240
    static let columnPadding: CGFloat = 64
    static let topbarHeight: CGFloat = 52
    /// The foot's band (ROR-118 round 3): a hairline over Back, Set up later, Skip and Continue, 88 pt tall, on the window's bottom edge.
    static let footHeight: CGFloat = 88
    static let cardMaxWidth: CGFloat = 640
    /// Welcome alone is wider (ROR-118): the room is its picture, 960 pt wide at 6 pt a cell, over a card of the same width.
    static let welcomeMaxWidth: CGFloat = 960
    static let cardBottom: CGFloat = 48
    static let gutter: CGFloat = 16
    /// The Sources grid's tile: wide enough for its two-line consent caption at 1×, so a 532 pt column holds 3.
    static let sourceTile: CGFloat = 150
    /// One height for every tile (looks pass 2026-10-23): a row of tiles sized to its longest caption made the grid's
    /// rows 100, 135 and 76 pt tall. The mark, the title, a two-line caption and the status line fit.
    static let sourceTileHeight: CGFloat = 128

    /// The room's pane gives way before the column does, and goes rather than become a sliver: it is art only
    /// (DR-13), so losing it loses no word. Always a whole number of cells wide (`OnboardingRoomLayout`).
    static func paneWidth(windowWidth w: CGFloat, scale: CGFloat) -> CGFloat {
        OnboardingRoomLayout.paneWidth(windowWidth: w, scale: scale)
    }

    static func cardWidth(windowWidth w: CGFloat, scale: CGFloat) -> CGFloat {
        max(0, min(cardMaxWidth * scale, w - 2 * gutter * scale))
    }

    static func welcomeWidth(windowWidth w: CGFloat, scale: CGFloat) -> CGFloat {
        max(0, min(welcomeMaxWidth * scale, w - 2 * gutter * scale))
    }
}
