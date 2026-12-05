import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// R-V6: the seam, not a mock. Everything worth testing about playback is a
/// decision made BEFORE AVFoundation is involved — which controller to keep,
/// whether space was handled, whether a local file is even readable — so the
/// tests drive a fake and no AVPlayer is ever constructed. "Does this codec
/// decode?" is a stated manual check (plan R8), not a mocked green.
final class FakePlaybackController: VideoPlaybackController {
    let url: URL
    private(set) var isPlaying = false
    private(set) var toggles = 0
    private(set) var currentTime: Double = 0
    var length: Double? = 600
    private(set) var stops = 0
    var speed: Double = 1
    var isMuted = false
    init(url: URL) { self.url = url }
    func seek(to seconds: Double) { currentTime = seconds }
    func stop() { isPlaying = false; stops += 1 }
    func play() { isPlaying = true }
    func pause() { isPlaying = false }
    func toggle() { toggles += 1; isPlaying.toggle() }
}

final class VideoPlayerTests: XCTestCase {
    private let a = URL(string: "https://example.com/media/clip.mp4")!
    private let b = URL(string: "https://example.com/media/other.mp4")!

    func testARerenderWithTheSameURLKeepsTheSameController() {
        let first = VideoPlayerModel.controller(for: a, existing: nil, make: FakePlaybackController.init)
        let second = VideoPlayerModel.controller(for: a, existing: first, make: FakePlaybackController.init)
        // The bug this guards is the one WebView.updateNSView already guards:
        // a SwiftUI re-render must not restart playback.
        XCTAssertTrue(first === second)
    }

    func testChangingTheURLSwapsTheControllerAndStartsPaused() {
        let first = VideoPlayerModel.controller(for: a, existing: nil, make: FakePlaybackController.init)
        first.play()
        let second = VideoPlayerModel.controller(for: b, existing: first, make: FakePlaybackController.init)
        XCTAssertFalse(first === second)
        XCTAssertEqual(second.url, b)
        XCTAssertFalse(second.isPlaying)
    }

    func testSpaceTogglesExactlyOncePerPressAndReportsHandled() {
        let c = FakePlaybackController(url: a)
        XCTAssertTrue(VideoPlayerModel.handleSpace(c))
        XCTAssertEqual(c.toggles, 1)
        XCTAssertTrue(c.isPlaying)
        XCTAssertTrue(VideoPlayerModel.handleSpace(c))
        XCTAssertEqual(c.toggles, 2)
        XCTAssertFalse(c.isPlaying)
    }

    func testSpaceWithNoControllerIsNotHandled() {
        // R10: the key must fall through rather than be swallowed when there
        // is nothing to toggle.
        XCTAssertFalse(VideoPlayerModel.handleSpace(nil))
    }

    func testARemoteURLIsAlwaysPlayable() {
        XCTAssertEqual(VideoPlayerModel.state(for: a), .playable(a))
    }

    func testAMissingLocalFileIsUnreadableAndNamesItsPath() throws {
        let missing = URL(fileURLWithPath: NSTemporaryDirectory())
            .appendingPathComponent("cicada-video-\(UUID().uuidString)/clip.mov")
        XCTAssertEqual(VideoPlayerModel.state(for: missing), .unreadable(path: missing.path))
    }

    func testAReadableLocalFileIsPlayable() throws {
        let file = URL(fileURLWithPath: NSTemporaryDirectory())
            .appendingPathComponent("cicada-video-\(UUID().uuidString).mov")
        try Data("not really a movie".utf8).write(to: file)
        defer { try? FileManager.default.removeItem(at: file) }
        // R9 is a READABILITY gate, not a decode gate — whether AVFoundation
        // can decode the bytes is the manual check, and a black rectangle is
        // never the answer either way.
        XCTAssertEqual(VideoPlayerModel.state(for: file), .playable(file))
    }
}

/// ROR-131 — the keys every player answers.
final class PlayerKeysTests: XCTestCase {
    private func controller(at time: Double, length: Double? = 100) -> FakePlaybackController {
        let c = FakePlaybackController(url: URL(string: "https://example.com/a.mp4")!)
        c.seek(to: time)
        c.length = length
        return c
    }

    func testKeysMapToTheirActionsAndOthersAreLeftAlone() {
        XCTAssertEqual(PlayerKeys.action(for: .space), .toggle)
        XCTAssertEqual(PlayerKeys.action(for: "k"), .toggle)
        XCTAssertEqual(PlayerKeys.action(for: .leftArrow), .skip(-5))
        XCTAssertEqual(PlayerKeys.action(for: .rightArrow), .skip(5))
        XCTAssertEqual(PlayerKeys.action(for: "j"), .skip(-10))
        XCTAssertEqual(PlayerKeys.action(for: "l"), .skip(10))
        XCTAssertEqual(PlayerKeys.action(for: "m"), .mute)
        XCTAssertNil(PlayerKeys.action(for: "x"))
    }

    func testASkipStaysInsideTheFile() {
        XCTAssertEqual(PlayerKeys.skipped(from: 3, by: -5, length: 100), 0)
        XCTAssertEqual(PlayerKeys.skipped(from: 98, by: 10, length: 100), 100)
        XCTAssertEqual(PlayerKeys.skipped(from: 20, by: 5, length: nil), 25)
        XCTAssertEqual(PlayerKeys.skipped(from: .nan, by: 5, length: 100), 5)
    }

    func testAKeyActsOnTheControllerAndDoesNothingWithoutOne() {
        let c = controller(at: 20)
        XCTAssertTrue(PlayerKeys.perform(.skip(10), on: c))
        XCTAssertEqual(c.currentTime, 30)
        XCTAssertTrue(PlayerKeys.perform(.mute, on: c))
        XCTAssertTrue(c.isMuted)
        XCTAssertTrue(PlayerKeys.perform(.toggle, on: c))
        XCTAssertTrue(c.isPlaying)
        XCTAssertFalse(PlayerKeys.perform(.toggle, on: nil))
    }

    func testSpeedsReadPlainly() {
        XCTAssertEqual(PlayerKeys.speedLabel(1), "1×")
        XCTAssertEqual(PlayerKeys.speedLabel(1.25), "1.25×")
        XCTAssertEqual(PlayerKeys.speedLabel(0.75), "0.75×")
    }
}
