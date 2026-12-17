import XCTest
@testable import CicadaApp
@testable import CicadaUI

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
        XCTAssertEqual(TailnetText.pollSeconds(node), 30)
        let account = TailnetText.account(node)
        XCTAssertEqual(account.title, "Signed in to Tailscale")
        XCTAssertEqual(account.detail, "Signed in as person@example.com")
        XCTAssertEqual(account.action, .signOut)
    }

    /// Owner 2026-12-05, Rex's account row: still signed in while serving is off; signing in; never signed in.
    func testTheAccountRowFollowsRex() {
        XCTAssertEqual(TailnetText.account(TailnetNode(state: "off", login: "person@example.com")).action, .signOut)
        XCTAssertEqual(TailnetText.account(TailnetNode(state: "off")).action, .signIn)
        XCTAssertEqual(TailnetText.account(TailnetNode(state: "needs_login", on: true,
                                                       authUrl: "https://login.example.invalid/a/1")).action, .reopen)
        XCTAssertEqual(TailnetText.account(TailnetNode(state: "starting", on: true)).action, .wait)
        XCTAssertEqual(TailnetText.controlName(TailnetNode()), "Tailscale")
        XCTAssertEqual(TailnetText.controlName(TailnetNode(controlUrl: "https://hs.example.com")), "hs.example.com")
        XCTAssertEqual(TailnetText.cleanHostname("  Studio-Mac \n"), "studio-mac")
    }

    /// Owner 2026-12-05: a failure says which step failed and why, never only "Try again".
    func testAFailureSaysWhatWentWrong() {
        let refused = APIError.httpError(400, #"{"detail": "Use letters, numbers and hyphens, up to 63."}"#)
        XCTAssertEqual(TailnetText.failure(nil, refused),
                       "Couldn't change the hostname. Use letters, numbers and hyphens, up to 63.")
        XCTAssertEqual(TailnetText.failure(.logout, APIError.httpError(500, "Internal Server Error")),
                       "Couldn't sign this Mac out of Tailscale. Cicada on this Mac hit an error (500).")
        XCTAssertEqual(TailnetText.failure(.on, URLError(.timedOut)),
                       "Couldn't start Cicada's Tailscale connection. Cicada on this Mac did not answer.")
    }

    func testWaitingAsksAgainQuickly() {
        XCTAssertEqual(TailnetText.pollSeconds(TailnetNode(state: "needs_login", on: true,
                                                           authUrl: "https://login.example.invalid/a/1")), 2)
        XCTAssertEqual(TailnetText.pollSeconds(TailnetNode(state: "running", on: true, https: "pending")), 2)
        XCTAssertEqual(TailnetText.pollSeconds(TailnetNode(state: "off")), 30)
    }

    func testACertificateThatFailedIsNotSaidAsTheTailnetsSwitches() {
        let failed = TailnetNode(state: "running", on: true, https: "pending", httpsError: "acme: no TXT record")
        XCTAssertEqual(TailnetText.step(failed), .wait)
        XCTAssertEqual(TailnetText.certificateNote(failed), Copy.DevicesPage.Tailnet.certificateFailed)
        XCTAssertEqual(TailnetText.certificateNote(TailnetNode(state: "running", on: true, https: "pending")),
                       Copy.DevicesPage.Tailnet.gettingCertificate)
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
        let words = [Copy.DevicesPage.Tailnet.signedOutDetail, Copy.DevicesPage.Tailnet.finishSignIn,
                     Copy.DevicesPage.Tailnet.serveDetail, Copy.DevicesPage.Tailnet.limitDetail(nil),
                     Copy.DevicesPage.Tailnet.hostnameDetail, Copy.DevicesPage.Tailnet.addressNone,
                     Copy.DevicesPage.Tailnet.httpsNeeded, Copy.DevicesPage.Tailnet.signOutMessage,
                     Copy.DevicesPage.Tailnet.gettingCertificate, Copy.DevicesPage.Tailnet.certificateFailed,
                     Copy.DevicesPage.Tailnet.missing,
                     Copy.DevicesPage.pairScan]
        for word in words { XCTAssertFalse(word.contains("\u{2014}"), word) }
    }
}
