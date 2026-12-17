import AppKit
import CicadaUI
import CoreGraphics
import LocalAuthentication
import Observation

/// What macOS said. `noLock`: this Mac has no password, so there is nothing to ask with. `refused`: anything else that
/// is not a yes (cancelled, failed, timed out).
enum AppLockAnswer: Equatable, Sendable { case ok, noLock, refused }

/// The outside world the lock reads, so a test runs every case with no prompt, no clock and no window.
struct AppLockSystem {
    var ask: @MainActor (_ reason: String) async -> AppLockAnswer
    var idleSeconds: @MainActor () -> TimeInterval
    /// Cicada is the app in front with its window showing. The prompt is never raised otherwise: a copy that opened
    /// behind the person's work must not put a password panel over it.
    var isFront: @MainActor () -> Bool
    var now: @MainActor () -> Date = { Date() }
}

/// G275 — the Mac's app lock (owner 2026-12-10: "like a bank or passwords app"), off until the person turns it on.
///
/// **It guards the window and nothing else.** Capture, the watchers, the backend, Sleep, the notch, hooks, the CLI and
/// agents never read it. The main window's views start and drive the capture readers (`CicadaApp.launch`, its
/// `.onChange`s), so a locked window is covered, never torn down, hidden or closed (`AppLockGate`, `AppLockCovers`).
///
/// **It is not encryption.** The memory stays plain files that any program running as the person can read, so the lock
/// can never keep them from their own data: the Mac's password always opens it, a Mac with no password opens without
/// asking, and the switch is an ordinary preference.
///
/// Locks: at launch; when the screen locks, the Mac sleeps or another user switches in; after `idleLimit` with no
/// input to the Mac; and `closedGrace` after the window is closed. The prompt is raised by itself once per lock, when
/// Cicada is in front; a person who dismisses it is left with the Unlock button, never asked in a loop.
@MainActor
@Observable
final class AppLock {
    static let key = "cicada.appLock"
    static let idleLimit: TimeInterval = 15 * 60
    static let closedGrace: TimeInterval = 2 * 60

    private(set) var isOn: Bool
    private(set) var isLocked: Bool
    private(set) var isAsking = false
    /// Said in the Settings row when the switch could not be turned on.
    private(set) var problem: String?

    /// Every lock and unlock, after the state moved (`AppLockCovers`).
    @ObservationIgnored var onChange: (() -> Void)?
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let system: AppLockSystem
    @ObservationIgnored private let idleLimit: TimeInterval
    /// Raised by each lock, spent by its one automatic prompt.
    @ObservationIgnored private var armed = true
    /// Counts locks: a yes given to a prompt raised before the latest one opens nothing.
    @ObservationIgnored private var round = 0
    @ObservationIgnored private var openedAt: Date
    @ObservationIgnored private var idleWait: Task<Void, Never>?
    @ObservationIgnored private var closedWait: Task<Void, Never>?

    init(defaults: UserDefaults = .standard, system: AppLockSystem, idleLimit: TimeInterval = AppLock.idleLimit) {
        self.defaults = defaults
        self.system = system
        self.idleLimit = idleLimit
        let on = defaults.bool(forKey: Self.key)
        isOn = on
        isLocked = on
        openedAt = system.now()
    }

    func lock() {
        guard isOn else { return }
        round += 1
        armed = true
        idleWait?.cancel()
        isLocked = true
        numbersShown = false
        onChange?()
    }

    /// Cicada came to the front, or the Mac's screen was unlocked with it there.
    func cameToFront() {
        guard isLocked, armed, !isAsking, system.isFront() else { return }
        Task { await unlock() }
    }

    func unlock() async {
        guard isLocked, let answer = await ask(Copy.AppLock.openReason), answer != .refused else { return }
        open()
    }

    /// Both ways ask first: on proves the prompt works before anything depends on it, off keeps someone at an open
    /// window from removing the lock.
    func setOn(_ on: Bool) async {
        guard on != isOn, !isLocked else { return }
        problem = nil
        guard let answer = await ask(on ? Copy.AppLock.turnOnReason : Copy.AppLock.turnOffReason),
              answer != .refused else { return }
        if on, answer == .noLock {
            problem = Copy.AppLock.needsPassword
            return
        }
        isOn = on
        defaults.set(on, forKey: Self.key)
        open()
    }

    // MARK: Asking again (ruling 111c)

    /// Touch ID or the password once more, right before an act someone at an open window shouldn't be able to do: each
    /// of `AppLockTests.testEverySensitiveActAsksFirst`'s. Only with the lock on; off, the person chose no questions.
    func confirm(_ reason: String) async -> Bool {
        guard isOn else { return true }
        guard !isLocked, let answer = await ask(reason) else { return false }
        return answer != .refused
    }

    /// Numbers Cicada keeps out of the memory (ruling 55) draw by themselves, and a prompt never comes up unasked, so
    /// with the lock on they read "a number" until the person presses Show numbers. One yes lasts until the next lock.
    private(set) var numbersShown = false
    var showsNumbers: Bool { !isOn || numbersShown }

    func showNumbers() async {
        if await confirm(Copy.AppLock.numbersReason) { numbersShown = true }
    }

    /// One prompt at a time. `nil` when one is already up, or the Mac locked while this one was.
    private func ask(_ reason: String) async -> AppLockAnswer? {
        guard !isAsking else { return nil }
        isAsking = true
        armed = false
        let asked = round
        let answer = await system.ask(reason)
        isAsking = false
        return asked == round ? answer : nil
    }

    private func open() {
        isLocked = false
        openedAt = system.now()
        onChange?()
        watchIdle()
    }

    // MARK: Idle and the closed window

    /// Locks when the Mac has been idle long enough; otherwise the seconds until it could be. Time before the last
    /// unlock never counts: Touch ID is not input, so a fresh unlock could otherwise lock again at once.
    func idleCheck() -> TimeInterval? {
        guard isOn, !isLocked else { return nil }
        let idle = min(system.idleSeconds(), system.now().timeIntervalSince(openedAt))
        guard idle >= idleLimit else { return max(idleLimit - idle, 1) }
        lock()
        return nil
    }

    private func watchIdle() {
        idleWait?.cancel()
        idleWait = Task { [weak self] in
            while !Task.isCancelled, let wait = self?.idleCheck() {
                try? await Task.sleep(for: .seconds(wait))
            }
        }
    }

    /// Locks while the window is away rather than as it opens, so a reopened window's first frame is already the lock.
    func windowClosed(grace: TimeInterval = AppLock.closedGrace) {
        guard isOn else { return }
        closedWait?.cancel()
        closedWait = Task { [weak self] in
            try? await Task.sleep(for: .seconds(grace))
            if !Task.isCancelled { self?.lock() }
        }
    }

    func windowOpened() { closedWait?.cancel() }
}

// MARK: - macOS

extension AppLock {
    static let shared = AppLock(system: .live, idleLimit: AppLockSystem.verifyCopy?.idleLimit ?? idleLimit)

    /// What locks it and what brings the prompt. Called once, from the app's launch.
    func observeMac() {
        let distributed = DistributedNotificationCenter.default(), workspace = NSWorkspace.shared.notificationCenter
        let app = NotificationCenter.default
        func on(_ center: NotificationCenter, _ name: Notification.Name, _ act: @escaping @MainActor () -> Void) {
            center.addObserver(forName: name, object: nil, queue: .main) { _ in MainActor.assumeIsolated { act() } }
        }
        on(distributed, Notification.Name("com.apple.screenIsLocked")) { [weak self] in self?.lock() }
        on(distributed, Notification.Name("com.apple.screenIsUnlocked")) { [weak self] in self?.cameToFront() }
        on(workspace, NSWorkspace.willSleepNotification) { [weak self] in self?.lock() }
        on(workspace, NSWorkspace.sessionDidResignActiveNotification) { [weak self] in self?.lock() }
        on(app, NSApplication.didBecomeActiveNotification) { [weak self] in self?.cameToFront() }
        on(app, NSWindow.didBecomeKeyNotification) { [weak self] in self?.cameToFront() }
        app.addObserver(forName: NSWindow.willCloseNotification, object: nil, queue: .main) { [weak self] note in
            let closing = note.object as? NSWindow
            MainActor.assumeIsolated {
                guard let closing, AppLockCovers.roots().contains(where: { $0 === closing }) else { return }
                self?.windowClosed()
            }
        }
        if isOn, !isLocked { watchIdle() }
    }
}

extension AppLockSystem {
    @MainActor static let live = AppLockSystem(
        ask: { reason in
            if let copy = verifyCopy { return copy.answer }
            let context = LAContext()
            var error: NSError?
            // Touch ID or Apple Watch where set up, else (and always as the fallback) this Mac's password.
            guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &error) else {
                return error?.code == LAError.passcodeNotSet.rawValue ? .noLock : .refused
            }
            let ok = (try? await context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason)) ?? false
            return ok ? .ok : .refused
        },
        // Hardware input only: an agent's synthetic clicks don't keep the window open.
        idleSeconds: { CGEventSource.secondsSinceLastEventType(.hidSystemState, eventType: CGEventType(rawValue: ~0)!) },
        isFront: {
            NSApp?.isActive == true && AppLockCovers.roots().contains { $0.isVisible && !$0.isMiniaturized }
        })

    struct VerifyCopy {
        let answer: AppLockAnswer
        let idleLimit: TimeInterval?
    }

    /// A verify-cicada copy never raises the real prompt on the person's screen: it answers what its own defaults say
    /// (`cicada.verify.lockAnswer` = `ok`, `noLock`; anything else refuses), read at each ask. Only under the copy's
    /// own bundle id, which the installed app never has.
    static var verifyCopy: VerifyCopy? {
        guard OnboardingSoundHost.live.verifyCopy else { return nil }
        let defaults = UserDefaults.standard
        let answer: AppLockAnswer = switch defaults.string(forKey: "cicada.verify.lockAnswer") {
        case "ok": .ok
        case "noLock": .noLock
        default: .refused
        }
        let idle = defaults.double(forKey: "cicada.verify.lockIdle")
        return VerifyCopy(answer: answer, idleLimit: idle > 0 ? idle : nil)
    }
}
