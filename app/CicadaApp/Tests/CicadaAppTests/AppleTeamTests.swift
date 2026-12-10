import XCTest
@testable import CicadaApp

/// G182 — the Apple team check against real signatures made and read on this machine; nothing touches the network or
/// a keychain. A Developer ID signature can't be made in a test, so the accepting side was checked by hand on the
/// notarized app, and here only the refusals are.
final class AppleTeamTests: XCTestCase {
    private var dir: URL!

    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent("AppleTeamTests-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws { try? FileManager.default.removeItem(at: dir) }

    func testOnlyATeamIDEntersTheRequirement() {
        XCTAssertNotNil(AppleTeam.requirement(team: "ABCDE12345"))
        for bad in ["", "abcde12345", "ABCDE1234", "ABCDE123456", "ABCDE1234\"", "ABCDÉ12345", "ABCDE 2345"] {
            XCTAssertNil(AppleTeam.requirement(team: bad), bad)
            XCTAssertFalse(AppleTeam.signed(URL(fileURLWithPath: "/bin/ls"), by: bad), bad)
        }
    }

    /// Apple's own programs carry Apple's root too: the Developer ID parts of the requirement are what refuse them.
    func testAppleSignedButNotByADeveloperIsRefused() {
        XCTAssertFalse(AppleTeam.signed(URL(fileURLWithPath: "/bin/ls"), by: "ABCDE12345"))
    }

    func testAnAdHocSignatureHasNoTeamAndIsNobodysUpdate() throws {
        let tool = dir.appendingPathComponent("tool")
        try FileManager.default.copyItem(at: URL(fileURLWithPath: "/usr/bin/true"), to: tool)
        let sign = Process()
        sign.executableURL = URL(fileURLWithPath: "/usr/bin/codesign")
        sign.arguments = ["--force", "--sign", "-", tool.path]
        sign.standardError = FileHandle.nullDevice
        try sign.run(); sign.waitUntilExit()
        XCTAssertEqual(sign.terminationStatus, 0)
        XCTAssertEqual(AppleTeam.signer(ofAppAt: tool), .noTeam)
        XCTAssertFalse(AppleTeam.signed(tool, by: "ABCDE12345"))
    }

    func testWhatIsNotThereIsUnreadableNeverWithoutATeam() {
        let gone = dir.appendingPathComponent("Gone.app")
        XCTAssertEqual(AppleTeam.signer(ofAppAt: gone), .unreadable)
        XCTAssertFalse(AppleTeam.signed(gone, by: "ABCDE12345"))
    }
}
