import Foundation

/// One finished play in Spotify's Mac app, as `POST /sources/spotify/listening/sync` takes it.
struct SpotifyPlay: Codable, Equatable, Sendable {
    /// When the play ended, ISO 8601 with its offset (the backend refuses a time with none).
    let endedAt: String
    let title: String
    let by: String
    let album: String
    /// `music` or `podcast`, the listening days' own kinds.
    let kind: String
    /// How long it actually played, pauses left out.
    let ms: Int
    /// `spotify:track:<id>` or `spotify:episode:<id>`; empty for anything else (a local file).
    let uri: String
}

struct SpotifyListeningPayload: Codable, Equatable, Sendable {
    let plays: [SpotifyPlay]
}

/// `POST /sources/spotify/listening/sync`'s answer.
struct SpotifyListeningSyncResult: Codable, Equatable, Sendable {
    var received = 0
    var kept = 0
    var ignored = 0
    var added = 0
    var days = 0
    var daysCreated = 0
    var daysUpdated = 0
    var daysUnchanged = 0
    var bank = ""
}

/// What Spotify's Mac app says on every change of what plays: its `com.spotify.client.PlaybackStateChanged`
/// distributed notification, keys as Spotify 1.3 sends them (`Player State`, `Track ID`, `Name`, `Artist`, `Album`,
/// `Duration` in milliseconds, `Playback Position` in seconds).
struct SpotifyPlaybackEvent: Equatable, Sendable {
    enum State: String, Sendable { case playing = "Playing", paused = "Paused", stopped = "Stopped" }

    let state: State
    let trackID: String
    let name: String
    let artist: String
    let album: String
    let durationMs: Int
    let positionSeconds: Double

    static let notification = Notification.Name("com.spotify.client.PlaybackStateChanged")

    /// `nil` for a notification that does not say a state Cicada knows.
    init?(userInfo: [AnyHashable: Any]) {
        guard let raw = userInfo["Player State"] as? String, let state = State(rawValue: raw) else { return nil }
        self.init(state: state, trackID: userInfo["Track ID"] as? String ?? "", name: userInfo["Name"] as? String ?? "",
                  artist: userInfo["Artist"] as? String ?? "", album: userInfo["Album"] as? String ?? "",
                  durationMs: (userInfo["Duration"] as? NSNumber)?.intValue ?? 0,
                  positionSeconds: (userInfo["Playback Position"] as? NSNumber)?.doubleValue ?? 0)
    }

    init(state: State, trackID: String, name: String = "", artist: String = "", album: String = "", durationMs: Int = 0,
         positionSeconds: Double = 0) {
        self.state = state
        self.trackID = trackID
        self.name = name
        self.artist = artist
        self.album = album
        self.durationMs = durationMs
        self.positionSeconds = positionSeconds
    }
}

/// Turns Spotify's playback notifications into finished plays. Pure: the clock is passed in.
///
/// A play starts when a track starts playing and ends when another track starts, the player stops, or the same track
/// starts over (a repeat); its length is the time it was playing, pauses left out, never more than the track itself
/// (a Mac that slept mid-song never reports the pause). An ad is never a play, and a play under `minimumMs` (a skip
/// past) is not kept. What Spotify reports is never sent anywhere until the person turned the switch on: the watcher
/// owns that; this only counts.
struct SpotifyPlayTracker {
    static let minimumMs = 5_000

    private struct Current {
        let event: SpotifyPlaybackEvent
        var playedMs: Double
        var resumedAt: Date?
        var lastPosition: Double
    }

    private var current: Current?

    var isPlaying: Bool { current?.resumedAt != nil }

    /// One notification; returns the play it finished, if any.
    mutating func handle(_ event: SpotifyPlaybackEvent, at now: Date) -> SpotifyPlay? {
        switch event.state {
        case .stopped:
            return finish(at: now)
        case .paused:
            guard var cur = current, cur.event.trackID == event.trackID else { return finish(at: now) }
            cur.playedMs += Self.elapsedMs(since: cur.resumedAt, now: now)
            cur.resumedAt = nil
            cur.lastPosition = event.positionSeconds
            current = cur
            return nil
        case .playing:
            if var cur = current, cur.event.trackID == event.trackID {
                // Back at the start after having played on: the same track again (repeat one), a new play.
                let expected = cur.lastPosition + Self.elapsedMs(since: cur.resumedAt, now: now) / 1000
                if event.positionSeconds < 3, expected > 10 {
                    let done = finish(at: now)
                    start(event, at: now)
                    return done
                }
                cur.playedMs += Self.elapsedMs(since: cur.resumedAt, now: now)
                cur.resumedAt = now
                cur.lastPosition = event.positionSeconds
                current = cur
                return nil
            }
            let done = finish(at: now)
            start(event, at: now)
            return done
        }
    }

    /// The app is quitting, or the person turned the switch off: the play so far, if it counts.
    mutating func finish(at now: Date) -> SpotifyPlay? {
        guard let cur = current else { return nil }
        current = nil
        var ms = cur.playedMs + Self.elapsedMs(since: cur.resumedAt, now: now)
        if cur.event.durationMs > 0 { ms = min(ms, Double(cur.event.durationMs)) }
        guard Int(ms) >= Self.minimumMs, let kind = Self.kind(of: cur.event.trackID) else { return nil }
        let title = cur.event.name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !title.isEmpty else { return nil }
        let uri = cur.event.trackID.hasPrefix("spotify:track:") || cur.event.trackID.hasPrefix("spotify:episode:")
            ? cur.event.trackID : ""
        return SpotifyPlay(endedAt: Self.iso(now), title: title, by: cur.event.artist, album: cur.event.album,
                           kind: kind, ms: Int(ms), uri: uri)
    }

    private mutating func start(_ event: SpotifyPlaybackEvent, at now: Date) {
        guard Self.kind(of: event.trackID) != nil else { current = nil; return }
        current = Current(event: event, playedMs: 0, resumedAt: now, lastPosition: event.positionSeconds)
    }

    /// `music` for a track or a local file, `podcast` for an episode; `nil` for an ad or anything unknown.
    static func kind(of trackID: String) -> String? {
        if trackID.hasPrefix("spotify:episode:") { return "podcast" }
        if trackID.hasPrefix("spotify:track:") || trackID.hasPrefix("spotify:local:") { return "music" }
        return nil
    }

    private static func elapsedMs(since: Date?, now: Date) -> Double {
        guard let since else { return 0 }
        return max(0, now.timeIntervalSince(since) * 1000)
    }

    static func iso(_ date: Date) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f.string(from: date)
    }
}
