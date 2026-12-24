import AppKit
import XCTest
@testable import CicadaApp
@testable import CicadaUI

// Onboarding v3 (2026-10-24, after HeyClicky): permissions as a designed flow, a live first agent call, Done ending on
// the person's own memory, the real menu-bar worm in the show, fewer words, and every way out. Everything here runs on
// fakes: no System Settings, no permission read, no relaunch, no network.

private final class V3Probe: TracePermissionProbe, @unchecked Sendable {
    var answers: [TracePermission: Bool] = [:]
    private(set) var asked: [TracePermission] = []
    func granted(_ permission: TracePermission) -> Bool {
        asked.append(permission)
        return answers[permission] ?? false
    }
}

@MainActor
private final class V3Opener: PermissionSettingsOpener {
    private(set) var opened: [URL] = []
    func open(_ url: URL) { opened.append(url) }
}

@MainActor
private final class V3Clock: PermissionPollClock {
    private(set) var tick: (@MainActor () -> Void)?
    private(set) var started = 0
    private(set) var cancelled = 0

    final class Token: PermissionPollToken {
        let onCancel: () -> Void
        init(onCancel: @escaping () -> Void) { self.onCancel = onCancel }
        func cancel() { onCancel() }
    }

    func every(_ interval: TimeInterval, _ tick: @escaping @MainActor () -> Void) -> PermissionPollToken {
        started += 1
        self.tick = tick
        return Token { [weak self] in self?.cancelled += 1; self?.tick = nil }
    }

    func fire() { tick?() }
}

@MainActor
private final class V3Relauncher: AppRelauncher {
    private(set) var relaunched: [PermissionResume] = []
    func relaunch(resume: PermissionResume) { relaunched.append(resume) }
}

// MARK: - 1. Permissions

@MainActor
final class OnboardingV3PermissionTests: XCTestCase {
    private var defaults: UserDefaults!
    private let suite = "OnboardingV3PermissionTests"

    override func setUp() {
        super.setUp()
        defaults = TestDefaults.suite(suite)
        defaults.removePersistentDomain(forName: TestDefaults.path(suite))
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: TestDefaults.path(suite))
        super.tearDown()
    }

    private func make(_ kind: TracePermission, place: PermissionPlace = .sources, relaunch: Bool = true)
        -> (PermissionDragHelperModel, V3Probe, V3Opener, V3Clock, V3Relauncher) {
        let probe = V3Probe()
        let opener = V3Opener()
        let clock = V3Clock()
        let relauncher = V3Relauncher()
        let model = PermissionDragHelperModel(kind: kind, probe: probe, opener: opener, clock: clock, place: place,
                                              memory: PermissionMemory(defaults: defaults),
                                              relauncher: relaunch ? relauncher : nil,
                                              now: { Date(timeIntervalSince1970: 1_800_000_000) })
        return (model, probe, opener, clock, relauncher)
    }

    func testDragMeInWhenCicadaIsNotInTheList() {
        for kind in TracePermission.allCases {
            let (model, _, _, _, _) = make(kind)
            model.start()
            XCTAssertEqual(model.ask, .drag, "\(kind)")
            XCTAssertEqual(model.need, Copy.Traces.need(kind))
            XCTAssertTrue(model.need.hasPrefix("Drag Cicada into"), "the app's own name, one line")
            XCTAssertEqual(PermissionBannerAction.of(model), .open, "not opened yet: Open is the one action")
        }
    }

    func testFlipMyToggleOnOnceCicadaHasBeenSeenInTheList() {
        PermissionMemory(defaults: defaults).noteGranted(.fullDiskAccess)
        let (model, _, _, _, _) = make(.fullDiskAccess)
        model.start()
        XCTAssertEqual(model.ask, .flip, "seen granted before, refused now: its switch is off")
        XCTAssertEqual(model.need, "Turn on Cicada's switch in Full Disk Access")
        let (other, _, _, _, _) = make(.screenRecording)
        XCTAssertEqual(other.ask, .drag, "the memory is per list")
    }

    func testAGrantIsRememberedSoTheNextAskIsTheToggle() {
        let (model, probe, _, clock, _) = make(.accessibility)
        model.start()
        model.open()
        probe.answers[.accessibility] = true
        clock.fire()
        XCTAssertEqual(model.phase, .granted)
        XCTAssertTrue(PermissionMemory(defaults: defaults).inList(.accessibility))
        let (later, _, _, _, _) = make(.accessibility)
        XCTAssertEqual(later.ask, .flip)
    }

    func testBackFromSettingsWithoutAGrantMovesTheWordsOn() {
        let (ax, _, _, _, _) = make(.accessibility)
        ax.start()
        ax.returned()
        XCTAssertEqual(ax.ask, .drag, "coming back before Open says nothing new")
        ax.open()
        ax.returned()
        XCTAssertEqual(ax.ask, .flip, "Accessibility applies at once: no relaunch, the toggle")
        XCTAssertEqual(ax.phase, .opened, "still asking")

        for kind in [TracePermission.screenRecording, .fullDiskAccess] {
            let (model, _, _, _, _) = make(kind)
            model.start()
            model.open()
            XCTAssertTrue(model.offersReopen, "\(kind): Already on? Reopen Cicada, quietly, once Settings is open")
            XCTAssertEqual(PermissionBannerAction.of(model), .alreadyOn)
            model.returned()
            XCTAssertEqual(model.ask, .reopen, "\(kind): the preflight can stay false until Cicada reopens")
            XCTAssertEqual(model.need, "Already on? macOS applies it after a restart")
            XCTAssertEqual(PermissionBannerAction.of(model), .reopen, "Reopen Cicada is the one primary")
        }
    }

    func testBackFromSettingsWithAGrantTicksAtOnce() {
        let (model, probe, _, clock, _) = make(.screenRecording)
        var ticks = 0
        model.onGranted = { ticks += 1 }
        model.start()
        model.open()
        probe.answers[.screenRecording] = true
        model.returned()
        XCTAssertEqual(model.phase, .granted)
        XCTAssertEqual(ticks, 1)
        XCTAssertEqual(clock.cancelled, 1)
    }

    func testReopenLeavesAMarkerForTheSameStepAndStopsThePoll() {
        let (model, _, _, clock, relauncher) = make(.screenRecording, place: .traces)
        model.start()
        model.open()
        model.returned()
        model.reopen()
        XCTAssertEqual(relauncher.relaunched,
                       [PermissionResume(kind: .screenRecording, place: .traces, at: Date(timeIntervalSince1970: 1_800_000_000))])
        XCTAssertEqual(clock.cancelled, 1)
    }

    /// Owner 2026-11-03: one banner, one line — never a title the body repeats — in the app's own name, and the icon's
    /// arrival hop is named motion that does not run under Reduce Motion.
    func testTheBannerSaysOneLineInTheAppsNameAndItsHopIsNamedMotion() {
        for kind in TracePermission.allCases {
            for ask in [PermissionAsk.drag, .flip, .reopen] {
                let line = Copy.Permission.line(kind, ask: ask, app: "Cicada Verify")
                XCTAssertFalse(line.contains("\n") || line.contains("!"), "\(kind) \(ask): one calm line")
                XCTAssertLessThanOrEqual(OnboardingWords.count([line]), 10, "\(kind) \(ask): short, even with a two-word name")
                if ask != .reopen { XCTAssertTrue(line.contains("Cicada Verify"), "\(kind) \(ask): the real name") }
            }
        }
        XCTAssertTrue(Copy.Traces.need(.screenRecording).contains("Screen & System Audio Recording"),
                      "the exact list, so the audio-only list beside it is not the target")
        let model = PermissionDragHelperModel(kind: .fullDiskAccess, probe: V3Probe(),
                                              opener: V3Opener(), clock: V3Clock(),
                                              appName: "Cicada Verify")
        XCTAssertEqual(model.need, "Drag Cicada Verify into Full Disk Access")
        XCTAssertEqual(Copy.Permission.reopen(model.appName), "Reopen Cicada Verify", "the bundle's own name")
        XCTAssertEqual(Copy.Permission.alreadyOn(model.appName), "Already on? Reopen Cicada Verify")

        XCTAssertNil(CicadaMotion.helperBounce(up: true, reduceMotion: true))
        XCTAssertNil(CicadaMotion.helperBounce(up: false, reduceMotion: true))
        XCTAssertNotNil(CicadaMotion.helperBounce(up: true, reduceMotion: false))
        XCTAssertLessThanOrEqual(CicadaMotion.helperBounceUpDuration, CicadaMotion.maxDuration)
        XCTAssertLessThanOrEqual(CicadaMotion.helperBounceDownDuration, CicadaMotion.maxDuration)
        XCTAssertEqual(CicadaMotion.helperBounceHops, 2, "a bit, at the start: two hops, then still")
    }

    func testAccessibilityNeverOffersAReopenAndNoRelauncherMeansNoReopen() {
        let (ax, _, _, _, _) = make(.accessibility)
        ax.start()
        ax.open()
        XCTAssertFalse(ax.offersReopen)
        XCTAssertEqual(PermissionBannerAction.of(ax), .none, "opened, Accessibility: the icon is the action")
        let (bare, _, _, _, relauncher) = make(.fullDiskAccess, relaunch: false)
        bare.start()
        bare.open()
        XCTAssertFalse(bare.offersReopen)
        bare.reopen()
        XCTAssertTrue(relauncher.relaunched.isEmpty)
    }

    /// Only ever a preflight: across start, the poll, a return and a reopen the probe's one question is asked, and the
    /// opener is used only by the person's Open.
    func testEveryLookIsAPreflightAndOnlyOpenOpensSettings() {
        let (model, probe, opener, clock, _) = make(.fullDiskAccess)
        model.start()
        clock.fire()
        XCTAssertTrue(opener.opened.isEmpty, "the poll never opens anything")
        model.open()
        clock.fire()
        model.returned()
        XCTAssertEqual(probe.asked, [.fullDiskAccess, .fullDiskAccess, .fullDiskAccess, .fullDiskAccess])
        XCTAssertEqual(opener.opened.map(\.absoluteString),
                       ["x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"])
        XCTAssertEqual(clock.started, 1, "one gentle poll")
    }

    func testAClosedHelperTurnsTheRowIntoAnOpenLink() {
        XCTAssertEqual(PermissionRowState.after(nil, granted: false), .ask)
        XCTAssertEqual(PermissionRowState.after(.asking, granted: false), .ask)
        XCTAssertEqual(PermissionRowState.after(.opened, granted: false), .ask)
        XCTAssertEqual(PermissionRowState.after(.cancelled, granted: false), .retry)
        XCTAssertEqual(PermissionRowState.after(.granted, granted: false), .granted)
        XCTAssertEqual(PermissionRowState.after(.cancelled, granted: true), .granted)
    }

    func testTheResumeMarkerRoundTripsAndIsReadOnce() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let marker = PermissionResume(kind: .fullDiskAccess, place: .settings, at: now)
        XCTAssertEqual(PermissionResume.decode(marker.encoded), marker)
        marker.save(defaults)
        XCTAssertEqual(PermissionResume.take(now: now.addingTimeInterval(30), defaults: defaults), marker)
        XCTAssertNil(defaults.string(forKey: PermissionResume.defaultsKey), "read once")

        PermissionResume(kind: .screenRecording, place: .traces, at: now).save(defaults)
        XCTAssertNil(PermissionResume.take(now: now.addingTimeInterval(PermissionResume.maxAge + 1), defaults: defaults),
                     "a stale marker is dropped unread")
        XCTAssertNil(defaults.string(forKey: PermissionResume.defaultsKey))
        // Ruling 124: onboarding asks for no permission, so the places older builds wrote from it are nobody's.
        let retired = ["onboarding", "onboarding:safari", "rerun", "rerun:safari", "permissions", "rerun-permissions"]
            .map { "fullDiskAccess|\($0)|\(Int(now.timeIntervalSince1970))" }
        for raw in retired + ["someday|nowhere|x"] {
            defaults.set(raw, forKey: PermissionResume.defaultsKey)
            XCTAssertNil(PermissionResume.take(now: now, defaults: defaults), raw)
            XCTAssertNil(defaults.string(forKey: PermissionResume.defaultsKey), "a value no caller reads never stays")
        }
        for place in [PermissionPlace.traces, .sources, .settings] {
            XCTAssertEqual(PermissionPlace(word: place.word), place)
        }
    }

    func testOnlyScreenRecordingAndFullDiskAccessWaitForARelaunch() {
        XCTAssertTrue(TracePermission.screenRecording.needsRelaunch)
        XCTAssertTrue(TracePermission.fullDiskAccess.needsRelaunch)
        XCTAssertFalse(TracePermission.accessibility.needsRelaunch)
    }

    /// Full Disk Access (Messages, Safari) is the drag helper; Calendar, Contacts, Reminders, Chrome's Automation and
    /// Notes keep macOS's own prompt — the helper has no kind for them.
    func testOnlyListsWithNoSystemPromptUseTheDragHelper() {
        XCTAssertEqual(Set(TracePermission.allCases), [.accessibility, .screenRecording, .fullDiskAccess])
    }

    func testABrowserMacOSHidesShowsTheDragHelperForItsChannel() async {
        var asked: [String] = []
        var opened: [URL] = []
        var deps = FoundTurnOnDeps(wiring: { nil }, runtime: .developer(codeRoot: URL(fileURLWithPath: "/R")),
                                   connect: { _, _, _ in .done }, syncBrowser: { _ in "" },
                                   readiness: { _ in .needsPermission }, open: { opened.append($0) },
                                   commitDrop: { _ in nil }, refresh: {})
        deps.askFullDiskAccess = { asked.append($0) }
        let result = await FoundTurnOn.run(.browser("safari"), deps: deps)
        XCTAssertEqual(result, .needsPermission)
        XCTAssertEqual(asked, ["safari"])
        XCTAssertTrue(opened.isEmpty, "the helper opens the list on the person's Open, not the tick")
    }

    /// The new files never name a prompting API outside their comments.
    func testNoPromptingAPIInTheNewPermissionCode() throws {
        for name in ["PermissionResume.swift", "PermissionDragHelper.swift", "OnboardingV3.swift"] {
            let file = try XCTUnwrap(try ThemeTokenTests.swiftSources().first { $0.lastPathComponent == name }, name)
            let code = try String(contentsOf: file, encoding: .utf8).components(separatedBy: .newlines)
                .filter { !$0.trimmingCharacters(in: .whitespaces).hasPrefix("//") }.joined(separator: "\n")
            for banned in ["CGRequestScreenCaptureAccess", "AXIsProcessTrustedWithOptions", "kAXTrustedCheckOptionPrompt",
                           "SCShareableContent", "AEDeterminePermissionToAutomateTarget", "requestAccess(", "requestFullAccess"] {
                XCTAssertFalse(code.contains(banned), "\(name): \(banned)")
            }
        }
    }
}

// MARK: - 2. The first agent call

@MainActor
final class OnboardingV3FirstCallTests: XCTestCase {
    /// Review blocker 1: Cicada's own wiring check (`claude mcp get` initializes as Claude Code) and an agent merely
    /// starting a session move `lastSeenAt`; only a tool call moves `lastCalledAt`, and only that is a first call.
    func testAConnectOrAWiringProbeIsNeverACallOnlyAToolCallIs() {
        let start = [AgentLiveRow(id: "claude-code", connected: true, lastSeenAt: "2026-10-24T09:00:00Z", via: "mcp")]
        let baseline = FirstAgentCall.baseline(start)
        XCTAssertEqual(baseline, [:], "seen, never called")
        XCTAssertNil(FirstAgentCall.detect(baseline: baseline, rows: [
            AgentLiveRow(id: "claude-code", connected: true, lastSeenAt: "2026-10-24T09:00:03Z", via: "mcp"),
        ]), "the wiring probe's initialize moved lastSeenAt: no call")
        XCTAssertNil(FirstAgentCall.detect(baseline: baseline,
                                           rows: [AgentLiveRow(id: "codex", connected: true, via: "config")]),
                     "wired but never called is no call")
        XCTAssertEqual(FirstAgentCall.detect(baseline: baseline, rows: [
            AgentLiveRow(id: "claude-code", connected: true, lastSeenAt: "2026-10-24T09:01:00Z", via: "mcp",
                         lastCalledAt: "2026-10-24T09:01:00Z"),
        ]), "claude-code", "a tools/call")
    }

    func testOnlyACallLaterThanTheBaselineCounts() {
        let baseline = ["claude-code": "2026-10-24T09:00:00Z"]
        func row(_ called: String) -> [AgentLiveRow] {
            [AgentLiveRow(id: "claude-code", connected: true, lastSeenAt: called, via: "mcp", lastCalledAt: called)]
        }
        XCTAssertNil(FirstAgentCall.detect(baseline: baseline, rows: row("2026-10-24T09:00:00Z")), "the same call")
        XCTAssertNil(FirstAgentCall.detect(baseline: baseline, rows: row("2026-10-24T08:59:00Z")), "never backwards")
        XCTAssertEqual(FirstAgentCall.detect(baseline: baseline, rows: row("2026-10-24T09:00:01Z")), "claude-code")
        XCTAssertEqual(FirstAgentCall.detect(baseline: baseline, rows: row("2026-10-24T09:00:01.250Z")), "claude-code",
                       "fractional seconds read too")
    }

    func testTheProbeTakesItsBaselineFromTheFirstAnswerAndKeepsTheFirstCaller() {
        let probe = AgentLiveProbe(fetch: { AgentLiveResponse() })
        let early = "2026-10-24T08:00:00Z"
        probe.apply(AgentLiveResponse(agents: [AgentLiveRow(id: "claude-code", connected: true, lastSeenAt: early,
                                                            via: "mcp", lastCalledAt: early)]))
        XCTAssertNil(probe.firstCall, "the first answer is the baseline, never a call")
        probe.apply(AgentLiveResponse(agents: [AgentLiveRow(id: "claude-code", connected: true,
                                                            lastSeenAt: "2026-10-24T08:00:30Z", via: "mcp",
                                                            lastCalledAt: early)]))
        XCTAssertNil(probe.firstCall, "a reconnect (the wiring re-read after Connect) is not a call")
        probe.apply(AgentLiveResponse(agents: [AgentLiveRow(id: "claude-code", connected: true,
                                                            lastSeenAt: "2026-10-24T08:01:00Z", via: "mcp",
                                                            lastCalledAt: "2026-10-24T08:01:00Z")]))
        XCTAssertEqual(probe.firstCall, "claude-code")
        probe.apply(AgentLiveResponse(agents: [
            AgentLiveRow(id: "codex", connected: true, lastSeenAt: "2026-10-24T08:02:00Z", via: "mcp",
                         lastCalledAt: "2026-10-24T08:02:00Z"),
        ]))
        XCTAssertEqual(probe.firstCall, "claude-code", "the moment happens once")
    }

    func testAnOlderBackendWithoutLastCalledAtNeverConfirms() throws {
        let json = #"{"agents":[{"id":"claude-code","connected":true,"lastSeenAt":"2026-10-24T09:00:00Z","via":"mcp"}]}"#
        let response = try JSONDecoder().decode(AgentLiveResponse.self, from: Data(json.utf8))
        XCTAssertNil(response.agents.first?.lastCalledAt)
        XCTAssertNil(FirstAgentCall.detect(baseline: [:], rows: response.agents))
        let fresh = #"{"agents":[{"id":"codex","connected":true,"lastSeenAt":null,"via":null,"lastCalledAt":"2026-10-24T09:00:00Z"}]}"#
        XCTAssertEqual(try JSONDecoder().decode(AgentLiveResponse.self, from: Data(fresh.utf8)).agents.first?.lastCalledAt,
                       "2026-10-24T09:00:00Z")
    }
}

// MARK: - 4. The real menu-bar worm

@MainActor
final class OnboardingV3WormTests: XCTestCase {
    func testTheHelloIsThePosesOwnFramesOnTheirSheetTimes() {
        let beats = MenuBarGreeting.beats(frameCount: 5, seconds: [1.6, 0.16, 0.16, 0.4, 1.2])
        XCTAssertEqual(beats.map(\.step), [1, 2, 3, 4], "after the key frame, to the end")
        XCTAssertEqual(beats.map(\.hold), [0.16, 0.16, 0.4, 1.2], "ruling 18: the sheet's own timings")
        XCTAssertTrue(MenuBarGreeting.beats(frameCount: 1, seconds: [1]).isEmpty)
        XCTAssertTrue(MenuBarGreeting.beats(frameCount: 4, seconds: []).isEmpty)
        let art = BookwormArt.clip(MenuBarGreeting.pose, look: .idle, set: .small)
        XCTAssertGreaterThan(art?.1.order.count ?? 0, 1, "the happy sheet has frames to play")
    }

    func testTheHelloOnlyPlaysWhereItCanBeSeenAndNeverUnderReduceMotion() {
        XCTAssertTrue(MenuBarGreeting.greets(isVisible: true, reduceMotion: false, flying: false))
        XCTAssertFalse(MenuBarGreeting.greets(isVisible: false, reduceMotion: false, flying: false), "a waiting worm")
        XCTAssertFalse(MenuBarGreeting.greets(isVisible: true, reduceMotion: true, flying: false), "DR-66")
        XCTAssertFalse(MenuBarGreeting.greets(isVisible: true, reduceMotion: false, flying: true), "mid-flight")
    }

    func testAWaitingWormKeepsItsNumberWhileItSaysHello() {
        let plain = BookwormRenderer.cacheKey(state: .curious(count: 3), rectIndex: 12, pointSize: 18)
        let posed = BookwormRenderer.smallImage(state: .curious(count: 3), frameStep: 1, pointSize: 18,
                                                pose: MenuBarGreeting.pose)
        XCTAssertEqual(posed.size, NSSize(width: 18, height: 18))
        XCTAssertFalse(plain.contains("pose"), "an ordinary frame's key is unchanged")
    }

    /// A first run's worm says hello on landing, after the last screen's flight.
    func testTheRealWormSaysHelloOnLanding() throws {
        let manager = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("MenuBarManager.swift") })
        XCTAssertTrue(try String(contentsOf: manager, encoding: .utf8).contains("self?.greet()"),
                      "a first run's worm says it on landing")
    }
}

// MARK: - 5. Every way out shows the worm

@MainActor
final class OnboardingV3ExitTests: XCTestCase {
    private var defaults: UserDefaults!
    private let suite = "OnboardingV3ExitTests"

    override func setUp() {
        super.setUp()
        defaults = TestDefaults.suite(suite)
        defaults.removePersistentDomain(forName: TestDefaults.path(suite))
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: TestDefaults.path(suite))
        super.tearDown()
    }

    func testEveryExitLetsAWaitingWormIntoTheMenuBar() {
        let frame = CGRect(x: 100, y: 100, width: 108, height: 108)
        for exit in OnboardingExit.allCases {
            for reduceMotion in [false, true] {
                defaults.removePersistentDomain(forName: TestDefaults.path(suite))
                let manager = MenuBarManager()
                manager.setIntroPhase(.waiting)
                XCTAssertFalse(manager.isVisible)
                manager.introduce(exit.reveal(from: frame, reduceMotion: reduceMotion), defaults: defaults)
                XCTAssertTrue(manager.isVisible, "\(exit), reduce motion \(reduceMotion)")
                XCTAssertEqual(MenuBarIntro.phase(defaults), .done)
            }
        }
    }

    func testOnlyAPointersOpenCicadaFlies() {
        let frame = CGRect(x: 1, y: 1, width: 9, height: 9)
        XCTAssertEqual(OnboardingExit.openCicadaByPointer.reveal(from: frame, reduceMotion: false), .fly(from: frame))
        XCTAssertEqual(OnboardingExit.openCicadaByPointer.reveal(from: frame, reduceMotion: true), .fade, "DR-66")
        for exit in OnboardingExit.allCases where exit != .openCicadaByPointer {
            XCTAssertEqual(exit.reveal(from: frame, reduceMotion: false), .instant, "\(exit): no flight (DR-60)")
        }
    }

    /// The window closing on any path still introduces the worm (D2: there is no worm step to skip).
    func testTheCatchAllAndSkipStillStand() throws {
        let content = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("/ContentView.swift") })
        XCTAssertTrue(try String(contentsOf: content, encoding: .utf8).contains("if !showing { menuBar?.introduce(.instant) }"))
        XCTAssertFalse(OnboardingPage.allCases.map(\.storedName).contains("menuBar"))
    }
}

// MARK: - 6. Fewer words, one action per step

final class OnboardingV3WordsTests: XCTestCase {
    func testTitlesAreSevenWordsOrFewerAndBodiesTwentyFive() {
        for step in OnboardingWords.steps {
            let title = OnboardingWords.count([step.title])
            let body = OnboardingWords.count(step.body)
            XCTAssertLessThanOrEqual(title, OnboardingWords.titleCap, "\(step.name) title: \(title) words")
            XCTAssertLessThanOrEqual(body, OnboardingWords.bodyCap, "\(step.name) body: \(body) words")
        }
        XCTAssertEqual(OnboardingWords.count(["I read tonight at 3:00 AM — ok · fine."]), 7, "a word has a letter")
    }

    func testTheWormSpeaksCalmlyWithAtMostOneJoke() {
        let lines = OnboardingWords.steps.flatMap { [$0.title] + $0.body }
        for line in lines {
            XCTAssertFalse(line.contains("!"), "DR-59: \(line)")
            let letters = line.filter(\.isLetter)
            XCTAssertNotEqual(letters, letters.uppercased(), "no ALL CAPS: \(line)")
        }
        XCTAssertTrue(Copy.FirstMinutes.notchTitle.hasPrefix("I'll ask"), "first person")
    }
}
