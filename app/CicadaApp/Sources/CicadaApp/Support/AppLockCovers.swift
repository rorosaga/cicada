import AppKit
import SwiftUI

/// What a key press does while Cicada is locked. The covered views stay in their windows, so a sheet's field could
/// still take typing and its default button a Return: nothing reaches them.
enum AppLockKeys {
    enum Verdict: Equatable { case pass, unlock, swallow }

    static func verdict(characters: String?, modifiers: NSEvent.ModifierFlags) -> Verdict {
        let flags = modifiers.intersection([.command, .option, .control, .shift])
        let key = characters?.lowercased() ?? ""
        if flags == .command { return ["q", "h", "m", "w", "`"].contains(key) ? .pass : .swallow }
        if flags.isEmpty, ["\r", "\u{3}", " "].contains(key) { return .unlock }
        return .swallow
    }
}

/// G275 — covers the windows `AppLockGate` can't: a sheet, an alert or a popover is a window of its own. Each one
/// attached to the main window gets the lock screen over its content, which stays alive underneath. The notch's panels
/// and the menu bar's are attached to nothing, so they are never touched.
@MainActor
final class AppLockCovers {
    private let lock: AppLock
    private var covers: [ObjectIdentifier: (content: NSView, cover: NSView)] = [:]
    private var keys: Any?
    private var updates: NSObjectProtocol?

    init(lock: AppLock) { self.lock = lock }

    func start() {
        guard keys == nil else { return }
        lock.onChange = { [weak self] in self?.sync() }
        // Only a window that opens while locked needs this (a sheet from the Help menu, an alert a task raised).
        updates = NotificationCenter.default.addObserver(forName: NSWindow.didUpdateNotification, object: nil,
                                                         queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { if self?.lock.isLocked == true { self?.sync() } }
        }
        keys = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            guard let self, lock.isLocked, let window = event.window, Self.guarded().contains(where: { $0 === window })
            else { return event }
            switch AppLockKeys.verdict(characters: event.charactersIgnoringModifiers, modifiers: event.modifierFlags) {
            case .pass: return event
            case .unlock: Task { await self.lock.unlock() }
            case .swallow: break
            }
            return nil
        }
        sync()
    }

    func sync() {
        guard lock.isLocked else {
            for (content, cover) in covers.values { Self.uncover(content, cover) }
            covers = [:]
            return
        }
        for window in Self.guarded() where !Self.roots().contains(where: { $0 === window }) {
            let id = ObjectIdentifier(window)
            if let held = covers[id], held.cover.window === window { continue }
            if let cover = Self.cover(window, lock: lock) { covers[id] = cover }
        }
    }

    /// Main windows, never a sheet or a popover of one.
    static func roots() -> [NSWindow] { MainWindow.all().filter { $0.sheetParent == nil && $0.parent == nil } }

    /// The main windows and everything attached to them, however deep.
    static func guarded() -> [NSWindow] { roots().flatMap(tree) }

    static func tree(_ window: NSWindow) -> [NSWindow] {
        var below = window.sheets
        for child in window.childWindows ?? [] where !below.contains(where: { $0 === child }) { below.append(child) }
        return [window] + below.flatMap(tree)
    }

    /// `isHidden`, which the main window must never be (its views run the capture readers): nothing in a sheet does, its
    /// state and tasks carry on, and it is what takes its words from VoiceOver. `setAccessibilityHidden` on a SwiftUI
    /// host left every word of a covered sheet readable from another app (seen on a running copy, 2026-12-10).
    static func cover(_ window: NSWindow, lock: AppLock) -> (content: NSView, cover: NSView)? {
        guard let content = window.contentView, let frame = content.superview else { return nil }
        let cover = NSHostingView(rootView: AppLockScreen(lock: lock))
        cover.sizingOptions = []
        cover.frame = content.frame
        cover.autoresizingMask = [.width, .height]
        frame.addSubview(cover, positioned: .above, relativeTo: content)
        content.isHidden = true
        return (content, cover)
    }

    static func uncover(_ content: NSView, _ cover: NSView) {
        cover.removeFromSuperview()
        content.isHidden = false
    }
}
