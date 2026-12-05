import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// 2026-12-05 (G237) — the Anthropic API on the person's own `ant` sign-in: the pinned install, the row's words, and
/// which row is in use. No network unless `CICADA_NETWORK_TESTS=1` (the one real install, into a scratch folder).
@MainActor
final class AntSignInTests: XCTestCase {

    func testTheInstallIsPinnedToOneSignedReleaseOnAnthropicsOwnHost() throws {
        for (_, asset) in AntTool.assets {
            XCTAssertEqual(asset.sha256.count, 64)
            XCTAssertTrue(asset.name.contains(AntTool.version))
            let url = AntTool.downloadURL(asset)
            XCTAssertEqual(url.host, "github.com")
            XCTAssertTrue(url.path.hasPrefix("/anthropics/anthropic-cli/releases/download/v\(AntTool.version)/"))
        }
        XCTAssertNotNil(AntTool.assets[AntTool.architecture])
        XCTAssertTrue(AntTool.signerRequirement.contains("Q6L2SF6YDW"))
        XCTAssertEqual(AntTool.sha256Hex(Data("abc".utf8)),
                       "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    }

    func testAKeyInCicadasEnvironmentNeverReachesTheSignIn() {
        let env = AntTool.environment(["ANTHROPIC_API_KEY": "x", "ANTHROPIC_AUTH_TOKEN": "y", "PATH": "/bin",
                                       "ANTHROPIC_CONFIG_DIR": "/tmp/a"])
        XCTAssertEqual(env, ["PATH": "/bin", "ANTHROPIC_CONFIG_DIR": "/tmp/a"])
    }

    func testTheRowSaysWhatItsClickIsDoingOrWhyItStopped() {
        XCTAssertEqual(IntelligenceRow.antLine(step: .installing, problem: nil), Copy.Intelligence.antInstalling)
        XCTAssertEqual(IntelligenceRow.antLine(step: .browser, problem: "old"), Copy.Intelligence.antBrowser)
        XCTAssertEqual(IntelligenceRow.antLine(step: nil, problem: "why"), "why")
        XCTAssertNil(IntelligenceRow.antLine(step: nil, problem: nil))
        XCTAssertTrue(Copy.Intelligence.antProblem(AntTool.Failure.checksum).contains("nothing was installed"))
        XCTAssertTrue(Copy.Intelligence.antProblem(AntTool.Failure.signIn(1)).contains("Try again"))
        for line in [Copy.Intelligence.antInstalling, Copy.Intelligence.antBrowser,
                     Copy.Intelligence.antProblem(AntTool.Failure.download)] {
            XCTAssertFalse(line.contains("\u{2014}"), "no em dashes in copy")
        }
    }

    func testTheRowInUseIsTheCredentialThePersonChose() {
        XCTAssertEqual(IntelligenceView.connection(forCard: "byok", provider: "anthropic"), "byok-anthropic")
        XCTAssertEqual(IntelligenceView.connection(forCard: "byok", provider: "anthropic", anthropicCredential: "signin"),
                       "anthropic-signin")
        XCTAssertEqual(IntelligenceView.connection(forCard: "byok", provider: "openai", anthropicCredential: "signin"),
                       "byok-openai")
        XCTAssertEqual(IntelligenceView.anthropicCredential(using: .init(connection: "anthropic-signin",
                                                                         label: "", kind: "signin")), "signin")
        XCTAssertEqual(IntelligenceView.anthropicCredential(using: .init(connection: "byok-anthropic",
                                                                         label: "", kind: "key")), "key")
        XCTAssertNil(IntelligenceView.anthropicCredential(using: .init(connection: "byok-openai", label: "", kind: "key")))
    }

    /// Owner 2026-12-05: the sign-in is the API on a Console account, not the Claude plan; the row says so itself,
    /// under the pay-per-use heading, and the page lays Sleep's groups in the owner's order.
    func testTheSignInRowSaysItIsNotThePlan() throws {
        XCTAssertEqual(Copy.Intelligence.antName, "Anthropic API · signed in with Anthropic's CLI")
        XCTAssertEqual(Copy.Intelligence.antBilling, "Billed per use to your Anthropic Console account, not your Claude plan.")
        XCTAssertEqual(Copy.Intelligence.apiGroup, "API (pay per use)")
        func source(_ suffix: String) throws -> String {
            let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix(suffix) }, suffix)
            return try String(contentsOf: file, encoding: .utf8)
        }
        let row = try source("Views/Settings/IntelligenceView.swift")
        XCTAssertTrue(row.contains("isAntRow ? Copy.Intelligence.antName : item.label"))
        XCTAssertTrue(row.contains("Copy.Intelligence.antBilling"))
        let page = try source("Views/Settings/SettingsSleepView.swift")
        let order = [".readsWith", "Copy.Intelligence.when", ".scheduledRows", ".plans", ".ownTools", ".api", "part: .preview"]
            .map { page.range(of: $0)?.lowerBound }
        XCTAssertFalse(order.contains { $0 == nil })
        XCTAssertEqual(order.compactMap { $0 }, order.compactMap { $0 }.sorted(), "Reads with, When, Plans, tools, API, Scenery")
    }

    func testTheChoiceDecodesAndAnOlderBackendMeansTheKey() throws {
        let row = #"{"id":"anthropic-signin","label":"Anthropic sign-in","kind":"usage","available":true,"connected":true,"billing":"usage","credential":"signin","login":{"mode":"ant","command":"ant auth login"}}"#
        let c = try JSONDecoder().decode(ConnectionStatus.self, from: Data(row.utf8))
        XCTAssertEqual(c.credential, "signin")
        XCTAssertEqual(c.login?.mode, "ant")
        let old = #"{"mode":"byok","model":"anthropic/claude-sonnet-5-5","disambiguationModel":"","source":"prefs"}"#
        XCTAssertEqual(try JSONDecoder().decode(SleepEngineResponse.self, from: Data(old.utf8)).anthropicCredential, "key")
        let new = #"{"mode":"byok","model":"m","disambiguationModel":"","source":"prefs","anthropicCredential":"signin"}"#
        XCTAssertEqual(try JSONDecoder().decode(SleepEngineResponse.self, from: Data(new.utf8)).anthropicCredential,
                       "signin")
    }

    /// The one real install: Anthropic's release downloaded, its sha256 and Developer ID checked, placed in a scratch
    /// folder (never the person's `~/.local/bin`), and run for its version. Opt-in: it reaches GitHub.
    func testTheRealReleaseInstallsAndVerifies() async throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["CICADA_NETWORK_TESTS"] == "1", "network")
        let scratch = FileManager.default.temporaryDirectory.appendingPathComponent("ant-install-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: scratch) }
        let ant = try await AntTool.install(into: scratch)
        XCTAssertEqual(ant.deletingLastPathComponent().standardizedFileURL, scratch.standardizedFileURL)
        XCTAssertTrue(FileManager.default.isExecutableFile(atPath: ant.path))
        let code = try await AntTool.run(ant.path, ["--version"])
        XCTAssertEqual(code, 0)
    }
}
