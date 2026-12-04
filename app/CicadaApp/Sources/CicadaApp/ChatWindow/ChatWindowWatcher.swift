import AppKit
import ApplicationServices
import Foundation

// Ruling 96: reads the conversation in an AI chat app's window while the person has it on, and sends each new turn to
// `/capture/turn` (`turn_capture`, one episode per conversation). What it reads and when
// (`docs/plans/2026-12-03-chat-window-reader.md`, ruling 6): a change the app announces (a node created or removed,
// a title changed, a layout finished) triggers a read a second later; while a window of the app is on screen a slow
// read runs every 5 s when the app is in front and every 20 s when it is not; nothing runs while the app is hidden,
// its windows are minimised, it is not running, the person's switch is off or Accessibility is not granted.

@MainActor
final class ChatWindowWatcher {
    static let debounce: TimeInterval = 1
    static let frontTick: TimeInterval = 5
    static let backTicks = 4

    /// Whether the person turned this app's window reading on (the backend's switch, `GET /sources/chat-window`).
    var isOn: (ChatWindowApp) -> Bool = { _ in false }
    var trusted: () -> Bool = { AXIsProcessTrusted() }
    /// Sends one post; true when the backend took it.
    var send: (ChatWindowApp, ChatTurnPost) async -> Bool = ChatWindowWatcher.liveSend

    private var ledger: ChatCaptureLedger
    private let ledgerURL: URL
    private var observers: [NSObjectProtocol] = []
    private var axObserver: AXObserver?
    private var armed: (app: ChatWindowApp, pid: pid_t)?
    private var timer: Timer?
    private var ticks = 0
    private var pending: Task<Void, Never>?
    private var reading = false
    /// Per window: the conversation it showed at the last read (`.some(nil)`: a new chat), so a conversation started
    /// in it is known to be live.
    private var lastShown: [Int: String?] = [:]

    init(ledgerURL: URL? = nil) {
        let url = ledgerURL ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent(ServerConnection.current.scoped("Cicada/chat-window-ledger.json"))
        self.ledgerURL = url
        self.ledger = (try? JSONDecoder().decode(ChatCaptureLedger.self, from: Data(contentsOf: url))) ?? ChatCaptureLedger()
    }

    func start() {
        guard observers.isEmpty else { return }
        let center = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.didLaunchApplicationNotification, NSWorkspace.didTerminateApplicationNotification,
                     NSWorkspace.didActivateApplicationNotification, NSWorkspace.didHideApplicationNotification,
                     NSWorkspace.didUnhideApplicationNotification] {
            observers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] note in
                let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
                MainActor.assumeIsolated {
                    guard let self else { return }
                    if ChatWindowApps.app(bundleId: app?.bundleIdentifier) != nil { self.refresh() }
                    else if name == NSWorkspace.didActivateApplicationNotification { self.schedule() }   // left the app
                }
            })
        }
        refresh()
    }

    func stop() {
        observers.forEach { NSWorkspace.shared.notificationCenter.removeObserver($0) }
        observers = []
        disarm()
    }

    /// The switch, the permission or the app's state changed: arm on the first running app that is on, or disarm.
    func refresh() {
        let target = ChatWindowApps.reading.lazy.compactMap { app -> (ChatWindowApp, NSRunningApplication)? in
            guard self.isOn(app),
                  let running = NSRunningApplication.runningApplications(withBundleIdentifier: app.bundleId).first
            else { return nil }
            return (app, running)
        }.first
        guard let (app, running) = target, trusted() else { disarm(); return }
        if armed?.pid == running.processIdentifier { schedule(); return }
        disarm()
        arm(app, running.processIdentifier)
    }

    private func arm(_ app: ChatWindowApp, _ pid: pid_t) {
        armed = (app, pid)
        Task.detached(priority: .utility) { ChatTreeReader.askForWebContent(pid: pid) }
        var observer: AXObserver?
        let callback: AXObserverCallback = { _, _, _, refcon in
            guard let refcon else { return }
            let watcher = Unmanaged<ChatWindowWatcher>.fromOpaque(refcon).takeUnretainedValue()
            MainActor.assumeIsolated { watcher.schedule() }
        }
        if AXObserverCreate(pid, callback, &observer) == .success, let observer {
            let element = AXUIElementCreateApplication(pid)
            let refcon = Unmanaged.passUnretained(self).toOpaque()
            for name in [kAXCreatedNotification, kAXUIElementDestroyedNotification, kAXTitleChangedNotification,
                         "AXLayoutComplete", kAXWindowMiniaturizedNotification, kAXWindowDeminiaturizedNotification] {
                AXObserverAddNotification(observer, element, name as CFString, refcon)
            }
            CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .defaultMode)
            axObserver = observer
        }
        timer = Timer.scheduledTimer(withTimeInterval: Self.frontTick, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }
        schedule()
    }

    private func disarm() {
        if let axObserver {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(axObserver), .defaultMode)
        }
        axObserver = nil
        timer?.invalidate()
        timer = nil
        pending?.cancel()
        pending = nil
        armed = nil
        lastShown = [:]
    }

    private func tick() {
        guard let armed, let running = NSRunningApplication(processIdentifier: armed.pid), !running.isHidden else { return }
        ticks += 1
        if running.isActive || ticks % Self.backTicks == 0 { read() }
    }

    /// Read once things settle: a burst of notifications is one read.
    func schedule() {
        guard armed != nil else { return }
        pending?.cancel()
        pending = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(Self.debounce * 1_000_000_000))
            guard !Task.isCancelled else { return }
            self?.read()
        }
    }

    private func read() {
        guard let armed, !reading, isOn(armed.app), trusted(),
              let running = NSRunningApplication(processIdentifier: armed.pid), !running.isHidden else { return }
        reading = true
        Task {
            let windows = await Task.detached(priority: .utility) { ChatTreeReader.windows(of: running) }.value
            await self.take(windows, app: armed.app)
            self.reading = false
        }
    }

    private func take(_ windows: [ChatTreeReader.Window], app: ChatWindowApp) async {
        var posts: [ChatTurnPost] = []
        let now = Date()
        for window in windows where !window.minimized {
            let read = ChatTranscriptParser.parse(window: window.tree)
            let before = lastShown[window.id]
            lastShown[window.id] = read.conversation
            let fresh = read.conversation != nil && before == .some(nil)
            let (planned, next) = ledger.plan(app: app.key, read: read, fresh: fresh, now: now)
            ledger = next
            posts += planned
        }
        save()
        var failed: Set<String> = []
        for post in posts where !failed.contains(post.conversation) {
            if await send(app, post) {
                ledger = ledger.confirm(app: app.key, post)
            } else {
                failed.insert(post.conversation)      // keep the order: the rest of this conversation waits
            }
        }
        if !posts.isEmpty { save() }
    }

    private func save() {
        guard let data = try? JSONEncoder().encode(ledger) else { return }
        try? FileManager.default.createDirectory(at: ledgerURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? data.write(to: ledgerURL, options: [.atomic])
    }

    /// Forget what was sent: the person turned reading off and on again, or removed what was captured.
    func forget() {
        ledger = ChatCaptureLedger()
        try? FileManager.default.removeItem(at: ledgerURL)
    }

    nonisolated static func liveSend(_ app: ChatWindowApp, _ post: ChatTurnPost) async -> Bool {
        var messages: [[String: String]] = [["speaker": "user", "text": post.user]]
        if let reply = post.reply { messages.append(["speaker": "assistant", "text": reply]) }
        do {
            try await APIClient.shared.captureWindowTurn(harness: app.harness, conversation: post.conversation,
                                                         turnId: post.turnId, messages: messages)
            return true
        } catch {
            ChatTreeReader.logger.info("a window turn was not taken (\(String(describing: type(of: error)), privacy: .public))")
            return false
        }
    }
}

/// Ruling 96 — the person's switch for each chat app's window, as the backend holds it (`GET /sources/chat-window`):
/// read at launch and after every change, so the watcher and the source row agree. Off until read.
@MainActor
@Observable
final class ChatWindowSwitchState {
    static let shared = ChatWindowSwitchState()
    private(set) var on: [String: Bool] = [:]
    @ObservationIgnored var changed: (() -> Void)?

    func isOn(_ app: ChatWindowApp) -> Bool { on[app.key] ?? false }

    func load() async {
        guard let state = try? await APIClient.shared.chatWindowSwitches() else { return }
        on = state.apps.mapValues(\.on)
        changed?()
    }

    func set(_ app: ChatWindowApp, on value: Bool) async throws {
        try await APIClient.shared.setChatWindowSwitch(app: app.key, on: value)
        on[app.key] = value
        changed?()
    }
}
