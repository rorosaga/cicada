import XCTest
@testable import CicadaApp

/// Ruling 51g: Settings → Devices' Tailscale row. One next step per state, the words the person reads, and how often it
/// asks again. Placeholder names only.
final class TailnetSectionTests: XCTestCase {
    func testEachStateHasOneNextStep() {
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "off")), .connect)
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "starting", on: false)), .connect)
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "starting", on: true)), .wait)
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "needs_login", on: true)), .wait)
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "needs_login", on: true,
                                                    authUrl: "https://login.example.invalid/a/1")), .signIn)
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "running", on: true, https: "pending")), .wait)
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "running", on: true, https: "off",
                                                    httpsError: "enable HTTPS")), .https)
        XCTAssertEqual(TailnetText.step(TailnetNode(state: "running", on: true, dnsName: "cicada-mac.example.ts.net",
                                                    url: "https://cicada-mac.example.ts.net", https: "available")), .ready)
    }

    func testMissingAndDisabledDrawNoRowOfTheirOwn() {
        XCTAssertFalse(TailnetText.shows(TailnetNode(state: "missing")))
        XCTAssertFalse(TailnetText.shows(TailnetNode(state: "disabled")))
        XCTAssertTrue(TailnetText.shows(TailnetNode(state: "off")))
    }

    func testConnectedSaysWhereAndWho() {
        let node = TailnetNode(state: "running", on: true, dnsName: "cicada-mac.example.ts.net",
                               url: "https://cicada-mac.example.ts.net", https: "available", login: "person@example.com")
        XCTAssertEqual(TailnetText.word(node), Copy.Status.connected)
        XCTAssertTrue(TailnetText.on(node))
        XCTAssertEqual(TailnetText.lines(node), ["Your devices reach this Mac at cicada-mac.example.ts.net.",
                                                 "Signed in as person@example.com"])
        XCTAssertEqual(TailnetText.pollSeconds(node), 30)
    }

    func testWaitingAsksAgainQuickly() {
        XCTAssertEqual(TailnetText.pollSeconds(TailnetNode(state: "needs_login", on: true,
                                                           authUrl: "https://login.example.invalid/a/1")), 2)
        XCTAssertEqual(TailnetText.pollSeconds(TailnetNode(state: "running", on: true, https: "pending")), 2)
        XCTAssertEqual(TailnetText.pollSeconds(TailnetNode(state: "off")), 30)
    }

    func testTheBackendsAnswerDecodes() throws {
        let raw = #"{"on":true,"hostname":"cicada-mac","controlUrl":null,"state":"running","dnsName":"cicada-mac.example.ts.net","url":"https://cicada-mac.example.ts.net","https":"available","login":"person@example.com","doorPort":51234}"#
        let node = try JSONDecoder().decode(TailnetNode.self, from: Data(raw.utf8))
        XCTAssertEqual(TailnetText.step(node), .ready)
        let bare = try JSONDecoder().decode(TailnetNode.self, from: Data(#"{"state":"missing"}"#.utf8))
        XCTAssertEqual(bare.https, "off")
        XCTAssertFalse(TailnetText.shows(bare))
    }

    func testTheWordsHaveNoEmDash() {
        let words = [Copy.DevicesPage.Tailnet.intro, Copy.DevicesPage.Tailnet.finishSignIn,
                     Copy.DevicesPage.Tailnet.httpsNeeded, Copy.DevicesPage.Tailnet.signOutMessage,
                     Copy.DevicesPage.Tailnet.gettingCertificate, Copy.DevicesPage.Tailnet.missing,
                     Copy.DevicesPage.pairScan]
        for word in words { XCTAssertFalse(word.contains("\u{2014}"), word) }
    }
}
