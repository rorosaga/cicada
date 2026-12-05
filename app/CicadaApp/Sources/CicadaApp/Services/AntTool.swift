import CryptoKit
import Foundation

/// 2026-12-05 (G237) — the Anthropic API on the person's own sign-in. Anthropic's `ant` CLI signs in through the
/// browser and keeps the sign-in in its own profile (`~/.config/anthropic/`); the backend's SDK reads it from there.
/// The backend never starts a browser, so the app runs `ant auth login` here, on the person's Sign in click.
///
/// When `ant` is missing, the same click installs it from Anthropic's own GitHub release, pinned the way the update
/// rail pins Cicada's own: one version, the zip's sha256 written here (checked before anything is unpacked), and the
/// binary's Developer ID signature checked against Anthropic's team before it is placed in `~/.local/bin`, a folder the
/// backend already looks in. Nothing here reads, prints or copies the profile or a token.
enum AntTool {
    static let version = "2.16.0"
    /// Anthropic PBC's Developer ID team (`spctl -a -vv` on the v2.16.0 release, 2026-12-05).
    static let teamID = "Q6L2SF6YDW"
    static let signerRequirement = "anchor apple generic and certificate leaf[subject.OU] = \"\(teamID)\""

    struct Asset: Equatable {
        let name: String
        let sha256: String
    }

    /// The release's own `ant_2.16.0_checksums.txt`, checked against the downloaded zips on 2026-12-05.
    static let assets: [String: Asset] = [
        "arm64": Asset(name: "ant_2.16.0_macos_arm64.zip",
                       sha256: "622e21aba6edff13e3d90a4007a418aa17ce4e85e33d0172b8cd5843bf130da6"),
        "x86_64": Asset(name: "ant_2.16.0_macos_amd64.zip",
                        sha256: "4ab6d8c8a6b01d1278c71b7cbcabbe1ac6f3b8a368d6f378a575da130504b7ba"),
    ]

    static var architecture: String {
        #if arch(arm64)
        "arm64"
        #else
        "x86_64"
        #endif
    }

    static func downloadURL(_ asset: Asset) -> URL {
        URL(string: "https://github.com/anthropics/anthropic-cli/releases/download/v\(version)/\(asset.name)")!
    }

    static var installDirectory: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin", isDirectory: true)
    }

    /// Where the backend looks too (`base._CLI_FALLBACK_DIRS`): a copy the person installed outranks Cicada's.
    static func searchDirectories(home: URL = FileManager.default.homeDirectoryForCurrentUser) -> [URL] {
        [home.appendingPathComponent(".local/bin"), URL(fileURLWithPath: "/opt/homebrew/bin"),
         URL(fileURLWithPath: "/usr/local/bin")]
    }

    static func find(fileManager: FileManager = .default) -> URL? {
        let pathDirs = (ProcessInfo.processInfo.environment["PATH"] ?? "").split(separator: ":")
            .map { URL(fileURLWithPath: String($0)) }
        return (pathDirs + searchDirectories()).map { $0.appendingPathComponent("ant") }
            .first { fileManager.isExecutableFile(atPath: $0.path) }
    }

    enum Failure: Error, Equatable {
        case noRelease, download, checksum, unpack, signature, place, signIn(Int32)
    }

    static func sha256Hex(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    /// `ant`, installed first when it is missing. Only ever on the person's Sign in click.
    static func ensureInstalled() async throws -> URL {
        if let found = find() { return found }
        return try await install()
    }

    static func install(into directory: URL = installDirectory) async throws -> URL {
        guard let asset = assets[architecture] else { throw Failure.noRelease }
        let data: Data
        do {
            let (bytes, response) = try await URLSession.shared.data(from: downloadURL(asset))
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw Failure.download }
            data = bytes
        } catch let failure as Failure {
            throw failure
        } catch {
            throw Failure.download
        }
        guard sha256Hex(data) == asset.sha256 else { throw Failure.checksum }

        let fm = FileManager.default
        let scratch = fm.temporaryDirectory.appendingPathComponent("cicada-ant-\(UUID().uuidString)", isDirectory: true)
        defer { try? fm.removeItem(at: scratch) }
        do {
            try fm.createDirectory(at: scratch, withIntermediateDirectories: true)
            let zip = scratch.appendingPathComponent(asset.name)
            try data.write(to: zip)
            guard try await run("/usr/bin/ditto", ["-x", "-k", zip.path, scratch.appendingPathComponent("x").path]) == 0
            else { throw Failure.unpack }
        } catch let failure as Failure {
            throw failure
        } catch {
            throw Failure.unpack
        }
        let unpacked = scratch.appendingPathComponent("x/ant")
        guard fm.isExecutableFile(atPath: unpacked.path),
              try await run("/usr/bin/codesign", ["--verify", "--strict", "-R=\(signerRequirement)", unpacked.path]) == 0
        else { throw Failure.signature }

        let target = directory.appendingPathComponent("ant")
        do {
            try fm.createDirectory(at: directory, withIntermediateDirectories: true)
            if fm.fileExists(atPath: target.path) { try fm.removeItem(at: target) }
            try fm.copyItem(at: unpacked, to: target)
            try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: target.path)
        } catch {
            throw Failure.place
        }
        return target
    }

    /// The environment `ant` runs under: a key in Cicada's own environment would outrank the sign-in in `ant`'s chain.
    static func environment(_ base: [String: String] = ProcessInfo.processInfo.environment) -> [String: String] {
        base.filter { !["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"].contains($0.key) }
    }

    /// `ant auth login`: it opens the person's browser and returns once they finish there (its own wait is 5 minutes).
    static func signIn(with binary: URL) async throws {
        let code = try await run(binary.path, ["auth", "login"], environment: environment())
        if code != 0 { throw Failure.signIn(code) }
    }

    private static let running = RunningProcess()

    /// Stops a sign-in still waiting for the browser (a second click starts a fresh one).
    static func cancel() { running.terminate() }

    @discardableResult
    static func run(_ path: String, _ arguments: [String], environment: [String: String]? = nil) async throws -> Int32 {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: path)
        process.arguments = arguments
        if let environment { process.environment = environment }
        // Nothing `ant` prints is kept: the output never reaches a log.
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.standardInput = FileHandle.nullDevice
        return try await withCheckedThrowingContinuation { continuation in
            process.terminationHandler = { finished in
                running.clear(finished)
                continuation.resume(returning: finished.terminationStatus)
            }
            do {
                try process.run()
                running.set(process)
            } catch {
                process.terminationHandler = nil
                continuation.resume(throwing: error)
            }
        }
    }
}

/// The one `ant` process the app may be waiting on.
private final class RunningProcess: @unchecked Sendable {
    private let lock = NSLock()
    private var process: Process?

    func set(_ process: Process) { lock.withLock { self.process = process } }
    func clear(_ process: Process) { lock.withLock { if self.process === process { self.process = nil } } }
    func terminate() { lock.withLock { process?.terminate(); process = nil } }
}
