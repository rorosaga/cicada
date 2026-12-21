import CryptoKit
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G182 — a dropped update download continues from the bytes it has, never joins two different files, and is checked
/// whole. The real downloader against a real server on 127.0.0.1; only the unzip, codesign and copy are faked.
final class UpdateResumeTests: XCTestCase {
    private var dir: URL!
    private var server: LocalFileServer!
    private let fm = FileManager.default
    private let bytes = Data((0..<400_000).map { UInt8(truncatingIfNeeded: $0 &* 31 &+ $0 >> 8) })
    private let key = Curve25519.Signing.PrivateKey()

    override func setUpWithError() throws {
        dir = fm.temporaryDirectory.appendingPathComponent("UpdateResumeTests-\(UUID().uuidString)")
        try fm.createDirectory(at: dir.appendingPathComponent("Apps/Cicada.app/Contents"), withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws {
        server?.stop()
        try? fm.removeItem(at: dir)
    }

    private var updates: URL { dir.appendingPathComponent("home/updates") }
    private var partial: URL { updates.appendingPathComponent("Cicada.zip") }
    private func kept() -> Int { ((try? fm.attributesOfItem(atPath: partial.path))?[.size] as? Int) ?? 0 }

    private func serve(_ answer: @escaping @Sendable (LocalFileServer.Request) -> LocalFileServer.Reply) throws {
        server = try LocalFileServer(answer)
    }

    private func manifest(_ content: Data? = nil, version: String = "0.3.1") throws -> UpdateManifest {
        let content = content ?? bytes
        return UpdateManifest(version: version, url: server.url(), size: Int64(content.count),
                              sha256: UpdateVerifier.sha256Hex(content),
                              signature: try key.signature(for: content).base64EncodedString())
    }

    /// A new installer each time, as after quitting and reopening: only what is on disk carries over.
    private func stage(_ manifest: UpdateManifest, progress: ProgressBox = ProgressBox()) async throws {
        var info = UpdateInstallerTests.goodInfo
        info["CFBundleShortVersionString"] = manifest.version
        let installer = UpdateInstaller(
            installedApp: dir.appendingPathComponent("Apps/Cicada.app"), bundleIdentifier: "com.cicada.app",
            publicKeyBase64: key.publicKey.rawRepresentation.base64EncodedString(),
            cicadaHome: dir.appendingPathComponent("home"), trashDir: dir.appendingPathComponent("Trash"),
            workRoot: dir.appendingPathComponent("work"), runner: UpdateInstallerTests.FakeTools(info: info),
            spawn: { _ in }, signer: .noTeam)
        _ = try await installer.stage(manifest, progress: { progress.append($0) })
    }

    private func stageFails(_ manifest: UpdateManifest, line: UInt = #line) async -> String {
        do { try await stage(manifest) } catch { return (error as? UpdateInstaller.Failure)?.message ?? "\(error)" }
        XCTFail("staged", line: line)
        return ""
    }

    /// Leaves a first part on disk: the connection drops after 150,000 bytes.
    private func dropOnce(line: UInt = #line) async throws {
        let bytes = bytes
        server.respond { .file(bytes, for: $0, cutAfter: 150_000) }
        let why = await stageFails(try manifest(), line: line)
        XCTAssertEqual(why, "the connection dropped", line: line)
        XCTAssertEqual(kept(), 150_000, line: line)
    }

    func testADroppedDownloadContinuesFromTheBytesItHasAfterReopening() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        let bytes = bytes
        server.respond { .file(bytes, for: $0) }
        let progress = ProgressBox()
        try await stage(try manifest(), progress: progress)
        XCTAssertEqual(server.requests.map(\.range), [nil, "bytes=150000-"])
        XCTAssertGreaterThanOrEqual(try XCTUnwrap(progress.values.first), 0.37, "it says how far it already was")
        XCTAssertEqual(try? fm.contentsOfDirectory(atPath: updates.path), [], "nothing left behind")
    }

    func testAServerThatIgnoresRangeStartsOverCleanly() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        let bytes = bytes
        server.respond { .file(bytes, for: .init(path: $0.path, range: nil)) }
        try await stage(try manifest())
        XCTAssertEqual(server.requests.count, 2, "the whole file came with that answer; nothing is asked twice")
    }

    /// GitHub's storage answers 206 whatever `If-Range` says, so the changed ETag is Cicada's own to notice.
    func testAFileChangedOnTheServerIsNeverJoined() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        let bytes = bytes
        server.respond { .file(bytes, for: $0, etag: "\"b\"") }
        try await stage(try manifest())
        XCTAssertEqual(server.requests.map(\.range), [nil, "bytes=150000-", nil])
    }

    func testANewerReleaseDropsTheOldOnesBytes() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        let next = Data(bytes.reversed())
        server.respond { .file(next, for: $0, etag: "\"b\"") }
        try await stage(try manifest(next, version: "0.3.2"))
        XCTAssertEqual(server.requests.map(\.range), [nil, nil])
    }

    func testAnExpiredSignedLinkIsAskedForAgainFromTheTop() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        let bytes = bytes, server = server!
        server.respond { request in
            switch request.path {
            case "/dl": .redirect(to: server.url("/signed/\(server.requests.count)"))
            case "/signed/2": .init(status: 403)
            default: .file(bytes, for: request)
            }
        }
        try await stage(try manifest())
        XCTAssertEqual(server.requests.map(\.path), ["/dl", "/dl", "/signed/2", "/dl", "/signed/4"])
        XCTAssertEqual(server.requests.last?.range, "bytes=150000-", "the range survives the redirect")
    }

    func testACorruptedTailIsThrownAwayAndFetchedOnceFromZero() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        let bytes = bytes
        var broken = bytes
        broken[399_999] ^= 0xFF
        let corrupted = broken
        server.respond { .file($0.range == nil ? bytes : corrupted, for: $0) }
        try await stage(try manifest())
        XCTAssertEqual(server.requests.map(\.range), [nil, "bytes=150000-", nil])
    }

    func testAFileThatFailsTheCheckAgainIsReportedAndLeavesNothing() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        var broken = bytes
        broken[399_999] ^= 0xFF
        let corrupted = broken
        server.respond { .file(corrupted, for: $0) }
        let why = await stageFails(try manifest())
        XCTAssertEqual(why, Copy.Updates.reasonHashMismatch)
        XCTAssertEqual(server.requests.map(\.range), [nil, "bytes=150000-", nil], "once from zero, then reported")
        XCTAssertEqual(try? fm.contentsOfDirectory(atPath: updates.path), [])
        XCTAssertFalse(fm.fileExists(atPath: dir.appendingPathComponent("Apps/.Cicada.app.update").path))
    }

    // MARK: What stops a download, and what stays

    func testAServerThatRefusesOrFailsIsNamedAndTheBytesStay() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        for (status, why) in [(403, Copy.Updates.reasonRefused(403)), (429, Copy.Updates.reasonRefused(429)),
                              (503, Copy.Updates.reasonServer(503)), (404, Copy.Updates.reasonHTTP(404))] {
            server.respond { _ in .init(status: status, headers: ["Retry-After": "90"]) }
            do {
                try await stage(try manifest())
                XCTFail("staged")
            } catch let failure as UpdateInstaller.Failure {
                XCTAssertEqual(failure.message, why)
                if case .network(_, let retryAfter) = failure { XCTAssertEqual(retryAfter, .seconds(90)) }
            }
            XCTAssertEqual(kept(), 150_000)
        }
    }

    func testAServerThatWontContinueFromThereStartsOver() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        let bytes = bytes
        server.respond { $0.range == nil ? .file(bytes, for: $0) : .init(status: 416) }
        try await stage(try manifest())
        XCTAssertEqual(server.requests.map(\.range), [nil, "bytes=150000-", nil])
    }

    /// Without an ETag or a date nothing says the server's file is still the same one.
    func testBytesWithNothingToTellTheirFileByAreNotContinued() async throws {
        let bytes = bytes
        try serve { .file(bytes, for: $0, etag: nil, cutAfter: 150_000) }
        _ = await stageFails(try manifest())
        server.respond { .file(bytes, for: $0, etag: nil) }
        try await stage(try manifest())
        XCTAssertEqual(server.requests.map(\.range), [nil, nil])
    }

    func testAFileLongerThanPromisedStopsAtTheFirstExtraByte() async throws {
        let long = bytes + Data(count: 200_000)
        try serve { _ in .init(body: long, hidesLength: true) }
        let why = await stageFails(try manifest())
        XCTAssertEqual(why, Copy.Updates.reasonWrongSize)
        XCTAssertEqual(try? fm.contentsOfDirectory(atPath: updates.path), [])
    }

    func testAnAnswerThatEndsEarlyWithoutSayingItsLengthIsADrop() async throws {
        let bytes = bytes
        try serve { _ in .init(headers: ["ETag": "\"a\""], body: bytes, cutAfter: 100_000, hidesLength: true) }
        let why = await stageFails(try manifest())
        XCTAssertEqual(why, Copy.Updates.reasonDropped)
        XCTAssertEqual(kept(), 100_000)
    }

    /// Quit between the last byte and the check: the file is checked, not fetched again.
    func testAWholeFileLeftUncheckedIsOnlyChecked() async throws {
        try serve { _ in .init(status: 500) }
        let m = try manifest()
        let handle = try UpdatePartial(home: dir.appendingPathComponent("home")).begin(m, validator: "\"a\"")
        try handle.write(contentsOf: bytes)
        try handle.close()
        try await stage(m)
        XCTAssertEqual(server.requests, [])
    }

    func testThePartialIsThePersonsAloneInOneFolder() async throws {
        try serve { _ in .init(status: 500) }
        try await dropOnce()
        func mode(_ url: URL) throws -> Int { try XCTUnwrap(fm.attributesOfItem(atPath: url.path)[.posixPermissions] as? Int) }
        XCTAssertEqual(try mode(updates), 0o700)
        XCTAssertEqual(try mode(partial), 0o600)
        XCTAssertEqual(try fm.contentsOfDirectory(atPath: updates.path).sorted(), ["Cicada.zip", "Cicada.zip.json"])
        XCTAssertEqual(try mode(updates.appendingPathComponent("Cicada.zip.json")), 0o600)
        XCTAssertEqual((try? fm.contentsOfDirectory(atPath: dir.appendingPathComponent("work").path)) ?? [], [])
    }

    func testAStalePartialIsRemovedAtLaunch() async throws {
        try serve { _ in .init(status: 500) }
        let store = UpdatePartial(home: dir.appendingPathComponent("home"))
        try await dropOnce()
        store.tidy(currentVersion: "0.3.0")
        XCTAssertEqual(store.kept?.bytes, 150_000, "a part of a newer version waits")
        store.tidy(currentVersion: "0.3.0", now: Date().addingTimeInterval(15 * 24 * 3600))
        XCTAssertNil(store.kept, "two weeks untouched")
        try await dropOnce()
        store.tidy(currentVersion: "0.3.1")
        XCTAssertEqual(try? fm.contentsOfDirectory(atPath: updates.path), [], "already on that version")
    }

    // MARK: A full disk

    func testATooFullDiskIsSaidBeforeAByteIsAskedFor() async throws {
        try serve { _ in .init(status: 500) }
        let installer = UpdateInstaller(
            installedApp: dir.appendingPathComponent("Apps/Cicada.app"), bundleIdentifier: "com.cicada.app",
            publicKeyBase64: key.publicKey.rawRepresentation.base64EncodedString(),
            cicadaHome: dir.appendingPathComponent("home"), workRoot: dir.appendingPathComponent("work"),
            runner: UpdateInstallerTests.FakeTools(info: [:]), spawn: { _ in }, signer: .noTeam, freeSpace: { _ in 100_000 })
        do {
            _ = try await installer.stage(try manifest(), progress: { _ in })
            XCTFail("staged")
        } catch {
            XCTAssertEqual(error as? UpdateInstaller.Failure, .diskFull(needed: 300_000))
        }
        XCTAssertEqual(server.requests, [])
        XCTAssertEqual(Copy.Updates.downloadFailed(Copy.Updates.reasonDiskFull(300_000)),
                       "Couldn't get the update ready: the disk is too full. It needs about 300 KB more.")
    }

    func testAFullDiskIsToldFromOtherWriteErrors() {
        XCTAssertTrue(UpdateDisk.isFull(POSIXError(.ENOSPC)))
        XCTAssertTrue(UpdateDisk.isFull(CocoaError(.fileWriteOutOfSpace)))
        XCTAssertTrue(UpdateDisk.isFull(CocoaError(.fileWriteUnknown, userInfo: [NSUnderlyingErrorKey: POSIXError(.ENOSPC)])))
        XCTAssertFalse(UpdateDisk.isFull(CocoaError(.fileWriteNoPermission)))
    }
}
