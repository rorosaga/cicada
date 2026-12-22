import SwiftUI
import AppKit
import CicadaUI

/// Owns the menu-bar `NSStatusItem`, the bookworm sprite animation, and the
/// dropdown. Driven by ``StatusSnapshot``s pushed in from the App's poll loop
/// (every 30s + immediately after quick actions) and by the live 1s sleep hook
/// (``applySleep(_:)``). All UI work happens on the main actor.
/// The status item is a single colour sprite (G107) — no text title; the
/// count of conversations waiting for Sleep is drawn into the frame (owner 2026-10-19; the inbox's count is a line in
/// the menu, in words).
@MainActor
@Observable
final class MenuBarManager: NSObject {
    private(set) var state: BookwormState = .awake

    /// F-10's *Show in menu bar* (R-HO16): the status item stays built — its sprite, badge and menu keep updating — and
    /// only its visibility follows the switch, so turning it back on shows the current state at once.
    /// Owner 2026-10-23: it also waits while onboarding has not introduced it (`MenuBarIntro`); the switch and the
    /// intro are two inputs, and the item shows only when both allow it.
    var isVisible: Bool { MenuBarIntro.shows(preference: preference, phase: introPhase) }
    private var preference = true
    /// `.waiting` from a fresh install's launch until onboarding's *Meet your bookworm* step is passed or skipped.
    private(set) var introPhase: MenuBarIntro.Phase = .done
    @ObservationIgnored private var flight: MenuBarFlight?
    /// Onboarding v3 — the hello in progress (`greet()`): which of the pose's beats shows now.
    @ObservationIgnored private var greeting: (beats: [MenuBarGreeting.Beat], index: Int)?

    func setVisible(_ visible: Bool) {
        preference = visible
        applyVisibility()
    }

    /// At launch, before `setup`: what `MenuBarIntro.prepareAtLaunch` read or wrote.
    func setIntroPhase(_ phase: MenuBarIntro.Phase) {
        introPhase = phase
        applyVisibility()
    }

    private func applyVisibility() {
        statusItem?.isVisible = isVisible
        statusItem?.button?.alphaValue = 1
        restartAnimation()
    }

    /// The worm's frame on screen, rendered at `pointSize` — what the step's flight carries to the menu bar, so it lands
    /// as the status item it becomes (the real state, not the step's illustration).
    func currentImage(pointSize: CGFloat) -> NSImage {
        BookwormRenderer.smallImage(state: state, frameStep: frameStep, pointSize: pointSize, keepingAwake: showsMug)
    }

    /// The intro is over: record it, and let the worm into the menu bar the way the caller asks — flown from the step
    /// (Continue by pointer), faded in (Reduce Motion), or simply there (⏎, Skip, Set up later, the demo, a settled
    /// gate). A second call, or a person whose switch is off, changes nothing on screen: the switch keeps the item
    /// hidden, and an item already showing is never flown again.
    func introduce(_ reveal: MenuBarReveal, defaults: UserDefaults = .standard) {
        guard introPhase == .waiting else { return }
        MenuBarIntro.finish(defaults)
        introPhase = .done
        guard preference, let item = statusItem, let button = item.button else { applyVisibility(); return }
        switch reveal {
        case .instant:
            applyVisibility()
        case .fade:
            button.alphaValue = 0
            item.isVisible = true
            restartAnimation()
            NSAnimationContext.runAnimationGroup { context in
                context.duration = CicadaMotion.wormRevealFadeDuration
                button.animator().alphaValue = 1
            }
        case .fly(let start):
            // The item takes its place in the bar invisibly first, so AppKit lays it out and its frame is real.
            button.alphaValue = 0
            item.isVisible = true
            restartAnimation()
            let image = currentImage(pointSize: max(start.width, Self.spritePointSize))
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                guard let target = Self.landingRect(button: button),
                      let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
                    button.alphaValue = 1
                    return
                }
                let flight = MenuBarFlight()
                self.flight = flight
                flight.fly(image: cg, from: start, to: target) { [weak self] in
                    button.alphaValue = 1
                    self?.flight = nil
                    // Onboarding v3's closing beat: it lands, and says hello in its own frames.
                    self?.greet()
                }
            }
        }
    }

    /// Onboarding v3 (2026-10-24, after HeyClicky's live notch) — the real menu-bar worm says hello: the happy pose's
    /// frames after its key frame, each on its own sheet time (ruling 18), under the real state's overlay (a waiting
    /// worm keeps its number), then back to its own animation. *Meet your bookworm* asks for it while it talks about the
    /// worm (a rerun, where the item is already up), and the flight asks for it on landing. Nothing under Reduce
    /// Motion, while hidden, or mid-flight (`MenuBarGreeting.greets`).
    func greet() {
        guard MenuBarGreeting.greets(isVisible: isVisible, reduceMotion: reduceMotion, flying: flight != nil),
              statusItem?.button != nil,
              let (_, clip) = BookwormArt.clip(MenuBarGreeting.pose, look: .idle, set: .small) else { return }
        let beats = MenuBarGreeting.beats(frameCount: clip.order.count, seconds: clip.seconds)
        guard !beats.isEmpty else { return }
        frameTimer?.invalidate()
        frameTimer = nil
        greeting = (beats, 0)
        playGreetingBeat()
    }

    private func playGreetingBeat() {
        guard let current = greeting else { return }
        guard current.index < current.beats.count, isVisible, !reduceMotion else {
            greeting = nil
            restartAnimation()
            return
        }
        renderCurrentFrame()
        let hold = current.beats[current.index].hold
        let timer = Timer(timeInterval: hold, repeats: false) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self, let g = self.greeting else { return }
                self.greeting = (g.beats, g.index + 1)
                self.playGreetingBeat()
            }
        }
        timer.tolerance = hold * CicadaMotion.spriteTimerTolerance
        frameTimer = timer
        RunLoop.main.add(timer, forMode: .common)
    }

    /// Where the sprite sits on screen inside the status item's button: its 18 × 18 image, centred. Nil when AppKit has
    /// not placed the button on a screen (a full menu bar can hide it behind the notch) — the caller then just shows it.
    private static func landingRect(button: NSStatusBarButton) -> CGRect? {
        guard let window = button.window, window.screen != nil else { return nil }
        let frame = window.convertToScreen(button.convert(button.bounds, to: nil))
        guard frame.width > 0, frame.height > 0,
              MenuBarFlight.landsOnMenuBar(frame, screens: NSScreen.screens.map(\.frame)) else { return nil }
        return MenuBarFlight.centred(size: spritePointSize, in: frame)
    }

    /// A new skin can have different frame holds. Redraw immediately and restart its chained timer at its key frame.
    func mascotChanged() {
        frameStep = 0
        restartAnimation()
    }

    /// One point per art pixel, at the standard status-item image height.
    nonisolated static let spritePointSize: CGFloat = 18

    nonisolated static func animates(_ state: BookwormState, reduceMotion: Bool) -> Bool {
        !reduceMotion && (BookwormArt.clip(state, look: .idle, set: .small)?.1.order.count ?? 0) > 1
    }

    nonisolated static func animationRuns(isVisible: Bool, displaysAsleep: Bool, reduceMotion: Bool) -> Bool {
        isVisible && !displaysAsleep && !reduceMotion
    }

    /// Whether Caffeinate holds the Mac now, and on battery: a hold is `holding` or `on_battery`, never a hold that is
    /// only planned ("Stays awake from 02:50") or refused.
    nonisolated static func caffeinateHold(_ status: CaffeinateStatus?) -> (holding: Bool, onBattery: Bool) {
        guard let status, status.on else { return (false, false) }
        switch status.state {
        case "holding": return (true, false)
        case "on_battery": return (true, true)
        default: return (false, false)
        }
    }

    nonisolated static func withCaffeinate(_ label: String, _ keepingAwake: Bool, manual: Bool = false) -> String {
        manual ? Copy.MenuBar.withKeepAwake(label) : keepingAwake ? Copy.MenuBar.withCaffeinate(label) : label
    }

    nonisolated static func accessibilityLabel(for state: BookwormState) -> String {
        Copy.MenuBar.itemLabel(state.title, state.detail)
    }

    /// The status item's hover text: what the badge counts when there is one, else the mood.
    nonisolated static func toolTip(for state: BookwormState) -> String {
        if case .curious(let n) = state { return Copy.MenuBar.itemWaiting(n) }
        return Copy.MenuBar.itemLabel(state.title, state.detail)
    }

    private var reduceMotion: Bool {
        NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    }

    private var statusItem: NSStatusItem?
    private var frameTimer: Timer?
    private var reduceMotionObserver: NSObjectProtocol?
    private var digestExpiryTask: Task<Void, Never>?
    private var frameStep = 0
    private var displaysAsleep = false
    private var displayObservers: [NSObjectProtocol] = []
    private var currentSnapshot: StatusSnapshot?
    /// G243, Caffeinate (owner 2026-11-30): while the Mac is held awake for Sleep the worm carries a mug and the menu
    /// says so. Read from `CaffeinateModel.shared` (the Sleep page's mug reads the same), each minute and whenever a
    /// run starts or ends, since the Store's status pushes do not carry it.
    private var keepingAwake = false
    private var caffeinateOnBattery = false
    /// The person's own keep-awake (owner 2026-11-30): the same mug, its own items (`KeepAwakeMenu`).
    private var manualOn = false
    private var showsMug: Bool { keepingAwake || manualOn }
    @ObservationIgnored private var caffeinateTask: Task<Void, Never>?
    @ObservationIgnored private var lastSleepStatus: String?
    /// Sleep page v5 — what the run item and the header say (`SleepDoor`): "Consolidate now — all 287", and while a run
    /// is paused "Paused — 98 of 287 filed" with "Continue on the Sleep page…", which opens the page and never continues.
    var sleepDoor: (@MainActor () -> SleepDoor)?
    private var justFinishedAt: Date?

    // Quick-action closures injected by the App.
    private var onOpenApp: (() -> Void)?
    private var onRunSleep: (() async -> Void)?
    private var onSaveClipboardURL: (() async -> Void)?
    /// Track I T5 (R-IA26) — "Import Chats or Files…" (CIC8) opens the one intake.
    private var onImportFile: (() -> Void)?
    /// Track I part b (R-IB22) — the export waits of the active memory, as the
    /// menu's lines. Set by the app; a closure, not state to observe, so it is
    /// read when the menu is built or opened and never re-renders anything.
    @ObservationIgnored var exportWaitLines: () -> [String] = { [] }
    /// G191 v2 — the developer harness (`SaveWhyPreview`): shows the ask-why panel for a sample bookmark from the
    /// given channel's browser. The items appear only while `SaveWhyPreview.isAvailable()` — never in a release app.
    @ObservationIgnored var onPreviewSaveWhy: ((String) -> Void)?
    /// G191 v3 — "Bookmarks…": the history list, anchored under the status item (its frame on screen).
    @ObservationIgnored var onShowBookmarks: ((NSRect?) -> Void)? {
        didSet { if statusItem != nil { rebuildMenu() } }
    }
    /// Tags the reminder lines so a menu open can swap them without a rebuild.
    static let exportWaitTag = 9_101
    /// G218 — what the menu says about activity traces, read as the menu is built or opened; nil while traces are off
    /// (nothing is shown, and nothing is captured).
    @ObservationIgnored var traceMenu: () -> TraceMenuState? = { nil }
    /// G218 — Pause ▸ / Resume / Forget the last 15 minutes, run by the app through the recorder.
    @ObservationIgnored var onTraceAction: ((TraceMenuAction) -> Void)?
    /// Tags the traces lines so a menu open can swap them without a rebuild.
    static let traceTag = 9_102
    /// The menu redesign (owner 2026-11-30): the mood line opens the Sleep page, *Search…* the app's find palette,
    /// *Questions waiting* Home, where the questions live.
    @ObservationIgnored var onOpenSleepPage: (() -> Void)?
    @ObservationIgnored var onSearch: (() -> Void)?
    @ObservationIgnored var onOpenQuestions: (() -> Void)?
    /// G243, *Keep this Mac awake* (always_on): its item and submenu, built by Caffeinate's own code, which sets each
    /// item's target and action. Read when the menu is built and again as it opens, so a "3 h 12 m left" is fresh;
    /// inserted after the status block, between separators.
    @ObservationIgnored var keepAwakeItems: (() -> [NSMenuItem])?
    /// Tags the keep-awake group so a menu open can swap it without a rebuild.
    static let keepAwakeTag = 9_103
    /// Tags the separator that closes the status block: traces and the keep-awake group are inserted after it.
    static let statusEndTag = 9_104
    /// Owner 2026-12-04 (Rex's menu): *Settings…* ⌘, opens the in-app panel, the window first when none is open.
    @ObservationIgnored var onOpenSettings: (() -> Void)? {
        didSet { if statusItem != nil { rebuildMenu() } }
    }
    /// G182 — *Check for Updates…*: a release build's alone (nil in a developer build, so the item is not shown);
    /// `checking` greys it while a look is under way. Read as the menu is built or opened.
    @ObservationIgnored var updates: (() -> (checking: Bool, check: () -> Void)?)?
    /// Tags the update item so a menu open can grey it without a rebuild.
    static let updatesTag = 9_105

    // MARK: - Setup

    func setup(
        onOpenApp: @escaping () -> Void,
        onRunSleep: @escaping () async -> Void,
        onSaveClipboardURL: @escaping () async -> Void,
        onImportFile: @escaping () -> Void
    ) {
        self.onOpenApp = onOpenApp
        self.onRunSleep = onRunSleep
        self.onSaveClipboardURL = onSaveClipboardURL
        self.onImportFile = onImportFile

        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem?.button?.imagePosition = .imageOnly
        // A fresh install's worm waits for onboarding's step (`MenuBarIntro`): never shown, not even for one frame.
        statusItem?.isVisible = isVisible
        transition(to: .awake)
        rebuildMenu()
        caffeinateTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refreshCaffeinate()
                try? await Task.sleep(for: .seconds(60))
            }
        }

        // Re-evaluate the timer when the user toggles Reduce Motion (R7).
        // NOT `NotificationCenter.default`: AppKit posts this one to the
        // workspace's own centre (SDK `NSAccessibility.h`: "Notification posted
        // to the NSWorkspace notification center"), so an observer on the
        // default centre never fires. The token is kept (the block-based API
        // is not `@discardableResult`) for the manager's app-long lifetime.
        reduceMotionObserver = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.accessibilityDisplayOptionsDidChangeNotification,
            object: nil, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { guard let self else { return }; self.restartAnimation() }
        }
        let center = NSWorkspace.shared.notificationCenter
        displayObservers = [
            center.addObserver(forName: NSWorkspace.screensDidSleepNotification, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.displaysAsleep = true; self?.restartAnimation() }
            },
            center.addObserver(forName: NSWorkspace.screensDidWakeNotification, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.displaysAsleep = false; self?.restartAnimation() }
            },
        ]

    }

    // MARK: - State input

    /// Called by the App's poll loop every 30s and immediately after actions.
    /// Recomputes ``deriveBookwormState`` and re-renders; the dropdown is always
    /// rebuilt because counts/times may move without a state-case change.
    func apply(snapshot: StatusSnapshot, justFinishedAt: Date?) {
        currentSnapshot = snapshot
        self.justFinishedAt = justFinishedAt
        let newState = deriveBookwormState(snapshot, justFinishedAt: justFinishedAt)
        if newState.caseName != state.caseName {
            transition(to: newState)
        } else {
            // Same animation, but the badge/stage overlay or detail may differ.
            state = newState
            renderCurrentFrame()
        }
        rebuildMenu()
        scheduleDigestExpiry(for: newState, snapshot: snapshot)
    }

    /// `digesting` is the one state that expires on a clock rather than on new
    /// data (`deriveBookwormState` drops it 6s after the cycle finished). Push
    /// models don't guarantee another status event inside that window, so
    /// re-derive once ourselves — otherwise the worm chews forever.
    private func scheduleDigestExpiry(for newState: BookwormState, snapshot: StatusSnapshot) {
        digestExpiryTask?.cancel()
        digestExpiryTask = nil
        guard case .digesting = newState, let finished = justFinishedAt else { return }
        let remaining = 6.1 - Date().timeIntervalSince(finished)
        guard remaining > 0 else { return }
        digestExpiryTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(remaining))
            guard !Task.isCancelled, let self else { return }
            // Same snapshot, later clock: `digesting` has aged out by now.
            self.apply(snapshot: snapshot, justFinishedAt: self.justFinishedAt)
        }
    }

    /// Reads Caffeinate's status; redraws the worm and the menu only when the hold changed.
    func refreshCaffeinate() async {
        await CaffeinateModel.shared.load()
        let hold = Self.caffeinateHold(CaffeinateModel.shared.status)
        let manual = CaffeinateModel.shared.status?.manual.on ?? false
        // While the person's own hold is on, the menu is rebuilt each time so its time left stays fresh.
        guard hold.holding != keepingAwake || hold.onBattery != caffeinateOnBattery || manual != manualOn || manual
        else { return }
        keepingAwake = hold.holding
        caffeinateOnBattery = hold.onBattery
        manualOn = manual
        renderCurrentFrame()
        rebuildMenu()
    }

    /// The ``Store`` owns sleep running→idle edge detection; it tells us when a
    /// cycle finished so `digesting` fires exactly once from one authority.
    func noteCycleFinished(at date: Date = Date()) {
        justFinishedAt = date
    }

    /// Patches only the sleep portion of the current snapshot and re-derives.
    /// Wired to ``SleepViewModel.onStatusChanged`` so the 1..5 stage dots advance
    /// within ~1s during a running cycle without waiting for the 30s poll.
    func applySleep(_ sleep: SleepStatusResponse) {
        if sleep.status != lastSleepStatus {
            // A run starting or ending takes or drops Caffeinate's hold: read it now, not at the next minute.
            lastSleepStatus = sleep.status
            Task { [weak self] in await self?.refreshCaffeinate() }
        }
        var snap = currentSnapshot ?? Self.unknownSnapshot
        snap.sleep = StatusSnapshot.Sleep(
            status: sleep.status,
            stage: sleep.stage,
            totalStages: sleep.totalStages,
            cycleId: sleep.cycleId,
            error: sleep.error
        )
        // NOTE: the running -> idle edge is NOT computed here. The Store is the
        // single owner of `justFinishedAt` (it sees both `/status` refreshes and
        // live `sleep` SSE events) and hands it to us via `apply` /
        // `noteCycleFinished(at:)`. Two independent edge detectors used to
        // double-fire `digesting`.
        apply(snapshot: snap, justFinishedAt: justFinishedAt)
    }

    private static let unknownSnapshot = StatusSnapshot(
        sleep: .init(status: "idle", stage: 0, totalStages: 5, cycleId: nil, error: nil),
        inbox: .init(total: 0, byKind: [:]),
        episodes: .init(unprocessed: 0, lastIngestedAt: nil),
        lastSleepAt: nil,
        nextSleepAt: nil
    )

    // MARK: - Animation

    private func transition(to newState: BookwormState) {
        state = newState
        frameStep = 0
        restartAnimation()
    }

    private func restartAnimation() {
        greeting = nil
        frameTimer?.invalidate()
        frameTimer = nil
        if reduceMotion { frameStep = 0 }
        renderCurrentFrame()
        scheduleNextFrame()
    }

    private func scheduleNextFrame() {
        guard Self.animationRuns(isVisible: isVisible, displaysAsleep: displaysAsleep, reduceMotion: reduceMotion),
              let (_, clip) = BookwormArt.clip(state, look: .idle, set: .small), clip.order.count > 1 else { return }
        let profile = SpritePlaybackProfile.of(reduceMotion: reduceMotion, lowPower: SceneStore.shared.lowPower)
        let seconds = clip.seconds[frameStep % clip.seconds.count] * profile.slowdown
        let timer = Timer(timeInterval: seconds, repeats: false) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }
        timer.tolerance = seconds * CicadaMotion.spriteTimerTolerance
        frameTimer = timer
        RunLoop.main.add(timer, forMode: .common)
    }

    private func tick() {
        frameTimer = nil
        guard Self.animationRuns(isVisible: isVisible, displaysAsleep: displaysAsleep, reduceMotion: reduceMotion),
              let (_, clip) = BookwormArt.clip(state, look: .idle, set: .small), !clip.order.isEmpty else { return }
        frameStep = (frameStep + 1) % clip.order.count
        renderCurrentFrame()
        scheduleNextFrame()
    }

    private func renderCurrentFrame() {
        guard let button = statusItem?.button else { return }
        let image: NSImage
        if let greeting, greeting.index < greeting.beats.count {
            image = BookwormRenderer.smallImage(state: state, frameStep: greeting.beats[greeting.index].step,
                                                pointSize: Self.spritePointSize, pose: MenuBarGreeting.pose,
                                                keepingAwake: showsMug)
        } else {
            image = BookwormRenderer.smallImage(state: state, frameStep: frameStep, pointSize: Self.spritePointSize,
                                                keepingAwake: showsMug)
        }
        let label = Self.withCaffeinate(Self.accessibilityLabel(for: state), keepingAwake, manual: manualOn)
        image.accessibilityDescription = label
        button.image = image
        button.setAccessibilityLabel(label)
        // The badge's number, in words, on hover ("12 conversations waiting for Sleep", owner 2026-10-19).
        button.toolTip = Self.withCaffeinate(Self.toolTip(for: state), keepingAwake, manual: manualOn)
        button.imagePosition = .imageOnly
        button.title = ""
    }

    // MARK: - Dropdown

    /// The menu, top to bottom (owner 2026-11-30, "shows the options that are actually used and looks good"):
    /// the status block (the worm's mood, which opens the Sleep page; when it last slept and sleeps next; Caffeinate's
    /// hold; export reminders), the traces block while traces record, *Keep this Mac awake* ▸, the four things used
    /// most (open, search, Sleep, save a link), *More* ▸ with the rest, and Quit.
    private func rebuildMenu() {
        let menu = NSMenu()

        // Status block. The mood line is the one way to the Sleep page from here, so it is a real item.
        let door = sleepDoor?()
        let header = NSMenuItem(title: door?.menuHeader ?? Copy.MenuBar.header(state.title, state.detail),
                                action: #selector(openSleepPageAction), keyEquivalent: "")
        header.target = self
        header.image = currentImage(pointSize: Self.headerImageSize)
        header.toolTip = Copy.MenuBar.openSleepPageHelp
        menu.addItem(header)

        let times = Self.secondaryLine(sleepTimesLine())
        menu.addItem(times)
        if keepingAwake {
            let awakeItem = Self.secondaryLine(Copy.MenuBar.caffeinateLine(onBattery: caffeinateOnBattery))
            awakeItem.image = NSImage(systemSymbolName: "mug.fill", accessibilityDescription: nil)
            menu.addItem(awakeItem)
        }
        // R-IB22 — the text twin of an export reminder, permission or not.
        insertExportWaitItems(in: menu, at: menu.items.count)

        let statusEnd = NSMenuItem.separator()
        statusEnd.tag = Self.statusEndTag
        menu.addItem(statusEnd)
        // G218 — while traces record or are paused: the line that says so, Pause ▸ or Resume, Forget.
        insertTraceItems(in: menu, at: menu.items.count)
        insertKeepAwakeItems(in: menu, at: menu.items.count)

        // What is used most.
        menu.addItem(actionItem(Copy.MenuBar.openCicada, #selector(openApp), key: "o"))
        if onSearch != nil {
            menu.addItem(actionItem(Copy.MenuBar.search, #selector(searchAction), key: "k"))
        }
        let isRunning = currentSnapshot?.sleep.status == "running"
        let runItem = actionItem(door?.menuItemTitle ?? Copy.consolidateNow, #selector(runSleepAction), key: "r")
        runItem.isEnabled = !isRunning || door?.isPaused == true
        menu.addItem(runItem)
        menu.addItem(actionItem(Copy.MenuBar.saveClipboardURL, #selector(saveClipboardAction), key: "s"))

        menu.addItem(NSMenuItem.separator())

        // More ▸ — what is used now and then.
        let more = NSMenuItem(title: Copy.MenuBar.more, action: nil, keyEquivalent: "")
        let moreMenu = NSMenu()
        // Track I T5 (R-IA26): the one intake from the menu bar.
        moreMenu.addItem(actionItem(Copy.intakeMenuBarItem, #selector(importFileAction), key: "i"))
        // G191 v3 — the bookmark history (Maccy-like): a searchable list under the status item.
        if onShowBookmarks != nil {
            moreMenu.addItem(actionItem(Copy.Bookmarks.menuItem, #selector(showBookmarksAction), key: "b"))
        }
        let inboxTotal = currentSnapshot?.inbox.total ?? 0
        let questions = actionItem(Copy.MenuBar.questionsItem(inboxTotal), #selector(openQuestionsAction), key: "")
        questions.isEnabled = inboxTotal > 0 && onOpenQuestions != nil
        moreMenu.addItem(questions)
        if onPreviewSaveWhy != nil, SaveWhyPreview.isAvailable() {
            moreMenu.addItem(NSMenuItem.separator())
            for browser in SaveWhyPreview.browsers {
                let item = actionItem(Copy.SaveWhy.previewItem(browser.name), #selector(previewSaveWhyAction(_:)),
                                      key: "")
                item.representedObject = browser.channel
                moreMenu.addItem(item)
            }
        }
        more.submenu = moreMenu
        menu.addItem(more)

        // Owner 2026-12-04 (Rex's menu): the version, which copies itself for a report, then About, Check for
        // Updates… and Settings… ⌘, — the items every Mac menu bar app has — then Quit.
        menu.addItem(NSMenuItem.separator())
        let version = Self.secondaryLine(Copy.MenuBarMore.version(Self.versionWords(AppVersion.current())))
        version.isEnabled = true
        version.action = #selector(copyVersionAction)
        version.target = self
        version.toolTip = Copy.MenuBarMore.copyVersion
        version.setAccessibilityHelp(Copy.MenuBarMore.copyVersion)
        menu.addItem(version)
        menu.addItem(NSMenuItem.separator())
        menu.addItem(actionItem(Copy.MenuBarMore.about, #selector(aboutAction), key: ""))
        if let look = updates?() {
            let item = actionItem(Copy.Updates.menuItem, #selector(checkForUpdatesAction), key: "")
            item.tag = Self.updatesTag
            item.isEnabled = !look.checking
            menu.addItem(item)
        }
        if onOpenSettings != nil {
            menu.addItem(actionItem(Copy.settingsMenuItem, #selector(openSettingsAction), key: ","))
        }
        menu.addItem(NSMenuItem.separator())
        menu.addItem(actionItem(Copy.MenuBar.quitCicada, #selector(quitApp), key: "q"))

        menu.delegate = self
        statusItem?.menu = menu
    }

    /// The mood line's sprite: the worm as the status item draws it now, a little larger than the text.
    static let headerImageSize: CGFloat = 18

    private func actionItem(_ title: String, _ action: Selector, key: String) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
        item.target = self
        return item
    }

    /// A quiet line under the mood: disabled, in the menu's small size, so it reads as a caption and never a choice.
    static func secondaryLine(_ text: String) -> NSMenuItem {
        let item = NSMenuItem(title: text, action: nil, keyEquivalent: "")
        item.isEnabled = false
        item.attributedTitle = NSAttributedString(string: text, attributes: [
            .font: NSFont.menuFont(ofSize: NSFont.smallSystemFontSize),
            .foregroundColor: NSColor.secondaryLabelColor,
        ])
        return item
    }

    /// Swaps the lines that must be true when the menu opens, not when it was last built: the export reminders
    /// (before the status block's end), then the traces block and the keep-awake group (after it).
    fileprivate func refreshLiveItems(in menu: NSMenu) {
        if let item = menu.items.first(where: { $0.tag == Self.updatesTag }) {
            item.isEnabled = updates?()?.checking == false
        }
        let tags: Set<Int> = [Self.exportWaitTag, Self.traceTag, Self.keepAwakeTag]
        for item in menu.items where tags.contains(item.tag) { menu.removeItem(item) }
        guard let end = menu.items.firstIndex(where: { $0.tag == Self.statusEndTag }) else { return }
        insertExportWaitItems(in: menu, at: end)
        guard let after = menu.items.firstIndex(where: { $0.tag == Self.statusEndTag }).map({ $0 + 1 }) else { return }
        let traces = insertTraceItems(in: menu, at: after)
        insertKeepAwakeItems(in: menu, at: after + traces)
    }

    /// G243 — *Keep this Mac awake* ▸, always_on's items followed by a separator; nothing while it gives none.
    @discardableResult
    private func insertKeepAwakeItems(in menu: NSMenu, at index: Int) -> Int {
        guard let built = keepAwakeItems?(), !built.isEmpty else { return 0 }
        let items = built + [NSMenuItem.separator()]
        for (offset, item) in items.enumerated() {
            item.tag = Self.keepAwakeTag
            menu.insertItem(item, at: index + offset)
        }
        return items.count
    }

    @discardableResult
    private func insertTraceItems(in menu: NSMenu, at index: Int) -> Int {
        guard let traces = traceMenu() else { return 0 }
        var items: [NSMenuItem] = []
        let line = NSMenuItem(title: Self.traceHeader(traces), action: nil, keyEquivalent: "")
        line.isEnabled = false
        items.append(line)
        if traces.isPaused {
            let resume = NSMenuItem(title: Copy.Traces.menuResume, action: #selector(traceAction(_:)), keyEquivalent: "")
            resume.representedObject = TraceMenuActionBox(.resume)
            items.append(resume)
        } else {
            let pause = NSMenuItem(title: Copy.Traces.menuPause, action: nil, keyEquivalent: "")
            let submenu = NSMenu()
            for (title, choice) in [(Copy.Traces.pauseHour, TraceRecorder.PauseChoice.hour),
                                    (Copy.Traces.pauseTomorrow, .untilTomorrow),
                                    (Copy.Traces.pauseResumed, .untilResumed)] {
                let item = NSMenuItem(title: title, action: #selector(traceAction(_:)), keyEquivalent: "")
                item.target = self
                item.representedObject = TraceMenuActionBox(.pause(choice))
                submenu.addItem(item)
            }
            pause.submenu = submenu
            items.append(pause)
        }
        let forget = NSMenuItem(title: Copy.Traces.menuForget, action: #selector(traceAction(_:)), keyEquivalent: "")
        forget.representedObject = TraceMenuActionBox(.forget)
        items.append(forget)
        items.append(NSMenuItem.separator())
        for (offset, item) in items.enumerated() {
            if item.action != nil { item.target = self }
            item.tag = Self.traceTag
            menu.insertItem(item, at: index + offset)
        }
        return items.count
    }

    /// "Recording traces", "Traces paused until 3:40 PM", "Traces paused until you resume".
    nonisolated static func traceHeader(_ state: TraceMenuState) -> String {
        switch state {
        case .recording: Copy.Traces.menuRecording
        case .paused(let until?): Copy.Traces.menuPausedUntil(until)
        case .paused(nil): Copy.Traces.menuPausedUntilResumed
        }
    }

    @objc private func traceAction(_ sender: NSMenuItem) {
        guard let box = sender.representedObject as? TraceMenuActionBox else { return }
        onTraceAction?(box.action)
    }

    private func insertExportWaitItems(in menu: NSMenu, at index: Int) {
        for (offset, line) in exportWaitLines().enumerated() {
            let item = NSMenuItem(title: line, action: nil, keyEquivalent: "")
            item.isEnabled = false
            item.tag = Self.exportWaitTag
            menu.insertItem(item, at: index + offset)
        }
    }

    /// "2 hours ago", or nil before the first Sleep.
    private func relativeLastSleep() -> String? {
        guard let date = StatusSnapshot.parseDate(currentSnapshot?.lastSleepAt) else { return nil }
        let fmt = RelativeDateTimeFormatter()
        fmt.unitsStyle = .full
        return fmt.localizedString(for: date, relativeTo: Date())
    }

    private func sleepTimesLine() -> String {
        Self.sleepTimesLine(last: relativeLastSleep(), next: StatusSnapshot.parseDate(currentSnapshot?.nextSleepAt))
    }

    /// "Slept 2 hours ago · next Tomorrow, 3:00 AM": the day in the app's one day grammar (`RelativeDay`, DR-58) and
    /// the time in the viewer's own clock style.
    nonisolated static func sleepTimesLine(last: String?, next date: Date?, now: Date = DayWords.today,
                                           calendar: Calendar = .autoupdatingCurrent,
                                           locale: Locale = .autoupdatingCurrent) -> String {
        guard let date else { return Copy.MenuBar.sleepTimes(last: last, nextDay: nil, nextTime: nil) }
        let day = RelativeDay.phrase(ISODay.today(now: date, calendar: calendar),
                                     today: ISODay.today(now: now, calendar: calendar), locale: locale)
        var style = Date.FormatStyle(date: .omitted, time: .shortened, locale: locale, calendar: calendar)
        style.timeZone = calendar.timeZone
        return Copy.MenuBar.sleepTimes(last: last, nextDay: day, nextTime: date.formatted(style))
    }

    // MARK: - Actions

    @objc private func openApp() {
        onOpenApp?()
    }

    @objc private func openSleepPageAction() {
        onOpenSleepPage?()
    }

    @objc private func searchAction() {
        onSearch?()
    }

    @objc private func openQuestionsAction() {
        onOpenQuestions?()
    }

    @objc private func runSleepAction() {
        guard let onRunSleep else { return }
        Task { await onRunSleep() }
    }

    @objc private func saveClipboardAction() {
        guard let onSaveClipboardURL else { return }
        Task { await onSaveClipboardURL() }
    }

    @objc private func importFileAction() {
        onImportFile?()
    }

    @objc private func showBookmarksAction() {
        // After the menu has closed, so the panel takes the keyboard.
        DispatchQueue.main.async { [weak self] in
            self?.onShowBookmarks?(self?.statusItem?.button?.window?.frame)
        }
    }

    @objc private func previewSaveWhyAction(_ sender: NSMenuItem) {
        guard let channel = sender.representedObject as? String else { return }
        onPreviewSaveWhy?(channel)
    }

    @objc private func quitApp() {
        NSApplication.shared.terminate(nil)
    }

    @objc private func openSettingsAction() { onOpenSettings?() }

    @objc private func checkForUpdatesAction() { updates?()?.check() }

    /// The system's About panel, brought forward over whatever is in front (a menu bar app is not the active app).
    @objc private func aboutAction() {
        NSApp.activate(ignoringOtherApps: true)
        NSApp.orderFrontStandardAboutPanel(nil)
    }

    /// Rex's version row: a click copies what a report needs, and the header says so until the menu is built again.
    @objc private func copyVersionAction() {
        AppPasteboard.board.clearContents()
        AppPasteboard.board.setString(Self.versionInfo(AppVersion.current(),
                                                       os: ProcessInfo.processInfo.operatingSystemVersionString),
                                      forType: .string)
        flashHeader(Copy.MenuBarMore.copiedVersion)
    }

    /// "0.8.2 (2723)", or "development build" for a bundle-less run.
    nonisolated static func versionWords(_ version: AppVersion) -> String {
        guard let short = version.short else { return Copy.MenuBarMore.developmentBuild }
        return version.build.map { "\(short) (\($0))" } ?? short
    }

    /// What *Copy Version Info* puts on the clipboard: the app's version and the macOS it runs on, nothing personal.
    nonisolated static func versionInfo(_ version: AppVersion, os: String) -> String {
        Copy.MenuBarMore.versionInfo(versionWords(version), os: os)
    }

    /// Reads a URL off the clipboard and posts it to the media/sources ingest
    /// endpoint. The endpoint ships in a later wave, so a 404 surfaces a
    /// transient "coming soon" header in the menu rather than crashing.
    func saveClipboardURL() async {
        guard let raw = AppPasteboard.board.string(forType: .string),
              let url = Self.firstURL(in: raw) else {
            flashHeader(Copy.MenuBar.clipboardHasNoURL)
            return
        }
        do {
            try await APIClient.shared.saveSource(url: url)
            flashHeader(Copy.MenuBar.saved(url))
            await refreshAfterAction()
        } catch let APIError.httpError(code, _) where code == 404 {
            flashHeader(Copy.MenuBar.saveComingSoon)
        } catch {
            flashHeader(Copy.MenuBar.saveFailed)
        }
    }

    /// One immediate poll + apply, used after a quick action so the icon/badge
    /// reacts without waiting for the 30s loop.
    func refreshAfterAction() async {
        if let snap = await StatusService.shared.fetch() {
            apply(snapshot: snap, justFinishedAt: justFinishedAt)
        }
    }

    /// Briefly swap the disabled header line to convey a transient message, then
    /// restore the real header on the next rebuild.
    private func flashHeader(_ message: String) {
        guard let menu = statusItem?.menu, let header = menu.items.first else { return }
        header.title = Copy.MenuBar.flash(message)
    }

    private static func firstURL(in text: String) -> String? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        // Accept a bare http(s) URL on the clipboard.
        if let url = URL(string: trimmed), let scheme = url.scheme,
           scheme == "http" || scheme == "https", url.host != nil {
            return trimmed
        }
        // Otherwise scan for the first http(s) substring.
        if let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue) {
            let range = NSRange(trimmed.startIndex..., in: trimmed)
            if let match = detector.firstMatch(in: trimmed, range: range),
               let u = match.url, let scheme = u.scheme,
               scheme == "http" || scheme == "https" {
                return u.absoluteString
            }
        }
        return nil
    }
}

#if DEBUG
extension MenuBarManager {
    /// Tiny harness so a frame can be eyeballed without launching the menu bar.
    /// Returns rendered colour images for each state at frame 0 (used in
    /// previews / manual inspection; costs nothing in release builds).
    /// Overlays are already baked into the frame (R2), so nothing is merged.
    static func debugRenderAllStates() -> [(String, NSImage)] {
        let states: [BookwormState] = [
            .awake, .sleeping(stage: 3), .digesting, .happy, .curious(count: 7), .hungry, .reading, .error,
        ]
        return states.map { st in
            (st.caseName, BookwormRenderer.smallImage(state: st, frameStep: 0, pointSize: spritePointSize))
        }
    }
}
#endif

extension MenuBarManager: NSMenuDelegate {
    /// "requested 2 hours ago" must be true when the menu opens, not when it was
    /// last rebuilt — AppKit calls this just before showing the menu.
    nonisolated func menuNeedsUpdate(_ menu: NSMenu) {
        MainActor.assumeIsolated {
            // Only the status item's own menu: a submenu opening asks too, and holds none of these lines.
            if menu === self.statusItem?.menu { self.refreshLiveItems(in: menu) }
        }
    }
}

/// G218 — the menu's traces state: recording, or paused until a time in words (nil: until the person resumes).
enum TraceMenuState: Equatable {
    case recording
    case paused(until: String?)

    var isPaused: Bool { if case .paused = self { true } else { false } }

    /// The recorder's state in menu terms; nil while traces are off (or on a server, or unreadable): no traces block.
    @MainActor
    static func of(_ recorder: TraceRecorder, now: Date = Date()) -> TraceMenuState? {
        switch recorder.state {
        case .recording: .recording
        case .paused: .paused(until: TracesControlsLogic.pausedWhen(recorder.settings.pausedUntil, now: now))
        case .off, .notThisMac, .failed: nil
        }
    }
}

enum TraceMenuAction: Equatable {
    case pause(TraceRecorder.PauseChoice)
    case resume
    case forget
}

/// `NSMenuItem.representedObject` holds an object.
private final class TraceMenuActionBox: NSObject {
    let action: TraceMenuAction
    init(_ action: TraceMenuAction) { self.action = action }
}

/// Onboarding v3 — the real menu-bar worm's hello, decided purely (`MenuBarGreetingTests`).
enum MenuBarGreeting {
    /// The happy sheet: its key frame holds, the frames after it are the hop.
    static let pose: BookwormState = .happy

    struct Beat: Equatable {
        let step: Int
        let hold: TimeInterval
    }

    /// The pose's frames after its key frame, each held for its sheet's own time (ruling 18). Empty for a pose of one
    /// frame (nothing to play).
    static func beats(frameCount: Int, seconds: [TimeInterval]) -> [Beat] {
        guard frameCount > 1, !seconds.isEmpty else { return [] }
        return (1..<frameCount).map { Beat(step: $0, hold: seconds[$0 % seconds.count]) }
    }

    /// Only where it can be seen and only as the sprite's own frames: never while hidden, under Reduce Motion (DR-66:
    /// the moving value is gated), or while the flight still carries it.
    static func greets(isVisible: Bool, reduceMotion: Bool, flying: Bool) -> Bool {
        isVisible && !reduceMotion && !flying
    }
}
