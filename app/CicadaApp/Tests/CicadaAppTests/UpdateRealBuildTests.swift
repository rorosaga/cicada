import Foundation
import XCTest
@testable import CicadaApp

/// G182 — before a release: the updater's own code on two real release builds, nothing faked but the download. An
/// installed app (`CICADA_UPDATE_TEST_FROM`, the `.app` of an earlier signed build) must stage the next build (the
/// release run's `dist` folder in `CICADA_UPDATE_TEST_TO`: `Cicada-X.Y.Z.zip` and `latest.json`): the Ed25519
/// signature against the key built into the installed app, its bundle id, `codesign --verify --strict --deep`, and the
/// Apple team read from the installed app's own signature. A copy of the same build re-signed by nobody must be
/// refused. Skipped unless both are set; `.github/workflows/release-first-launch.yml` sets them on a clean runner.
/// With `CICADA_UPDATE_TEST_LIVE=1` (after publishing) nothing is faked: the installed app's own checker asks GitHub for
/// the latest release, must be offered the version in the dist folder, and the real downloader fetches it.
/// `CICADA_UPDATE_TEST_PROXY` (a port on 127.0.0.1, live only) sends that download through a proxy that may cut it; each
/// drop is then followed by a new installer, as after a relaunch, which must go on from the bytes on disk.
final class UpdateRealBuildTests: XCTestCase {
    func testAnInstalledReleaseStagesTheNextBuildOfItsOwnTeamOnly() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let from = env["CICADA_UPDATE_TEST_FROM"], !from.isEmpty,
              let to = env["CICADA_UPDATE_TEST_TO"], !to.isEmpty else {
            throw XCTSkip("set CICADA_UPDATE_TEST_FROM (an installed release .app) and CICADA_UPDATE_TEST_TO (a dist folder)")
        }
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent("UpdateRealBuildTests-\(UUID().uuidString)")
        try fm.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: dir) }

        let dist = URL(fileURLWithPath: to)
        let manifest = try UpdateManifest.decode(Data(contentsOf: dist.appendingPathComponent("latest.json")))
        let zip = dist.appendingPathComponent("Cicada-\(manifest.version).zip")
        XCTAssertTrue(fm.fileExists(atPath: zip.path), "no \(zip.lastPathComponent) in \(to)")

        // The installed copy, in a folder of the test's own, so staging writes beside it and nowhere else.
        let installed = dir.appendingPathComponent("Applications/Cicada.app")
        try fm.createDirectory(at: installed.deletingLastPathComponent(), withIntermediateDirectories: true)
        XCTAssertEqual(try ditto([URL(fileURLWithPath: from).path, installed.path]), 0)
        let info = try XCTUnwrap(UpdateInstaller.info(of: installed))
        let signer = AppleTeam.signer(ofAppAt: installed)
        guard case .team(let team) = signer else {
            return XCTFail("the installed app carries no Apple team (\(signer)); a Developer ID build is needed")
        }
        print("installed: \(info["CFBundleShortVersionString"] ?? "?") of team \(team); offered: \(manifest.version)")
        XCTAssertGreaterThan(try XCTUnwrap(SemVer(manifest.version)),
                             try XCTUnwrap(SemVer(info["CFBundleShortVersionString"] as? String ?? "")))

        var offered = manifest
        let live = env["CICADA_UPDATE_TEST_LIVE"] == "1"
        if live {
            let checker = UpdateChecker(repo: info[UpdateChecker.repoInfoKey] as? String,
                                        currentVersion: info["CFBundleShortVersionString"] as? String)
            guard case .available(let fromGitHub) = try await checker.check() else {
                return XCTFail("the installed app's checker was not offered an update")
            }
            XCTAssertEqual(fromGitHub.version, manifest.version, "GitHub's latest is not the build in the dist folder")
            XCTAssertEqual(fromGitHub.sha256, manifest.sha256)
            print("live: offered \(fromGitHub.version) from \(fromGitHub.url)")
            offered = fromGitHub
        }

        let proxy = env["CICADA_UPDATE_TEST_PROXY"].flatMap(Int.init)
        let download = UpdateDownloader.download(configuration: {
            let config = UpdateDownloader.configuration()
            if let proxy {
                config.connectionProxyDictionary = [kCFNetworkProxiesHTTPSEnable as String: 1,
                                                    kCFNetworkProxiesHTTPSProxy as String: "127.0.0.1",
                                                    kCFNetworkProxiesHTTPSPort as String: proxy]
            }
            return config
        })
        func installer() -> UpdateInstaller { UpdateInstaller(
            installedApp: installed, bundleIdentifier: info["CFBundleIdentifier"] as? String,
            publicKeyBase64: info["CicadaUpdatePublicKey"] as? String, cicadaHome: dir.appendingPathComponent("home"),
            launchAgentPlist: dir.appendingPathComponent("LaunchAgents/none.plist"),
            trashDir: dir.appendingPathComponent("Trash"), workRoot: dir.appendingPathComponent("work"),
            download: live ? download : { @Sendable manifest, partial, progress in
                try partial.begin(manifest, validator: nil).close()
                try FileManager.default.removeItem(at: partial.file)
                try FileManager.default.copyItem(at: zip, to: partial.file)
                progress(1)
                return false
            },
            spawn: { _ in XCTFail("staging never spawns") },
            signer: signer) }
        var done: StagedUpdate?
        while done == nil {
            let before = installer().partial.bytes(of: offered)
            do {
                done = try await installer().stage(offered) { _ in }
            } catch UpdateInstaller.Failure.network(let problem, _) where proxy != nil {
                let kept = installer().partial.bytes(of: offered)
                print("live: \(problem.message) with \(kept) of \(offered.size) bytes on disk (\(before) before)")
                XCTAssertGreaterThan(kept, before, "each try goes on from the last")
                guard kept > before else { return }
            }
        }
        let staged = try XCTUnwrap(done)
        XCTAssertTrue(fm.fileExists(atPath: staged.stagedApp.appendingPathComponent("Contents/Info.plist").path))
        XCTAssertTrue(AppleTeam.signed(staged.stagedApp, by: team))

        // The same build signed by nobody: the team check refuses it.
        let adhoc = dir.appendingPathComponent("adhoc/Cicada.app")
        try fm.createDirectory(at: adhoc.deletingLastPathComponent(), withIntermediateDirectories: true)
        XCTAssertEqual(try ditto([staged.stagedApp.path, adhoc.path]), 0)
        XCTAssertEqual(try run("/usr/bin/codesign", ["--force", "--sign", "-", adhoc.path]), 0)
        XCTAssertThrowsError(try UpdateInstaller.checkTeam(
            of: adhoc, signer: signer, signedByTeam: { AppleTeam.signed($0, by: $1) })) { error in
            guard case UpdateInstaller.Failure.wrongTeam = error else { return XCTFail("refused for \(error)") }
        }
    }

    private func ditto(_ args: [String]) throws -> Int32 { try run("/usr/bin/ditto", args) }

    private func run(_ tool: String, _ args: [String]) throws -> Int32 {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: tool)
        p.arguments = args
        try p.run()
        p.waitUntilExit()
        return p.terminationStatus
    }
}
