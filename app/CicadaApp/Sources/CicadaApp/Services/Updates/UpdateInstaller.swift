import Foundation
import CicadaUI

/// A verified update, copied beside the installed app and waiting for the swap (G182).
struct StagedUpdate: Equatable, Sendable {
    let manifest: UpdateManifest
    /// `<folder>/.Cicada.app.update` — a hidden sibling, so the swap is a rename on one volume.
    let stagedApp: URL
    let installedApp: URL
}

/// What the helper leaves behind for the next launch (G182): `<CICADA_HOME>/update-failed.json` when a swap failed
/// (`installed` absent) or when the swap worked but the background service didn't start again (`installed: true`,
/// `service_stopped: true`).
struct UpdateFailureRecord: Codable, Equatable, Sendable {
    let version: String
    let reason: String
    var installed: Bool?
    var serviceStopped: Bool?

    enum CodingKeys: String, CodingKey {
        case version, reason, installed
        case serviceStopped = "service_stopped"
    }

    init(version: String, reason: String, installed: Bool? = nil, serviceStopped: Bool? = nil) {
        self.version = version
        self.reason = reason
        self.installed = installed
        self.serviceStopped = serviceStopped
    }
}

/// G182 — the helper's notes' one reader. Each is read once, then deleted, so it is said on the launch after it and
/// never again. `update-deferred.json` is the soft one: Sleep was writing when the helper looked, so nothing moved.
enum UpdateFailureMarker {
    static func url(home: URL) -> URL { home.appendingPathComponent("update-failed.json") }
    static func deferredURL(home: URL) -> URL { home.appendingPathComponent("update-deferred.json") }

    static func consume(home: URL, fileManager: FileManager = .default) -> UpdateFailureRecord? {
        guard let data = take(url(home: home), fileManager) else { return nil }
        return try? JSONDecoder().decode(UpdateFailureRecord.self, from: data)
    }

    /// The version whose install waited for Sleep, if the helper deferred one.
    static func consumeDeferral(home: URL, fileManager: FileManager = .default) -> String? {
        struct Deferral: Decodable { let version: String }
        guard let data = take(deferredURL(home: home), fileManager) else { return nil }
        return (try? JSONDecoder().decode(Deferral.self, from: data))?.version
    }

    private static func take(_ file: URL, _ fileManager: FileManager) -> Data? {
        guard let data = fileManager.contents(atPath: file.path) else { return nil }
        try? fileManager.removeItem(at: file)
        return data
    }
}

/// G182 — "is Sleep writing right now?", asked of the backend itself at hand-off rather than read from the Store's
/// cached status (which is nil before the first poll). Busy means `status == "running"` — the gate the app's own
/// write controls once used (`ProjectWriteGate.sleepRunning` now), wider than G177's `writing` because installing stops the backend and
/// would cut a drain between batches too — or `writing == true`, or `inboxTidy == true` (a real inbox tidy, ruling 29). Only nothing listening
/// means no cycle is running there (owner 2026-11-05): a slow answer, a dropped one or one that can't be read is busy, until `BackendSilence` says the backend is hung.
enum SleepProbe {
    enum Answer: Equatable, Sendable { case idle, busy, noAnswer, slow, ambiguous }

    static func isBusy(_ answer: Answer) -> Bool { answer == .busy || answer == .slow || answer == .ambiguous }

    static func statusURL(port: Int) -> URL { URL(string: "http://127.0.0.1:\(port)/sleep/status")! }

    static func classify(statusCode: Int?, body: Data?, error: Error?) -> Answer {
        if let error {
            if let u = error as? URLError {
                if [.cannotConnectToHost, .cannotFindHost, .notConnectedToInternet].contains(u.code) { return .noAnswer }
                if [.timedOut, .networkConnectionLost, .zeroByteResource].contains(u.code) { return .slow }
            }
            return .ambiguous
        }
        guard statusCode == 200, let body,
              let object = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any],
              let status = object["status"] as? String else { return .ambiguous }
        // Ruling 29: a running inbox tidy settles question by question; a restart would cut it (and its counts) short.
        let busy = status == "running" || (object["writing"] as? Bool) == true || (object["inboxTidy"] as? Bool) == true
        return busy ? .busy : .idle
    }

    /// One GET with the backend's bearer token (when the file exists) and the given timeout.
    static func live(port: Int, tokenFile: URL) -> @Sendable (Duration) async -> Answer {
        { timeout in
            do {
                let (data, response) = try await ask(statusURL(port: port), tokenFile: tokenFile, timeout: timeout)
                return classify(statusCode: (response as? HTTPURLResponse)?.statusCode, body: data, error: nil)
            } catch {
                return classify(statusCode: nil, body: nil, error: error)
            }
        }
    }

    /// One request to this Mac's own backend, a GET or (with a body) a POST.
    fileprivate static func ask(_ url: URL, body: Data? = nil, tokenFile: URL, timeout: Duration) async throws -> (Data, URLResponse) {
        let seconds = Double(timeout.components.seconds) + Double(timeout.components.attoseconds) / 1e18
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: seconds)
        if let body {
            request.httpMethod = "POST"
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let mayRead = !AppPasteboard.isRunningTests || APIClient.testMayReadToken(at: tokenFile)
        if mayRead, let raw = try? String(contentsOf: tokenFile, encoding: .utf8) {
            let token = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if !token.isEmpty { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        }
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = seconds
        config.connectionProxyDictionary = [:]
        // Under XCTest the probe never reaches the backend running on this Mac (as `APIClient.shared`).
        if AppPasteboard.isRunningTests { config.protocolClasses = [NoBackendURLProtocol.self] }
        let session = URLSession(configuration: config)
        defer { session.finishTasksAndInvalidate() }
        return try await session.data(for: request)
    }
}

/// Asks a reading Sleep to stop between two steps so an update can go in (G294, `POST /sleep/update/ask`). `nil` is no
/// answer, or a backend from before it knew the question: then the update waits as it always did.
enum SleepRoom: String, Sendable {
    case go, soon, wait

    static func ask(port: Int, tokenFile: URL) -> @Sendable (String, Duration) async -> SleepRoom? {
        { version, timeout in
            guard let body = try? JSONEncoder().encode(["version": version]),
                  let url = URL(string: "http://127.0.0.1:\(port)/sleep/update/ask"),
                  let (data, response) = try? await SleepProbe.ask(url, body: body, tokenFile: tokenFile, timeout: timeout),
                  (response as? HTTPURLResponse)?.statusCode == 200,
                  let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                  let state = object["state"] as? String else { return nil }
            return SleepRoom(rawValue: state)
        }
    }

    /// The update did not go in: a run that stopped for it goes on now rather than when its wait is up.
    static func done(port: Int, tokenFile: URL) -> @Sendable () async -> Void {
        {
            guard let url = URL(string: "http://127.0.0.1:\(port)/sleep/update/done") else { return }
            _ = try? await SleepProbe.ask(url, body: Data("{}".utf8), tokenFile: tokenFile, timeout: .seconds(2))
        }
    }
}

/// A backend that won't answer, told apart from one that is merely slow (owner 2026-11-05). Slow must never lose a
/// batch; hung must never block the update that may be its fix. Hung takes all of: three looks at least ten minutes
/// apart with no real answer between them, two hours from the first to now, and no running drain's record
/// (`$CICADA_HOME/sleep/<bank>/run.json`, rewritten at every batch commit) touched in those two hours. Two hours is
/// about seven of the longest batch measured (17 minutes), and being wrong costs at most that batch. The record is the
/// stronger signal because it is the drain's own progress: CPU can't tell a drain waiting on a model from a stuck one.
/// The looks live on disk so they outlast the app quitting between them; any real answer, or nothing listening, ends them.
enum BackendSilence {
    static let span: TimeInterval = 2 * 60 * 60
    static let looksNeeded = 3
    static let lookGap: TimeInterval = 10 * 60

    struct Record: Codable, Equatable, Sendable {
        var first: TimeInterval
        var last: TimeInterval
        var looks: Int
    }

    static func url(home: URL) -> URL { home.appendingPathComponent("update-backend-silent.json") }

    /// The series after one more look; nil once the backend has answered or nothing is listening.
    static func next(_ record: Record?, after answer: SleepProbe.Answer, now: TimeInterval) -> Record? {
        guard answer == .slow || answer == .ambiguous else { return nil }
        guard var record, record.first <= now else { return Record(first: now, last: now, looks: 1) }
        if now - record.last >= lookGap {
            record.last = now
            record.looks += 1
        }
        return record
    }

    static func isHung(_ record: Record?, now: TimeInterval, runningRecordTouched: TimeInterval?) -> Bool {
        guard let record, record.looks >= looksNeeded, now - record.first >= span else { return false }
        guard let runningRecordTouched else { return true }
        return now - runningRecordTouched >= span
    }

    /// When a drain's record saying `running` was last written, across every bank.
    static func newestRunningRecord(home: URL, fileManager fm: FileManager = .default) -> TimeInterval? {
        let root = home.appendingPathComponent("sleep")
        let banks = (try? fm.contentsOfDirectory(atPath: root.path)) ?? []
        return banks.compactMap { bank -> TimeInterval? in
            let file = root.appendingPathComponent(bank).appendingPathComponent("run.json")
            guard let data = fm.contents(atPath: file.path),
                  let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                  object["phase"] as? String == "running",
                  let touched = (try? fm.attributesOfItem(atPath: file.path))?[.modificationDate] as? Date else { return nil }
            return touched.timeIntervalSince1970
        }.max()
    }

    /// One look, recorded. True when this answer finds the backend hung.
    static func note(_ answer: SleepProbe.Answer, home: URL, now: Date = Date(), fileManager fm: FileManager = .default) -> Bool {
        let file = url(home: home)
        let held = fm.contents(atPath: file.path).flatMap { try? JSONDecoder().decode(Record.self, from: $0) }
        let seconds = now.timeIntervalSince1970
        guard let record = next(held, after: answer, now: seconds) else {
            try? fm.removeItem(at: file)
            return false
        }
        if record != held, let data = try? JSONEncoder().encode(record) { try? data.write(to: file, options: .atomic) }
        return isHung(record, now: seconds, runningRecordTouched: newestRunningRecord(home: home, fileManager: fm))
    }
}

/// G182 phase 5 — gets a release ready and hands the swap to a helper that outlives the app.
///
/// **Stage** (in the background, while the person keeps working): download the zip to `UpdatePartial`'s file, going on
/// from what an earlier try left there, verify the whole of it (`UpdateVerifier`), unzip it with `ditto`, check that what came out is this app — the same
/// bundle id, a release build, the version the manifest promised, a signature `codesign --verify --strict --deep`
/// accepts, and the same Apple team as the running app (`AppleTeam`) — then copy it to a hidden sibling of the installed app, with the manifest in a sidecar beside it so a
/// deferred install survives a relaunch (`recoverStaged`). Nothing the person runs has changed yet.
///
/// **Hand off** (as the app quits): write a small `/bin/sh` script (`helperScript`, pure and tested) and start it
/// detached (`DetachedSpawn`). It waits for this process to exit, asks the backend whether Sleep is writing (and
/// defers if so), stops the background service if one is installed, renames the installed app aside and the staged one
/// into place, moves the old copy to the Trash, starts the service again (three tries), and reopens the app when
/// asked. Any failure puts the old copy back and leaves `update-failed.json`. The new app rewrites `~/.cicada/bin`'s
/// launchers itself when it opens (`LauncherInstaller`), so the helper never touches them.
struct UpdateInstaller: Sendable {
    /// Fills the partial's file; true when it holds bytes from an earlier try.
    typealias Download = @Sendable (UpdateManifest, UpdatePartial, @escaping @Sendable (Double) -> Void) async throws -> Bool
    typealias Spawn = @Sendable ([String]) throws -> Void
    /// Whether the app at this path carries a Developer ID signature of this team.
    typealias SignedByTeam = @Sendable (URL, String) -> Bool

    static let unzipTimeout: Duration = .seconds(600)
    static let codesignTimeout: Duration = .seconds(300)
    static let toolEnvironment = ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
    /// Always this name — never the URL's last path component, which the manifest controls.
    static let downloadName = "Cicada.zip"
    /// `~/.Trash`; under XCTest the test home's (`CicadaRuntime.testHome`), so no test moves anything into the real one.
    static var defaultTrashDir: URL {
        (AppPasteboard.isRunningTests ? CicadaRuntime.testHome : FileManager.default.homeDirectoryForCurrentUser)
            .appendingPathComponent(".Trash")
    }

    enum Failure: Error, Equatable {
        case folderNotWritable(String)
        case download(String)
        /// It may pass by itself: what was downloaded is kept, and the next try goes on from there.
        case network(UpdateNetworkProblem, retryAfter: Duration?)
        case http(Int)
        case insecureRedirect
        case diskFull(needed: Int64)
        case cannotWrite
        case verify(UpdateVerifier.Failure)
        case unzip
        case noApp
        case wrongApp
        case notRelease
        case wrongVersion(found: String?, expected: String)
        case codesign
        case signerUnreadable
        case wrongTeam
        case stage
        case helper(String)

        /// A phrase that follows "Couldn't get the update ready: " (or "Couldn't start the update: ").
        var message: String {
            switch self {
            case .folderNotWritable(let folder): Copy.Updates.reasonFolderNotWritable(folder)
            case .download(let why): why
            case .network(let problem, _): problem.message
            case .http(let code): Copy.Updates.reasonHTTP(code)
            case .insecureRedirect: Copy.Updates.reasonInsecure
            case .diskFull(let needed): Copy.Updates.reasonDiskFull(needed)
            case .cannotWrite: Copy.Updates.reasonCannotWrite
            case .verify(let f): f.message
            case .unzip: Copy.Updates.reasonUnzip
            case .noApp: Copy.Updates.reasonNoApp
            case .wrongApp: Copy.Updates.reasonWrongApp
            case .notRelease: Copy.Updates.reasonNotRelease
            case .wrongVersion(let found, let expected): Copy.Updates.reasonWrongVersion(found: found, expected: expected)
            case .codesign: Copy.Updates.reasonCodesign
            case .signerUnreadable: Copy.Updates.reasonSignerUnreadable
            case .wrongTeam: Copy.Updates.reasonWrongTeam
            case .stage: Copy.Updates.reasonStage
            case .helper(let why): Copy.Updates.reasonHelper(why)
            }
        }
    }

    let installedApp: URL
    let bundleIdentifier: String?
    let publicKeyBase64: String?
    let cicadaHome: URL
    let port: Int
    let uid: uid_t
    let pid: Int32
    let launchAgentPlist: URL
    let trashDir: URL
    let workRoot: URL
    let download: Download
    let runner: AgentProcessRunning
    let spawn: Spawn
    let signer: AppleTeam.Signer
    let signedByTeam: SignedByTeam
    let freeSpace: @Sendable (URL) -> Int64?

    init(installedApp: URL, bundleIdentifier: String?, publicKeyBase64: String?, cicadaHome: URL,
         port: Int = CicadaRuntime.defaultPort,
         uid: uid_t = getuid(), pid: Int32 = ProcessInfo.processInfo.processIdentifier,
         launchAgentPlist: URL = BackendAgentPolicy.plistURL(),
         trashDir: URL = UpdateInstaller.defaultTrashDir,
         workRoot: URL = FileManager.default.temporaryDirectory.appendingPathComponent("CicadaUpdate"),
         download: @escaping Download = UpdateDownloader.download(),
         runner: AgentProcessRunning = LiveAgentProcessRunner(),
         spawn: @escaping Spawn = DetachedSpawn.run,
         signer: AppleTeam.Signer = AppleTeam.running(),
         signedByTeam: @escaping SignedByTeam = { AppleTeam.signed($0, by: $1) },
         freeSpace: @escaping @Sendable (URL) -> Int64? = UpdateDisk.freeSpace) {
        self.installedApp = installedApp.standardizedFileURL
        self.bundleIdentifier = bundleIdentifier
        self.publicKeyBase64 = publicKeyBase64
        self.cicadaHome = cicadaHome
        self.port = port
        self.uid = uid
        self.pid = pid
        self.launchAgentPlist = launchAgentPlist
        self.trashDir = trashDir
        self.workRoot = workRoot
        self.download = download
        self.runner = runner
        self.spawn = spawn
        self.signer = signer
        self.signedByTeam = signedByTeam
        self.freeSpace = freeSpace
    }

    // MARK: Paths

    static func stagedURL(installedApp: URL) -> URL {
        installedApp.deletingLastPathComponent().appendingPathComponent(".\(installedApp.lastPathComponent).update")
    }

    static func backupURL(installedApp: URL) -> URL {
        installedApp.deletingLastPathComponent().appendingPathComponent(".\(installedApp.lastPathComponent).old")
    }

    /// `.Cicada.app.update.json` — the staged copy's manifest, so a relaunch can adopt it without a new download.
    static func sidecarURL(stagedApp: URL) -> URL {
        stagedApp.deletingLastPathComponent().appendingPathComponent(stagedApp.lastPathComponent + ".json")
    }

    var logFile: URL { cicadaHome.appendingPathComponent("logs/update.log") }
    var helperPIDFile: URL { cicadaHome.appendingPathComponent("update-helper.pid") }
    var partial: UpdatePartial { UpdatePartial(home: cicadaHome) }
    var tokenFile: URL { cicadaHome.appendingPathComponent("api_token") }

    // MARK: Stage

    /// Download, verify, unzip, validate, copy beside the installed app. Throws `Failure` in plain words. The temporary
    /// folder is removed on every path; the download is kept only when the connection, or the disk, cut it short.
    func stage(_ manifest: UpdateManifest, progress: @escaping @Sendable (Double) -> Void) async throws -> StagedUpdate {
        let fm = FileManager.default
        let folder = installedApp.deletingLastPathComponent()
        // Fail before a byte is downloaded when the swap could never happen.
        guard fm.isWritableFile(atPath: folder.path) else { throw Failure.folderNotWritable(folder.path) }
        do { _ = try UpdateVerifier.publicKey(base64: publicKeyBase64) } catch { throw Failure.verify(.noPublicKey) }
        guard signer != .unreadable else { throw Failure.signerUnreadable }

        let work = workRoot.appendingPathComponent(UUID().uuidString)
        try? fm.createDirectory(at: work, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: work) }

        try await fetchVerified(manifest, progress: progress)
        let zip = partial.file

        let extracted = work.appendingPathComponent("extracted")
        try? fm.createDirectory(at: extracted, withIntermediateDirectories: true)
        let unzip = await runner.run(["/usr/bin/ditto", "-x", "-k", zip.path, extracted.path],
                                     environment: Self.toolEnvironment, timeout: Self.unzipTimeout)
        guard unzip.status == 0 else {
            // With no room to unzip, the checked download waits for some; one that won't open is no use.
            let full = isOutOfRoom(manifest)
            if !full { partial.discard() }
            throw full ? Failure.diskFull(needed: Self.unpackedRoom(manifest)) : Failure.unzip
        }
        partial.discard()   // ~230 MB the copy below doesn't need

        let apps = ((try? fm.contentsOfDirectory(at: extracted, includingPropertiesForKeys: nil)) ?? [])
            .filter { $0.pathExtension == "app" }
        guard apps.count == 1, let app = apps.first else { throw Failure.noApp }
        try Self.validate(info: Self.info(of: app), bundleIdentifier: bundleIdentifier, version: manifest.version)
        let codesign = await runner.run(["/usr/bin/codesign", "--verify", "--strict", "--deep", app.path],
                                        environment: Self.toolEnvironment, timeout: Self.codesignTimeout)
        guard codesign.status == 0 else { throw Failure.codesign }
        try Self.checkTeam(of: app, signer: signer, signedByTeam: signedByTeam)

        let staged = Self.stagedURL(installedApp: installedApp)
        let sidecar = Self.sidecarURL(stagedApp: staged)
        try? fm.removeItem(at: sidecar)
        if fm.fileExists(atPath: staged.path) { try? fm.removeItem(at: staged) }
        let copy = await runner.run(["/usr/bin/ditto", app.path, staged.path],
                                    environment: Self.toolEnvironment, timeout: Self.unzipTimeout)
        guard copy.status == 0, fm.fileExists(atPath: staged.appendingPathComponent("Contents/Info.plist").path) else {
            let full = isOutOfRoom(manifest)
            try? fm.removeItem(at: staged)
            throw full ? Failure.diskFull(needed: Self.unpackedRoom(manifest)) : Failure.stage
        }
        // Without the sidecar the copy still installs this session; it just isn't adopted after a relaunch.
        if let data = try? JSONEncoder().encode(manifest) { try? data.write(to: sidecar, options: .atomic) }
        return StagedUpdate(manifest: manifest, stagedApp: staged, installedApp: installedApp)
    }

    /// The whole file, checked from its first byte however many tries it took. One that fails after going on from an
    /// earlier try is deleted and fetched once more from zero; one that came in a single piece, or fails that second
    /// go, is deleted and reported.
    private func fetchVerified(_ manifest: UpdateManifest, progress: @escaping @Sendable (Double) -> Void) async throws {
        var partial = partial
        while true {
            do { try partial.prepare() } catch {
                throw UpdateDisk.isFull(error) ? Failure.diskFull(needed: manifest.size) : Failure.cannotWrite
            }
            let missing = manifest.size - partial.bytes(of: manifest)
            if let free = freeSpace(partial.folder), free < missing { throw Failure.diskFull(needed: missing - free) }
            let joined: Bool
            do {
                joined = try await download(manifest, partial, progress)
            } catch let f as Failure {
                if case .verify = f { partial.discard() }
                throw f
            } catch {
                throw Failure.download(error.localizedDescription)
            }
            do {
                return try UpdateVerifier.verify(file: partial.file, manifest: manifest, publicKeyBase64: publicKeyBase64)
            } catch let f as UpdateVerifier.Failure {
                let last = !joined || partial.note?.again == true
                partial.discard()
                if last { throw Failure.verify(f) }
                partial.again = true
                progress(0)
            }
        }
    }

    /// Unzipped, a release is about three times its zip.
    private static func unpackedRoom(_ manifest: UpdateManifest) -> Int64 { manifest.size * 3 }

    private func isOutOfRoom(_ manifest: UpdateManifest) -> Bool {
        freeSpace(partial.folder).map { $0 < Self.unpackedRoom(manifest) } ?? false
    }

    static func info(of app: URL) -> [String: Any]? {
        NSDictionary(contentsOf: app.appendingPathComponent("Contents/Info.plist")) as? [String: Any]
    }

    /// The extracted app is this app, a release, at the promised version — anything else is never staged.
    static func validate(info: [String: Any]?, bundleIdentifier: String?, version: String) throws {
        guard let info else { throw Failure.noApp }
        guard let expected = bundleIdentifier, !expected.isEmpty,
              (info["CFBundleIdentifier"] as? String) == expected else { throw Failure.wrongApp }
        guard (info[CicadaRuntime.distributionInfoKey] as? String) == "release" else { throw Failure.notRelease }
        let found = info["CFBundleShortVersionString"] as? String
        guard found == version else { throw Failure.wrongVersion(found: found, expected: version) }
    }

    /// A copy signed by an Apple team takes updates from that team only, and one that can't tell who signed it takes
    /// none. A copy with no team (a build made without a Developer ID) has nothing to compare.
    static func checkTeam(of app: URL, signer: AppleTeam.Signer, signedByTeam: SignedByTeam) throws {
        switch signer {
        case .noTeam: return
        case .unreadable: throw Failure.signerUnreadable
        case .team(let team): guard signedByTeam(app, team) else { throw Failure.wrongTeam }
        }
    }

    // MARK: Hand off

    /// Writes the helper and starts it detached. `relaunch` reopens the app after the swap ("Restart to update"); a
    /// quit-time install leaves it closed, as the person asked.
    func handOff(_ staged: StagedUpdate, relaunch: Bool, currentVersion: String?, sleepGate: SleepGate = .strict) throws {
        let fm = FileManager.default
        guard fm.fileExists(atPath: staged.stagedApp.path) else { throw Failure.stage }
        let plan = HelperPlan(
            pid: pid, installedApp: staged.installedApp.path, stagedApp: staged.stagedApp.path,
            backupApp: Self.backupURL(installedApp: staged.installedApp).path, trashDir: trashDir.path,
            version: staged.manifest.version, fromVersion: currentVersion, logFile: logFile.path,
            failureMarker: UpdateFailureMarker.url(home: cicadaHome).path,
            deferredMarker: UpdateFailureMarker.deferredURL(home: cicadaHome).path, pidFile: helperPIDFile.path,
            statusURL: SleepProbe.statusURL(port: port).absoluteString, tokenFile: tokenFile.path,
            launchAgentPlist: fm.fileExists(atPath: launchAgentPlist.path) ? launchAgentPlist.path : nil,
            uid: uid, relaunch: relaunch, sleepGate: sleepGate)
        do {
            try fm.createDirectory(at: workRoot, withIntermediateDirectories: true)
            let script = workRoot.appendingPathComponent("cicada-update-\(UUID().uuidString).sh")
            guard fm.createFile(atPath: script.path, contents: Data(Self.helperScript(plan).utf8),
                                attributes: [.posixPermissions: NSNumber(value: 0o700)]) else {
                throw CocoaError(.fileWriteUnknown, userInfo: [NSFilePathErrorKey: script.path])
            }
            try spawn(["/bin/sh", script.path])
        } catch let f as Failure {
            throw f
        } catch {
            throw Failure.helper(error.localizedDescription)
        }
    }

    /// At launch: a staged copy left by a deferred install is adopted — no new download — when its sidecar names a
    /// version newer than the running one and the copy's own Info.plist still says it is this app, a release, at that
    /// version (its files were checked when it was staged) and it still carries the running app's team. Anything else is removed with its sidecar. A copy a
    /// running helper is still using (its PID file names a live process) is left alone and not adopted.
    static func recoverStaged(installedApp: URL, helperPIDFile: URL, bundleIdentifier: String?, currentVersion: String?,
                              signer: AppleTeam.Signer = AppleTeam.running(),
                              signedByTeam: SignedByTeam = { AppleTeam.signed($0, by: $1) },
                              isAlive: (pid_t) -> Bool = { kill($0, 0) == 0 },
                              fileManager: FileManager = .default) -> StagedUpdate? {
        if let raw = fileManager.contents(atPath: helperPIDFile.path).map({ String(decoding: $0, as: UTF8.self) }),
           let helper = pid_t(raw.trimmingCharacters(in: .whitespacesAndNewlines)), helper > 0, isAlive(helper) {
            return nil
        }
        let staged = stagedURL(installedApp: installedApp)
        let sidecar = sidecarURL(stagedApp: staged)
        if fileManager.fileExists(atPath: staged.path),
           let data = fileManager.contents(atPath: sidecar.path),
           let manifest = try? JSONDecoder().decode(UpdateManifest.self, from: data),
           let offered = SemVer(manifest.version), let current = currentVersion.flatMap(SemVer.init), offered > current,
           (try? validate(info: info(of: staged), bundleIdentifier: bundleIdentifier, version: manifest.version)) != nil,
           (try? checkTeam(of: staged, signer: signer, signedByTeam: signedByTeam)) != nil {
            return StagedUpdate(manifest: manifest, stagedApp: staged, installedApp: installedApp)
        }
        if fileManager.fileExists(atPath: staged.path) { try? fileManager.removeItem(at: staged) }
        try? fileManager.removeItem(at: sidecar)
        return nil
    }

    // MARK: The helper script

    struct HelperPlan: Equatable, Sendable {
        var pid: Int32
        var installedApp: String
        var stagedApp: String
        var backupApp: String
        var trashDir: String
        var version: String
        var fromVersion: String?
        var logFile: String
        var failureMarker: String
        var deferredMarker: String
        var pidFile: String
        /// `http://127.0.0.1:<port>/sleep/status` — asked once more right before anything moves.
        var statusURL: String
        var tokenFile: String
        /// The background service's plist; nil leaves every `launchctl` line out of the script.
        var launchAgentPlist: String?
        var uid: uid_t
        var relaunch: Bool
        var sleepGate: SleepGate = .strict
        /// The helper has outlived the app, so nobody waits on this: long enough for a slow answer to arrive.
        var probeSeconds = 10
    }

    /// What the helper does with its last look at the backend. `strict` defers on anything but a clear idle or nothing
    /// listening. `hung` (`BackendSilence` found it so) still defers on a clear "running". `insisted`, only from the
    /// person's click on the line that says what it costs, doesn't ask.
    enum SleepGate: String, Sendable { case strict, hung, insisted }

    /// Half a second per poll; 120 polls is the minute the helper waits for the app to exit.
    static let quitPolls = 120
    /// launchd can refuse a bootstrap that races its own bootout: `install-backend-agent.sh`'s three tries, 1 s apart.
    static let bootstrapTries = 3

    /// The helper, as text. Every path is single-quoted (`LauncherInstaller.singleQuoted`, an embedded `'` spelled
    /// `'\''`); versions pass through `SemVer`, so only digits and dots reach the script and its JSON.
    ///
    /// - **Before anything moves:** the staged copy must still be there (an install script may have removed it — then
    ///   the helper steps aside quietly, no marker, no relaunch), the app must have exited (a minute at most), and the
    ///   backend must not be running a cycle (`curl` with the bearer token fed on stdin, never in argv). A cycle defers
    ///   the install: nothing moves, the staged copy stays for the next quit, `update-deferred.json` says why.
    /// - **The swap** is two renames inside the app's own folder (atomic on one volume): installed → `.Cicada.app.old`,
    ///   staged → installed. If something else put an app at the installed path in between, that app is left in place
    ///   and the helper steps aside. Only after the swap does the old copy go to the Trash — a move that may cross
    ///   volumes and may fail (the copy stays beside the app; the log says so).
    /// - **TERM** (logout, shutdown) puts the old copy back when it is out of place and restarts the service.
    /// - **The service** restarts with three tries; a service that won't start is written into `update-failed.json`
    ///   (`service_stopped`) so the next launch repairs it.
    static func helperScript(_ plan: HelperPlan) -> String {
        let q = LauncherInstaller.singleQuoted
        let version = SemVer(plan.version)?.description ?? "unknown"
        let from = plan.fromVersion.flatMap(SemVer.init)?.description ?? "unknown"
        let domain = "gui/\(plan.uid)"
        let sidecar = sidecarURL(stagedApp: URL(fileURLWithPath: plan.stagedApp)).path
        var s = """
        #!/bin/sh
        # Cicada updater (G182): written by Cicada.app as it quits, run once, detached from it.
        # Waits for the app to exit, swaps in the verified copy staged beside it, and moves the old copy to the Trash.
        # On any failure the old copy goes back where it was and the reason is left for the app to show once.
        trap '' HUP INT
        pid=\(plan.pid)
        app=\(q(plan.installedApp))
        staged=\(q(plan.stagedApp))
        sidecar=\(q(sidecar))
        backup=\(q(plan.backupApp))
        trash=\(q(plan.trashDir))
        log=\(q(plan.logFile))
        marker=\(q(plan.failureMarker))
        deferred=\(q(plan.deferredMarker))
        pidfile=\(q(plan.pidFile))
        statusurl=\(q(plan.statusURL))
        tokenfile=\(q(plan.tokenFile))
        version=\(q(version))
        relaunch=\(plan.relaunch ? 1 : 0)
        booted=0

        """
        if let plist = plan.launchAgentPlist {
            s += """
            plist=\(q(plist))
            service=\(q("\(domain)/\(BackendAgentPolicy.label)"))

            """
        }
        s += """
        /bin/mkdir -p "$(/usr/bin/dirname "$log")" "$(/usr/bin/dirname "$marker")"
        echo "$$" > "$pidfile"
        say() { printf '%s %s\\n' "$(/bin/date '+%Y-%m-%dT%H:%M:%S%z')" "$1" >> "$log"; }

        """
        if plan.launchAgentPlist != nil {
            s += """
            start_service() {
              if [ "$booted" != 1 ]; then return 0; fi
              booted=0
              tries=0
              while [ "$tries" -lt \(bootstrapTries) ]; do
                if /bin/launchctl bootstrap \(q(domain)) "$plist" >> "$log" 2>&1; then
                  say "started the background service again"
                  return 0
                fi
                tries=$((tries + 1))
                if [ "$tries" -lt \(bootstrapTries) ]; then /bin/sleep 1; fi
              done
              say "the background service did not start again"
              return 1
            }

            """
        } else {
            s += """
            start_service() { return 0; }

            """
        }
        s += """
        finish() {
          /bin/rm -f "$pidfile"
          if [ "$relaunch" = 1 ]; then /usr/bin/open "$app" >> "$log" 2>&1; fi
          /bin/rm -f "$0"
          exit "$1"
        }
        fail() {
          say "update to $version failed: $1"
          svc=''
          start_service || svc=', "service_stopped": true'
          printf '{"version": "%s", "reason": "%s"%s}\\n' "$version" "$1" "$svc" > "$marker"
          /bin/rm -rf "$staged" "$sidecar"
          finish 1
        }
        step_aside() {
          say "$1; leaving it be"
          start_service || :
          /bin/rm -f "$pidfile" "$0"
          exit 0
        }
        on_term() {
          say "stopped by the system"
          if [ ! -e "$app" ] && [ -d "$backup" ]; then /bin/mv "$backup" "$app" && say "put the old copy back"; fi
          start_service || :
          /bin/rm -f "$pidfile"
          exit 143
        }
        trap on_term TERM
        sleepgate=\(q(plan.sleepGate.rawValue))
        no_clear_answer() {
          if [ "$sleepgate" = hung ]; then
            say "the backend has given no answer across the bound and no drain moved; treating it as hung"
            return 1
          fi
          say "the backend gave no clear answer; treating Sleep as running"
          return 0
        }
        sleep_busy() {
          if [ "$sleepgate" = insisted ]; then
            say "the person chose to restart without waiting for Sleep"
            return 1
          fi
          if [ -r "$tokenfile" ]; then
            answer=$(printf 'header = "Authorization: Bearer %s"\\n' "$(/bin/cat "$tokenfile")" | /usr/bin/curl -fsS --noproxy '*' --max-time \(plan.probeSeconds) -K - "$statusurl" 2>/dev/null)
          else
            answer=$(/usr/bin/curl -fsS --noproxy '*' --max-time \(plan.probeSeconds) "$statusurl" 2>/dev/null)
          fi
          code=$?
          case "$code" in
            0) ;;
            7) return 1 ;;
            *) no_clear_answer; return $? ;;
          esac
          answer=$(printf '%s' "$answer" | /usr/bin/tr -d ' \\n')
          case "$answer" in
            *'"writing":true'*|*'"status":"running"'*|*'"inboxTidy":true'*) return 0 ;;
            *'"status":'*) return 1 ;;
            *) no_clear_answer; return $? ;;
          esac
        }

        say \(q("updating from \(from) to \(version)"))
        if [ ! -d "$staged" ]; then step_aside "the new copy is gone"; fi
        waited=0
        while kill -0 "$pid" 2>/dev/null; do
          if [ "$waited" -ge \(quitPolls) ]; then fail \(q(Copy.Updates.helperDidNotQuit)); fi
          /bin/sleep 0.5
          waited=$((waited + 1))
        done
        if [ ! -d "$staged" ]; then step_aside "the new copy is gone"; fi
        if sleep_busy; then
          say "Sleep is writing; the update waits for the next quit"
          printf '{"version": "%s"}\\n' "$version" > "$deferred"
          finish 0
        fi

        """
        if plan.launchAgentPlist != nil {
            s += """
            if [ -f "$plist" ] && /bin/launchctl bootout "$service" >> "$log" 2>&1; then
              booted=1
              say "stopped the background service"
            fi

            """
        }
        s += """
        /bin/rm -rf "$backup"
        if ! /bin/mv "$app" "$backup"; then fail \(q(Copy.Updates.helperMoveAside)); fi
        if [ -e "$app" ]; then
          /bin/mkdir -p "$trash"
          /bin/mv "$backup" "$trash/Cicada $(/bin/date '+%Y-%m-%d %H.%M.%S').app" >> "$log" 2>&1 || :
          /bin/rm -rf "$staged" "$sidecar"
          step_aside "another copy of Cicada was put in place meanwhile"
        fi
        if ! /bin/mv "$staged" "$app"; then
          if [ ! -e "$app" ]; then /bin/mv "$backup" "$app" || say "the old copy could not be put back; it is at $backup"; fi
          fail \(q(Copy.Updates.helperMoveIn))
        fi
        /bin/rm -f "$marker" "$deferred" "$sidecar"
        say "installed $version"
        if ! start_service; then
          printf '{"version": "%s", "reason": "%s", "installed": true, "service_stopped": true}\\n' "$version" \(q(Copy.Updates.helperServiceDidNotStart)) > "$marker"
        fi
        /bin/mkdir -p "$trash"
        /bin/mv "$backup" "$trash/Cicada $(/bin/date '+%Y-%m-%d %H.%M.%S').app" >> "$log" 2>&1 || say "the old copy stays at $backup"
        finish 0

        """
        return s
    }
}

/// G182 — starts the helper so it outlives the app. `posix_spawn` with `POSIX_SPAWN_SETSID` puts it in a session and
/// process group of its own, so nothing aimed at the app's group (a terminal's hang-up, launchd tidying the app's job)
/// reaches it; when the app exits it is re-parented to launchd and keeps running. Every inherited descriptor is closed
/// (`POSIX_SPAWN_CLOEXEC_DEFAULT`; stdin/out/err are `/dev/null`, the script logs to its own file), every signal is
/// back to its default (the app ignores SIGTERM for `TerminateOnSignal`, and a helper must not inherit that), and the
/// environment is a fixed PATH and HOME. Never waited on: the app quits right after.
enum DetachedSpawn {
    struct Failed: Error, LocalizedError {
        let code: Int32
        var errorDescription: String? { String(cString: strerror(code)) }
    }

    static let run: UpdateInstaller.Spawn = { argv in
        precondition(!argv.isEmpty)
        var attr: posix_spawnattr_t?
        posix_spawnattr_init(&attr)
        defer { posix_spawnattr_destroy(&attr) }
        let flags = POSIX_SPAWN_SETSID | POSIX_SPAWN_CLOEXEC_DEFAULT | POSIX_SPAWN_SETSIGDEF | POSIX_SPAWN_SETSIGMASK
        posix_spawnattr_setflags(&attr, Int16(flags))
        var noSignals = sigset_t()
        posix_spawnattr_setsigmask(&attr, &noSignals)
        var allSignals = ~sigset_t()
        posix_spawnattr_setsigdefault(&attr, &allSignals)

        var actions: posix_spawn_file_actions_t?
        posix_spawn_file_actions_init(&actions)
        defer { posix_spawn_file_actions_destroy(&actions) }
        posix_spawn_file_actions_addopen(&actions, 0, "/dev/null", O_RDONLY, 0)
        posix_spawn_file_actions_addopen(&actions, 1, "/dev/null", O_WRONLY, 0)
        posix_spawn_file_actions_addopen(&actions, 2, "/dev/null", O_WRONLY, 0)

        let env = ["PATH=/usr/bin:/bin:/usr/sbin:/sbin", "HOME=\(NSHomeDirectory())"]
        let cArgs = argv.map { strdup($0) } + [nil]
        let cEnv = env.map { strdup($0) } + [nil]
        defer {
            cArgs.forEach { free($0) }
            cEnv.forEach { free($0) }
        }
        var pid: pid_t = 0
        let rc = posix_spawn(&pid, argv[0], &actions, &attr, cArgs, cEnv)
        guard rc == 0 else { throw Failed(code: rc) }
    }
}
