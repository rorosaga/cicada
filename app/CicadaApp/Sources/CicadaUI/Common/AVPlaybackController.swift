import AVKit
import Foundation
import SwiftUI

/// The production `VideoPlaybackController` (R-V6). This is the ONLY file in
/// the app that imports AVFoundation — `AVImportLintTests` fails the build on
/// a second one — so every view, layout and key-handling decision above it is
/// unit-testable against `FakePlaybackController` with no player involved.
///
/// AVKit rather than WebKit is what makes local files and HLS work at all:
/// `WKWebView` refuses a `file://` document loaded via `URLRequest`, and will
/// not play a bare `.m3u8` manifest as a document.
///
/// The ToS rail (R-V4) is upstream of this file, not in it: the only URLs that
/// ever reach here are ones the USER saved as a direct file URL. Cicada never
/// derives a stream — no `yt-dlp`, no provider CDN URL, no `.m3u8` lifted out
/// of a page.
public final class AVPlaybackController: VideoPlaybackController {
    public let url: URL
    public let player: AVPlayer
    public var isPlaying: Bool { player.timeControlStatus != .paused }

    public init(url: URL) {
        self.url = url
        // Starts PAUSED on purpose: a player that begins the moment an entity
        // page renders is the same surprise the hero embed deliberately avoids
        // (`HeroPreview` uses `VideoRef.embedURL`, never `autoplayURL` — R11).
        self.player = AVPlayer(url: url)
    }

    public var currentTime: Double {
        let t = player.currentTime().seconds
        return t.isFinite ? max(0, t) : 0
    }

    public var length: Double? {
        guard let t = player.currentItem?.duration.seconds, t.isFinite, t > 0 else { return nil }
        return t
    }

    public func seek(to seconds: Double) {
        guard seconds.isFinite else { return }
        let target = CMTime(seconds: max(0, seconds), preferredTimescale: 600)
        player.seek(to: target, toleranceBefore: .zero, toleranceAfter: .zero)
    }

    public func stop() {
        player.pause()
        player.replaceCurrentItem(with: nil)
    }

    /// ROR-131 — `defaultRate` is what `play()` starts at, so a speed chosen while paused holds without starting it.
    public var speed: Double {
        get { Double(player.defaultRate) }
        set {
            player.defaultRate = Float(newValue)
            if isPlaying { player.rate = Float(newValue) }
        }
    }

    public var isMuted: Bool {
        get { player.isMuted }
        set { player.isMuted = newValue }
    }

    public func play() {
        // A finished file plays again from the start, as every player does; AVPlayer would sit at the end.
        if let length, currentTime >= length - 0.1 { seek(to: 0) }
        player.play()
    }
    public func pause() { player.pause() }
    public func toggle() { isPlaying ? pause() : play() }
}

/// `AVPlayerView` with inline transport controls, wrapped so `VideoPlayerView`
/// stays AVFoundation-free.
///
/// It takes the **protocol**, not `AVPlaybackController`, and does the cast
/// here: `VideoPlayerView` holds a `VideoPlaybackController?` (that is the
/// whole point of R-V6), so if this surface demanded the concrete type the
/// view would have to name an AV type to build it and `AVImportLintTests`
/// would be linting a seam that no longer exists. A fake controller in a
/// preview or a test simply renders an empty player rather than crashing.
public struct AVPlayerSurface: NSViewRepresentable {
    public init(controller: VideoPlaybackController) {
        self.controller = controller
    }

    public let controller: VideoPlaybackController

    private var player: AVPlayer? { (controller as? AVPlaybackController)?.player }

    public func makeNSView(context: Context) -> AVPlayerView {
        let view = AVPlayerView()
        view.controlsStyle = .inline
        // ROR-131 — the system's own full-size button (the sheet is fixed; a video deserves the whole screen).
        view.showsFullScreenToggleButton = true
        view.videoGravity = .resizeAspect
        view.player = player
        return view
    }

    public func updateNSView(_ view: AVPlayerView, context: Context) {
        // Same rule as `WebView.updateNSView`: only swap when the player really
        // changed, so a re-render never restarts playback.
        if view.player !== player { view.player = player }
    }
}
