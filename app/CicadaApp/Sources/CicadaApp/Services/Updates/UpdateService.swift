import AppKit
import Foundation
import Observation
import CicadaUI

/// Where the updater stands (G182). Every case is what Settings → General says in one line.
enum UpdateState: Equatable {
    case idle
    case checking
    case upToDate(checkedAt: Date)
    /// Newer, found by a check while automatic updates are off: the person chooses when to download it.
    case available(UpdateManifest)
    /// Newer, but this Mac's macOS is older than the release needs.
    case needsNewerMacOS(UpdateManifest, minimum: String)
    case downloading(UpdateManifest, progress: Double)
    /// The download stopped partway for a reason that can pass; it goes on by itself from `progress`.
    case waiting(UpdateManifest, progress: Double, UpdateNetworkProblem)
    /// Downloaded, verified and staged beside the installed app; installs when the person quits, or now on
    /// "Restart to update".
    case ready(UpdateManifest)
    case installing(UpdateManifest)
    /// The whole line to show, in words.
    case failed(String)
}

/// G182 phase 5 — the in-app updater: checks the release repo, gets a newer version ready in the background, and
/// installs it when the person quits (or at once, on "Restart to update").
///
/// **Only a release build** that runs from a real folder (`runtime.isRelease && runtime.launchersAreStable`) and
/// carries a release repo ever does any of this; anywhere else the service is inert — no check, no timer, no
/// observer — and Settings and the app menu hide it. A developer build never checks or updates itself.
///
/// **The switch is the gate.** *Install updates automatically* (`cicada.updates.automatic`, on by default) gates every
/// network call the app starts on its own: the check ~20 s after launch, one every 6 hours, and the background
/// download that follows a find. With it off, only the app menu's *Check for Updates…* looks, and a found update waits
/// for the person's Download.
///
/// **A dropped download goes on by itself (2026-12-21)** from the bytes it has (`UpdatePartial`): after a wait that
/// grows (`UpdateBackoff`), as soon as the connection is back, and after a relaunch, where the first check finds the
/// same version again. Turning the switch off ends the waits of a download the app started.
///
/// **Never while Sleep writes.** Installing stops the background service (the helper boots it out to swap the
/// bundle it runs from), which would cut a cycle mid-stage — the G85 smear. Three looks, freshest last: the Store's
/// cached status disables "Restart to update" (DR-41); at hand-off the backend is asked directly (`SleepProbe` — the
/// cache is nil before the first poll); and the helper asks once more right before anything moves. A slow answer is
/// busy; only `BackendSilence` calls a backend hung, and only the person's click on the line that names the cost goes
/// past a Sleep still reading (owner 2026-11-05). A quit never does. "Restart to update" while Sleep reads asks the run
/// to stop between two steps (`SleepRoom`, G294); the new version's backend goes on with it by itself. A deferred install
/// keeps its staged copy, and the next launch adopts it (`UpdateInstaller.recoverStaged`) — no second download.
///
/// **Not at logout or shutdown.** A quit macOS starts on its way down (`NSWorkspace.willPowerOffNotification`)
/// installs nothing: the helper would be stopped mid-swap. The staged copy waits for the next quit.
///
/// **After an update** (the first launch on a new version, or a helper that said so) a background service whose plist
/// exists but which launchd isn't running is installed again once (`BackendAgentService.reinstallIfStopped`).
@MainActor
@Observable
final class UpdateService {
    static let automaticKey = "cicada.updates.automatic"
    static let firstCheckDelay: Duration = .seconds(20)
    static let checkInterval: Duration = .seconds(6 * 60 * 60)
    /// The version this app last launched as — a change means "just updated" (the service repair's trigger).
    static let lastLaunchedKey = "cicada.updates.lastLaunchedVersion"
    static let handOffProbeTimeout: Duration = .seconds(2)
    static let quitProbeTimeout: Duration = .milliseconds(1500)
    /// How often a run that said "soon" is asked again, and for how long: 95 in 100 steps end within 13 minutes.
    static let roomInterval: Duration = .seconds(15)
    static let roomAsks = 180

    /// Every effect the service has on the world, injected so tests drive the state machine with fakes.
    struct Dependencies {
        var check: @MainActor () async throws -> UpdateCheckResult
        var stage: @MainActor (UpdateManifest, @escaping @Sendable (Double) -> Void) async throws -> StagedUpdate
        /// Writes and starts the helper; the Bool is "reopen Cicada afterwards".
        var handOff: @MainActor (StagedUpdate, Bool, UpdateInstaller.SleepGate) throws -> Void
        var terminate: @MainActor () -> Void
        var consumeFailure: @MainActor () -> UpdateFailureRecord?
        /// The version the helper left waiting for Sleep (`update-deferred.json`), read once.
        var consumeDeferral: @MainActor () -> String? = { nil }
        /// Adopts a staged copy a deferred install left behind, or removes a stale one.
        var recoverStaged: @MainActor () -> StagedUpdate?
        /// `ProjectWriteGate.sleepRunning` over the Store's status — the cached answer, for the button. The whole run,
        /// not G177's write window: installing stops the backend, which ends a drain between its batches too.
        var isSleepWriting: @MainActor () -> Bool
        /// The backend asked directly, with a timeout (`SleepProbe`).
        var probeSleep: @Sendable (Duration) async -> SleepProbe.Answer = { _ in .noAnswer }
        /// Asks a reading Sleep to stop between two steps, for this version (`SleepRoom`).
        var askRoom: @Sendable (String, Duration) async -> SleepRoom? = { _, _ in nil }
        var roomDone: @Sendable () async -> Void = {}
        var roomWait: @Sendable () async -> Void = { try? await Task.sleep(for: UpdateService.roomInterval) }
        /// One look recorded on disk (`BackendSilence`); true when it finds the backend hung.
        var noteBackendLook: @MainActor (SleepProbe.Answer) -> Bool = { _ in false }
        /// `BackendAgentService.reinstallIfStopped`: true when the service runs afterwards.
        var repairService: @MainActor () async -> Bool = { true }
        /// The part of an update already on disk.
        var kept: @MainActor () -> UpdatePartial.Kept? = { nil }
        var isOnline: @Sendable () async -> Bool = { true }
        /// Waits before a retry; the Bool ends the wait as soon as a lost connection is back.
        var retryWait: @Sendable (Duration, Bool) async -> Void = { delay, _ in try? await Task.sleep(for: delay) }
        var sleep: @Sendable (Duration) async throws -> Void = { try await Task.sleep(for: $0) }
        var now: @MainActor () -> Date = { Date() }
    }

    private(set) var state: UpdateState = .idle
    /// The swap that failed while the app was closed (`update-failed.json`), read once at launch; said for this session.
    private(set) var lastInstallFailure: UpdateFailureRecord?
    /// The version whose install the helper deferred because Sleep was writing — said beside the ready line.
    private(set) var deferredVersion: String?
    /// "Restart to update" was turned down by the backend's fresh answer; cleared by the next restart that goes ahead.
    private(set) var sleepRefusedRestart = false
    /// "Restart to update" was pressed while Sleep reads: the run stops at its next step, then this installs (G294).
    private(set) var makingRoom = false
    /// Persisted per viewer. Turning it on is the person's own click, so it looks right away.
    var automatic: Bool {
        didSet {
            guard automatic != oldValue else { return }
            defaults.set(automatic, forKey: Self.automaticKey)
            if automatic { Task { await self.check(userInitiated: false) } }
        }
    }
    /// False in a developer build, a copy run from a disk image or a translocated download, or a release missing its
    /// repo: nothing runs and nothing shows.
    let isActive: Bool
    let currentVersion: String?

    @ObservationIgnored private let deps: Dependencies
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private var staged: StagedUpdate?
    @ObservationIgnored private var scheduler: Task<Void, Never>?
    /// The wait before the next try; *Check for Updates…* ends it early.
    @ObservationIgnored private var retry: Task<Void, Never>?
    /// Why the last check failed, when it may pass by itself.
    @ObservationIgnored private var checkProblem: UpdateNetworkProblem?
    @ObservationIgnored private var terminateObserver: NSObjectProtocol?
    @ObservationIgnored private var powerOffObserver: NSObjectProtocol?
    @ObservationIgnored private var handedOff = false
    @ObservationIgnored private(set) var poweringOff = false
    /// The launch-time service repair, kept so tests can await it.
    @ObservationIgnored private(set) var repairTask: Task<Void, Never>?

    init(runtime: CicadaRuntime, repoConfigured: Bool, currentVersion: String?,
         defaults: UserDefaults = .standard, dependencies: Dependencies) {
        isActive = Self.isActive(runtime: runtime, repoConfigured: repoConfigured)
        self.currentVersion = currentVersion
        self.defaults = defaults
        self.deps = dependencies
        automatic = defaults.object(forKey: Self.automaticKey) as? Bool ?? true
    }

    static func isActive(runtime: CicadaRuntime, repoConfigured: Bool) -> Bool {
        runtime.isRelease && runtime.launchersAreStable && repoConfigured
    }

    /// True once `start()` armed the timer — never in an inert build.
    var isScheduled: Bool { scheduler != nil }

    // MARK: Launch

    /// Once per launch: say a failed swap, adopt (or tidy) a staged copy, repair the service after an update, hook
    /// quit and power-off, and arm the schedule. Inert builds return at once.
    func start() {
        guard isActive, scheduler == nil else { return }
        let failure = deps.consumeFailure()
        lastInstallFailure = failure
        deferredVersion = deps.consumeDeferral()
        if let recovered = deps.recoverStaged() {
            staged = recovered
            state = .ready(recovered.manifest)
        }
        let previous = defaults.string(forKey: Self.lastLaunchedKey)
        if let currentVersion { defaults.set(currentVersion, forKey: Self.lastLaunchedKey) }
        let justUpdated = previous != nil && previous != currentVersion
        if failure?.serviceStopped == true || justUpdated {
            repairTask = Task { await self.repairServiceOnce(after: failure) }
        }
        terminateObserver = NotificationCenter.default.addObserver(
            forName: NSApplication.willTerminateNotification, object: nil, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.appWillTerminate() }
        }
        powerOffObserver = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.willPowerOffNotification, object: nil, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.systemWillPowerOff() }
        }
        let sleep = deps.sleep
        scheduler = Task { [weak self] in
            try? await sleep(Self.firstCheckDelay)
            while !Task.isCancelled {
                guard let self else { return }
                await self.scheduledTick()
                try? await sleep(Self.checkInterval)
            }
        }
    }

    /// The background service, put back once if an update left it stopped — never while Sleep may be writing (an
    /// install stops the app's own backend child). A repaired service retires the "didn't start again" sentence.
    private func repairServiceOnce(after failure: UpdateFailureRecord?) async {
        guard !deps.isSleepWriting(), !SleepProbe.isBusy(await deps.probeSleep(Self.handOffProbeTimeout)) else { return }
        let running = await deps.repairService()
        if running, failure?.installed == true, lastInstallFailure == failure { lastInstallFailure = nil }
    }

    /// Logout, restart or shutdown is on its way: the quit that follows installs nothing.
    func systemWillPowerOff() { poweringOff = true }

    /// One turn of the schedule: a check only while the switch is on.
    func scheduledTick() async {
        // A ready update counts its looks here too, so a hung backend reaches the bound while the app stays open.
        if case .ready = state, staged != nil { _ = deps.noteBackendLook(await deps.probeSleep(Self.handOffProbeTimeout)) }
        guard automatic else { return }
        await check(userInitiated: false)
        // Cicada opened before the Wi-Fi was up: with part of an update on disk, the check is tried again too, or the
        // rest would wait six hours.
        var backoff = UpdateBackoff()
        while automatic, deps.kept() != nil, case .failed = state, let problem = checkProblem {
            let online = await deps.isOnline()
            guard let delay = backoff.next(after: problem, online: online) else { return }
            await wait(delay, after: problem)
            guard case .failed = state else { return }
            await check(userInitiated: false)
        }
    }

    private func wait(_ delay: Duration, after problem: UpdateNetworkProblem) async {
        let deps = deps
        // A server that turned the request away wants the whole wait, whatever the connection does.
        let endsOnReconnect = if case .refused = problem { false } else { true }
        let task = Task { await deps.retryWait(delay, endsOnReconnect) }
        retry = task
        await task.value
        retry = nil
    }

    // MARK: Check, download, install

    /// `userInitiated` is the app menu's item: it checks whatever the switch says. A check never interrupts a
    /// download, a staged update or an install; asked for while a download waits, it goes on at once.
    func check(userInitiated: Bool) async {
        guard isActive, userInitiated || automatic else { return }
        switch state {
        case .checking, .downloading, .ready, .installing: return
        case .waiting:
            if userInitiated { retry?.cancel() }
            return
        default: break
        }
        state = .checking
        checkProblem = nil
        do {
            switch try await deps.check() {
            case .upToDate:
                state = .upToDate(checkedAt: deps.now())
            case .needsNewerMacOS(let manifest, let minimum):
                state = .needsNewerMacOS(manifest, minimum: minimum)
            case .available(let manifest):
                state = .available(manifest)
                if automatic { await fetch(manifest, startedByApp: true) }
            }
        } catch {
            var failure = UpdateChecker.Failure.from(error)
            if case .network(let problem) = failure {
                let named = await deps.isOnline() ? problem : .offline
                failure = .network(named)
                checkProblem = named
            }
            state = .failed(Copy.Updates.checkFailed(failure.message))
        }
    }

    /// The person's Download.
    func download() async {
        guard isActive, case .available(let manifest) = state else { return }
        await fetch(manifest, startedByApp: false)
    }

    /// Download, verify and stage the found version, going on after a drop until it is done or the tries are used up.
    private func fetch(_ manifest: UpdateManifest, startedByApp: Bool) async {
        var backoff = UpdateBackoff()
        while true {
            let before = bytes(of: manifest)
            state = .downloading(manifest, progress: fraction(before, of: manifest))
            do {
                staged = try await deps.stage(manifest) { [weak self] fraction in
                    Task { @MainActor in self?.progressed(manifest, fraction) }
                }
                state = .ready(manifest)
                return
            } catch UpdateInstaller.Failure.network(let problem, let retryAfter) {
                let online = await deps.isOnline()
                let named = online ? problem : .offline
                let have = bytes(of: manifest)
                let progress = fraction(have, of: manifest)
                guard let delay = backoff.next(after: named, online: online, gained: have - before,
                                               retryAfter: retryAfter) else {
                    state = .failed(Copy.Updates.stopped(manifest.version, percent: Copy.Updates.percent(progress), named,
                                                         automatic: automatic))
                    return
                }
                state = .waiting(manifest, progress: progress, named)
                await wait(delay, after: named)
                if startedByApp, !automatic {
                    state = .available(manifest)
                    return
                }
            } catch {
                let reason = (error as? UpdateInstaller.Failure)?.message ?? error.localizedDescription
                state = .failed(Copy.Updates.downloadFailed(reason))
                return
            }
        }
    }

    private func bytes(of manifest: UpdateManifest) -> Int64 {
        deps.kept().map { $0.manifest.sha256 == manifest.sha256 ? $0.bytes : 0 } ?? 0
    }

    private func fraction(_ bytes: Int64, of manifest: UpdateManifest) -> Double {
        Double(bytes) / Double(max(manifest.size, 1))
    }

    /// Forward by whole percents, or back to nothing when the file starts over.
    private func progressed(_ manifest: UpdateManifest, _ fraction: Double) {
        guard case .downloading(let current, let shown) = state, current == manifest else { return }
        let next = min(max(fraction, 0), 1)
        if next == 0 || Copy.Updates.percent(next) > Copy.Updates.percent(shown) { state = .downloading(manifest, progress: next) }
    }

    /// "Restart to update": ask the backend fresh, hand off with relaunch, then quit through the normal flow (a held
    /// Inbox answer is still sent, the backend child still stopped). While Sleep reads, the run is asked for room and
    /// this waits for its next step, the app still in use. Deferred with a sentence when it won't, or the backend won't say.
    func restartToUpdate() async {
        guard isActive, !handedOff, !makingRoom, case .ready(let manifest) = state else { return }
        let answer = await deps.probeSleep(Self.handOffProbeTimeout)
        // The state may have moved while the backend answered.
        guard !handedOff, state == .ready(manifest) else { return }
        if let gate = sleepGate(after: answer) { return install(manifest, gate: gate) }
        makingRoom = true
        let room = await roomMade(for: manifest)
        makingRoom = false
        guard !handedOff, state == .ready(manifest) else { return }
        guard room else {
            sleepRefusedRestart = true
            return
        }
        install(manifest, gate: .strict)
        if !handedOff { await deps.roomDone() }
    }

    /// True once the run has stopped for this version and the backend itself says nothing of Sleep runs. A few answers
    /// missing in a row, a "no", or a step that never ends is a no.
    private func roomMade(for manifest: UpdateManifest) async -> Bool {
        var missed = 0
        for _ in 0..<Self.roomAsks {
            let said = await deps.askRoom(manifest.version, Self.handOffProbeTimeout)
            guard !handedOff, state == .ready(manifest) else { return false }
            switch said {
            case .go: return !SleepProbe.isBusy(await deps.probeSleep(Self.handOffProbeTimeout))
            case .wait: return false
            case .soon: missed = 0
            case nil:
                missed += 1
                if missed == 3 { return false }
            }
            await deps.roomWait()
        }
        return false
    }

    /// The person read the line and went ahead: at most the batch in progress is lost, and it is read again.
    func restartAnyway() {
        guard isActive, !handedOff, case .ready(let manifest) = state else { return }
        install(manifest, gate: .insisted)
    }

    /// The helper's gate for this answer, or nil to wait. Never `insisted`: only `restartAnyway` is.
    private func sleepGate(after answer: SleepProbe.Answer) -> UpdateInstaller.SleepGate? {
        if deps.noteBackendLook(answer) { return .hung }
        return deps.isSleepWriting() || SleepProbe.isBusy(answer) ? nil : .strict
    }

    private func install(_ manifest: UpdateManifest, gate: UpdateInstaller.SleepGate) {
        guard let staged else { return }
        do {
            try deps.handOff(staged, true, gate)
            handedOff = true
            sleepRefusedRestart = false
            state = .installing(manifest)
            deps.terminate()
        } catch {
            let reason = (error as? UpdateInstaller.Failure)?.message ?? error.localizedDescription
            state = .failed(Copy.Updates.installStartFailed(reason))
        }
    }

    /// The person quit with an update ready: hand off without relaunch. While Sleep writes, or while macOS logs out
    /// or shuts down, nothing is installed. The backend is asked fresh, blocking the quit for at most ~1.5 s (a
    /// notification handler can't await); the helper asks again before anything moves.
    func appWillTerminate() {
        guard isActive, !handedOff, !poweringOff, case .ready = state, let staged else { return }
        guard let gate = sleepGate(after: probeBlocking(Self.quitProbeTimeout)) else { return }
        if (try? deps.handOff(staged, false, gate)) != nil { handedOff = true }
    }

    /// The async probe, waited for on this thread. The probe runs off the main actor (a detached task on the global
    /// executor), so blocking here can't deadlock it; no answer in time counts as slow.
    private func probeBlocking(_ timeout: Duration) -> SleepProbe.Answer {
        final class Box: @unchecked Sendable { var answer: SleepProbe.Answer = .slow }
        let box = Box()
        let done = DispatchSemaphore(value: 0)
        let probe = deps.probeSleep
        Task.detached {
            box.answer = await probe(timeout)
            done.signal()
        }
        let seconds = Double(timeout.components.seconds) + Double(timeout.components.attoseconds) / 1e18
        return done.wait(timeout: .now() + seconds + 0.5) == .timedOut ? .slow : box.answer
    }

    // MARK: Live wiring

    /// The real thing, from this app's Info.plist (`CicadaUpdateRepo`, `CicadaUpdatePublicKey`) and runtime.
    static func live(runtime: CicadaRuntime = .current,
                     info: @escaping (String) -> Any? = { Bundle.main.object(forInfoDictionaryKey: $0) },
                     isSleepWriting: @escaping @MainActor () -> Bool,
                     repairService: @escaping @MainActor () async -> Bool) -> UpdateService {
        let repo = (info(UpdateChecker.repoInfoKey) as? String)?.trimmingCharacters(in: .whitespaces)
        let version = (info("CFBundleShortVersionString") as? String)?.trimmingCharacters(in: .whitespaces)
        let checker = UpdateChecker(repo: repo, currentVersion: version)
        let bundleIdentifier = info("CFBundleIdentifier") as? String ?? Bundle.main.bundleIdentifier
        let installer = UpdateInstaller(
            installedApp: URL(fileURLWithPath: runtime.bundlePath), bundleIdentifier: bundleIdentifier,
            publicKeyBase64: info(UpdateVerifier.publicKeyInfoKey) as? String,
            cicadaHome: runtime.cicadaHome, port: runtime.port)
        let deps = Dependencies(
            check: {
                let result = try await checker.check()
                if result == .upToDate { installer.partial.discard() }
                return result
            },
            stage: { manifest, progress in try await installer.stage(manifest, progress: progress) },
            handOff: { staged, relaunch, gate in
                try installer.handOff(staged, relaunch: relaunch, currentVersion: version, sleepGate: gate)
            },
            terminate: { NSApp.terminate(nil) },
            consumeFailure: { UpdateFailureMarker.consume(home: runtime.cicadaHome) },
            consumeDeferral: { UpdateFailureMarker.consumeDeferral(home: runtime.cicadaHome) },
            recoverStaged: {
                installer.partial.tidy(currentVersion: version)
                return UpdateInstaller.recoverStaged(installedApp: installer.installedApp, helperPIDFile: installer.helperPIDFile,
                                              bundleIdentifier: bundleIdentifier, currentVersion: version,
                                              signer: installer.signer, signedByTeam: installer.signedByTeam)
            },
            isSleepWriting: isSleepWriting,
            probeSleep: SleepProbe.live(port: runtime.port, tokenFile: installer.tokenFile),
            askRoom: SleepRoom.ask(port: runtime.port, tokenFile: installer.tokenFile),
            roomDone: SleepRoom.done(port: runtime.port, tokenFile: installer.tokenFile),
            noteBackendLook: { BackendSilence.note($0, home: runtime.cicadaHome) },
            repairService: repairService, kept: { installer.partial.kept }, isOnline: UpdateNetwork.isOnline,
            retryWait: UpdateNetwork.wait)
        return UpdateService(runtime: runtime, repoConfigured: UpdateChecker.isValidRepo(repo), currentVersion: version,
                             dependencies: deps)
    }
}
