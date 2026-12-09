import AppKit
import Foundation
import Observation
import CicadaUI

protocol SpotifyListeningSyncAPI: Sendable {
    func syncSpotifyListening(_ payload: SpotifyListeningPayload) async throws -> SpotifyListeningSyncResult
}

extension APIClient: SpotifyListeningSyncAPI {}

/// G32 (owner 2026-12-09, "make Spotify work properly"): what the person listens to in Spotify's Mac app, as it plays.
///
/// **What it reads.** Only Spotify's own `com.spotify.client.PlaybackStateChanged` notification, which Spotify's Mac
/// app posts to every app on this Mac whenever what plays changes: no permission, no sign-in, no network, no Spotify
/// API. `SpotifyPlayTracker` turns it into finished plays (name, artist, album, how long it played, the track's URI).
/// **Its own switch.** `cicada.spotifyListening.enabled`, off until the person turns it on; nothing is listened to
/// before, and turning it off stops at once (the play under way is dropped; the days already in memory stay).
/// **Where it goes.** Each finished play is posted to `POST /sources/spotify/listening/sync`, which keeps it in the
/// listening day the Spotify download also writes, so a play the download brings later is the same play. A play is
/// bound to the memory on screen when it ended (G183(d)); one the backend did not take waits on this Mac
/// (`pendingKey`, at most `maxPending`) and is sent again on the next play, every `retryInterval`, and on launch.
@MainActor
@Observable
final class SpotifyListeningWatcher {
    nonisolated static let channel = "spotify-listening"
    nonisolated static let enabledKey = "cicada.spotifyListening.enabled"
    nonisolated static var pendingKey: String { ServerConnection.current.scoped("cicada.spotifyListening.pending") }
    nonisolated static let maxPending = 2_000
    nonisolated static let batch = 500

    private(set) var enabled: Bool
    /// The last post's failure in words, nil once one goes through.
    private(set) var failure: String?
    /// How many listening days memory holds, from the backend's last answer.
    private(set) var days: Int?

    struct Pending: Codable, Equatable { let bank: String; let play: SpotifyPlay }

    @ObservationIgnored private var tracker = SpotifyPlayTracker()
    @ObservationIgnored private let api: any SpotifyListeningSyncAPI
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let bank: @MainActor () -> String
    @ObservationIgnored private let now: () -> Date
    @ObservationIgnored private let retryInterval: Duration
    @ObservationIgnored private let center: DistributedNotificationCenter?
    @ObservationIgnored private var observers: [NSObjectProtocol] = []
    @ObservationIgnored private var retry: Task<Void, Never>?
    @ObservationIgnored private var flushing: Task<Void, Never>?

    init(api: any SpotifyListeningSyncAPI = APIClient.shared, defaults: UserDefaults = .standard,
         center: DistributedNotificationCenter? = .default(), retryInterval: Duration = .seconds(300),
         now: @escaping () -> Date = Date.init, bank: @escaping @MainActor () -> String = { "default" }) {
        self.api = api
        self.defaults = defaults
        self.center = center
        self.retryInterval = retryInterval
        self.now = now
        self.bank = bank
        self.enabled = defaults.bool(forKey: Self.enabledKey)
    }

    /// On launch: listen, and send what waited, only if the person turned it on.
    func start() {
        guard enabled else { return }
        observe()
        flush()
    }

    /// The switch, on: from the next change of what plays.
    func enable() {
        defaults.set(true, forKey: Self.enabledKey)
        enabled = true
        observe()
        flush()
    }

    /// The switch, off: stops listening at once and drops the play under way. Deletes nothing in memory; plays that
    /// already ended while it was on are still sent.
    func disable() {
        defaults.set(false, forKey: Self.enabledKey)
        enabled = false
        stopObserving()
        tracker = SpotifyPlayTracker()
    }

    /// One notification from Spotify (the observer's, and tests').
    func receive(_ event: SpotifyPlaybackEvent) {
        guard enabled, let play = tracker.handle(event, at: now()) else { return }
        enqueue(play)
        flush()
    }

    /// The app is quitting: keep the play under way so far, to be sent on the next launch.
    func appWillTerminate() {
        guard enabled, let play = tracker.finish(at: now()) else { return }
        enqueue(play)
    }

    var pending: [Pending] {
        guard let data = defaults.data(forKey: Self.pendingKey),
              let rows = try? JSONDecoder().decode([Pending].self, from: data) else { return [] }
        return rows
    }

    private func setPending(_ rows: [Pending]) {
        if rows.isEmpty { defaults.removeObject(forKey: Self.pendingKey); return }
        defaults.set(try? JSONEncoder().encode(Array(rows.suffix(Self.maxPending))), forKey: Self.pendingKey)
    }

    private func enqueue(_ play: SpotifyPlay) {
        setPending(pending + [Pending(bank: bank(), play: play)])
    }

    /// Sends what waits, a memory at a time. One flush at a time; a later play joins the next.
    func flush() {
        guard flushing == nil, !pending.isEmpty else { return }
        flushing = Task { @MainActor [weak self] in
            await self?.send()
            self?.flushing = nil
        }
    }

    /// Waits for the flush under way (tests).
    func settle() async { await flushing?.value }

    private func send() async {
        while let first = pending.first {
            let bank = first.bank
            let rows = Array(pending.filter { $0.bank == bank }.prefix(Self.batch))
            do {
                let result = try await BankScope.bound(to: bank) {
                    try await api.syncSpotifyListening(SpotifyListeningPayload(plays: rows.map(\.play)))
                }
                if bank == self.bank() { days = result.days }
                failure = nil
                var left = pending
                for row in rows { if let i = left.firstIndex(of: row) { left.remove(at: i) } }
                setPending(left)
            } catch {
                failure = Copy.spotifyListeningFailed
                armRetry()
                return
            }
        }
    }

    private func armRetry() {
        guard retry == nil else { return }
        let interval = retryInterval
        retry = Task { @MainActor [weak self] in
            try? await Task.sleep(for: interval)
            guard let self, !Task.isCancelled else { return }
            self.retry = nil
            if self.enabled || !self.pending.isEmpty { self.flush() }
        }
    }

    private func observe() {
        guard observers.isEmpty, let center else { return }
        observers.append(center.addObserver(forName: SpotifyPlaybackEvent.notification, object: nil, queue: .main) {
            [weak self] note in
            guard let info = note.userInfo, let event = SpotifyPlaybackEvent(userInfo: info) else { return }
            MainActor.assumeIsolated { self?.receive(event) }
        })
        observers.append(NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification,
                                                                object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.appWillTerminate() }
        })
    }

    private func stopObserving() {
        for token in observers {
            center?.removeObserver(token)
            NotificationCenter.default.removeObserver(token)
        }
        observers = []
    }
}
