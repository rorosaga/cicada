import AppKit
import ApplicationServices
import Foundation

// Ruling 96: reads the conversation in an AI chat app's window while the person has it on, and sends each new turn to
// `/capture/turn` (`turn_capture`, one episode per conversation). What it reads and when
// (`docs/plans/2026-12-03-chat-window-reader.md`, ruling 6): a change the app announces (a node created or removed,
// a title changed, a layout finished) triggers a read a second later; while a window of the app is on screen a slow
// read runs every 5 s when the app is in front and every 20 s when it is not; nothing runs while the app is hidden,
// its windows are minimised, it is not running, the person's switch is off or Accessibility is not granted. A browser
// (a chat site, G255 2026-12-06) is read on the tick and on a tab or window switch, its front window only.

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

    /// One process read: an app, or a browser and the sites on in it.
    private struct Armed {
        var targets: [ChatWindowApp]
        var observer: AXObserver?
        var pending: Task<Void, Never>?
        var reading = false
    }

    private var armed: [pid_t: Armed] = [:]
    private var timer: Timer?
    private var ticks = 0
    /// Per window: the conversation it showed at the last read (`.some(nil)`: a new chat), so a conversation started
    /// in it is known to be live. A browser's front window is keyed by the site too: a tab switched to another site
    /// starts over.
    private var lastShown: [String: String?] = [:]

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
                    if !ChatWindowApps.targets(bundleId: app?.bundleIdentifier).isEmpty { self.refresh() }
                    else if name == NSWorkspace.didActivateApplicationNotification { self.scheduleAll() }   // left one
                }
            })
        }
        refresh()
    }

    func stop() {
        observers.forEach { NSWorkspace.shared.notificationCenter.removeObserver($0) }
        observers = []
        for pid in Array(armed.keys) { disarm(pid) }
    }

    /// The switches, the permission or an app's state changed: arm on every running process with a target that is
    /// on, disarm the rest.
    func refresh() {
        var wanted: [pid_t: [ChatWindowApp]] = [:]
        if trusted() {
            for app in ChatWindowApps.reading where isOn(app) {
                guard let running = NSRunningApplication.runningApplications(withBundleIdentifier: app.bundleId).first
                else { continue }
                wanted[running.processIdentifier, default: []].append(app)
            }
        }
        for pid in Array(armed.keys) where wanted[pid] == nil { disarm(pid) }
        for (pid, targets) in wanted {
            if armed[pid] != nil {
                armed[pid]?.targets = targets
                schedule(pid)
            } else {
                arm(pid, targets)
            }
        }
        if armed.isEmpty {
            timer?.invalidate()
            timer = nil
            lastShown = [:]
        } else if timer == nil {
            timer = Timer.scheduledTimer(withTimeInterval: Self.frontTick, repeats: true) { [weak self] _ in
                MainActor.assumeIsolated { self?.tick() }
            }
        }
    }

    private func arm(_ pid: pid_t, _ targets: [ChatWindowApp]) {
        armed[pid] = Armed(targets: targets)
        Task.detached(priority: .utility) { ChatTreeReader.askForWebContent(pid: pid) }
        var observer: AXObserver?
        let callback: AXObserverCallback = { observer, _, _, refcon in
            guard let refcon else { return }
            let watcher = Unmanaged<ChatWindowWatcher>.fromOpaque(refcon).takeUnretainedValue()
            MainActor.assumeIsolated { watcher.schedule(observedBy: observer) }
        }
        // A browser announces every page's changes, so it is watched for a tab or window switch only and read on the
        // slow tick otherwise; an app's own page changes are its conversation's.
        let names = targets.contains(where: \.isSite)
            ? [kAXTitleChangedNotification, kAXMainWindowChangedNotification, kAXWindowDeminiaturizedNotification]
            : [kAXCreatedNotification, kAXUIElementDestroyedNotification, kAXTitleChangedNotification,
               "AXLayoutComplete", kAXWindowMiniaturizedNotification, kAXWindowDeminiaturizedNotification]
        if AXObserverCreate(pid, callback, &observer) == .success, let observer {
            let element = AXUIElementCreateApplication(pid)
            let refcon = Unmanaged.passUnretained(self).toOpaque()
            for name in names {
                AXObserverAddNotification(observer, element, name as CFString, refcon)
            }
            CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .defaultMode)
            armed[pid]?.observer = observer
        }
        schedule(pid)
    }

    private func disarm(_ pid: pid_t) {
        guard let entry = armed.removeValue(forKey: pid) else { return }
        if let observer = entry.observer {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .defaultMode)
        }
        entry.pending?.cancel()
        lastShown = lastShown.filter { !$0.key.hasPrefix("\(pid):") }
    }

    private func tick() {
        ticks += 1
        for pid in Array(armed.keys) {
            guard let running = NSRunningApplication(processIdentifier: pid), !running.isHidden else { continue }
            if running.isActive || ticks % Self.backTicks == 0 { read(pid) }
        }
    }

    private func schedule(observedBy observer: AXObserver) {
        guard let pid = armed.first(where: { $0.value.observer === observer })?.key else { return }
        schedule(pid)
    }

    private func scheduleAll() { armed.keys.forEach(schedule) }

    /// Read once things settle: a burst of notifications is one read.
    func schedule(_ pid: pid_t) {
        guard armed[pid] != nil else { return }
        armed[pid]?.pending?.cancel()
        armed[pid]?.pending = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(Self.debounce * 1_000_000_000))
            guard !Task.isCancelled else { return }
            self?.read(pid)
        }
    }

    private func read(_ pid: pid_t) {
        guard let entry = armed[pid], !entry.reading, trusted(),
              let running = NSRunningApplication(processIdentifier: pid), !running.isHidden else { return }
        let targets = entry.targets.filter(isOn)
        guard !targets.isEmpty else { return }
        armed[pid]?.reading = true
        Task {
            if let app = targets.first(where: { !$0.isSite }) {
                let windows = await Task.detached(priority: .utility) { ChatTreeReader.windows(of: running) }.value
                await self.take(windows.map { ("\(pid):\($0.id)", $0) }, app: { _ in app })
            } else if let bundleId = running.bundleIdentifier {
                await self.readBrowser(running, bundleId: bundleId, targets: targets)
            }
            self.armed[pid]?.reading = false
        }
    }

    /// A browser: only its front window, only when the browser says it is not private, only on a site that is on, and
    /// only when the window's page is the tab the browser named (anything unclear reads nothing).
    private func readBrowser(_ running: NSRunningApplication, bundleId: String, targets: [ChatWindowApp]) async {
        guard let front = await ChatTreeReader.browserFront(bundleId: bundleId), !front.isPrivate,
              let site = ChatWindowApps.site(host: URL(string: front.url)?.host, in: bundleId),
              targets.contains(site) else { return }
        guard let window = await Task.detached(priority: .utility, operation: { ChatTreeReader.frontWindow(of: running) })
            .value, !window.minimized,
              let shown = ChatTranscriptParser.webArea(window.tree)?.url, Self.samePage(shown, front.url) else { return }
        await take([("\(running.processIdentifier):\(window.id):\(site.key)", window)], app: { _ in site })
    }

    /// The page the window shows is the tab the browser named: the same host and path (a fragment or a query may
    /// differ while the page updates its address).
    nonisolated static func samePage(_ a: String, _ b: String) -> Bool {
        guard let x = URL(string: a), let y = URL(string: b), let host = x.host?.lowercased() else { return false }
        return host == y.host?.lowercased() && x.path == y.path
    }

    private func take(_ windows: [(key: String, window: ChatTreeReader.Window)],
                      app appFor: (ChatTreeReader.Window) -> ChatWindowApp) async {
        var posts: [(ChatWindowApp, ChatTurnPost)] = []
        let now = Date()
        for (key, window) in windows where !window.minimized {
            let app = appFor(window)
            let read = ChatTranscriptParser.parse(window: window.tree, layout: app.layout)
            let before = lastShown[key]
            lastShown[key] = read.conversation
            let fresh = read.conversation != nil && before == .some(nil)
            let (planned, next) = ledger.plan(app: app.key, read: read, fresh: fresh, now: now)
            ledger = next
            posts += planned.map { (app, $0) }
        }
        save()
        var failed: Set<String> = []
        for (app, post) in posts where !failed.contains(app.key + post.conversation) {
            if await send(app, post) {
                ledger = ledger.confirm(app: app.key, post)
            } else {
                failed.insert(app.key + post.conversation)      // keep the order: the rest of this conversation waits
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
