import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G32 (owner 2026-12-09): Spotify's Mac app's playback notifications become finished plays, sent only while the
/// switch is on. Synthetic events, placeholder names and ids; never the person's own Spotify.
final class SpotifyPlayTrackerTests: XCTestCase {
    private let t0 = Date(timeIntervalSince1970: 1_800_000_000)
    private let song = "spotify:track:0000000000000000000001"
    private let other = "spotify:track:0000000000000000000002"

    private func ev(_ s: SpotifyPlaybackEvent.State, _ id: String, name: String = "Example Song One",
                    duration: Int = 200_000, position: Double = 0) -> SpotifyPlaybackEvent {
        SpotifyPlaybackEvent(state: s, trackID: id, name: name, artist: "Artist A", album: "Album A",
                             durationMs: duration, positionSeconds: position)
    }

    func testTheNotificationsKeysAreReadAsSpotifySendsThem() {
        let info: [AnyHashable: Any] = ["Player State": "Playing", "Track ID": song, "Name": "Example Song One",
                                        "Artist": "Artist A", "Album": "Album A", "Duration": NSNumber(value: 200_000),
                                        "Playback Position": NSNumber(value: 12.5)]
        let event = SpotifyPlaybackEvent(userInfo: info)
        XCTAssertEqual(event?.state, .playing)
        XCTAssertEqual(event?.durationMs, 200_000)
        XCTAssertEqual(event?.positionSeconds, 12.5)
        XCTAssertNil(SpotifyPlaybackEvent(userInfo: ["Player State": "Buffering"]))
    }

    func testANextTrackEndsThePlayWithItsTimeAndPausesLeftOut() {
        var tracker = SpotifyPlayTracker()
        XCTAssertNil(tracker.handle(ev(.playing, song), at: t0))
        XCTAssertNil(tracker.handle(ev(.paused, song, position: 60), at: t0.addingTimeInterval(60)))
        XCTAssertNil(tracker.handle(ev(.playing, song, position: 60), at: t0.addingTimeInterval(600)))
        let play = tracker.handle(ev(.playing, other, name: "Example Song Two"), at: t0.addingTimeInterval(690))
        XCTAssertEqual(play?.title, "Example Song One")
        XCTAssertEqual(play?.ms, 150_000)
        XCTAssertEqual(play?.kind, "music")
        XCTAssertEqual(play?.uri, song)
        XCTAssertEqual(play?.endedAt, SpotifyPlayTracker.iso(t0.addingTimeInterval(690)))
    }

    func testAPlayIsNeverLongerThanItsTrackASkipIsNotKeptAndAnAdIsNoPlay() {
        var tracker = SpotifyPlayTracker()
        _ = tracker.handle(ev(.playing, song, duration: 100_000), at: t0)
        // The Mac slept mid-song: no pause was ever said. The play is the track's length, not the night.
        XCTAssertEqual(tracker.handle(ev(.stopped, ""), at: t0.addingTimeInterval(8 * 3600))?.ms, 100_000)
        _ = tracker.handle(ev(.playing, song), at: t0)
        XCTAssertNil(tracker.handle(ev(.playing, other), at: t0.addingTimeInterval(2)))   // skipped past
        _ = tracker.handle(ev(.playing, "spotify:ad:0000000000000000000003", name: "An ad"), at: t0.addingTimeInterval(3))
        XCTAssertNil(tracker.handle(ev(.playing, song), at: t0.addingTimeInterval(33)))   // the ad
    }

    func testAnEpisodeIsAPodcastAndALocalFileCarriesNoLink() {
        var tracker = SpotifyPlayTracker()
        _ = tracker.handle(ev(.playing, "spotify:episode:0000000000000000000009", name: "Episode 12"), at: t0)
        XCTAssertEqual(tracker.handle(ev(.stopped, ""), at: t0.addingTimeInterval(120))?.kind, "podcast")
        _ = tracker.handle(ev(.playing, "spotify:local:Artist:Album:Song:180", name: "A local song"), at: t0)
        let local = tracker.handle(ev(.stopped, ""), at: t0.addingTimeInterval(120))
        XCTAssertEqual(local?.kind, "music")
        XCTAssertEqual(local?.uri, "")
    }

    func testTheSameTrackStartingOverIsANewPlayButASeekIsNot() {
        var tracker = SpotifyPlayTracker()
        _ = tracker.handle(ev(.playing, song), at: t0)
        // A seek forward within the song: the same play.
        XCTAssertNil(tracker.handle(ev(.playing, song, position: 120), at: t0.addingTimeInterval(30)))
        // Repeat one: back at the start after playing on.
        let first = tracker.handle(ev(.playing, song, position: 0.5), at: t0.addingTimeInterval(110))
        XCTAssertEqual(first?.ms, 110_000)
        XCTAssertTrue(tracker.isPlaying)
    }
}

final class FakeSpotifyListeningAPI: SpotifyListeningSyncAPI, @unchecked Sendable {
    var posted: [SpotifyListeningPayload] = []
    var fail = false

    func syncSpotifyListening(_ payload: SpotifyListeningPayload) async throws -> SpotifyListeningSyncResult {
        if fail { throw APIError.serverUnreachable }
        posted.append(payload)
        return SpotifyListeningSyncResult(received: payload.plays.count, added: payload.plays.count, days: 3)
    }
}

@MainActor
final class SpotifyListeningWatcherTests: XCTestCase {
    private let song = "spotify:track:0000000000000000000001"

    private func make(_ api: FakeSpotifyListeningAPI, clock: @escaping () -> Date) -> (SpotifyListeningWatcher, UserDefaults) {
        let defaults = TestDefaults.suite("spotify-listening-\(UUID().uuidString)")!
        return (SpotifyListeningWatcher(api: api, defaults: defaults, center: nil, retryInterval: .seconds(3600),
                                        now: clock, bank: { "bank-a" }), defaults)
    }

    func testNothingIsKeptOrSentWhileTheSwitchIsOff() async {
        let api = FakeSpotifyListeningAPI()
        var now = Date(timeIntervalSince1970: 1_800_000_000)
        let (watcher, _) = make(api) { now }
        watcher.receive(SpotifyPlaybackEvent(state: .playing, trackID: song, name: "Example Song One"))
        now += 120
        watcher.receive(SpotifyPlaybackEvent(state: .stopped, trackID: ""))
        await watcher.settle()
        XCTAssertTrue(api.posted.isEmpty)
        XCTAssertTrue(watcher.pending.isEmpty)
    }

    func testAFinishedPlayIsSentAndAFailedOneWaitsOnThisMac() async {
        let api = FakeSpotifyListeningAPI()
        var now = Date(timeIntervalSince1970: 1_800_000_000)
        let (watcher, defaults) = make(api) { now }
        watcher.enable()
        XCTAssertTrue(defaults.bool(forKey: SpotifyListeningWatcher.enabledKey))
        api.fail = true
        watcher.receive(SpotifyPlaybackEvent(state: .playing, trackID: song, name: "Example Song One"))
        now += 120
        watcher.receive(SpotifyPlaybackEvent(state: .stopped, trackID: ""))
        await watcher.settle()
        XCTAssertEqual(watcher.pending.count, 1)
        XCTAssertEqual(watcher.pending.first?.bank, "bank-a")
        XCTAssertNotNil(watcher.failure)
        api.fail = false
        watcher.flush()
        await watcher.settle()
        XCTAssertEqual(api.posted.first?.plays.first?.title, "Example Song One")
        XCTAssertTrue(watcher.pending.isEmpty)
        XCTAssertNil(watcher.failure)
        XCTAssertEqual(watcher.days, 3)
    }

    func testTurningItOffDropsThePlayUnderWayAndQuittingKeepsIt() async {
        let api = FakeSpotifyListeningAPI()
        var now = Date(timeIntervalSince1970: 1_800_000_000)
        let (watcher, _) = make(api) { now }
        watcher.enable()
        watcher.receive(SpotifyPlaybackEvent(state: .playing, trackID: song, name: "Example Song One"))
        now += 60
        watcher.disable()
        watcher.enable()
        now += 60
        watcher.receive(SpotifyPlaybackEvent(state: .stopped, trackID: ""))
        await watcher.settle()
        XCTAssertTrue(api.posted.isEmpty)
        api.fail = true
        watcher.receive(SpotifyPlaybackEvent(state: .playing, trackID: song, name: "Example Song One"))
        now += 60
        watcher.appWillTerminate()
        XCTAssertEqual(watcher.pending.map(\.play.ms), [60_000])
    }

    func testTheLineSaysAFailureFirstThenTheDays() {
        XCTAssertNil(SpotifyWays.line(enabled: false, failure: nil, days: 4))
        XCTAssertEqual(SpotifyWays.line(enabled: true, failure: nil, days: 4)?.text, "4 days of listening in memory")
        XCTAssertEqual(SpotifyWays.line(enabled: true, failure: "x", days: 4)?.isAttention, true)
    }
}
