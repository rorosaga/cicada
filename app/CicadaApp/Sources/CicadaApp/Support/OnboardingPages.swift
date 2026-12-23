import CoreGraphics
import SwiftUI
import CicadaUI

/// The first launch (ruling 124, owner 2026-12-22; G92, G217): three screens, then Home with one card (`HomeStart`).
/// Hello, or the memory that is already here (`FoundMemory`); Connect your agents, with one line for who reads; the notch.
enum OnboardingPage: Int, CaseIterable, Comparable {
    case welcome, agents, notch

    static func < (a: OnboardingPage, b: OnboardingPage) -> Bool { a.rawValue < b.rawValue }

    /// This screen's number (1-based), for VoiceOver.
    var number: Int { rawValue + 1 }
    var next: OnboardingPage? { OnboardingPage(rawValue: rawValue + 1) }

    /// The one working screen is the split frame, the room in its pane; the others are a picture over a card.
    var isSplit: Bool { self == .agents }

    /// The name a step is stored under (`OnboardingState.savedStep`) — a word, never the raw value, so a reorder
    /// never moves a stored step.
    var storedName: String {
        switch self {
        case .welcome: "welcome"
        case .agents: "agents"
        case .notch: "notch"
        }
    }

    /// Hyrum mode B: every step name any build could have stored, mapped to the screen a person who quit there comes back
    /// to: who reads is a line on Connect your agents, and everything after the agents is behind them.
    init?(stored: String) {
        switch stored {
        case "welcome": self = .welcome
        case "agents", "intelligence", "whoReads": self = .agents
        case "notch", "sources", "import", "skills", "permissions", "memory", "savedLists", "done", "ready",
             "keepRunning", "menuBar": self = .notch
        default: return nil
        }
    }

    /// The worm's mood in onboarding's room (owner 2026-10-16: the study room is onboarding's one illustration,
    /// DR-13): awake to say hello, happy to meet the agents.
    var roomMood: BookwormState { self == .agents ? .happy : .awake }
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
    /// The two card screens (ROR-118): the picture, 960 pt wide at 6 pt a cell, over a card of the same width.
    static let welcomeMaxWidth: CGFloat = 960
    static let gutter: CGFloat = 16
    /// The room's pane gives way before the column does, and goes rather than become a sliver: it is art only
    /// (DR-13), so losing it loses no word. Always a whole number of cells wide (`OnboardingRoomLayout`).
    static func paneWidth(windowWidth w: CGFloat, scale: CGFloat) -> CGFloat {
        OnboardingRoomLayout.paneWidth(windowWidth: w, scale: scale)
    }

    static func welcomeWidth(windowWidth w: CGFloat, scale: CGFloat) -> CGFloat {
        max(0, min(welcomeMaxWidth * scale, w - 2 * gutter * scale))
    }
}
