import XCTest
@testable import CicadaApp

/// G129 slice 1 — the watch that makes a bookmark reach the queue without a
/// button. The policy half is pure; the watcher half is exercised against a
/// real temp directory, because the behaviour worth proving is what happens
/// when a file is *replaced* underneath the watch, which no amount of mocking
/// would tell us.
final class BrowserWatchPolicyTests: XCTestCase {
    private let a = BrowserFileSignature(size: 100, modified: 1_000)

    func testANeverSyncedBrowserSyncsEvenIfItsFileIsOld() {
        XCTAssertTrue(
            BrowserWatchPolicy.shouldSync(current: a, lastSynced: nil),
            "the case that finally reads a browser the product listed and never opened"
        )
    }

    func testAnUnchangedFileDoesNotSync() {
        XCTAssertFalse(BrowserWatchPolicy.shouldSync(current: a, lastSynced: a))
    }

    func testAChangeInEitherHalfOfTheSignatureSyncs() {
        XCTAssertTrue(BrowserWatchPolicy.shouldSync(
            current: BrowserFileSignature(size: 101, modified: 1_000), lastSynced: a))
        XCTAssertTrue(BrowserWatchPolicy.shouldSync(
            current: BrowserFileSignature(size: 100, modified: 1_001), lastSynced: a),
            "a bookmark can be added and another removed in the same edit, leaving the size alone")
    }

    func testAMissingFileIsNeverASync() {
        XCTAssertFalse(BrowserWatchPolicy.shouldSync(current: nil, lastSynced: a),
                       "an uninstalled browser is not a sync and not an error")
    }

    /// The light's precedence, stated as the questions it answers in order.
    func testStatePrecedence() {
        func state(exists: Bool = true, enabled: Bool = true, blocked: Bool = false, syncing: Bool = false,
                   armed: Bool = true, upToDate: Bool = true, failed: Bool = false) -> BrowserWatchState {
            BrowserWatchPolicy.state(fileExists: exists, enabled: enabled, blocked: blocked, syncing: syncing,
                                     armed: armed, upToDate: upToDate, lastSyncFailed: failed)
        }
        XCTAssertEqual(state(), .watching)
        XCTAssertEqual(state(blocked: true, syncing: true), .syncing, "what is happening now wins")
        XCTAssertEqual(state(blocked: true, failed: true), .blocked,
                       "a permission problem outranks a failure — it is the one with a fix")
        XCTAssertEqual(state(exists: false), .absent)
        XCTAssertEqual(state(exists: false, blocked: true), .blocked,
                       "an unreadable file may not be reported as an absent one")
        XCTAssertEqual(state(failed: true), .failed)
        XCTAssertEqual(state(upToDate: false), .stale)
        XCTAssertEqual(state(armed: false), .stale, "no watch means we cannot claim to be watching")
    }

    /// Watching iCloud tabs would turn "what I have open" into a capture
    /// stream. A bookmark is an intentional act; an open tab is not.
    func testOnlyBookmarksAreWatched() {
        let watched = BrowserWatchPolicy.watched.map(\.channel)
        XCTAssertEqual(watched, ["chrome-bookmarks", "safari-bookmarks", "brave-bookmarks", "vivaldi-bookmarks",
                                 "comet-bookmarks", "dia-bookmarks"])
        XCTAssertFalse(BrowserWatcher.isWatched("safari-tabs"))
        XCTAssertFalse(BrowserWatcher.isWatched("notes"))
        XCTAssertTrue(BrowserWatcher.isWatched("chrome-bookmarks"))
    }

    /// Track I T1 (design §4.3, F1) — first launch used to read Chrome before
    /// anyone was asked. A browser nobody turned on is never read, however old
    /// or new its file is.
    func testNothingSyncsBeforeTheChannelIsTurnedOn() {
        XCTAssertFalse(BrowserWatchPolicy.shouldSync(current: a, lastSynced: nil, enabled: false),
                       "F1: the never-synced case must not read without consent")
        XCTAssertTrue(BrowserWatchPolicy.shouldSync(current: a, lastSynced: nil, enabled: true))
        XCTAssertFalse(BrowserWatchPolicy.shouldSync(current: nil, lastSynced: nil, enabled: true),
                       "a missing file is still never a sync")
    }

    /// R-IA2 — an install that already synced a browser keeps it; an explicit
    /// off outranks that migration.
    func testAStoredSignatureCountsAsOnAndAnExplicitOffWins() {
        XCTAssertTrue(BrowserWatchPolicy.isEnabled(flag: nil, hasSignature: true))
        XCTAssertFalse(BrowserWatchPolicy.isEnabled(flag: nil, hasSignature: false))
        XCTAssertTrue(BrowserWatchPolicy.isEnabled(flag: true, hasSignature: false))
        XCTAssertFalse(BrowserWatchPolicy.isEnabled(flag: false, hasSignature: true))
        XCTAssertEqual(BrowserWatchPolicy.enabledKey("chrome-bookmarks"),
                       "cicada.browserWatch.enabled.chrome-bookmarks")
    }

    /// R-IA3 — present but not turned on reads Off, never Behind.
    func testAPresentBrowserNobodyTurnedOnReadsOff() {
        func state(exists: Bool = true, enabled: Bool, syncing: Bool = false) -> BrowserWatchState {
            BrowserWatchPolicy.state(fileExists: exists, enabled: enabled, blocked: false, syncing: syncing,
                                     armed: true, upToDate: false, lastSyncFailed: false)
        }
        XCTAssertEqual(state(enabled: false), .off)
        XCTAssertEqual(state(exists: false, enabled: false), .absent, "an absent browser is absent, on or off")
        XCTAssertEqual(state(enabled: false, syncing: true), .syncing, "what is happening now wins")
        XCTAssertEqual(state(enabled: true), .stale)
        XCTAssertTrue(BrowserWatchState.off.isHealthy, "not turned on is not a fault")
    }

    func testEveryLightStateHasItsOwnTitle() {
        let titles = BrowserWatchState.allCases.map(BrowserStatusLight.title(for:))
        XCTAssertEqual(Set(titles).count, titles.count)
    }
}

@MainActor
final class BrowserWatcherTests: XCTestCase {
    private var dir: URL!
    private var defaults: UserDefaults!
    /// Held for the test's lifetime on purpose: a watcher whose store has been
    /// deallocated is exactly the bug these tests caught.
    private var store: Store!
    private let suite = "cicada.browserwatch.tests"

    override func setUp() async throws {
        dir = URL(fileURLWithPath: NSTemporaryDirectory())
            .appendingPathComponent("cicada-watch-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defaults = TestDefaults.suite(suite)
        defaults.removePersistentDomain(forName: TestDefaults.path(suite))
        store = Store.withActiveMemory()
    }

    override func tearDown() async throws {
        defaults.removePersistentDomain(forName: TestDefaults.path(suite))
        try? FileManager.default.removeItem(at: dir)
    }

    private var bookmarks: URL { dir.appendingPathComponent("Bookmarks") }

    /// Exactly how Chrome saves: write a sibling temp file, then rename it over
    /// the target. The old inode is unlinked and never written again.
    private func atomicallyReplace(with contents: String) throws {
        let tmp = dir.appendingPathComponent("Bookmarks.tmp")
        try contents.write(to: tmp, atomically: false, encoding: .utf8)
        _ = try FileManager.default.replaceItemAt(bookmarks, withItemAt: tmp)
    }

    private func makeWatcher(_ onSync: @escaping @MainActor (String) -> Void) -> BrowserWatcher {
        BrowserWatcher(
            defaults: defaults,
            channels: [("chrome-bookmarks", .chromeBookmarks)],
            paths: { [dir] _ in [dir!.appendingPathComponent("Bookmarks")] },
            debounce: .milliseconds(60),
            minimumInterval: .milliseconds(1),
            performSync: { channel, _ in onSync(channel); return "ok" }
        )
    }

    private func turnOn() { defaults.set(true, forKey: BrowserWatchPolicy.enabledKey("chrome-bookmarks")) }

    /// sync_watch (9 Dec, #1318) — fseventsd backlogged: a save made with no event is read on the next beat; a rescan
    /// event on the folder (MustScanSubDirs names the folder, never the file) catches up too; a beat or a rescan with
    /// the file unmoved syncs nothing. A fake stream and a fake pulse: no real FSEvents, no clock.
    func testABeatAndARescanCatchUpASaveNoEventReportedAndNothingTwice() async throws {
        turnOn()
        try atomicallyReplace(with: "{\"one\": 1}")
        var synced: [String] = []
        var handler: (@MainActor (Bool) -> Void)?
        let pulse = CatchUpPulse()
        let watcher = BrowserWatcher(
            defaults: defaults,
            channels: [("chrome-bookmarks", .chromeBookmarks)],
            paths: { [dir] _ in [dir!.appendingPathComponent("Bookmarks")] },
            debounce: .milliseconds(10), minimumInterval: .milliseconds(1),
            performSync: { channel, _ in synced.append(channel); return "ok" },
            pulse: pulse,
            makeEvents: { _, _, onEvent in handler = onEvent; return nil })
        watcher.start(store: store)
        try await eventually("the launch catch-up") { synced.count == 1 }
        XCTAssertNotNil(handler, "the stream was asked for")

        await watcher.catchUp()
        XCTAssertEqual(synced.count, 1, "a beat with nothing moved syncs nothing")

        try atomicallyReplace(with: "{\"two\": 2}")   // no event: FSEvents said nothing
        pulse.fire(.wake)
        try await eventually("the beat reads the save") { synced.count == 2 }

        try atomicallyReplace(with: "{\"three\": 33}")
        handler?(true)   // a MustScanSubDirs on the folder, as `BrowserFileEvents.match` now passes it
        try await eventually("the rescan reads the next save") { synced.count == 3 }
        await watcher.catchUp()
        XCTAssertEqual(synced.count, 3, "and nothing twice")
        watcher.stop()
        XCTAssertEqual(pulse.listenerCount, 0, "stop leaves the pulse")
    }

    /// Waits for a condition rather than sleeping a fixed time, so the test is
    /// neither flaky nor slower than it has to be.
    private func eventually(
        _ description: String, timeout: Duration = .seconds(5), _ condition: @MainActor () -> Bool
    ) async throws {
        let deadline = ContinuousClock.now + timeout
        while ContinuousClock.now < deadline {
            if condition() { return }
            try await Task.sleep(for: .milliseconds(25))
        }
        XCTFail("timed out waiting for: \(description)")
    }

    /// The regression that matters. A watch opened on the *file* dies with the
    /// first atomic replace — it fires once and then never again, which reads
    /// as "works in testing, broken in life". This asserts the second and third
    /// saves are still seen.
    func testTheWatchSurvivesRepeatedAtomicReplaces() async throws {
        turnOn()
        try atomicallyReplace(with: "{\"one\": 1}")
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await eventually("the initial catch-up sync") { !synced.isEmpty }

        for i in 2...3 {
            let before = synced.count
            // A distinct size each time, so a signature check cannot skip it.
            try atomicallyReplace(with: String(repeating: "x", count: i * 10))
            try await eventually("sync \(i) after an atomic replace") { synced.count > before }
        }

        XCTAssertGreaterThanOrEqual(synced.count, 3, "each replace must be noticed, not just the first")
        XCTAssertTrue(synced.allSatisfy { $0 == "chrome-bookmarks" })
        watcher.stop()
    }

    /// A browser that has never been synced is read on launch, even though
    /// nothing changed while the app was running — once it is turned on
    /// (Track I T1). This is the case the owner's own machine was in: Chrome
    /// listed, never once read.
    func testCatchUpSyncsATurnedOnBrowserThatWasNeverSynced() async throws {
        turnOn()
        try atomicallyReplace(with: "{}")
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await eventually("the catch-up sync") { !synced.isEmpty }
        XCTAssertEqual(synced, ["chrome-bookmarks"])
        watcher.stop()
    }

    /// The signature is only recorded after a sync succeeds, so a relaunch does
    /// not re-read a file nothing has touched — and the light says `watching`.
    func testASecondLaunchDoesNotResyncAnUnchangedFile() async throws {
        turnOn()
        try atomicallyReplace(with: "{}")
        var first: [String] = []
        let watcher = makeWatcher { first.append($0) }
        watcher.start(store: store)
        try await eventually("the first launch's sync") { !first.isEmpty }
        try await eventually("the light to settle") { watcher.state(for: "chrome-bookmarks") == .watching }
        watcher.stop()

        var second: [String] = []
        let relaunched = makeWatcher { second.append($0) }
        relaunched.start(store: store)
        try await Task.sleep(for: .milliseconds(400))
        XCTAssertTrue(second.isEmpty, "an unchanged file must not be re-read on every launch")
        XCTAssertEqual(relaunched.state(for: "chrome-bookmarks"), .watching)
        relaunched.stop()
    }

    /// 2026-11-03 (live): a launch whose browser file has not moved since the last sync reads nothing — correctly —
    /// and the watcher now says when the browser itself last changed that file, so the page can say "up to date
    /// with a file last changed five days ago" instead of a bare, healthy-looking "Last synced 5 days ago".
    func testTheWatcherReportsWhenTheBrowserLastChangedItsFile() async throws {
        turnOn()
        try atomicallyReplace(with: "{}")
        let fiveDaysAgo = Date().addingTimeInterval(-5 * 86_400)
        try FileManager.default.setAttributes([.modificationDate: fiveDaysAgo], ofItemAtPath: bookmarks.path)
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await eventually("the catch-up sync") { watcher.state(for: "chrome-bookmarks") == .watching }
        watcher.stop()

        var second: [String] = []
        let relaunched = makeWatcher { second.append($0) }
        relaunched.start(store: store)
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertTrue(second.isEmpty, "the file has not moved since the last sync: nothing to read")
        let changed = try XCTUnwrap(relaunched.browserChanged(for: "chrome-bookmarks"))
        XCTAssertEqual(changed.timeIntervalSince1970, fiveDaysAgo.timeIntervalSince1970, accuracy: 1)
        XCTAssertNil(relaunched.browserChanged(for: "safari-bookmarks"), "not a channel this watcher reads")
        relaunched.stop()
    }

    /// A browser that is not installed is reported as absent, not as broken,
    /// and never syncs.
    func testAnAbsentBrowserIsNotAnError() async throws {
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertEqual(watcher.state(for: "chrome-bookmarks"), .absent)
        XCTAssertTrue(synced.isEmpty)
        XCTAssertTrue(BrowserWatchState.absent.isHealthy, "a browser you don't use is not a fault")
        watcher.stop()
    }

    /// Task 3 review, round 1: a file the app may not open (Full Disk Access missing) stats as absent, so the light
    /// asks an open instead — blocked, with the fix's error, and not sticky: once access is back, Try again (a Sync
    /// now) reads it and the light moves on.
    func testARefusedFileReadsBlockedNotAbsentAndRecoversOnTryAgain() async throws {
        try atomicallyReplace(with: "{}")
        try FileManager.default.setAttributes([.posixPermissions: 0o000], ofItemAtPath: dir.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path) }
        turnOn()   // final review, finding 4: only a browser the person chose is probed
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await Task.sleep(for: .milliseconds(200))
        XCTAssertEqual(watcher.state(for: "chrome-bookmarks"), .blocked)
        guard case .notReadable? = watcher.error(for: "chrome-bookmarks") else {
            return XCTFail("a blocked row needs the Full Disk Access error for its hint")
        }
        XCTAssertTrue(synced.isEmpty, "the probe reads nothing")

        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path)
        _ = try await watcher.syncNow("chrome-bookmarks")
        XCTAssertEqual(synced, ["chrome-bookmarks"])
        XCTAssertNil(watcher.error(for: "chrome-bookmarks"))
        XCTAssertNotEqual(watcher.state(for: "chrome-bookmarks"), .blocked)
        watcher.stop()
    }

    /// Final review, finding 4 (R-IA3): a refused file nobody turned on is never "Needs Full Disk Access" with a hint
    /// and a Try again for something never tried.
    func testARefusedFileNobodyTurnedOnIsOffNotBlocked() async throws {
        try atomicallyReplace(with: "{}")
        try FileManager.default.setAttributes([.posixPermissions: 0o000], ofItemAtPath: dir.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path) }
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await Task.sleep(for: .milliseconds(200))
        // Not opened, so it reads as not found — the round-1 path, whose row offers Turn on with "Nothing from … yet".
        XCTAssertNotEqual(watcher.state(for: "chrome-bookmarks"), .blocked)
        XCTAssertEqual(watcher.state(for: "chrome-bookmarks"), .absent)
        XCTAssertNil(watcher.error(for: "chrome-bookmarks"))
        XCTAssertTrue(synced.isEmpty)
        watcher.stop()
    }

    func testTheOpenProbeTellsPresentBlockedAndAbsentApart() throws {
        XCTAssertEqual(BrowserFileAccess.probe([dir.appendingPathComponent("nope")]), .absent)
        try atomicallyReplace(with: "{}")
        XCTAssertEqual(BrowserFileAccess.probe([dir.appendingPathComponent("nope"), bookmarks]), .present)
        try FileManager.default.setAttributes([.posixPermissions: 0o000], ofItemAtPath: dir.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path) }
        XCTAssertEqual(BrowserFileAccess.probe([bookmarks]), .blocked(bookmarks.path))
    }

    /// F1, end to end: the file exists, nobody turned the browser on, the app
    /// launches and the file changes — nothing is read, and the light says Off.
    func testFirstLaunchReadsNoBrowserBeforeConsent() async throws {
        try atomicallyReplace(with: "{}")
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertTrue(synced.isEmpty, "catch-up read a browser nobody turned on")
        XCTAssertEqual(watcher.state(for: "chrome-bookmarks"), .off)

        try atomicallyReplace(with: String(repeating: "x", count: 40))
        try await Task.sleep(for: .milliseconds(400))
        XCTAssertTrue(synced.isEmpty, "the file-change path is gated too")
        watcher.stop()
    }

    /// A Sync now is the consent: it turns the browser on, syncs ONCE through
    /// the watcher (so the signature is recorded), and the watch is live after.
    func testSyncNowTurnsTheBrowserOnSyncsOnceAndKeepsWatching() async throws {
        try atomicallyReplace(with: "{}")
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        let line = try await watcher.syncNow("chrome-bookmarks")
        XCTAssertEqual(line, "ok")
        XCTAssertEqual(synced, ["chrome-bookmarks"])
        XCTAssertEqual(defaults.object(forKey: BrowserWatchPolicy.enabledKey("chrome-bookmarks")) as? Bool, true)
        try await eventually("the light to settle") { watcher.state(for: "chrome-bookmarks") == .watching }

        try atomicallyReplace(with: String(repeating: "y", count: 50))
        try await eventually("the watch to pick up the next save") { synced.count == 2 }
        watcher.stop()
    }

    /// R-OB8 — an untick on the Import page: the watch stops reading this browser, what came in stays, and the next
    /// Turn on reads again.
    func testDisableStopsTheWatchAndATurnOnReadsAgain() async throws {
        try atomicallyReplace(with: "{}")
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        _ = try await watcher.syncNow("chrome-bookmarks")
        watcher.disable("chrome-bookmarks")
        XCTAssertFalse(watcher.isEnabled("chrome-bookmarks"))
        XCTAssertEqual(watcher.state(for: "chrome-bookmarks"), .off)
        try atomicallyReplace(with: String(repeating: "q", count: 40))
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertEqual(synced, ["chrome-bookmarks"], "off means off")
        _ = try await watcher.syncNow("chrome-bookmarks")
        XCTAssertEqual(synced.count, 2)
        watcher.stop()
    }

    /// R-IA2's migration: an install that synced before the gate existed has a
    /// signature and no flag, and keeps syncing.
    func testAnInstallThatSyncedBeforeTheGateKeepsWatching() async throws {
        try atomicallyReplace(with: "{}")
        turnOn()
        var first: [String] = []
        let watcher = makeWatcher { first.append($0) }
        watcher.start(store: store)
        try await eventually("the first sync") { !first.isEmpty }
        watcher.stop()
        defaults.removeObject(forKey: BrowserWatchPolicy.enabledKey("chrome-bookmarks"))

        var second: [String] = []
        let relaunched = makeWatcher { second.append($0) }
        relaunched.start(store: store)
        try atomicallyReplace(with: String(repeating: "z", count: 60))
        try await eventually("a signature alone keeps the watch on") { !second.isEmpty }
        relaunched.stop()
    }

    /// The `+` panel's all-folders import calls `enable`, which catches up.
    func testEnableCatchesUp() async throws {
        try atomicallyReplace(with: "{}")
        var synced: [String] = []
        let watcher = makeWatcher { synced.append($0) }
        watcher.start(store: store)
        try await Task.sleep(for: .milliseconds(150))
        XCTAssertTrue(synced.isEmpty)
        watcher.enable("chrome-bookmarks")
        try await eventually("enable's catch-up") { synced == ["chrome-bookmarks"] }
        watcher.stop()
    }

    /// R-SR11 — × stops the run: no failure light, no error, and no signature, so the next save reads it again.
    func testCancelStopsTheRunWithoutAFailureAndWithoutRecordingTheFile() async throws {
        try atomicallyReplace(with: "{}")
        let activity = SyncActivity()
        let watcher = BrowserWatcher(
            defaults: defaults, channels: [("chrome-bookmarks", .chromeBookmarks)],
            paths: { [dir] _ in [dir!.appendingPathComponent("Bookmarks")] },
            debounce: .milliseconds(60), minimumInterval: .milliseconds(1), activity: activity,
            performSync: { _, _ in try await Task.sleep(for: .seconds(30)); return "never" },
            // No real FSEvents: the write above could be reported during the run and start another one.
            makeEvents: { _, _, _ in nil })
        watcher.start(store: store)
        let running = Task { try await watcher.syncNow("chrome-bookmarks") }
        try await eventually("the run to register") { activity.run(for: "chrome-bookmarks")?.cancellable == true }
        activity.cancel("chrome-bookmarks")
        do { _ = try await running.value; XCTFail("a cancelled sync must not report a line") }
        catch { XCTAssertTrue(SyncCancellation.isCancellation(error), "\(error)") }
        XCTAssertNil(activity.run(for: "chrome-bookmarks"))
        XCTAssertNotEqual(watcher.state(for: "chrome-bookmarks"), .failed)
        XCTAssertNil(watcher.error(for: "chrome-bookmarks"))
        XCTAssertNil(defaults.data(forKey: BrowserWatcher.signatureKey("chrome-bookmarks", bank: "default")),
                     "no signature: the next change re-reads")
        watcher.stop()
    }

    /// R-SR11 — a save seen while the run was going is dropped by ×, not started the moment the run stops; a save
    /// made after × is read as usual. A fake stream: no real FSEvents.
    func testCancelDropsTheFollowUpASaveDuringTheRunOwed() async throws {
        try atomicallyReplace(with: "{}")
        let activity = SyncActivity()
        var runs = 0
        var owed = false
        var handler: (@MainActor (Bool) -> Void)?
        let watcher = BrowserWatcher(
            defaults: defaults, channels: [("chrome-bookmarks", .chromeBookmarks)],
            paths: { [dir] _ in [dir!.appendingPathComponent("Bookmarks")] },
            debounce: .milliseconds(10), minimumInterval: .milliseconds(1), activity: activity,
            performSync: { _, _ in runs += 1; try await Task.sleep(for: .seconds(30)); return "never" },
            peek: { _ in owed = true },
            makeEvents: { _, _, onEvent in handler = onEvent; return nil })
        watcher.start(store: store)
        let running = Task { try await watcher.syncNow("chrome-bookmarks") }
        try await eventually("the run to start") { runs == 1 }
        try atomicallyReplace(with: "{\"one\": 1}")
        handler?(false)
        try await eventually("the save to wait behind the run") { owed }
        watcher.cancel("chrome-bookmarks")
        _ = try? await running.value
        try await Task.sleep(for: .milliseconds(150))
        XCTAssertEqual(runs, 1, "the stopped run does not start again")
        XCTAssertNil(activity.run(for: "chrome-bookmarks"))

        try atomicallyReplace(with: "{\"two\": 22}")
        handler?(false)
        try await eventually("a save after × is read") { runs == 2 }
        watcher.cancel("chrome-bookmarks")
        watcher.stop()
    }
}

extension Store {
    /// A Store whose roster names its active memory, as the app's is once `hydrate()` has read it. The bookmark watch
    /// reads nothing before then (2026-11-03, `BrowserWatcher.catchUp`), so a test of what it reads starts here.
    @MainActor
    static func withActiveMemory(_ name: String = "default") -> Store {
        let store = Store()
        store.banks.value = BanksResponse(banks: [MemoryBank(name: name, active: true, entityCount: 0, episodeCount: 0,
                                                             createdAt: "2026-10-01", description: nil)],
                                          active: name)
        store.bank = name
        return store
    }
}
