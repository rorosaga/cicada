import SwiftUI

/// The app's motion vocabulary (G137, spec R-M4) — the one place outside
/// `SleepMotion` where an animation duration is spelled.
///
/// Before this file, 47 `.animation(…)` / `withAnimation(…)` sites in 13
/// files each spelled their own literal and not one of them honoured Reduce
/// Motion — only the Sleep page did, through `SleepMotion`. Every function
/// here returns `nil` under Reduce Motion, which is SwiftUI for "jump to the
/// new value": the terminal frame, the same rule `SleepMotion` states.
/// `MotionLiteralLintTests` fails the build on a `duration` label anywhere
/// else, so a new literal cannot quietly skip that switch.
///
/// Named by curve, documented by use — a new call site picks by what it is
/// doing, not by what number looked right:
///
/// - `press` — easeOut 0.12 s: a button's press dip (`CicadaPlainButtonStyle`).
/// - `hover` — easeInOut 0.15 s: pointer hover fills, and short state fades
///   (selected, copied, asking, drag-over).
/// - `snap` — spring 0.2 s: a small in-place change (a row showing more
///   lines, a resolving flag, a strip collapsing).
/// - `standard` — spring 0.25 s: switching tabs, toggling a group.
/// - `panel` — spring 0.3 s: a card, panel or overlay arriving or leaving; a
///   list reflowing.
/// - `expand` — spring 0.3 s, bounce 0.15: an inbox card opening with give.
/// - `lift` — snappy 0.18 s: `hoverLift()`.
/// - `settle` — easeInOut 0.35 s: a value-driven bar (= `SleepMotion.settle`).
/// - `morph` — smooth 0.35 s: glass or matched-geometry shapes changing form.
public enum CicadaMotion {
    /// The ceiling every transition here sits under — the same 400 ms budget
    /// `SleepMotion.maxDuration` holds for the Sleep page.
    public static let maxDuration: TimeInterval = 0.4

    /// Was `CicadaPlainButtonStyle.pressAnimationDuration` (G83).
    public static let pressDuration: TimeInterval = 0.12
    public static let hoverDuration: TimeInterval = 0.15
    public static let snapDuration: TimeInterval = 0.2
    public static let standardDuration: TimeInterval = 0.25
    public static let panelDuration: TimeInterval = 0.3
    public static let expandDuration: TimeInterval = 0.3
    public static let expandBounce: Double = 0.15
    public static let liftDuration: TimeInterval = 0.18
    public static let settleDuration: TimeInterval = 0.35
    public static let morphDuration: TimeInterval = 0.35
    /// A result group's "Show all" (round-3 design §1.1).
    public static let groupExpandDuration: TimeInterval = 0.2
    /// G118 slice 2 (design §1.1): the Reader's cited-span wash fading in
    /// after it lands. Short — the eye is already moving to the words.
    public static let spanRevealDuration: TimeInterval = 0.25

    /// G139 (design §1.1, R-O7) — a landed Settings row holds its wash, then fades.
    /// Under Reduce Motion the wash is held for both and removed with no fade.
    /// Deliberately outside `maxDuration` and NOT added to
    /// `CicadaMotionTests.testEveryDurationIsInsideTheBudget`: this is how long
    /// an emphasis lingers so the eye can find the row, not a transition
    /// between two layouts — the 400 ms budget is for the latter.
    public static let rowHighlightHold: TimeInterval = 1.2
    public static let rowHighlightFadeDuration: TimeInterval = 0.6

    /// DR-22 / R-F2 (R-DS14) — the rail's first tooltip waits, the next opens at once while
    /// one is showing or within this window of one hiding. Not an animation: a hover delay.
    public static let railTooltipDelay: TimeInterval = 0.45
    public static let railTooltipWarmWindow: TimeInterval = 1.0

    /// Links show as what they are (owner rulings 2026-10-14) — a link row's preview card opens after a short hover
    /// and closes soon after the pointer leaves (research-hub's HoverCard 250 / 80). Hover delays, not animations.
    public static let linkPreviewOpenDelay: TimeInterval = 0.25
    public static let linkPreviewCloseDelay: TimeInterval = 0.08

    /// ROR-135 — the graph's hover card. The pointer must rest this long on a node before its card opens (sweeping
    /// across a dense graph opens nothing), and within `hoverCardWarmWindow` of a card closing the next opens at once,
    /// as the rail's tooltips do. Hover delays, not animations.
    public static let hoverCardOpenDelay: TimeInterval = 0.1
    /// Speed 2026-12-04: an open page says it is being read only when the read takes longer than this; most land
    /// sooner and draw with no loading line at all. A wait, not an animation.
    public static let loadingLineDelay: TimeInterval = 0.3
    /// Speed 2026-12-04: the pointer resting on a list row this long starts reading its page, so a click opens it
    /// whole (a sweep across the list reads nothing). A hover delay, not an animation.
    public static let prefetchHoverDelay: TimeInterval = 0.12
    public static let hoverCardWarmWindow: TimeInterval = 0.3

    /// A Settings landing keeps its row on screen this long while the page's late cards arrive (Agents' setup steps,
    /// the devices list): each move of the row above the fold lands again, never animated. A bound, not an
    /// animation; the person's own scroll, a new search or a sidebar pick ends it sooner (`SettingsFocus`).
    public static let settingsLandingWindow: TimeInterval = 3.0

    /// Clouds drift, grass never moves (R-M6): at most 8 pt either way over a
    /// 60–120 s period — peripheral, never noticed as movement — at no more
    /// than 30 frames a second.
    public static let ambientMaxAmplitude: CGFloat = 8
    public static let ambientPeriodRange: ClosedRange<TimeInterval> = 60...120
    public static let ambientDefaultPeriod: TimeInterval = 90
    public static let ambientFrameInterval: TimeInterval = 1.0 / 30.0

    public static func press(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .easeOut(duration: pressDuration) }
    public static func hover(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .easeInOut(duration: hoverDuration) }
    public static func snap(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .spring(duration: snapDuration) }
    public static func standard(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .spring(duration: standardDuration) }
    public static func panel(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .spring(duration: panelDuration) }
    public static func expand(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .spring(duration: expandDuration, bounce: expandBounce)
    }
    public static func lift(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .snappy(duration: liftDuration) }
    public static func settle(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .easeInOut(duration: settleDuration) }
    public static func morph(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .smooth(duration: morphDuration) }
    public static func rowHighlightFade(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .easeOut(duration: rowHighlightFadeDuration)
    }
    public static func groupExpand(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .snappy(duration: groupExpandDuration) }

    // Track I T4 (design §7). The drifting cloud reuses `ambientDefaultPeriod` /
    // `ambientMaxAmplitude` — two names for one value is the drift this file
    // exists to stop (R-IA18).
    /// Welcome rows reveal one after another (W1), at most this many staggered.
    public static let revealStagger: TimeInterval = 0.04
    public static let revealMaxRows = 8
    /// One nod of a brand mark on hover (`MarkHover`).
    public static let markNodDuration: TimeInterval = 0.32
    /// A glyph's hover nod (`IconHover`).
    public static let iconNodDuration: TimeInterval = 0.24
    /// The window-wide drop veil fading in (I1).
    public static let dropVeilDuration: TimeInterval = 0.18
    /// The one-shot ✓ on a finished import (I6, W9).
    public static let successDuration: TimeInterval = 0.4

    public static func dropVeil(reduceMotion: Bool) -> Animation? { reduceMotion ? nil : .easeOut(duration: dropVeilDuration) }

    // MARK: Drop anything: the dither (owner 2026-12-05, `DitherUpload.swift`)
    // Cicada's own ordered dither, inspired by the look of chatcn's dither-upload (whose code is not open source and
    // is not used). Frame-driven, so the values are rates and steps, not SwiftUI animations; each is inside the 300 ms
    // UI budget (DR-61) except the frame interval and the crawl, which are speeds. Under Reduce Motion every one of
    // them stops (DR-66): the picture shows whole at once, the bar fills without its crawl or eased head.

    /// A dropped thing's picture resolving from coarse dither to itself as the card arrives: the whole reveal, split
    /// evenly over the levels. Pointer-driven (a drop), so it may move; the card is usable from its first frame.
    public static let ditherRevealDuration: TimeInterval = 0.3
    /// The bar's head following the send's real progress: an exponential ease at this rate per second (≈ 250 ms to
    /// within 5 %), so a send that lands at once still reads as filling.
    public static let ditherFollowRate: Double = 12
    /// How fast the bar's dither pattern crawls while a send is running, in 2 pt cells per second.
    public static let ditherCrawlCellsPerSecond: Double = 16
    /// The dither's drawing rate: the app's ambient 30 fps ceiling.
    public static let ditherFrameInterval: TimeInterval = 1.0 / 30.0
    /// The veil's spotlight easing toward the pointer while something is dragged over the window, per second.
    public static let ditherSpotlightRate: Double = 14
    /// How long a sent card stays with its ✓ before it leaves. A hold, not an animation (like `rowHighlightHold`).
    public static let dropSavedHold: TimeInterval = 0.9
    public static func success(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .spring(duration: successDuration, bounce: 0.3)
    }
    /// Row `index` of a staggered reveal. Past `revealMaxRows` a row waits no
    /// longer than the eighth — capped, never dropped — so a long list never
    /// makes its last rows arrive seconds late.
    public static func reveal(index: Int, reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .easeOut(duration: hoverDuration).delay(revealStagger * Double(min(index, revealMaxRows)))
    }
    /// `spanReveal` — the Reader's wash arriving on the cited sentence. nil
    /// under Reduce Motion: the wash is simply there (a static wash, §4.3).
    public static func spanReveal(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .easeOut(duration: spanRevealDuration)
    }

    // MARK: - Connect an app (owner 2026-12-02: "animated arrows like a connection, and a green checkmark")
    /// One pass of the dots travelling from Cicada to the app while a connection is under way: an ambient loop, not a
    /// transition, so it sits outside the 300 ms ceiling like the weather. Under Reduce Motion the dots stand still.
    public static let connectFlowPeriod: TimeInterval = 1.4
    /// The floating guide's cursor gliding to its next target (hoff's glide, capped at the UI ceiling).
    public static let guideGlideDuration: TimeInterval = 0.3
    public static func guideGlide(reduceMotion: Bool) -> Animation { reduceMotion ? fade : CicadaCurve.out(guideGlideDuration) }

    // MARK: - Zoom percentage (owner 2026-11-06)
    /// The pill that reads the new size stays this long after the last change, then fades on its own. The change it
    /// reports is never animated (a keyboard action never animates); only the pill's leaving is.
    public static let zoomPillHold: TimeInterval = 1.2
    public static let zoomPillFadeDuration: TimeInterval = 0.25
    public static func zoomPillFade(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .easeOut(duration: zoomPillFadeDuration)
    }

    // MARK: - Progressive columns (DR-61, DR-66)
    public static let columnDuration: TimeInterval = 0.25
    public static let readerInDuration: TimeInterval = 0.25
    public static let readerOutDuration: TimeInterval = 0.18
    public static let cardFadeDuration: TimeInterval = 0.15
    /// A page changing under the pointer (the rail's click): the old page fades out as the new one fades in. A key never
    /// animates (DR-60, `Instant`); the shortest fade that reads as a change, not a cut (ROR snappy, 2026-11-06).
    public static let pageFadeDuration: TimeInterval = 0.12
    public static let rowLeaveDuration: TimeInterval = 0.15
    public static let undoFadeDuration: TimeInterval = 0.12
    /// DR-66 — Reduce Motion removes movement; a fade stays, shortened. The one family here that is
    /// not nil under Reduce Motion, on purpose: a column appearing with no fade at all reads as a jump.
    public static let reducedFadeDuration: TimeInterval = 0.1
    public static var fade: Animation { .linear(duration: reducedFadeDuration) }

    // MARK: - G233: the book scanner's window
    /// The mark on a taken code growing and filling. Movement (a slight scale) goes under Reduce Motion; the fill stays
    /// as DR-66's short fade.
    public static let scanLockDuration: TimeInterval = 0.25
    /// How long the confirmed mark stays before the scanner goes back to looking. A hold, not an animation.
    public static let scanLockHold: TimeInterval = 0.7
    /// How long a one-line notice ("not a book's number") stays. A hold, not an animation.
    public static let scanNoticeHold: TimeInterval = 2.5
    /// How long the app may sit in the background before the scanner closes and the camera stops. Not an animation.
    public static let scanAwayGrace: TimeInterval = 3.0
    public static func scanLock(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.out(scanLockDuration)
    }

    // MARK: - G191: the "what made you save this?" panel growing out of the notch
    /// The panel arriving: the notch's own black shape grows down and out into the panel, a quick spring with a
    /// little give (owner 2026-10-14: "the thing coming down out of the notch").
    public static let notchGrowDuration: TimeInterval = 0.34
    public static let notchGrowBounce: Double = 0.16
    /// Leaving: the shape shrinks back into the notch, a little quicker than it came and without the give.
    public static let notchShrinkDuration: TimeInterval = 0.22

    /// The grow. Under Reduce Motion there is no growing (the panel is drawn at full size), only DR-66's short fade.
    public static func notchGrow(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : .spring(duration: notchGrowDuration, bounce: notchGrowBounce)
    }

    /// Owner 2026-12-02 — the sign-in approval panel: a whole code in the field waits this long before it is looked up
    /// (a paste is found with no click, typing is not asked at every key), and the green check holds this long before
    /// the host moves on. Waits, not transitions: outside `maxDuration` like `rowHighlightHold`.
    public static let signInFindSettle: TimeInterval = 0.25
    public static let signInApprovedHold: TimeInterval = 1.2

    /// G221 — a site connected from the notch: the ring closes around the worm, then the check appears.
    public static let connectRingDuration: TimeInterval = 0.6
    public static let connectCheckDuration: TimeInterval = 0.2
    public static func connectRing(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.out(connectRingDuration)
    }
    public static func connectCheck(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.out(connectCheckDuration).delay(connectRingDuration)
    }

    /// Owner 2026-11-25 — a notch panel's patience, drawn: the bar along its bottom edge fills at a steady rate over
    /// the panel's own timer (`SaveWhyPolicy.askTimeout`), so the length is the timer's, never a number spelled
    /// here. It runs under Reduce Motion too: it is the clock itself (a determinate progress bar), two points high,
    /// and a bar that jumped would not say how long is left.
    public static func notchCountdown(length: TimeInterval) -> Animation { .linear(duration: max(0, length)) }

    public static func notchShrink(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : .spring(duration: notchShrinkDuration)
    }

    /// How long AppKit waits before ordering the window out after the shrink starts — the shrink's own length.
    public static func notchShrinkLength(reduceMotion: Bool) -> TimeInterval {
        reduceMotion ? reducedFadeDuration : notchShrinkDuration
    }

    /// G191 v7 — the field growing a line as the words wrap or break (owner 2026-10-23: "vertically expand smoothly").
    /// Shorter than a key repeat, so the growth never trails the typing. Not a keyboard command (DR-60 lists those):
    /// the content's own size changing; height is movement, so none under Reduce Motion (DR-66; `SaveWhyField`).
    public static let fieldGrowDuration: TimeInterval = 0.12
    /// G191 v7 — the suggested reasons arriving under the fixed row once the link is known: the card makes room and the
    /// chips fade in (owner: "more options that appear smoothly").
    public static let suggestInDuration: TimeInterval = 0.2

    public static func fieldGrow(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.out(fieldGrowDuration)
    }
    /// The card making room for the suggestions: movement, so none under Reduce Motion.
    public static func suggestGrow(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.out(suggestInDuration)
    }
    /// The suggestions' own fade: DR-66's short fade under Reduce Motion.
    public static func suggestFade(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.out(suggestInDuration)
    }

    /// STATE 0 → 1 by pointer: the list's width on the drawer curve. Width is movement, so nil under
    /// Reduce Motion.
    public static func columns(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.drawer(columnDuration)
    }
    public static func readerIn(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.drawer(readerInDuration)
    }
    public static func readerOut(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.drawer(readerOutDuration)
    }
    public static func pageFade(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.out(pageFadeDuration)
    }
    public static func cardFade(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.out(cardFadeDuration)
    }
    public static func rowLeave(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.out(rowLeaveDuration)
    }
    public static func undoFade(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.out(undoFadeDuration)
    }
    /// The Reader column arriving: 16 pt of travel plus a fade, leaving by a fade (DR-61, DR-65);
    /// a fade alone under Reduce Motion.
    public static func readerTransition(reduceMotion: Bool) -> AnyTransition {
        reduceMotion ? .opacity
            : .asymmetric(insertion: .opacity.combined(with: .offset(x: 16)), removal: .opacity)
    }
}

// MARK: - Sprites (TODO ruling 18)
extension CicadaMotion {
    public static let spriteFrameMin: TimeInterval = 0.04
    public static let spriteFrameMax: TimeInterval = 4.0
    public static let spriteLoopMin: TimeInterval = 0.4
    public static let spriteLoopMax: TimeInterval = 30
    public static let spritePerkMax: TimeInterval = 0.4
    public static let spriteBeatMax: TimeInterval = 0.8
    public static let spriteTransitionMax: TimeInterval = 1.6
    public static let spriteGentleSlowdown: Double = 2
    public static let spriteTimerTolerance: Double = 0.2
    /// In-app sprite layers (`SpriteLayerPlayer`): a few milliseconds lets the system batch the room's boundaries into
    /// one wake without moving a frame visibly (the shortest room frame is 80 ms).
    public static let spriteBoundaryTolerance: TimeInterval = 0.004
    /// The wall clock is real time, independent of every ambient sprite loop (owner, 2026-10-02).
    public static let roomClockTick: TimeInterval = 1
}

// MARK: - The living painting (round-4 T-Home, C10)

/// rationale-F's motion table and ART_DIRECTION §5, as the tokens `SceneMotion` reads (R-HO3). Ambient, not UI
/// motion: these periods run for seconds to minutes and the crossfade for 1.2 s, outside the 400 ms UI budget and
/// DR-61's 0.4 s ambient ceiling on purpose (R-HO4) — none is a transition between two layouts. Under Reduce Motion or
/// Low Power the scene is `SceneProfile.gentle`: nothing travels, but it never freezes (DR-66).
extension CicadaMotion {
    /// ≤ 30 fps (the brief's cap); 15 under Low Power (R-HO7). The one knob if Home's CPU runs over budget.
    public static let sceneFrameInterval: TimeInterval = 1.0 / 30.0
    public static let sceneLowPowerFrameInterval: TimeInterval = 1.0 / 15.0
    /// A Scene pick, or the clock crossing a line, crossfades the same composition (owner, round-4 decision 8).
    public static let sceneCrossfadeDuration: TimeInterval = 1.2
    public static let sceneCrossfadeReducedDuration: TimeInterval = 0.6
    public static func sceneCrossfade(reduceMotion: Bool) -> Animation {
        CicadaCurve.ease(reduceMotion ? sceneCrossfadeReducedDuration : sceneCrossfadeDuration)
    }
    /// R-HO5 — the scene always draws this much larger than its frame, so a swaying clump never uncovers the plate's
    /// edge (art-r4 REVIEW §3); the camera breathes from here to `sceneCameraScale`.
    public static let sceneOverscan: CGFloat = 1.01
    public static let sceneCameraScale: CGFloat = 1.028
    /// 52 s each way ("52 s alternate").
    public static let sceneCameraPeriod: TimeInterval = 104
    public static let sceneCameraDrift = CGSize(width: 12, height: 5)
    /// Seconds for one cloud to cross, slow lane first (one way only).
    public static let sceneCloudCrossings: [TimeInterval] = [330, 250]
    /// Degrees either way, from the roots (§5's ceiling is 1.5°).
    public static let sceneGrassAmplitude: Double = 0.75
    public static let sceneGrassGentleAmplitude: Double = 0.25
    public static let sceneGrassMaxAmplitude: Double = 1.5
    public static let sceneGrassPeriodLeft: TimeInterval = 8
    public static let sceneGrassPeriodRight: TimeInterval = 9.5
    public static let sceneGrassGentlePeriod: TimeInterval = 15
    public static let sceneGrassLag: TimeInterval = 2.5
    public static let sceneStarPeriods: ClosedRange<Double> = 3.9...6.3
    public static let sceneStarGentlePeriod: TimeInterval = 8
    public static let sceneFireflyWanderPeriods: ClosedRange<Double> = 13...20
    public static let sceneFireflyGlowPeriods: ClosedRange<Double> = 4.9...7.2
    public static let sceneFireflyGentleGlow: TimeInterval = 9
    /// Points a side, so the diagonal stays ≤ 17 pt (§5).
    public static let sceneFireflyReach: CGFloat = 12
    public static let sceneSeedCrossings: ClosedRange<Double> = 40...50
    public static let sceneSeedBob: CGFloat = 4.5
    public static let sceneSeedBobPeriod: TimeInterval = 5.6
    public static let sceneSeedTilt: Double = 9
    public static let sceneSeedGentlePulse: TimeInterval = 9
    public static let sceneSeedRestProgress: Double = 0.3
    public static let sceneLightDayPeriod: TimeInterval = 19
    public static let sceneLightNightPeriod: TimeInterval = 23
    public static let sceneLightGentlePeriod: TimeInterval = 34
    public static let sceneLightPeak: Double = 0.22

    /// F-09's "Make it yours" rises once, 300 ms after Home lands, over 240 ms (DR-67's rare first appearance); a fade
    /// alone under Reduce Motion (DR-66).
    public static let tipRiseDelay: TimeInterval = 0.3
    public static let tipRiseDuration: TimeInterval = 0.24
    public static func tipRise(reduceMotion: Bool) -> Animation {
        (reduceMotion ? fade : CicadaCurve.out(tipRiseDuration)).delay(tipRiseDelay)
    }

    // MARK: See how (F-03, R-OB21)
    // A demonstration of a click path at reading pace — a dated DR-61 exception like `sceneCrossfade` (R-HO4): the
    // camera is the lesson, not chrome. UI around it keeps the 300 ms ceiling.
    public static let walkthroughStep: TimeInterval = 3
    public static let walkthroughGlide: TimeInterval = 0.9
    public static let walkthroughPointer: TimeInterval = 1.2
    public static let walkthroughRing: ClosedRange<TimeInterval> = 1.6...2.2
    /// The menu, a dialog, the mail notice crossfade in 150 ms; under Reduce Motion the steps themselves crossfade.
    public static func walkthroughOverlay(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.ease(cardFadeDuration)
    }
}

// MARK: - Meet the bookworm (onboarding, owner 2026-10-23)

/// The menu-bar worm's flight from Done into the menu bar (`MenuBarFlight`): a dated DR-61 exception (DESIGN_RULES §9,
/// 2026-10-23) that shows *where it went*, not a transition between two layouts. Under Reduce Motion the flight is a
/// fade of the status item (DR-66); ⏎ never animates (DR-60). The sprite's own frames keep their sheet timings (ruling
/// 18). D2 (2026-12-03): the counting step that also lived here is gone with Meet your bookworm.
extension CicadaMotion {

    /// The worm shrinking and flying from the step to its place in the menu bar: long enough to follow with the eye.
    public static let wormFlightDuration: TimeInterval = 0.7
    /// Reduce Motion: the status item fades in over DR-66's short fade.
    public static let wormRevealFadeDuration: TimeInterval = reducedFadeDuration

    /// The flight's curve, CicadaCurve.inOut's control points as a Core Animation timing (the panel's frame is an
    /// AppKit animation, not SwiftUI's).
    public static let wormFlightCurve: (Float, Float, Float, Float) = (0.77, 0, 0.175, 1)
}

// MARK: - Disclosures (inbox v2, owner 2026-10-26: "When I open the drop-downs, it can be smoother")

extension CicadaMotion {
    /// A fold opening: its content grows from the header and fades in (`DisclosureReveal`), the rows under it eased
    /// down with it, on the drawer curve — no bounce (DR-62), under the 300 ms UI ceiling (DR-61).
    public static let disclosureOpenDuration: TimeInterval = 0.24
    /// A fold closing is quicker than it opened (DR-65: exits are faster than entrances).
    public static let disclosureCloseDuration: TimeInterval = 0.18

    /// Reduce Motion keeps the fade and drops the growth (DR-66): `fade`, ~100 ms linear.
    public static func disclosure(opening: Bool, reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.drawer(opening ? disclosureOpenDuration : disclosureCloseDuration)
    }
}

// MARK: - The guided tour (G152)

/// F-08's motion for the coach mark: on its first appearance it rises 6 pt over 240 ms with the scrim fading in
/// beside it; under Reduce Motion both only fade (DR-66). A step change is instant, pointer or key (DR-60): the mark
/// swaps in place, never travels.
extension CicadaMotion {
    public static let coachMarkDuration: TimeInterval = 0.24
    public static let coachMarkRise: CGFloat = 6
    public static func coachMark(reduceMotion: Bool) -> Animation {
        reduceMotion ? fade : CicadaCurve.out(coachMarkDuration)
    }
}

/// DR-62 — the four curves, with the approved mocks' control points: `out` is their
/// `cubic-bezier(.23,1,.32,1)`, `drawer` is the drawer curve columns open on, `ease` is CSS `ease`.
/// `.easeIn` never appears.
public enum CicadaCurve {
    public static func out(_ duration: TimeInterval) -> Animation { .timingCurve(0.23, 1, 0.32, 1, duration: duration) }
    public static func inOut(_ duration: TimeInterval) -> Animation { .timingCurve(0.77, 0, 0.175, 1, duration: duration) }
    public static func drawer(_ duration: TimeInterval) -> Animation { .timingCurve(0.32, 0.72, 0, 1, duration: duration) }
    public static func ease(_ duration: TimeInterval) -> Animation { .timingCurve(0.25, 0.1, 0.25, 1, duration: duration) }
}

/// DR-60 — a keyboard action never animates. `body` runs in a transaction that disables every
/// implicit animation, so a pointer path's `.animation(_:value:)` on the same value cannot catch it.
public enum Instant {
    public static func run(_ body: () -> Void) {
        var transaction = Transaction()
        transaction.disablesAnimations = true
        withTransaction(transaction, body)
    }
}

// MARK: - Hover lift (R-M14)

/// For things that OPEN something — a card, a tile, an empty state's one
/// action. Never on dense rows (R9 §3.2: 20 jittering inbox rows), which keep
/// their `surfaceHover` fill change.
public struct HoverLift: ViewModifier {
    public init(scale: CGFloat = 1.015, lift: CGFloat = 2) {
        self.scale = scale
        self.lift = lift
    }

    /// Past ~1.02 text visibly softens mid-scale; past 2 pt it reads as a jump.
    public static let maxScale: CGFloat = 1.02
    public static let maxLift: CGFloat = 2

    public var scale: CGFloat = 1.015
    public var lift: CGFloat = 2

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public struct Pose: Equatable {
        public init(scale: CGFloat, lift: CGFloat, shadowOpacity: Double, shadowRadius: CGFloat, shadowY: CGFloat) {
            self.scale = scale
            self.lift = lift
            self.shadowOpacity = shadowOpacity
            self.shadowRadius = shadowRadius
            self.shadowY = shadowY
        }

        public var scale: CGFloat
        public var lift: CGFloat
        public var shadowOpacity: Double
        public var shadowRadius: CGFloat
        public var shadowY: CGFloat
    }

    /// Pure; tested. Scale and lift are motion and switch off under Reduce
    /// Motion; the deeper shadow is not motion and stays — so hover still
    /// reads for a person who asked for stillness.
    public static func pose(hovering: Bool, reduceMotion: Bool, scale: CGFloat, lift: CGFloat) -> Pose {
        let moving = hovering && !reduceMotion
        return Pose(scale: moving ? min(scale, maxScale) : 1,
                    lift: moving ? min(lift, maxLift) : 0,
                    shadowOpacity: hovering ? 0.16 : 0.06,
                    shadowRadius: hovering ? 10 : 4,
                    shadowY: hovering ? 5 : 2)
    }

    public func body(content: Content) -> some View {
        let pose = Self.pose(hovering: hovering, reduceMotion: reduceMotion, scale: scale, lift: lift)
        content
            .scaleEffect(pose.scale)
            .offset(y: -pose.lift)
            .shadow(color: .black.opacity(pose.shadowOpacity), radius: pose.shadowRadius, y: pose.shadowY)
            .animation(CicadaMotion.lift(reduceMotion: reduceMotion), value: hovering)
            .onHover { hovering = $0 }
    }
}

// MARK: - Icon hover (R-M13)

/// A glyph acknowledges the pointer once with a small grow-and-settle of the
/// whole glyph (scale 1 → 1.05 → 1, no rotation); when `selected` turns true,
/// one bounce. Never repeating — the one indefinite symbol motion in this app
/// is a true state (the Sleep pulse), not a hover.
///
/// One motion everywhere (owner, 2026-10-06: the help icon "wiggles way too
/// much" — make every icon match the side panel). SF Symbols' per-layer
/// `.wiggle` was the default until then; its strength cannot be set, so it is
/// gone rather than tuned. The rail had moved to this nod on 2026-09-30.
///
/// Reduce Motion is enforced by never changing the trigger (`nextBump`), with
/// `symbolEffectsRemoved` inside the effects as a second guard: R9 could not
/// confirm symbol effects damp themselves, and `symbolEffectsRemoved` acts on
/// INHERITED effects, a direction that is easy to get backwards.
public struct IconHover: ViewModifier {
    public init(hovering: Bool? = nil, selected: Bool = false) {
        self.hovering = hovering
        self.selected = selected
    }

    /// `nil`: track the glyph's own hover. Non-nil: the hover of a larger
    /// target the glyph sits in (a sidebar row).
    public var hovering: Bool?
    public var selected: Bool = false

    /// No tilt at all (owner, 2026-09-30, after the first nod: it still read as a jiggle): the glyph only grows a touch
    /// and settles.
    public static let scaleKeys: [CGFloat] = [1.05, 1]

    @State private var hoverBumps = 0
    @State private var selectBumps = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// Pure; tested. Wrapping add, so a very long session never traps.
    public static func nextBump(_ current: Int, entering: Bool, reduceMotion: Bool) -> Int {
        entering && !reduceMotion ? current &+ 1 : current
    }

    public func body(content: Content) -> some View {
        nod(content.symbolEffectsRemoved(reduceMotion))
            .symbolEffect(.bounce.up.byLayer, options: .nonRepeating, value: selectBumps)
            .onHover { inside in
                guard hovering == nil else { return }
                hoverBumps = Self.nextBump(hoverBumps, entering: inside, reduceMotion: reduceMotion)
            }
            .onChange(of: hovering ?? false) { _, now in
                hoverBumps = Self.nextBump(hoverBumps, entering: now, reduceMotion: reduceMotion)
            }
            .onChange(of: selected) { _, now in
                selectBumps = Self.nextBump(selectBumps, entering: now, reduceMotion: reduceMotion)
            }
    }

    /// One small keyframed grow-and-settle of the whole glyph per entry (`hoverBumps` is already held at its value under
    /// Reduce Motion, so nothing moves then).
    private func nod(_ view: some View) -> some View {
        view.keyframeAnimator(initialValue: CGFloat(1), trigger: hoverBumps) { glyph, scale in
            glyph.scaleEffect(scale)
        } keyframes: { _ in
            KeyframeTrack {
                CubicKeyframe(Self.scaleKeys[0], duration: CicadaMotion.iconNodDuration * 0.4)
                CubicKeyframe(Self.scaleKeys[1], duration: CicadaMotion.iconNodDuration * 0.6)
            }
        }
    }
}

// MARK: - Mark hover (Track I T4, design §7)

/// A brand mark acknowledges the pointer once: rotate −5° → +3° → 0 and scale
/// 1 → 1.08 → 1 over `markNodDuration`. `symbolEffect` cannot animate a raster,
/// so this is a `keyframeAnimator` on the transform only — it never tints (Track
/// L: a vendor mark is never recoloured). Under Reduce Motion the nod is a 1 pt
/// accent ring while hovered: a cue, not motion. Lives here because its keyframes
/// spell durations, which only this file may (R-IA17). Apply it to the mark view
/// that already clips itself (`LogoImage.platformTile`), so the clip sits inside
/// the transform (design §14 item 4).
public struct MarkHover: ViewModifier {
    public init(hovering: Bool? = nil) {
        self.hovering = hovering
    }

    /// `nil`: follow the mark's own hover; set: a larger target's (a row, a card).
    public var hovering: Bool?

    @State private var ownHover = false
    @State private var nods = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public struct Pose: Equatable {
        public init(rotation: Double = 0, scale: CGFloat = 1) {
            self.rotation = rotation
            self.scale = scale
        }

        public var rotation: Double = 0
        public var scale: CGFloat = 1
    }

    public static let rotationKeys: [Double] = [-5, 3, 0]
    public static let scaleKeys: [CGFloat] = [1.08, 1]

    /// Pure; tested. Wrapping add, like `IconHover.nextBump`.
    public static func nextNod(_ current: Int, entering: Bool, reduceMotion: Bool) -> Int {
        entering && !reduceMotion ? current &+ 1 : current
    }

    public static func showsRing(hovering: Bool, reduceMotion: Bool) -> Bool { hovering && reduceMotion }

    private var isHovering: Bool { hovering ?? ownHover }

    public func body(content: Content) -> some View {
        content
            .keyframeAnimator(initialValue: Pose(), trigger: nods) { view, pose in
                view.rotationEffect(.degrees(pose.rotation)).scaleEffect(pose.scale)
            } keyframes: { _ in
                KeyframeTrack(\.rotation) {
                    LinearKeyframe(Self.rotationKeys[0], duration: CicadaMotion.markNodDuration * 0.3)
                    LinearKeyframe(Self.rotationKeys[1], duration: CicadaMotion.markNodDuration * 0.35)
                    LinearKeyframe(Self.rotationKeys[2], duration: CicadaMotion.markNodDuration * 0.35)
                }
                KeyframeTrack(\.scale) {
                    LinearKeyframe(Self.scaleKeys[0], duration: CicadaMotion.markNodDuration * 0.5)
                    LinearKeyframe(Self.scaleKeys[1], duration: CicadaMotion.markNodDuration * 0.5)
                }
            }
            .overlay {
                if Self.showsRing(hovering: isHovering, reduceMotion: reduceMotion) {
                    RoundedRectangle(cornerRadius: CicadaTheme.cornerRadiusSmall, style: .continuous)
                        .stroke(CicadaTheme.accent, lineWidth: 1)
                }
            }
            .onHover { inside in
                guard hovering == nil else { return }
                ownHover = inside
                nods = Self.nextNod(nods, entering: inside, reduceMotion: reduceMotion)
            }
            .onChange(of: hovering ?? false) { _, now in
                nods = Self.nextNod(nods, entering: now, reduceMotion: reduceMotion)
            }
    }
}

extension View {
    /// See `HoverLift` — only on things that open something.
    public func hoverLift(scale: CGFloat = 1.015, lift: CGFloat = 2) -> some View {
        modifier(HoverLift(scale: scale, lift: lift))
    }

    /// See `IconHover`. `iconHover()` follows the glyph's own hover;
    /// `iconHover(hovering: rowIsHovered, selected: isSelected)` a larger target's.
    public func iconHover(hovering: Bool? = nil, selected: Bool = false) -> some View {
        modifier(IconHover(hovering: hovering, selected: selected))
    }

    /// See `MarkHover` — for brand marks (rasters); glyphs use `iconHover()`.
    public func markHover(hovering: Bool? = nil) -> some View { modifier(MarkHover(hovering: hovering)) }
}

// MARK: - The permission banner's arrival (owner 2026-11-03)

/// The drag helper's banner holds the app's icon to drag; when the banner arrives (and again as System Settings opens
/// under it) the icon hops twice so the eye finds it — owner: *"maybe bounces a bit at the start so the user notices"*.
/// A quick rise, a springy landing; under Reduce Motion it does not move at all (DR-66): the icon is simply there.
extension CicadaMotion {
    public static let helperBounceUpDuration: TimeInterval = 0.16
    public static let helperBounceDownDuration: TimeInterval = 0.34
    public static let helperBounceSpring: Double = 0.5
    /// Points the icon rises per hop.
    public static let helperBounceRise: CGFloat = 8
    public static let helperBounceHops = 2

    /// The rise (`up`) or the landing; nil under Reduce Motion, where no hop runs.
    public static func helperBounce(up: Bool, reduceMotion: Bool) -> Animation? {
        guard !reduceMotion else { return nil }
        return up ? CicadaCurve.out(helperBounceUpDuration)
            : .spring(duration: helperBounceDownDuration, bounce: helperBounceSpring)
    }
}

// MARK: - The website-reading card (ROR-118, Sources round 1)

/// An explanation that plays once, in the connect card before the switch, and again on the person's click (the card's
/// Replay). Like the worm's flight it is longer than the 0.4 s UI ceiling on purpose: it is the content, not a
/// transition between two layouts, and a person must be able to follow it with the eye (DESIGN_RULES §9, 2026-11-06).
/// Four beats of about a second and a half each, about six seconds in all. Reduce Motion shows the finished picture;
/// a keyboard action never animates it (DR-60).
extension CicadaMotion {
    /// A line drawing from one node to the next.
    public static let webTravelDuration: TimeInterval = 0.7
    /// A node coming up to full strength as the line reaches it.
    public static let webLightDuration: TimeInterval = 0.25
    /// How long a beat rests before the next starts (after its line has drawn).
    public static let webBeatHold: TimeInterval = 0.8
    /// The pause before the first beat, so the eye is on the card when it starts.
    public static let webStartDelay: TimeInterval = 0.4

    public static func webTravel(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.ease(webTravelDuration)
    }
    public static func webLight(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .easeOut(duration: webLightDuration)
    }
}

// MARK: - Back to the newest message (owner 2026-11-23)

extension CicadaMotion {
    /// "Fast but smooth … if the conversation is super huge, it goes faster down, like in WhatsApp": the glide grows with
    /// the distance, far slower than it, so a long way down moves faster — never past the 400 ms ceiling.
    public static func jumpToLatestDuration(distance: CGFloat) -> TimeInterval {
        min(maxDuration, 0.18 + 0.05 * log2(1 + Double(max(0, distance)) / 1000))
    }
    /// The most one glide travels, in views: further down, the chat first moves this far above the end in one frame, so a
    /// huge chat never lays out every row on the way.
    public static let jumpToLatestGlideScreens: CGFloat = 6
    /// The last stretch once the rows on the way are measured (a lazy stack's end moves as they are).
    public static let jumpToLatestSettleDuration: TimeInterval = 0.12
}

// MARK: - Page loads (DR-84; ui-research §4 PR 1, owner ruling 2026-12-05 01:28 (4): "modern animations", Rex the feel)
// One vocabulary for a page arriving, applied where pages are switched (the rail's container, the Settings detail, the
// Graph's entity column), never per view. The phone's `src/constants/motion.ts` (cicada-app #28) spells the same
// numbers under the same names: 180 ms and 6 pt for `pageIn`, 40 ms apart and at most 8 rows for `rowIn`.
extension CicadaMotion {
    /// A page's content as it first draws: there on its first frame, settling from 6 pt below and fading in, no delay.
    public static let pageInDuration: TimeInterval = 0.18
    public static let pageInDistance: CGFloat = 6
    /// The loading skeleton's slow breath: one half of the pulse, and how far the bars dim. A loop while a first fetch
    /// is out, not a transition, so it sits outside the 300 ms UI ceiling like the ambient periods do.
    public static let loadingBreathPeriod: TimeInterval = 1.1
    public static let loadingDim: Double = 0.55
    /// How long a list's stagger stays open after its first row draws: the last staggered row's wait plus its settle
    /// (8 × 40 ms + 180 ms = 500 ms). A row that draws later, on a refresh or a scroll, is simply there (DR-67).
    public static var rowInWindow: TimeInterval { revealStagger * Double(revealMaxRows) + pageInDuration }

    /// A page arriving by the pointer. nil under Reduce Motion: the page is simply there. A key never asks for it: its
    /// `Instant.run` transaction carries no animation, so the same transition lands in one frame (DR-60).
    public static func pageIn(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.out(pageInDuration)
    }
    /// Row `index` of a list's first appearance: `pageIn`'s settle, 40 ms after the row above it. Past `revealMaxRows`
    /// a row waits no longer than the eighth, capped and never dropped.
    public static func rowIn(index: Int, reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil
            : CicadaCurve.out(pageInDuration).delay(revealStagger * Double(min(max(index, 0), revealMaxRows)))
    }
    /// One half of the skeleton's breath. nil under Reduce Motion: the bars hold still.
    public static func loading(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : CicadaCurve.inOut(loadingBreathPeriod)
    }
}

/// DR-84: a page arriving. It is drawn on its first frame at no opacity and 6 pt low, and settles in the transaction
/// that inserted it; it leaves by a fade, so two pages cross rather than leave a blank frame between them. Movement is
/// gated, not only its animation (DR-66): under Reduce Motion the pose has no offset.
public struct PageInTransition: Transition {
    public init() {
    }

    public func body(content: Content, phase: TransitionPhase) -> some View {
        content.modifier(PageInPose(phase: phase))
    }
}

/// The pose `PageInTransition` puts a page in, pure so a test can read it.
public struct PageInPose: ViewModifier {
    public init(phase: TransitionPhase) {
        self.phase = phase
    }

    public let phase: TransitionPhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public static func opacity(_ phase: TransitionPhase) -> Double { phase.isIdentity ? 1 : 0 }
    public static func offset(_ phase: TransitionPhase, reduceMotion: Bool) -> CGFloat {
        phase == .willAppear && !reduceMotion ? CicadaMotion.pageInDistance : 0
    }

    public func body(content: Content) -> some View {
        content
            .opacity(Self.opacity(phase))
            .offset(y: CicadaTheme.scaled(Self.offset(phase, reduceMotion: reduceMotion)))
    }
}

extension Transition where Self == PageInTransition {
    /// DR-84: a page's content arriving (`PageInTransition`).
    public static var pageIn: PageInTransition { PageInTransition() }
}

extension View {
    /// DR-84: this view is a page root, one per value of `id`. A new value is a new page that arrives through
    /// `pageIn` in the caller's transaction: a pointer path wraps its change in
    /// `withAnimation(CicadaMotion.pageIn(reduceMotion:))`, a key path in `Instant.run` (DR-60). The parent must let
    /// two pages overlap while they cross (a `ZStack`). `PageRootLintTests` holds every page container to it.
    public func pageRoot<ID: Hashable>(_ id: ID) -> some View {
        self.id(id).transition(.pageIn)
    }

    /// DR-84 / DR-67: row `index` of the list named `list` staggers in the first time that list draws rows in this run
    /// of the app, and never again: not on a sync refresh, a return to the page or a scroll (`RowInLedger`).
    public func rowIn(_ index: Int, of list: String) -> some View { modifier(RowIn(index: index, list: list)) }

    /// DR-84 / DR-43: a loading skeleton's bars breathe together while a first fetch is out (`PhaseAnimator`): one
    /// slow dim and back, never a shimmer sweeping across them. Still under Reduce Motion.
    public func cicadaLoading() -> some View { modifier(LoadingBreath()) }
}

/// When each list first drew rows in this run of the app. A list staggers only inside `CicadaMotion.rowInWindow` of
/// that moment (DR-67: a stagger is for a rare first appearance).
@MainActor
public enum RowInLedger {
    private static var opened: [String: Date] = [:]

    /// Whether a row of `list` drawing at `now` still staggers; the first call for a list opens its window.
    public static func staggers(_ list: String, now: Date = Date()) -> Bool {
        let start = opened[list] ?? now
        if opened[list] == nil { opened[list] = start }
        return now.timeIntervalSince(start) < CicadaMotion.rowInWindow
    }

    /// Tests only: forget every list.
    public static func reset() { opened = [:] }
}

public struct RowIn: ViewModifier {
    public let index: Int
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// Seeded once, when the row is first made: false only inside its list's first-appearance window.
    @State private var settled: Bool

    public init(index: Int, list: String) {
        self.index = index
        _settled = State(initialValue: !RowInLedger.staggers(list))
    }

    public func body(content: Content) -> some View {
        let waiting = !settled && !reduceMotion
        content
            .opacity(waiting ? 0 : 1)
            .offset(y: waiting ? CicadaTheme.scaled(CicadaMotion.pageInDistance) : 0)
            .onAppear {
                guard !settled else { return }
                withAnimation(CicadaMotion.rowIn(index: index, reduceMotion: reduceMotion)) { settled = true }
            }
    }
}

public struct LoadingBreath: ViewModifier {
    public init() {
    }

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public func body(content: Content) -> some View {
        if reduceMotion {
            content
        } else {
            content.phaseAnimator([false, true]) { view, dim in
                view.opacity(dim ? CicadaMotion.loadingDim : 1)
            } animation: { _ in
                CicadaMotion.loading(reduceMotion: false)
            }
        }
    }
}
