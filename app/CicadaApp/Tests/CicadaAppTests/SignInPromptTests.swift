import AppKit
import XCTest
@testable import CicadaApp

/// Owner 2026-12-21: a waiting sign-in comes to the person, and a stranger who can make one wait gets nowhere with it.
@MainActor
final class SignInPromptTests: XCTestCase {
    private final class Presenter: SignInPromptPresenting {
        var shows: [Bool] = []
        var hides = 0
        func show(_ center: SignInPromptCenter, keyboard: Bool) { shows.append(keyboard) }
        func hide() { hides += 1 }
        func refit() {}
    }

    private var suite = ""
    private var clock = Date(timeIntervalSince1970: 1_800_000_000)
    private var waiting: [String]? = []
    private let presenter = Presenter()

    private func center(attached: Bool = true) -> SignInPromptCenter {
        if suite.isEmpty { suite = "sign-in-prompt-\(UUID().uuidString)" }
        let made = SignInPromptCenter(defaults: TestDefaults.suite(suite)!)
        made.now = { self.clock }
        made.load = { self.waiting }
        if attached { made.attach(presenter: presenter) }
        return made
    }

    override func tearDown() {
        if !suite.isEmpty { UserDefaults().removePersistentDomain(forName: TestDefaults.path(suite)) }
        super.tearDown()
    }

    func testAWaitingSignInShowsOnceNeutrallyAndWithoutTheKeyboard() async {
        let it = center()
        await it.check()
        XCTAssertEqual(presenter.shows, [], "nothing waits")
        waiting = ["rq_1"]
        await it.check()
        XCTAssertEqual(presenter.shows, [false])
        XCTAssertNil(it.expected, "nobody started one from Cicada, so no app is named")
        it.close()
        clock += 24 * 3600
        await it.check()
        XCTAssertEqual(presenter.shows.count, 1, "the same sign-in never shows twice")
    }

    func testAStrangerCanShowItThreeTimesInARowAndNoMore() async {
        var it = center()
        for n in 0..<400 {
            waiting = ["rq_\(n)"]           // a fresh sign-in every ten minutes, for days
            await it.check()
            it.close()
            clock += 10 * 60
            if n == 100 { it = center() }   // a relaunch forgets nothing
        }
        XCTAssertEqual(presenter.shows.count, 3)
        it.open()                            // the person still gets the box the moment they ask
        XCTAssertEqual(presenter.shows.last, true)
    }

    func testOneLeftUntilItRanOutCountsAsClosed() async {
        let it = center()
        waiting = ["rq_1"]
        await it.check()
        waiting = []
        await it.check()
        XCTAssertFalse(it.isShowing)
        waiting = ["rq_2"]
        await it.check()
        XCTAssertEqual(presenter.shows.count, 1, "quiet after it")
        clock += SignInPromptPolicy.quiet[0]
        await it.check()
        XCTAssertEqual(presenter.shows.count, 2)
    }

    func testAnAppThePersonStartedIsNamedInTheTitleAndWakesAQuietNotice() async {
        let it = center()
        waiting = ["rq_1"]
        await it.check()
        it.close()
        it.expect(.muse)
        waiting = ["rq_2"]
        await it.check()
        XCTAssertEqual(it.expected, .muse)
        it.close()
        clock += SignInPromptPolicy.expects  // long after, a sign-in is nobody's again
        waiting = ["rq_3"]
        it.open()
        XCTAssertNil(it.expected)
    }

    /// Security review of #1524, blocker 3: a flood while the person connects an app is not a new notice every look.
    func testAFloodWhileAnAppIsExpectedIsCountedToo() async {
        let it = center()
        it.expect(.muse)
        for n in 0..<90 {                    // fifteen minutes, a fresh sign-in and a close every ten seconds
            waiting = ["rq_\(n)"]
            await it.check()
            it.close()
            clock += SignInPromptCenter.poll
        }
        XCTAssertLessThanOrEqual(presenter.shows.count, 2, "the second only after ten quiet minutes")
        for n in 90..<5000 {
            waiting = ["rq_\(n)"]
            await it.check()
            it.close()
            clock += SignInPromptCenter.poll
        }
        XCTAssertEqual(presenter.shows.count, 3)
    }

    func testItWaitsWhileAnotherVoiceHasTheNotch() async {
        let it = center()
        var busy = true
        it.busy = { busy }
        waiting = ["rq_1"]
        await it.check()
        XCTAssertEqual(presenter.shows, [])
        busy = false
        await it.check()
        XCTAssertEqual(presenter.shows, [false])
    }

    func testABackendThatDoesNotAnswerChangesNothing() async {
        let it = center()
        waiting = ["rq_1"]
        await it.check()
        waiting = nil
        await it.check()
        XCTAssertTrue(it.isShowing)
    }

    func testTheLinkOpensTheBoxAndCarriesNothing() throws {
        for ok in ["cicada://sign-in", "CICADA://sign-in", "cicada://sign-in/?code=ABCD-EFGH&approve=1"] {
            XCTAssertTrue(SignInLink.opensTheBox(try XCTUnwrap(URL(string: ok))), ok)
        }
        for no in ["cicada://approve", "cicada://entity/x", "https://sign-in", "file:///sign-in"] {
            XCTAssertFalse(SignInLink.opensTheBox(try XCTUnwrap(URL(string: no))), no)
        }
        // Opened before the window's panel exists (a cold launch), it shows once attached, and nothing rides along.
        let it = center(attached: false)
        it.open()
        XCTAssertFalse(it.isShowing)
        it.attach(presenter: presenter)
        XCTAssertEqual(presenter.shows, [true])
    }

    /// The real window: only the box the person asked for can take the keyboard.
    func testTheRealPanelTakesTheKeyboardOnlyWhenAsked() async throws {
        let controller = SignInPromptPanelController()
        let it = center(attached: false)
        it.attach(presenter: controller)
        waiting = ["rq_1"]
        await it.check()
        XCTAssertFalse(try XCTUnwrap(controller.window).canBecomeKey)
        XCTAssertEqual(controller.window?.alphaValue, 0, "never seen on the person's desktop")
        it.close()
        it.open()
        XCTAssertTrue(try XCTUnwrap(controller.window).canBecomeKey)
        it.close()
    }
}
