import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-10-23 — the menu-bar worm appears only after onboarding's *Meet your bookworm* step explained it: hidden
/// before the step, shown after it, shown after Skip (with no flight), and every install from before the gate keeps its
/// worm exactly as it was (Hyrum: an absent key reads `done`; `cicada.menuBar.visible` is untouched).
@MainActor
final class MenuBarIntroTests: XCTestCase {
    private var defaults: UserDefaults!
    private var suite: String!

    override func setUp() {
        super.setUp()
        suite = "MenuBarIntroTests.\(UUID().uuidString)"
        defaults = TestDefaults.suite(suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: TestDefaults.path(suite))
        super.tearDown()
    }

    // MARK: The gate

    func testAFreshInstallsWormWaitsForTheStep() {
        XCTAssertEqual(MenuBarIntro.prepareAtLaunch(defaults, keys: { [] }), .waiting)
        XCTAssertEqual(defaults.string(forKey: MenuBarIntro.defaultsKey), "waiting", "stored as a word")
        let manager = MenuBarManager()
        manager.setIntroPhase(MenuBarIntro.phase(defaults))
        manager.setVisible(true)
        XCTAssertFalse(manager.isVisible, "hidden before the step, though the switch is on")
    }

    func testPassingTheStepShowsTheWormAndRemembersIt() {
        MenuBarIntro.prepareAtLaunch(defaults, keys: { [] })
        let manager = MenuBarManager()
        manager.setIntroPhase(MenuBarIntro.phase(defaults))
        manager.introduce(.fly(from: CGRect(x: 100, y: 100, width: 144, height: 144)), defaults: defaults)
        XCTAssertTrue(manager.isVisible)
        XCTAssertEqual(MenuBarIntro.phase(defaults), .done)
        XCTAssertEqual(MenuBarIntro.prepareAtLaunch(defaults, keys: { [] }), .done,
                       "the next launch never hides it again")
    }

    func testSkipShowsTheWormWithoutTheFlight() {
        MenuBarIntro.prepareAtLaunch(defaults, keys: { [] })
        let manager = MenuBarManager()
        manager.setIntroPhase(.waiting)
        manager.introduce(.instant, defaults: defaults)
        XCTAssertTrue(manager.isVisible)
        XCTAssertEqual(MenuBarIntro.phase(defaults), .done)
        // Onboarding v3: the flight is Done's closing beat (D2, 2026-12-03: there is no worm step before it any more);
        // Open Cicada by pointer flies (when the worm's frame is known), ⏎ never does (DR-60).
        let view = try? source("Views/Onboarding/OnboardingView.swift")
        XCTAssertFalse(view?.contains("MenuBarStep(") == true, "no worm step")
        XCTAssertTrue(view?.contains("case .done: openCicada(input == .keyboard ? .openCicadaByKey : .openCicadaByPointer")
                      == true, "⏎ on Done is the key's exit")
        XCTAssertEqual(OnboardingExit.openCicadaByKey.reveal(from: CGRect(x: 1, y: 1, width: 9, height: 9),
                                                            reduceMotion: false), .instant, "⏎ never flies (DR-60)")
        XCTAssertEqual(OnboardingExit.openCicadaByPointer.reveal(from: nil, reduceMotion: false), .instant,
                       "no frame, no flight")
    }

    /// Hyrum: anyone who ran an earlier build has some `cicada.` key — the switch, a theme, an onboarded bank — and no
    /// intro key. Their worm is never hidden, and nothing is written for them.
    func testAnInstallFromBeforeTheGateKeepsItsWorm() {
        for keys in [["cicada.hasOnboarded.default"], ["cicada.menuBar.visible"], ["cicada.colorScheme"],
                     ["cicada.onboarding.step.default", "NSWindow Frame main"]] {
            XCTAssertEqual(MenuBarIntro.prepareAtLaunch(defaults, keys: { keys }), .done, "\(keys)")
            XCTAssertNil(defaults.object(forKey: MenuBarIntro.defaultsKey), "\(keys): nothing written")
        }
        let manager = MenuBarManager()
        manager.setIntroPhase(MenuBarIntro.phase(defaults))
        XCTAssertTrue(manager.isVisible, "an absent key reads done")
    }

    func testTheSwitchStillHidesItAndAWaitingWormNeverOverridesTheSwitch() {
        XCTAssertTrue(MenuBarIntro.shows(preference: true, phase: .done))
        XCTAssertFalse(MenuBarIntro.shows(preference: false, phase: .done))
        XCTAssertFalse(MenuBarIntro.shows(preference: true, phase: .waiting))
        XCTAssertFalse(MenuBarIntro.shows(preference: false, phase: .waiting))
        let manager = MenuBarManager()
        manager.setIntroPhase(.waiting)
        manager.setVisible(false)
        manager.introduce(.instant, defaults: defaults)
        XCTAssertFalse(manager.isVisible, "the person's switch keeps it hidden")
        XCTAssertEqual(MenuBarIntro.phase(defaults), .done, "but the intro is over")
        manager.setVisible(true)
        XCTAssertTrue(manager.isVisible)
    }

    func testAStoredValueNoBuildWroteReadsDoneNeverTraps() {
        defaults.set("someday", forKey: MenuBarIntro.defaultsKey)
        XCTAssertEqual(MenuBarIntro.phase(defaults), .done)
        defaults.set(true, forKey: MenuBarIntro.defaultsKey)
        XCTAssertEqual(MenuBarIntro.phase(defaults), .done)
    }

    /// A rerun (Run setup again) meets a worm already in the menu bar: passing the step again changes nothing.
    func testARerunNeverHidesOrFliesAWormAlreadyThere() {
        let manager = MenuBarManager()
        manager.setIntroPhase(.done)
        manager.introduce(.fly(from: .zero), defaults: defaults)
        XCTAssertTrue(manager.isVisible)
        XCTAssertNil(defaults.object(forKey: MenuBarIntro.defaultsKey), "nothing to record")
    }

    /// Unknown is never "no onboarding" (`FirstRunGate`'s rule): the worm is let out without its step only once the
    /// gate's inputs are known and it will not raise onboarding.
    func testTheGateSettlesAWaitingWormOnlyWhenNoOnboardingIsComing() {
        XCTAssertTrue(MenuBarIntro.settlesWithoutStep(bankResolved: true, graphLoaded: true, gateShows: false,
                                                      onboardingShowing: false))
        XCTAssertFalse(MenuBarIntro.settlesWithoutStep(bankResolved: false, graphLoaded: true, gateShows: false,
                                                       onboardingShowing: false))
        XCTAssertFalse(MenuBarIntro.settlesWithoutStep(bankResolved: true, graphLoaded: false, gateShows: false,
                                                       onboardingShowing: false))
        XCTAssertFalse(MenuBarIntro.settlesWithoutStep(bankResolved: true, graphLoaded: true, gateShows: true,
                                                       onboardingShowing: false))
        XCTAssertFalse(MenuBarIntro.settlesWithoutStep(bankResolved: true, graphLoaded: true, gateShows: false,
                                                       onboardingShowing: true))
    }

    func testEveryWayOutOfOnboardingLetsTheWormIn() throws {
        let content = try source("ContentView.swift")
        XCTAssertTrue(content.contains("if !showing { menuBar?.introduce(.instant) }"),
                      "Set up later, the demo and every other exit show it, with no flight")
        let app = try source("CicadaApp.swift")
        // Stored properties initialise in declaration order before `init`, and some write a `cicada.` key as they are
        // built (`ExportWaits`, seen live 2026-10-23): the decision is the first stored property.
        let prepare = try XCTUnwrap(app.range(of: "private let menuBarIntroAtLaunch = MenuBarIntro.prepareAtLaunch()"))
        let firstState = try XCTUnwrap(app.range(of: "@State private var"))
        XCTAssertLessThan(prepare.lowerBound, firstState.lowerBound, "decided before anything writes a cicada. key")
        let phase = try XCTUnwrap(app.range(of: "menuBarManager.setIntroPhase(MenuBarIntro.phase())"))
        let setup = try XCTUnwrap(app.range(of: "menuBarManager.setup("))
        XCTAssertLessThan(phase.lowerBound, setup.lowerBound, "a waiting worm is never shown for a frame")
    }

    func testReduceMotionTurnsTheFlightIntoAFadeAndNothingElse() {
        let fly = MenuBarReveal.fly(from: CGRect(x: 1, y: 2, width: 3, height: 4))
        XCTAssertEqual(fly.resolved(reduceMotion: true), .fade)
        XCTAssertEqual(fly.resolved(reduceMotion: false), fly)
        XCTAssertEqual(MenuBarReveal.instant.resolved(reduceMotion: true), .instant)
        XCTAssertEqual(MenuBarReveal.instant.resolved(reduceMotion: false), .instant)
    }

    func testTheFlightLandsOnTheSpriteCentredInItsButton() {
        let landing = MenuBarFlight.centred(size: 18, in: CGRect(x: 1000, y: 875, width: 30, height: 24))
        XCTAssertEqual(landing, CGRect(x: 1006, y: 878, width: 18, height: 18))
        let screens = [CGRect(x: 0, y: 0, width: 1512, height: 949)]
        XCTAssertTrue(MenuBarFlight.landsOnMenuBar(CGRect(x: 1000, y: 925, width: 30, height: 24), screens: screens))
        // Seen live 2026-10-23: a full menu bar kept the item off screen while its frame still read as a rect.
        XCTAssertFalse(MenuBarFlight.landsOnMenuBar(CGRect(x: -6, y: -42, width: 30, height: 24), screens: screens))
        XCTAssertFalse(MenuBarFlight.landsOnMenuBar(CGRect(x: 700, y: 400, width: 30, height: 24), screens: screens),
                       "the middle of a screen is not the menu bar")
        XCTAssertGreaterThan(CicadaMotion.wormFlightDuration, CicadaMotion.maxDuration,
                             "a demonstration at reading pace, the dated DR-61 exception")
        XCTAssertLessThanOrEqual(CicadaMotion.wormFlightDuration, CicadaMotion.walkthroughGlide)
        XCTAssertEqual(CicadaMotion.wormRevealFadeDuration, CicadaMotion.reducedFadeDuration, "DR-66's short fade")
    }

    private func source(_ suffix: String) throws -> String {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("CicadaApp/" + suffix) })
        return try String(contentsOf: file, encoding: .utf8)
    }
}

/// D2 (owner 2026-12-03): Meet your bookworm is no longer a step; Done's worm says its one line, in plain words.
final class MenuBarStepTests: XCTestCase {
    func testDonesWormSaysWhereItLivesAndWhatItsNumberCounts() throws {
        XCTAssertEqual(Copy.MeetWorm.doneLine, "I live in your menu bar. My number counts what waits to be read.")
        for jargon in ["episode", "consolidat", "badge", "queue", "readable", "Sleep cycle"] {
            XCTAssertFalse(Copy.MeetWorm.doneLine.localizedCaseInsensitiveContains(jargon), jargon)
        }
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("Views/Onboarding/DonePage.swift") })
        XCTAssertTrue(try String(contentsOf: file, encoding: .utf8).contains("Text(Copy.MeetWorm.doneLine)"))
        XCTAssertFalse(OnboardingPage.allCases.map(\.storedName).contains("menuBar"), "no worm step")
        XCTAssertEqual(OnboardingPage(stored: "menuBar"), .done, "a stored worm step resumes on Done")
    }
}
