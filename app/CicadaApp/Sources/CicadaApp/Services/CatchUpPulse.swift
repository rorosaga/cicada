import AppKit
import CoreServices
import Foundation

/// sync_watch (9 Dec, #1318) — the beat every Swift file watcher catches up on when FSEvents says nothing.
///
/// On 9 Dec fseventsd was backlogged for hours and delivered no events at all. The backend's `bank_watch` walks the
/// bank every 10 s whatever FSEvents says, so it never noticed; the app's watchers (`FSEventsWatch` behind the folders,
/// Wispr Flow, tab groups, Messages and WhatsApp; `BrowserFileEvents` behind the bookmark files) caught up only on
/// launch, a bank switch, Sync now or the next event, so a save made while fseventsd was deaf waited hours.
///
/// The pulse fires on two things, never on a file event:
/// - **A slow timer, every `interval` (5 min).** Long enough that the check is free in practice (each watcher
///   compares a stat signature, a size and a modification time, against the one its last pass began with, and reads
///   nothing when they match); short enough that a lost event costs minutes, not hours. Chrome's sessions file and
///   Messages' WAL change on nearly every minute of use, so a shorter beat would mostly duplicate the events that do
///   arrive. The timer carries a minute of tolerance so macOS can fold it into other wakeups.
/// - **Wake from sleep**, after `wakeSettle`: a Mac that slept through a save may never be told, and the backend
///   and the network need a moment after wake.
///
/// FSEvents' own "rescan" flags (`FSEventsRescan`) are the third trigger; they arrive through each stream and reach
/// the same catch-up path. The app starts the shared pulse once (`start()`); a test builds its own and calls `fire`,
/// so nothing waits on a clock.
@MainActor
final class CatchUpPulse {
    enum Reason: Equatable, Sendable { case timer, wake }

    static let interval: Duration = .seconds(300)
    static let tolerance: TimeInterval = 60
    static let wakeSettle: Duration = .seconds(10)

    /// The app's pulse. Silent until `start()`, so a watcher built in a test never hears a real clock.
    static let shared = CatchUpPulse()

    private struct Listener {
        weak var owner: AnyObject?
        let handler: @MainActor (Reason) -> Void
    }

    private var listeners: [ObjectIdentifier: Listener] = [:]
    private var timer: Timer?
    private var wakeObserver: NSObjectProtocol?
    private var wakeTask: Task<Void, Never>?

    init() {}

    /// Listen until `owner` is released (held weakly) or calls `unsubscribe`. One listener per owner: a second
    /// `subscribe` replaces the first, so a watcher's `start()` may run more than once.
    func subscribe(_ owner: AnyObject, _ handler: @escaping @MainActor (Reason) -> Void) {
        listeners[ObjectIdentifier(owner)] = Listener(owner: owner, handler: handler)
    }

    func unsubscribe(_ owner: AnyObject) {
        listeners[ObjectIdentifier(owner)] = nil
    }

    var listenerCount: Int { listeners.values.filter { $0.owner != nil }.count }

    /// Tell every listener to catch up. The timer and the wake observer call this; tests call it directly.
    func fire(_ reason: Reason) {
        listeners = listeners.filter { $0.value.owner != nil }
        for listener in listeners.values { listener.handler(reason) }
    }

    /// Arm the timer and the wake observer. Idempotent.
    func start() {
        if timer == nil {
            let seconds = TimeInterval(Self.interval.components.seconds)
            let timer = Timer(timeInterval: seconds, repeats: true) { [weak self] _ in
                MainActor.assumeIsolated { self?.fire(.timer) }
            }
            timer.tolerance = Self.tolerance
            RunLoop.main.add(timer, forMode: .common)
            self.timer = timer
        }
        if wakeObserver == nil {
            wakeObserver = NSWorkspace.shared.notificationCenter.addObserver(
                forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.wokeUp() }
            }
        }
    }

    private func wokeUp() {
        wakeTask?.cancel()
        wakeTask = Task { [weak self] in
            try? await Task.sleep(for: Self.wakeSettle)
            guard !Task.isCancelled else { return }
            self?.fire(.wake)
        }
    }
}

/// The FSEvents flags that mean "events were lost here: look at everything again", shared by `FSEventsWatch` and
/// `BrowserFileEvents`. A stream that gets one of these has no per-file path to trust (MustScanSubDirs names a folder,
/// a dropped batch names nothing useful), so its watcher catches up instead of matching names.
enum FSEventsRescan {
    static let mask: FSEventStreamEventFlags = FSEventStreamEventFlags(
        kFSEventStreamEventFlagMustScanSubDirs | kFSEventStreamEventFlagUserDropped
            | kFSEventStreamEventFlagKernelDropped | kFSEventStreamEventFlagRootChanged
            | kFSEventStreamEventFlagHistoryDone)

    static func isRescan(_ flags: FSEventStreamEventFlags) -> Bool { flags & mask != 0 }

    static func anyRescan<S: Sequence>(_ flags: S) -> Bool where S.Element == FSEventStreamEventFlags {
        flags.contains(where: isRescan)
    }
}

/// A stat-only signature of a few files: size and modification time each, `[-1, -1]` for one that is missing. What a
/// catch-up compares before it reads anything (WhatsApp's store had its own; now every chat reader shares this).
enum FileStatSignature {
    /// A `stat` each time: `URL.resourceValues` caches per URL object, so a watcher that keeps its URL would compare a
    /// stale answer with itself and never see the file move.
    static func of(_ urls: [URL]) -> [Double] {
        urls.flatMap { url -> [Double] in
            var info = stat()
            guard stat(url.path, &info) == 0 else { return [-1, -1] }
            let modified = Double(info.st_mtimespec.tv_sec) + Double(info.st_mtimespec.tv_nsec) / 1e9
            return [Double(info.st_size), modified]
        }
    }

    /// A SQLite database and its write-ahead log: an append to the WAL moves no byte of the main file.
    static func sqlite(_ database: URL) -> [Double] {
        of([database, URL(fileURLWithPath: database.path + "-wal")])
    }

    /// Every file directly inside `directory` (names sorted), for a folder whose newest file is the one read (Chrome's
    /// `Sessions/`). Empty when the folder is missing.
    static func directory(_ directory: URL) -> [String] {
        let names = ((try? FileManager.default.contentsOfDirectory(atPath: directory.path)) ?? []).sorted()
        return names.map { name in
            let stat = of([directory.appendingPathComponent(name)])
            return "\(name):\(stat[0]):\(stat[1])"
        }
    }
}
