import SwiftUI
import CicadaUI

/// G275 — the locked window: nothing of the memory, one way in (DR-50: text alone, one symbol).
struct AppLockScreen: View {
    let lock: AppLock

    var body: some View {
        EmptyStateView(systemImage: "lock", title: Copy.AppLock.lockedTitle, message: "",
                       actionLabel: Copy.AppLock.unlock) { Task { await lock.unlock() } }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(CicadaTheme.background)
            .contentShape(Rectangle())
    }
}

/// The main window's content under the lock: drawn at nothing, inert and out of VoiceOver, but alive, because the
/// views under it run the capture readers (`AppLock`). Modifiers, never a branch: a branch would rebuild the window.
struct AppLockGate: ViewModifier {
    let lock: AppLock

    func body(content: Content) -> some View {
        content
            .opacity(lock.isLocked ? 0 : 1)
            .disabled(lock.isLocked)
            .accessibilityHidden(lock.isLocked)
            .overlay { if lock.isLocked { AppLockScreen(lock: lock) } }
    }
}
