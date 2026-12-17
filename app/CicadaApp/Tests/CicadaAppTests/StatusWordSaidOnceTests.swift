import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// A source's status dot says on or off by itself (owner 2026-12-01: "no text that repeats what an icon/component
/// already says"), so a plain on/off word moves to the hover and VoiceOver, while a word that says more stays printed.
final class StatusWordSaidOnceTests: XCTestCase {
    func testAnOnOrOffWordIsSaidByTheDotAlone() {
        for word in [Copy.SourcePage.connected, Copy.SourcePage.off, Copy.Streams.read, Copy.Streams.off,
                     Copy.Streams.notConnected] {
            XCTAssertFalse(StatusWord.printsWord(word), "\(word) only repeats the dot")
        }
    }

    func testAWordThatSaysMoreThanTheDotStaysPrinted() {
        for word in [Copy.SourcePage.syncing, Copy.SourcePage.needsYou, Copy.SourcePage.notReading,
                     Copy.SourcePage.notInstalledRow, Copy.Streams.signedOut, Copy.Streams.couldntRead,
                     Copy.Streams.needsAccess, Copy.Streams.paused, Copy.Streams.notReadYet] {
            XCTAssertTrue(StatusWord.printsWord(word), "\(word) says something the dot cannot")
        }
    }

    /// VoiceOver still hears the whole line, word included, for a source that is off and keeps something.
    func testAnOffSourceStillSaysOffToVoiceOver() {
        let line = SourcePageStatus.off(lastItem: nil, kept: Copy.SourcePage.kept(1, noun: (one: "thread", many: "threads")))
            .line(today: ISODay.today(now: Date()))
        XCTAssertTrue(line.hasPrefix(Copy.SourcePage.off), line)
    }
}
