import Foundation

// MARK: - Permissions as a designed flow (onboarding v3, 2026-10-24, after HeyClicky's permission rows)

/// The drag helper's one line per state (`PermissionAsk`; owner 2026-11-03, one banner holding the app's icon): drag the
/// app in when it is not in the list, turn its switch on when it is, and reopen to apply it when macOS wants a fresh
/// process. Each says it once — no title repeated in a body. Calm, no "!" (DR-59).
extension Copy {
    /// The Full Disk Access fix's button (Messages, Safari), which shows the drag helper.
    public static let allowFullDiskAccess = "Allow Full Disk Access…"

}
