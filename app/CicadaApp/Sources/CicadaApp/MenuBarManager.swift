import SwiftUI
import AppKit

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
        BookwormRenderer.smallImage(state: state, frameStep: frameStep, pointSize: pointSize, keepingAwake: keepingAwake)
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

    nonisolated static func withCaffeinate(_ label: String, _ keepingAwake: Bool) -> String {
        keepingAwake ? Copy.MenuBar.withCaffeinate(label) : label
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
        guard hold.holding != keepingAwake || hold.onBattery != caffeinateOnBattery else { return }
        keepingAwake = hold.holding
        caffeinateOnBattery = hold.onBattery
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
                                                keepingAwake: keepingAwake)
        } else {
            image = BookwormRenderer.smallImage(state: state, frameStep: frameStep, pointSize: Self.spritePointSize,
                                                keepingAwake: keepingAwake)
        }
        let label = Self.withCaffeinate(Self.accessibilityLabel(for: state), keepingAwake)
        image.accessibilityDescription = label
        button.image = image
        button.setAccessibilityLabel(label)
        // The badge's number, in words, on hover ("12 conversations waiting for Sleep", owner 2026-10-19).
        button.toolTip = Self.withCaffeinate(Self.toolTip(for: state), keepingAwake)
        button.imagePosition = .imageOnly
        button.title = ""
    }

    // MARK: - Dropdown

    private func rebuildMenu() {
        let menu = NSMenu()

        // Status header (disabled): "<icon> <title> — <detail>".
        let door = sleepDoor?()
        let header = NSMenuItem(title: door?.menuHeader ?? Copy.MenuBar.header(state.title, state.detail), action: nil,
                                keyEquivalent: "")
        header.isEnabled = false
        menu.addItem(header)

        menu.addItem(NSMenuItem.separator())
        // G218 — while traces record or are paused: the line that says so, Pause ▸ or Resume, Forget.
        insertTraceItems(in: menu, at: menu.items.count)

        // Inbox count.
        let inboxTotal = currentSnapshot?.inbox.total ?? 0
        let inboxTitle = Copy.menuBarInboxLine(inboxTotal)
        let inboxItem = NSMenuItem(title: inboxTitle, action: nil, keyEquivalent: "")
        inboxItem.isEnabled = false
        menu.addItem(inboxItem)

        // Last / next sleep.
        let lastItem = NSMenuItem(title: Copy.MenuBar.lastSleep(relativeLastSleep()), action: nil, keyEquivalent: "")
        lastItem.isEnabled = false
        menu.addItem(lastItem)

        let nextItem = NSMenuItem(title: nextSleepLine(), action: nil, keyEquivalent: "")
        nextItem.isEnabled = false
        menu.addItem(nextItem)
        if keepingAwake {
            let awakeItem = NSMenuItem(title: Copy.MenuBar.caffeinateLine(onBattery: caffeinateOnBattery), action: nil,
                                       keyEquivalent: "")
            awakeItem.image = NSImage(systemSymbolName: "mug.fill", accessibilityDescription: nil)
            awakeItem.isEnabled = false
            menu.addItem(awakeItem)
        }
        // R-IB22 — the text twin of an export reminder, permission or not.
        insertExportWaitItems(in: menu, at: menu.items.count)

        menu.addItem(NSMenuItem.separator())

        // Quick actions.
        let isRunning = currentSnapshot?.sleep.status == "running"
        let runItem = NSMenuItem(title: door?.menuItemTitle ?? Copy.consolidateNow, action: #selector(runSleepAction),
                                 keyEquivalent: "r")
        runItem.target = self
        runItem.isEnabled = !isRunning || door?.isPaused == true
        menu.addItem(runItem)

        let saveItem = NSMenuItem(title: Copy.MenuBar.saveClipboardURL, action: #selector(saveClipboardAction), keyEquivalent: "s")
        saveItem.target = self
        menu.addItem(saveItem)

        // Track I T5 (R-IA26): the one intake from the menu bar; the status
        // button as a drag target waits on design §14 item 5.
        let importItem = NSMenuItem(title: Copy.intakeMenuBarItem, action: #selector(importFileAction), keyEquivalent: "i")
        importItem.target = self
        menu.addItem(importItem)

        // G191 v3 — the bookmark history (Maccy-like): a searchable list under the status item.
        if onShowBookmarks != nil {
            let bookmarksItem = NSMenuItem(title: Copy.Bookmarks.menuItem, action: #selector(showBookmarksAction),
                                           keyEquivalent: "b")
            bookmarksItem.target = self
            menu.addItem(bookmarksItem)
        }

        let openItem = NSMenuItem(title: Copy.MenuBar.openCicada, action: #selector(openApp), keyEquivalent: "o")
        openItem.target = self
        menu.addItem(openItem)

        if onPreviewSaveWhy != nil, SaveWhyPreview.isAvailable() {
            menu.addItem(NSMenuItem.separator())
            for browser in SaveWhyPreview.browsers {
                let item = NSMenuItem(title: Copy.SaveWhy.previewItem(browser.name),
                                      action: #selector(previewSaveWhyAction(_:)), keyEquivalent: "")
                item.target = self
                item.representedObject = browser.channel
                menu.addItem(item)
            }
        }

        menu.addItem(NSMenuItem.separator())

        let quitItem = NSMenuItem(title: Copy.MenuBar.quitCicada, action: #selector(quitApp), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        menu.delegate = self
        statusItem?.menu = menu
    }

    /// Swaps the tagged reminder lines for the current ones, right after "Next sleep".
    fileprivate func refreshExportWaitItems(in menu: NSMenu) {
        for item in menu.items where item.tag == Self.exportWaitTag { menu.removeItem(item) }
        let anchor = menu.items.firstIndex { $0.title.hasPrefix(Copy.MenuBar.nextSleepPrefix) }
        insertExportWaitItems(in: menu, at: anchor.map { $0 + 1 } ?? 0)
    }

    /// G218 — swaps the traces block for the current one, right after the header and its separator.
    fileprivate func refreshTraceItems(in menu: NSMenu) {
        for item in menu.items where item.tag == Self.traceTag { menu.removeItem(item) }
        insertTraceItems(in: menu, at: min(2, menu.items.count))
    }

    private func insertTraceItems(in menu: NSMenu, at index: Int) {
        guard let traces = traceMenu() else { return }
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

    /// "2 hours ago", or nil before the first Sleep (the line then says "never").
    private func relativeLastSleep() -> String? {
        guard let date = StatusSnapshot.parseDate(currentSnapshot?.lastSleepAt) else { return nil }
        let fmt = RelativeDateTimeFormatter()
        fmt.unitsStyle = .full
        return fmt.localizedString(for: date, relativeTo: Date())
    }

    private func nextSleepLine() -> String {
        Self.nextSleepLine(StatusSnapshot.parseDate(currentSnapshot?.nextSleepAt))
    }

    /// "Next sleep: Today, 3:00 AM": the day in the app's one day grammar (`RelativeDay`, DR-58) and the time in the
    /// viewer's own clock style (it was a hand-spelled "today 3:00 AM" / "EEE h:mm a" until round 3).
    nonisolated static func nextSleepLine(_ date: Date?, now: Date = Date(), calendar: Calendar = .autoupdatingCurrent,
                                          locale: Locale = .autoupdatingCurrent) -> String {
        guard let date else { return Copy.MenuBar.nextSleep(day: nil, time: nil) }
        let day = RelativeDay.phrase(ISODay.today(now: date, calendar: calendar),
                                     today: ISODay.today(now: now, calendar: calendar), locale: locale)
        var style = Date.FormatStyle(date: .omitted, time: .shortened, locale: locale, calendar: calendar)
        style.timeZone = calendar.timeZone
        return Copy.MenuBar.nextSleep(day: day, time: date.formatted(style))
    }

    // MARK: - Actions

    @objc private func openApp() {
        onOpenApp?()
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
            self.refreshExportWaitItems(in: menu)
            // G218 — whether traces record is true when the menu opens, not when it was last rebuilt. Only the
            // status item's own menu (a Pause submenu opening asks too, and has no traces block of its own).
            if menu === self.statusItem?.menu { self.refreshTraceItems(in: menu) }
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
