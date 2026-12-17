import Foundation

/// Delays that are not motion (design §1.1): how long the pointer must rest
/// before something opens, and how long a surface waits before closing so the
/// pointer can travel into it. Reduce Motion leaves these alone — a delay is
/// not an animation — which is exactly why they do not live in
/// `CicadaMotion`, whose every member turns into `nil` under it.
public enum CicadaTiming {
    /// G118 slice 2 — the dwell before an evidence chip's quote preview opens.
    /// Long enough that sweeping the pointer across a row of chips opens
    /// nothing; short enough that resting on one feels immediate.
    public static let hoverPreviewDelay: TimeInterval = 0.35
    /// The grace before a preview closes after the pointer leaves the chip,
    /// so it can cross the gap into the popover (and its "Open conversation").
    public static let hoverPreviewGrace: TimeInterval = 0.2
    /// DR-42 — how long an answer waits for Undo before it is sent. A delay, not motion: Reduce
    /// Motion never shortens the time a person has to take a tap back.
    public static let undoWindow: TimeInterval = 5
    /// G198 review B3 — "Who wrote it" asks again this long after the backend said its blame is still running, at
    /// most `blamePendingTries` times in all. A wait, not motion.
    public static let blamePendingRetry: TimeInterval = 1.5
    public static let blamePendingTries = 4
    /// R-DI3 — how long quit waits for a held answer to land before the app closes anyway.
    public static let quitFlushLimit: TimeInterval = 3
    /// Round-4 D5 — how long a Copy button reads "Copied" before it reads Copy again (`CommandBox`'s 1.5 s). A
    /// confirmation's dwell, not motion, so Reduce Motion leaves it alone.
    public static let copiedConfirmation: TimeInterval = 1.5
    /// G212 — how often the Sleep page asks `GET /devices/status` while it shows (a machine is "connected" within ten
    /// minutes of its last request, so a half-minute poll is plenty). A wait, not motion.
    public static let machinePoll: TimeInterval = 30
    /// G229 — while a machine's app is syncing after it was closed, the strip asks this often, so its "N new so far"
    /// moves with the bank and "synced" lands within seconds of the end. A wait, not motion.
    public static let machinePollWhileSyncing: TimeInterval = 5
    /// G132 phase 2 — while the memory's home is moving, the Sleep page's strip asks again this often (a move takes
    /// seconds), at most `homeMoveFollowTries` times, then falls back to `machinePoll`. A wait, not motion.
    public static let homeMoveFollow: TimeInterval = 2
    public static let homeMoveFollowTries = 45
    /// How long a toast (`Store.toast`) stays before it clears itself.
    public static let toastDwell: TimeInterval = 4
    /// G218 — how often `PermissionDragHelper` asks, by preflight only, whether the person has allowed the permission
    /// yet. Gentle: a preflight is a cheap local read, and a second is quick enough that the panels close as the switch
    /// flips. A wait, not motion.
    public static let permissionPoll: TimeInterval = 1
    /// The Permissions rows (onboarding's step, Settings → Privacy & data) look again this often while they show, by
    /// preflight only, so a switch flipped in System Settings turns its row green. A wait, not motion.
    public static let permissionRowsPoll: TimeInterval = 2
    /// Automation asks only while the target app runs: after the person's click opens it in the background, the ask
    /// waits up to `automationLaunchTries` × `automationLaunchStep` seconds for it to finish launching. A wait.
    public static let automationLaunchTries = 20
    public static let automationLaunchStep: TimeInterval = 0.25
    /// G218 — how long screenshots stay shown after Touch ID before they are dropped from memory and hidden again.
    public static let traceScreenshotsShown: TimeInterval = 300
    /// G132 ruling 51f — the Local Network ask waits this long for the person's answer to macOS's prompt; a silent
    /// re-check of a refused answer (macOS never asks twice) this long; the probe looks every step. Waits, not motion.
    public static let localNetworkAskLimit: TimeInterval = 60
    public static let localNetworkRecheck: TimeInterval = 3
    /// The app's return re-checks a refused answer at most this often (review of #573).
    public static let localNetworkRecheckEvery: TimeInterval = 30
    public static let localNetworkProbeStep: TimeInterval = 0.25
    /// How often the app reads `GET /sync/discovery` again (the door's port can open after a share), how long found
    /// doors settle before they are posted, and how often the same set is posted again. Waits, not motion.
    public static let discoveryRefresh: TimeInterval = 60
    public static let discoverySettle: TimeInterval = 1
    public static let discoveryRepost: TimeInterval = 300
    /// A network change is told to the backend once it settled this long; an app return at most this often.
    public static let networkChangeSettle: TimeInterval = 2
    public static let networkReturnEvery: TimeInterval = 30
    /// The firewall's state is read with this bound (`socketfilterfw --getglobalstate`).
    public static let firewallReadLimit: TimeInterval = 2
}
