import AppKit
import SwiftUI
import CicadaUI
import XCTest
@testable import CicadaApp

/// G275 — the app lock: what locks it, what opens it, and that it guards the window alone.
@MainActor
final class AppLockTests: XCTestCase {
    private final class Mac {
        var answers: [AppLockAnswer] = []
        var asked: [String] = []
        var idle: TimeInterval = 0
        var front = true
        var now = Date(timeIntervalSince1970: 1_000_000)
        /// Runs while the prompt is up.
        var during: (@MainActor () -> Void)?
    }

    private var defaults: UserDefaults!
    private var suite = ""

    override func setUp() async throws {
        suite = "app-lock-tests-\(UUID().uuidString)"
        defaults = TestDefaults.suite(suite)
    }

    override func tearDown() async throws { defaults.removePersistentDomain(forName: TestDefaults.path(suite)) }

    private func make(on: Bool, _ mac: Mac) -> AppLock {
        defaults.set(on, forKey: AppLock.key)
        return AppLock(defaults: defaults, system: AppLockSystem(
            ask: { reason in
                mac.asked.append(reason)
                mac.during?()
                return mac.answers.isEmpty ? .refused : mac.answers.removeFirst()
            },
            idleSeconds: { mac.idle }, isFront: { mac.front }, now: { mac.now }))
    }

    private func settle() async { for _ in 0..<20 { await Task.yield() } }

    func testOffIsTheDefaultAndNeverLocks() {
        let lock = AppLock(defaults: defaults, system: .init(ask: { _ in .ok }, idleSeconds: { 9_999 }, isFront: { true }))
        XCTAssertFalse(lock.isOn)
        lock.lock()
        XCTAssertFalse(lock.isLocked)
        XCTAssertNil(lock.idleCheck())
    }

    func testOnItOpensLockedAndAYesOpensIt() async {
        let mac = Mac(); mac.answers = [.ok]
        let lock = make(on: true, mac)
        XCTAssertTrue(lock.isLocked)
        await lock.unlock()
        XCTAssertFalse(lock.isLocked)
    }

    func testADismissedPromptStaysLockedAsksOnceAndTheButtonAsksAgain() async {
        let mac = Mac(); mac.answers = [.refused, .ok]
        let lock = make(on: true, mac)
        lock.cameToFront(); await settle()
        XCTAssertTrue(lock.isLocked)
        // The panel closing makes Cicada active again: that must not raise a second one.
        lock.cameToFront(); await settle()
        XCTAssertEqual(mac.asked.count, 1)
        await lock.unlock()
        XCTAssertFalse(lock.isLocked)
    }

    func testBehindOtherWorkItNeverRaisesThePrompt() async {
        let mac = Mac(); mac.front = false; mac.answers = [.ok]
        let lock = make(on: true, mac)
        lock.cameToFront(); await settle()
        XCTAssertEqual(mac.asked, [])
        XCTAssertTrue(lock.isLocked)
        mac.front = true
        lock.cameToFront(); await settle()
        XCTAssertFalse(lock.isLocked)
    }

    func testAYesToAPromptFromBeforeTheScreenLockedOpensNothing() async {
        let mac = Mac(); mac.answers = [.ok]
        let lock = make(on: true, mac)
        mac.during = { lock.lock() }
        await lock.unlock()
        XCTAssertTrue(lock.isLocked)
    }

    func testAMacWithNoPasswordIsNeverShutOutAndCannotTurnItOn() async {
        let mac = Mac(); mac.answers = [.noLock, .noLock]
        let on = make(on: true, mac)
        await on.unlock()
        XCTAssertFalse(on.isLocked)

        let off = make(on: false, mac)
        await off.setOn(true)
        XCTAssertFalse(off.isOn)
        XCTAssertEqual(off.problem, Copy.AppLock.needsPassword)
    }

    func testTheSwitchMovesOnlyOnAYesBothWays() async {
        let mac = Mac(); mac.answers = [.refused, .ok, .refused, .ok]
        let lock = make(on: false, mac)
        await lock.setOn(true)
        XCTAssertFalse(lock.isOn)
        await lock.setOn(true)
        XCTAssertTrue(lock.isOn)
        XCTAssertFalse(lock.isLocked, "turning it on leaves the window the person is using open")
        await lock.setOn(false)
        XCTAssertTrue(lock.isOn)
        XCTAssertTrue(defaults.bool(forKey: AppLock.key))
        await lock.setOn(false)
        XCTAssertFalse(lock.isOn)
        XCTAssertFalse(defaults.bool(forKey: AppLock.key))
        XCTAssertEqual(mac.asked, [Copy.AppLock.turnOnReason, Copy.AppLock.turnOnReason,
                                   Copy.AppLock.turnOffReason, Copy.AppLock.turnOffReason])
    }

    func testWhileLockedTheSwitchCannotMove() async {
        let mac = Mac(); mac.answers = [.ok]
        let lock = make(on: true, mac)
        await lock.setOn(false)
        XCTAssertTrue(lock.isOn)
        XCTAssertEqual(mac.asked, [])
    }

    func testIdleLocksAndTimeBeforeTheUnlockNeverCounts() async {
        let mac = Mac(); mac.answers = [.ok]; mac.idle = 3_600
        let lock = make(on: true, mac)
        await lock.unlock()
        XCTAssertEqual(lock.idleCheck(), AppLock.idleLimit, "Touch ID is not input: an hour idle before it is not idle now")
        mac.now += 60; mac.idle = 10
        XCTAssertEqual(lock.idleCheck(), AppLock.idleLimit - 10)
        mac.now += 3_600; mac.idle = AppLock.idleLimit
        XCTAssertNil(lock.idleCheck())
        XCTAssertTrue(lock.isLocked)
    }

    func testAClosedWindowLocksAfterItsGraceAndReopeningSoonerKeepsItOpen() async throws {
        let mac = Mac(); mac.answers = [.ok]
        let lock = make(on: true, mac)
        await lock.unlock()
        lock.windowClosed(grace: 0.05)
        lock.windowOpened()
        try await Task.sleep(for: .milliseconds(150))
        XCTAssertFalse(lock.isLocked)
        lock.windowClosed(grace: 0.05)
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertTrue(lock.isLocked)
    }

    func testKeysReachNothingUnderTheLockButTheWaysOut() {
        XCTAssertEqual(AppLockKeys.verdict(characters: "\r", modifiers: []), .unlock)
        XCTAssertEqual(AppLockKeys.verdict(characters: "q", modifiers: .command), .pass)
        XCTAssertEqual(AppLockKeys.verdict(characters: "w", modifiers: .command), .pass)
        XCTAssertEqual(AppLockKeys.verdict(characters: "k", modifiers: .command), .swallow)
        XCTAssertEqual(AppLockKeys.verdict(characters: "a", modifiers: []), .swallow)
        XCTAssertEqual(AppLockKeys.verdict(characters: "\r", modifiers: .command), .swallow)
    }

    // MARK: The window

    private struct Beat: View {
        let heart: Heart
        var body: some View {
            Color.clear.onAppear { heart.appeared += 1 }.onChange(of: heart.beat) { _, new in heart.seen = new }
        }
    }

    @Observable final class Heart {
        var beat = 0
        @ObservationIgnored var appeared = 0
        @ObservationIgnored var seen = 0
    }

    private func pump(_ seconds: TimeInterval = 0.2) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }

    /// The capture readers start in the main window's `onAppear` and follow its `onChange`s (`CicadaApp.launch`), so a
    /// window that opens locked must still do both, and unlocking must not build it again.
    func testALockedWindowsViewsStillAppearAndKeepReacting() async {
        let mac = Mac(); mac.answers = [.ok]
        let lock = make(on: true, mac), heart = Heart()
        let window = NSWindow(contentRect: CGRect(x: -20_000, y: -20_000, width: 400, height: 300),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = NSHostingView(rootView: Beat(heart: heart).modifier(AppLockGate(lock: lock)))
        AppScreen.orderFront(window)
        defer { window.orderOut(nil) }
        pump()
        XCTAssertTrue(lock.isLocked)
        XCTAssertEqual(heart.appeared, 1)
        heart.beat = 7
        pump()
        XCTAssertEqual(heart.seen, 7)
        await lock.unlock()
        pump()
        XCTAssertEqual(heart.appeared, 1, "unlocking uncovers the same window, it never rebuilds it")
    }

    func testASheetIsCoveredWhileLockedAndComesBackAsItWas() throws {
        let lock = make(on: true, Mac())
        let window = NSWindow(contentRect: CGRect(x: -20_000, y: -20_000, width: 300, height: 200),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        let content = try XCTUnwrap(window.contentView)
        let (held, cover) = try XCTUnwrap(AppLockCovers.cover(window, lock: lock))
        XCTAssertTrue(held === content)
        XCTAssertTrue(content.isHidden, "anything less leaves the sheet's words to VoiceOver and other apps")
        XCTAssertEqual(cover.frame, content.frame)
        XCTAssertTrue(content.superview?.hitTest(CGPoint(x: content.frame.midX, y: content.frame.midY))?
            .isDescendant(of: cover) == true, "a click lands on the lock, never the sheet")
        AppLockCovers.uncover(held, cover)
        XCTAssertFalse(content.isHidden)
        XCTAssertNil(cover.superview)
    }

    // MARK: Asking again (ruling 111c)

    func testAskingAgainIsOnlyForAWindowWithTheLockOn() async {
        let mac = Mac()
        let off = make(on: false, mac)
        let free = await off.confirm("x")
        XCTAssertTrue(free)
        XCTAssertTrue(off.showsNumbers)
        XCTAssertEqual(mac.asked, [], "with the lock off nothing asks")

        mac.answers = [.ok, .ok, .refused, .noLock, .ok, .ok]
        let lock = make(on: true, mac)
        let whileLocked = await lock.confirm("x")
        XCTAssertFalse(whileLocked, "a locked window does nothing")
        await lock.unlock()
        let yes = await lock.confirm("a"), no = await lock.confirm("b"), noPassword = await lock.confirm("c")
        XCTAssertEqual([yes, no, noPassword], [true, false, true], "each act asks by itself; no password, no lock-out")
        XCTAssertFalse(lock.isLocked)
        mac.during = { lock.lock() }
        let late = await lock.confirm("d")
        XCTAssertFalse(late, "a yes from before the Mac locked does nothing after it")
        XCTAssertEqual(mac.asked.suffix(4), ["a", "b", "c", "d"])
    }

    func testNumbersStayHiddenUntilAskedForAndHideAgainAtTheNextLock() async {
        let mac = Mac(); mac.answers = [.ok, .refused, .ok]
        let lock = make(on: true, mac)
        await lock.unlock()
        XCTAssertFalse(lock.showsNumbers, "opening the window is not the yes for numbers")
        await lock.showNumbers()
        XCTAssertFalse(lock.showsNumbers)
        await lock.showNumbers()
        XCTAssertTrue(lock.showsNumbers)
        lock.lock()
        XCTAssertFalse(lock.showsNumbers)
    }

    /// Every call that does one of these acts sits just after its question, and numbers have one door.
    func testEverySensitiveActAsksFirst() throws {
        let acts = ["APIClient.shared.createPairing(", "APIClient.shared.createRemoteConnector(",
                    "APIClient.shared.approveRemoteSignIn(", "APIClient.shared.changeRemotePermissions(", "model.deleteNow(", "model.deleteAll()",
                    "APIClient.shared.deleteBank(", "APIClient.shared.exportBank(", "model.makeHome(", "model.takeOver("]
        var found = Set<String>()
        for file in try ThemeTokenTests.swiftSources() {
            let lines = try String(contentsOf: file, encoding: .utf8).components(separatedBy: "\n")
            for (n, line) in lines.enumerated() {
                XCTAssertFalse(line.contains("revealNumbers(") && !["NumberTokens.swift", "APIClient.swift"]
                    .contains(file.lastPathComponent), "\(file.lastPathComponent):\(n + 1) - use NumberTokens.reveal")
                for act in acts where line.contains(act) {
                    found.insert(act)
                    XCTAssertTrue(lines[max(0, n - 9)...n].contains { $0.contains("AppLock.shared.confirm(") },
                                  "\(file.lastPathComponent):\(n + 1) does \(act) without asking again")
                }
            }
        }
        XCTAssertEqual(found, Set(acts), "an act moved: this list no longer guards it")
    }

    /// The lock is the window's: no watcher, reader, panel, menu-bar or service file may read it.
    func testOnlyTheWindowReadsTheLock() throws {
        let readers = try ThemeTokenTests.swiftSources().filter {
            try String(contentsOf: $0, encoding: .utf8).range(of: #"\b[aA]ppLock\b"#, options: .regularExpression) != nil
        }.map(\.lastPathComponent).sorted()
        XCTAssertEqual(readers, ["AppLock.swift", "AppLockCovers.swift", "AppLockScreen.swift", "CicadaApp.swift",
                                 "ConnectionPermissionsSheet.swift", "ContentView.swift", "Copy+AppLock.swift", "HomeStripView.swift",
                                 "NewConnectorSheet.swift", "NumberTokens.swift", "PairDeviceSheet.swift",
                                 "PrivacyView.swift", "QuoteBlock.swift", "RecentlyDeletedPage.swift",
                                 "SettingsIndex.swift", "SettingsRowID.swift", "ShareSheet.swift", "SignInApprovalPanel.swift"])
    }
}
