import SwiftUI
import AppKit
import UniformTypeIdentifiers
import CicadaUI

struct ContentView: View {
    /// Home is the front door (G108, R-IB2); a stored selection still wins.
    @State private var selectedTab: AppTab = .home
    /// The links behind a login wall as of the last look (`nil` before the first); see `noteReadWalls`.
    @State private var seenWalls: Set<String>?
    /// Reopen where the user left off. Always read back through
    /// `AppTab.restored(from:)`: this string can name a tab that no longer
    /// exists (G68 retired five of them).
    @AppStorage("cicada.selectedTab") private var selectedTabRaw = AppTab.home.rawValue
    /// R-DS15 — the sidebar with words (the default since 2026-12-21, ruling 116 (3)) or the icon rail (`SidebarFold`).
    private var labelledSidebar: Bool { SidebarFold.shared.labelled }
    /// G218 (owner 2026-10-26) — the Traces page is on the rail (mirrored from the recorder's answer).
    @AppStorage(TracesPageVisibility.key) private var tracesPage = false
    @Environment(TraceRecorder.self) private var traceRecorder: TraceRecorder?
    // G117 / G145 (round 4 phase B) — the onboarding flow: six pages (Welcome,
    // Import, Agents, Who reads, Keep it running, You're set) replacing Track I's
    // one-screen Welcome and, before it, the four-step first-run sheet. Still gated per-bank (`OnboardingState`, R5)
    // rather than the old machine-global `hasSeenConnectGuide` flag: switching
    // to a fresh bank must show it again even on a Mac that already onboarded
    // a different one. `FirstRunGate` still decides, and unknown is still
    // never empty. the Agents page keeps the long-form wiring.
    @State private var showFirstRun = false
    /// First run, or Settings → General's *Run setup again* (R-IB16).
    @State private var welcomeMode: OnboardingMode = .firstRun
    /// G136 — the ⌘K find palette (Find, with Ask as a mode; round-3 design
    /// §3). An overlay on this root, not a sheet (A11).
    @State private var paletteOpen = false
    /// "Switch to light/dark" writes the key `CicadaApp` already observes.
    @AppStorage(ThemeStore.defaultsKey) private var colorSchemeRaw = AppearancePreference.defaultChoice.rawValue
    @Environment(FindPaletteModel.self) private var find
    /// R-IB5 — ⌘K on Home focuses this field instead of opening the overlay.
    @Environment(HomeSearch.self) private var homeSearch
    /// "Switch to <bank>" makes `BankSwitcher`'s own call (R-SU13).
    @Environment(BanksViewModel.self) private var banksVM

    @Environment(GraphViewModel.self) private var graphVM
    @Environment(InboxViewModel.self) private var inboxVM
    @Environment(Store.self) private var store
    @Environment(SleepViewModel.self) private var sleepVM
    @Environment(SleepEngineViewModel.self) private var sleepEngineVM
    @Environment(ConnectionsViewModel.self) private var connectionsVM
    /// G126 R9 — consumes a the Sources page "Import in Sleep →"
    /// hand-off by switching the rail's own selection.
    @Environment(AppRouter.self) private var router
    /// G152 — the guided tour: modal over the page area, the rail and the titlebar inert under it.
    @Environment(TourController.self) private var tour
    @Environment(AppLock.self) private var appLock: AppLock?
    /// Track I T5 — the one intake: every file dropped on this window lands here.
    @Environment(IntakeRouter.self) private var intake
    /// G118 slice 2 — drives the Reader inspector below; a bank switch
    /// closes it and empties the cache (R-PU26).
    @Environment(ProvenanceRouter.self) private var provenance
    @Environment(ProvenanceCache.self) private var provenanceCache
    @Environment(ProjectsCache.self) private var projectsCache
    @Environment(BacklogCache.self) private var backlogCache
    @Environment(ReadingSitesCache.self) private var readingSitesCache
    @Environment(RemindersCache.self) private var remindersCache
    @Environment(SourceStreamsModel.self) private var sourceStreams
    @Environment(ChannelItemsCache.self) private var channelItemsCache
    @Environment(SavedItemsModel.self) private var savedItems: SavedItemsModel?
    @Environment(SavedGroupsModel.self) private var savedGroups: SavedGroupsModel?
    @Environment(GroupSuggestionModel.self) private var groupSuggestion: GroupSuggestionModel?
    @Environment(VideoStateCache.self) private var videoStateCache
    @Environment(ExploreCache.self) private var exploreCache
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// The menu-bar worm waits while onboarding has not introduced it (`MenuBarIntro`, owner 2026-10-23).
    @Environment(MenuBarManager.self) private var menuBar: MenuBarManager?
    /// True while a file is dragged over the window — shows the drop veil (I1).
    @State private var dropTargeted = false
    /// Drop anything (owner 2026-12-05): where the pointer is while something is dragged over the window (the veil's
    /// dither follows it), and the card a drop of a picture, a link, a document or words opens.
    @State private var dropPoint: CGPoint?
    @State private var dropCapture = DropCaptureCenter()

    /// The first half of the window's lifecycle modifiers — split from `body` so the type checker never faces
    /// one chain of every `onChange` (G162 and G166 both add to it).
    private var lifecycleStage: some View {
        overlayLayers
        // No `.task { load() }` here: `graphVM`/`inboxVM` are thin
        // projections over `Store.graph`/`Store.inbox` (§5.5). The Store
        // hydrates both from disk and refreshes them itself
        // (`store.bootstrap()`, wired in `CicadaApp`'s `.onAppear`); the VMs
        // pick up every subsequent change reactively (`GraphViewModel`'s
        // `observeStore()`; `InboxViewModel.items` reads the snapshot
        // directly), so there's nothing left for ContentView to kick off.
        // R6 — still reads Store snapshots only, no extra fetch. But it can no
        // longer decide on `.onAppear` alone: `store.bootstrap()` is async, so
        // at this point `store.bank` is usually still the placeholder
        // `"default"` and `store.graph` is unloaded. Deciding there asked
        // `isOnboarded` about the wrong bank and read "not loaded" as "empty",
        // which put the sheet on top of an onboarded bank's real data on every
        // cold launch. `FirstRunGate` holds the rule (unknown is never empty);
        // this view just re-asks it whenever an input lands.
        .onAppear {
            selectedTab = AppTab.restored(from: selectedTabRaw).landing(tracesPage: tracesPage)
            evaluateFirstRun()
            intake.welcomeActive = showFirstRun
            // A page's own drop target hands its pictures and documents to the window's drop card.
            intake.onCaptures = { [dropCapture, store] items in
                WindowDrop.present(items, capture: dropCapture, store: store)
            }
            resumePermissionStep()
        }
        // The gear's dot reads the engine the person chose (owner 2026-10-16), so the choice is read once the backend
        // answers, not only when a page that shows it is visited. Keyed on the first status landing: a read before
        // the backend is up fails quietly and runs again when it answers.
        .task(id: store.status.value == nil) {
            if store.status.value != nil, sleepEngineVM.response == nil { await sleepEngineVM.load() }
        }
        // DR-42 (R-DI3) — the window closing sends a held answer now; the app lives on in the menu bar.
        .onDisappear { Task { await store.flushHeld() } }
        // R-IB15 — while the Welcome shows, every arrival is staged on it.
        .onChange(of: showFirstRun) { _, showing in
            intake.welcomeActive = showing
            // Onboarding ended without passing the worm's step (Set up later, the demo, a rerun's Close, Open Cicada
            // after a jump): the worm is let into the menu bar, with no flight. A no-op once it is already there.
            if !showing { menuBar?.introduce(.instant) }
        }
        // The roster resolving the active bank, and the graph snapshot landing
        // (from the on-disk cache or the network), are the two events that turn
        // an unknown input into a known one.
        .onChange(of: store.bank) { _, _ in evaluateFirstRun() }
        // G205 — a new agent request is posted once as a Mac notification, whichever page shows.
        .onChange(of: inboxVM.agentRequests.map(\.id), initial: true) { _, _ in
            AgentRequestNotifier.shared.observe(inboxVM.agentRequests)
        }
        // G118 slice 2 (R-PU26) — the Reader and its cache belong to no bank:
        // episode ids restart every day in every bank, so a switch closes the
        // Reader and forgets every cached document rather than show another
        // bank's conversation under this one.
        // R-DI19 — and the Inbox's open question and tab go with it: ids repeat across banks — and the Projects
        // cache: project ids repeat across banks (R-PP3) — and the backlog's: item ids repeat across banks (R-B18) —
        // and what each source brought in (G161): episode and page ids repeat across banks too.
        .onChange(of: store.bank) { old, _ in
            provenance.close()
            provenanceCache.reset()
            LinkFactsCache.shared.reset()
            Task { await APIClient.shared.resetEntityCards() }
            projectsCache.reset()
            backlogCache.reset()
            channelItemsCache.reset()
            savedItems?.reset()
            savedGroups?.reset()
            groupSuggestion?.reset()
            videoStateCache.reset()
            // G162 — a page on screen keeps its video rows: the reset forgot the answers, never what was asked.
            if videoStateCache.wantsReads { Task { await videoStateCache.revalidate() } }
            // G166 exploring — the run is per bank; a page on screen reads the new bank's at once.
            exploreCache.reset()
            Task { await exploreCache.revalidate() }
            // G166 — the sites list and its icons are per bank.
            readingSitesCache.reset()
            remindersCache.reset()
            // G245 — a source's streams, counts and health are per bank.
            sourceStreams.reset()
            Task { await SiteIconStore.shared.clear(bank: old) }
            inboxVM.resetColumns()
        }
    }

    var body: some View {
        refreshStage
        .onChange(of: selectedTab) { _, newValue in
            // Owner 2026-10-26 — a hidden page is never shown, whichever door asked for it (a stored selection, a
            // hand-off, ⌘K, the tour): it lands where its content is now (`AppTab.landing`).
            let landing = newValue.landing(tracesPage: tracesPage)
            guard landing == newValue else { selectedTab = landing; return }
            selectedTabRaw = newValue.rawValue
            // Bug 3 / G108 — a different tab drops the entity card's stale
            // "go deeper" trail (the currently-open card, if any, is left
            // alone; only its click-through history is cleared).
            graphVM.resetNavigationHistory()
        }
        .onChange(of: router.pendingPalette) { _, _ in consumePaletteRequest() }
        // G260 S4 — the Graph page's view last shown, for the rail's Graph cell and ⌘2.
        .onChange(of: GraphPageView.showing(tab: selectedTab, pageView: graphVM.pageView)) { _, view in
            if let view { GraphPageMemory.remember(view) }
        }
        // G218 — the recorder's answer decides the Traces page; before it answers, the last answer stands. A Wipe (or
        // traces never turned on) takes the page away, and a page left showing lands on Sources.
        .onChange(of: traceRecorder?.pageShown, initial: true) { _, shown in
            guard let shown else { return }
            tracesPage = shown
            if !shown, selectedTab == .traces { selectedTab = .sources }
        }
        // R-SU5 — the instant tier is rebuilt off the main actor whenever an
        // input moves, open or not, so the first ⌘K never waits on a build.
        .background { FindIndexTask() }
        // G126 R9 — Integrations is a page of the Settings panel (DR-33), a
        // view that cannot flip `selectedTab` itself; it stages a tab on the
        // shared `AppRouter` and this view is the one that actually switches.
        // Leaving for a page closes the panel first (R-DS24): General's *Show
        // setup checklist* writes `pendingTab` directly, not through a router
        // hand-off, and would otherwise change the page under a panel that
        // stays up.
        .onChange(of: router.pendingTab) { _, newTab in
            guard let newTab else { return }
            router.closeSettings()
            // A hand-off a key made (the full list's Esc back to Home) lands in one frame (DR-60).
            if router.pendingTabByKey {
                router.pendingTabByKey = false
                Instant.run { selectedTab = newTab }
            } else {
                withAnimation(CicadaMotion.pageIn(reduceMotion: reduceMotion)) { selectedTab = newTab }
            }
            router.pendingTab = nil
        }
        // Ruling 48 (1): a question's reason says its age in words, worded by the server for today — a new day
        // asks for them again (the inbox's ETag moves with the date, so this is one fresh read, never a stale 304).
        .onReceive(NotificationCenter.default.publisher(for: .NSCalendarDayChanged)) { _ in
            Task { await store.refresh([.inbox]) }
        }
        // G139 — Settings → You → "Show on graph": the tab switch above and
        // the reveal here are staged together by `routeToEntity`.
        .onChange(of: router.pendingRevealEntity) { _, id in
            guard id != nil, let id = router.consumeRevealEntity() else { return }
            graphVM.revealEntity(id: id)
        }
        // G117 — Settings → General's "Run setup again" hand-off. The panel's
        // pages cannot flip `showFirstRun` themselves (same reason
        // `pendingTab` exists above), so `requestFirstRun` closes the panel
        // and stages this flag on the shared `AppRouter`.
        .onChange(of: router.pendingFirstRun) { _, isPending in
            guard isPending else { return }
            welcomeMode = .rerun
            withAnimation(CicadaMotion.morph(reduceMotion: reduceMotion)) { showFirstRun = true }
            router.pendingFirstRun = false
        }
        // G118 slice 2 (P5) — an evidence chip inside the palette's Ask mode
        // opens the Reader, which lives on THIS window; the palette steps
        // aside so the person sees the sentence instead of an overlay
        // covering it (the Ask sheet did the same before G136).
        .onChange(of: provenance.revision) { _, _ in if paletteOpen { closePalette() } }
    }

    /// The caches and the first-run check follow the Store — split out of `body`, whose one modifier chain took the
    /// type checker several seconds in a release build (the 0.6.0 runner gave up on a smaller one elsewhere).
    private var refreshStage: some View {
        lifecycleStage
        // G162 — the video reads follow what their ETags fold (a 304 costs nothing); a cache no page has asked of
        // stays unread until a page that shows it appears. A bank switch keeps what was asked (`wantsReads`).
        .onChange(of: store.version) { old, new in
            guard VideoRefresh.shouldRevalidate(old: old, new: new), videoStateCache.wantsReads else { return }
            Task { await videoStateCache.revalidate() }
        }
        // G166 exploring — "Picked up" and each recorded capture show within a second of the queue file or a capture
        // record moving (the `exploreQueue` and `captures` components); unread until Sources asks.
        .onChange(of: store.version) { old, new in
            guard ExploreRefresh.shouldRevalidate(old: old, new: new), exploreCache.wantsReads else { return }
            Task { await exploreCache.revalidate() }
        }
        // The engine choice changed somewhere else (or a run started or ended on another engine): the Sleep page's
        // button, lamp and answers follow it without a revisit.
        .onChange(of: store.version) { old, new in
            guard SleepEngineRefresh.shouldReload(old: old, new: new, loaded: sleepEngineVM.response != nil,
                                                  saving: sleepEngineVM.isSaving) else { return }
            Task { await sleepEngineVM.load() }
        }
        // A cached hover preview has no validator, so any change to the
        // bank's episodes or entities forgets them (final review): `/inbox`
        // ETags over inbox + entities + episodes, so its snapshot landing a
        // new value is the one Store signal that covers an episode rewritten
        // in place (G104) as well as a page re-enriched; the graph covers
        // entities on its own. A 304 leaves `loadedAt` alone, so an idle
        // sync never empties the cache.
        .onChange(of: store.inbox.loadedAt) { _, _ in provenanceCache.forgetSpans() }
        // G166 — a link an agent found behind a login wall is announced once, wherever the person is; the row in
        // the Feed keeps the flag. The first look after launch or a bank switch announces nothing.
        .onChange(of: store.sources.loadedAt) { _, _ in noteReadWalls() }
        .onChange(of: store.bank) { _, _ in seenWalls = nil }
        .onChange(of: store.graph.loadedAt) { _, _ in provenanceCache.forgetSpans() }
        .onChange(of: store.banks.loadedAt) { _, _ in evaluateFirstRun() }
        .onChange(of: store.graph.loadedAt) { _, _ in evaluateFirstRun() }
    }

    /// The two layers that cover the whole window — the ⌘K palette and the Settings panel
    /// (DR-33) — split out of `body` for the reason `windowLayers` is: one modifier chain
    /// holding both passed what the type checker solves in reasonable time.
    private var overlayLayers: some View {
        windowLayers
        // G136 — ⌘K is a menu command (`FindCommands`, A6) that stages a
        // request on the router; `PaletteToggle` ignores it while the Settings
        // panel is up (R-DS21).
        .overlay {
            if paletteOpen {
                FindPalette(model: find, open: openFind, close: closePalette)
            }
        }
        // DR-33 — Settings is a panel inside this window, above every other layer; the shell
        // under it is inert (R-DS21).
        .overlay { if router.settingsOpen { SettingsPanel() } }
        // Ruling 98: Delete's one confirm, wherever a conversation shows.
        .conversationDeleteSheet(Binding(get: { router.deleteRequest }, set: { router.deleteRequest = $0 }))
        // Owner 2026-11-06 — the text size's percentage, a moment after each zoom; it never takes a click.
        .overlay(alignment: .top) { ZoomPill() }
        // G260 S6 — Sleep's suggested groups: the groups column's line and the Inbox card open it here, wherever he is.
        .sheet(isPresented: Binding(get: { groupSuggestion?.sheetOpen ?? false }, set: { groupSuggestion?.sheetOpen = $0 })) {
            if let groupSuggestion, let savedGroups {
                GroupSuggestionSheet(model: groupSuggestion, groups: savedGroups) { Task { await store.refresh([.inbox]) } }
            }
        }
        // The card and the suggestion go together: a new card, or its answer elsewhere, reads the suggestion again.
        .onChange(of: inboxVM.groupSuggestions.map(\.id), initial: true) { _, _ in
            Task { await groupSuggestion?.refresh() }
        }
        // Report a problem… (tester readiness 2026-10-26): the Help menu and Settings → General open it here.
        .sheet(isPresented: Binding(get: { router.reportProblemOpen }, set: { router.reportProblemOpen = $0 })) {
            ReportProblemSheet { router.reportProblemOpen = false }
        }
        // ROR-117 — an added recording, video or photo plays or shows here; the sheet closing stops the player.
        .sheet(item: Binding(get: { router.mediaRoute }, set: { router.mediaRoute = $0 })) { route in
            MediaSheet(route: route, onAdd: addMedia, openPage: { page in
                router.mediaRoute = nil
                router.routeToEntity(page)
            }) { router.mediaRoute = nil }
        }
        // R-DS24 — the palette never shares the window with the panel, and the intake's overlay
        // (a drop, the Dock) takes the window back from it.
        .onChange(of: router.settingsOpen) { _, open in if open && paletteOpen { closePalette() } }
        .onChange(of: intake.isOverlayPresented) { _, shown in if shown { router.closeSettings() } }
        // Drop anything (real drag test 2026-12-05): the drop card sits under the palette and the Settings panel, so a
        // drop while either was open saved behind it and looked like nothing happened. The card takes the window back
        // the way the intake's overlay does.
        .onChange(of: dropCapture.isPresented) { _, shown in
            guard shown else { return }
            router.closeSettings()
            if paletteOpen { closePalette() }
        }
    }

    /// The shell and its window-wide layers (the drop veil, the Welcome,
    /// the one drop target), split out of `body`: with the Welcome's layer the
    /// single modifier chain passed what the type checker solves in reasonable
    /// time.
    private var windowLayers: some View {
        // Direction D's shell (DR-22, R-DS13): the rail, then the page. The rail draws above its
        // sibling so its tooltips float over the page instead of under it.
        HStack(spacing: 0) {
            NavRail(
                selectedTab: $selectedTab,
                labelled: labelledSidebar,
                // Owner 2026-12-05 (G253, ruling 92 amendment): an agent's decisions never count here, so the
                // Questions row's badge is Sleep's questions alone; the page still lists the decisions.
                isSleeping: store.status.value?.sleep.status == "running" || sleepVM.isRunning,
                needsAttention: connectionsVM.needsAttention(engine: sleepEngineVM.response)
            )
            .zIndex(1)
            .disabled(tour.isActive)
            // G118 slice 2 (design §4.4) — the Reader opens BESIDE whatever is showing, never over
            // it: the entity card stays up, so a belief and the sentence it came from are on screen
            // together. Content, not chrome, so it is never glass (R-M5).
            // DR-31 / R-DI6 — the Reader is a column beside whatever is open, sized first; the page gets
            // the rest. It replaced a trailing `.inspector`, whose width was not the page's to give.
            // The list pages host their own Reader as their third progressive column (R-DI6, R-DL7).
            ShellReaderHost(panel: "shell.\(selectedTab.rawValue.lowercased())",
                            showsReader: provenance.isPresented && !selectedTab.hostsOwnReader,
                            navWidth: ShellMetrics.navWidth(labelled: labelledSidebar)) {
                detailContent
                    .disabled(tour.isActive)
                    .background(CicadaTheme.background)
                    // A rolled-back mutation (or a refresh that failed with
                    // nothing on screen) posts `store.toast`; show it at the
                    // bottom of whatever page is open (§5.4).
                    .overlay(alignment: .bottom) { toastBanner }
                    // Production blocker (2026-11-06) — the backend not answering is said here, once, over every page.
                    .safeAreaInset(edge: .top, spacing: 0) { BackendBannerView() }
            } reader: {
                ReaderColumn().disabled(tour.isActive)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            // Owner 2026-10-07 — the page host is a panel with a rounded top-leading corner inside the rail-coloured
            // band and rail. Before the tour, so its scrim is not clipped.
            .shellContentPanel()
            // G152 — the tour over the page area, reading the targets the pages publish (`.tourAnchor`). An overlay
            // on the host, so the rail, the titlebar and the demo banner below are outside the scrim.
            .overlayPreferenceValue(TourAnchorKey.self) { anchors in
                TourLayer(anchors: anchors, hidden: showFirstRun || router.settingsOpen,
                          navWidth: ShellMetrics.navWidth(labelled: labelledSidebar))
            }
            // F-08 — the demo banner is laid out under the page and the Reader, never over a row (ruling R-DT8); it
            // takes no space outside the demo.
            .safeAreaInset(edge: .bottom, spacing: 0) { DemoBanner() }
        }
        .toolbar {
            ShellToolbar(labelled: labelledSidebar, toggleSidebar: { SidebarFold.shared.toggle() }, help: .page(selectedTab),
                         chrome: ShellChrome(welcomeShowing: showFirstRun, settingsOpen: router.settingsOpen,
                                             tourActive: tour.isActive, locked: appLock?.isLocked == true),
                         quietSearch: selectedTab == .home && !tour.spotlights(.commandBar))
        }
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { SidebarFold.shared.measured($0) }
        .onChange(of: CicadaTheme.uiScale) { _, _ in SidebarFold.shared.measured(SidebarFold.shared.width) }
        // No `.id(colorSchemeRaw)` here any more. Keying this subtree on the
        // mode string used to be what repainted it, because the tokens were
        // static reads SwiftUI could not track — but it rebuilt the whole
        // rail/page tree on every flip, which tears down and reloads the
        // graph's WKWebView and loses its layout. `CicadaTheme.mode` is now
        // backed by an `@Observable` store, so each view that reads a token
        // subscribes to the mode itself and repaints on its own.
        // The Welcome is an overlay, not a modal sheet, so without this the
        // shell under it stays live: Home's field takes keyboard focus and
        // swallows typing, Tab and VoiceOver reach the hidden rail and cards,
        // ⌘1–9 switch a hidden tab, and in rerun mode Home's Esc answers before
        // the Welcome's (I-b final review, finding 3). Inert while it shows.
        // R-DS25 — the page under the Settings panel never answers ⌘F.
        .environment(\.pageFindSuppressed, router.settingsOpen)
        // R-HO7 — Home's band rests while the Welcome covers it; the Welcome's own painting is in the overlay,
        // outside this environment.
        .environment(\.scenePaused, showFirstRun || appLock?.isLocked == true)
        // R-DS21 — the Settings panel is modal the same way: ⌘1–9 and page controls are inert.
        .disabled(showFirstRun || router.settingsOpen)
        .accessibilityHidden(showFirstRun || router.settingsOpen)
        // Track I T5 (R-IA24) — drop anywhere: one window-level target, the veil
        // while a file hovers, the overlay while the router shows it.
        .overlay { IntakeLayer(dropTargeted: dropTargeted && !showFirstRun, dropPoint: dropPoint, capture: dropCapture) }
        // Track I part b (spec decision 14, R-IB11) — the onboarding flow is a full-window
        // layer, not a sheet: the shell underneath is already on Home, so
        // Open Cicada reveals it. It sits above the intake layer, which stays unused
        // while it shows (R-IB15), and INSIDE the window's one drop target below:
        // a modifier's drop region is the view it wraps, so an overlay stacked
        // after `.onDrop` would take a drag over the Welcome without delivering it.
        // A panel opened from the Welcome (`FoundRow`'s settings link) must own Esc alone.
        .overlay { welcomeLayer.disabled(router.settingsOpen) }
        // The delegate reads the Welcome's state and routes the drop through the long-lived objects themselves, not
        // through this view's values: SwiftUI on macOS can keep the delegate made while the Welcome showed, so a
        // captured `showFirstRun` stayed true after Set up later and every drop went to the Welcome's door (real
        // drag test, 2026-12-05).
        .onDrop(of: DropRouting.windowTypes,
                delegate: WindowDropDelegate(targeted: $dropTargeted, point: $dropPoint,
                                             drop: WindowDrop(intake: intake, capture: dropCapture, store: store)))
    }

    /// Onboarding v3 (2026-10-24) — Cicada was reopened from the drag helper's *Reopen Cicada* (Screen Recording or Full
    /// Disk Access waiting for a fresh process): back to the same step, and the helper looks again by preflight — it
    /// closes at once when the grant took, or asks again. Onboarding's own marker waits for onboarding (`OnboardingView`).
    private func resumePermissionStep() {
        guard let marker = PermissionResume.take(matching: { !$0.isOnboarding }) else { return }
        switch marker.place {
        case .traces: router.routeToSourceDetail(SourceCatalog.tracesId)
        case .settings: router.open(.settings(.privacy, .permissions))
        default: router.routeToSources()
        }
        PermissionDragHelper.present(kind: marker.kind, place: marker.place) {}
    }

    /// G145 — the paged onboarding over the whole window (R-IB11's placement), or nothing.
    @ViewBuilder
    private var welcomeLayer: some View {
        if showFirstRun {
            OnboardingView(mode: welcomeMode, dropTargeted: dropTargeted,
                           onShowHome: {
                               withAnimation(CicadaMotion.morph(reduceMotion: reduceMotion)) {
                                   selectedTab = .home
                                   showFirstRun = false
                               }
                           },
                           onClose: {
                               withAnimation(CicadaMotion.morph(reduceMotion: reduceMotion)) { showFirstRun = false }
                           })
                .transition(.opacity)
        }
    }

    /// G117 — the one place the Welcome is raised automatically.
    /// `store.banks.value != nil` is the honest "the bank is resolved" signal:
    /// `Store` has no `hydrated` flag, and `hydrate()` sets `bank` from the
    /// roster it just read (`Store.swift`, `roster.value.active`), so the
    /// roster snapshot having a value is exactly the moment `store.bank` stops
    /// being the placeholder. A hydrated on-disk cache counts as loaded for
    /// both roster and graph — rendering the first frame from disk is the
    /// point of that cache. Never lowers `showFirstRun`: dismissal belongs to
    /// the Welcome's Start, Set up later, demo and (rerun) Close, and a
    /// re-evaluation firing under an open Welcome must not close it.
    private func evaluateFirstRun() {
        guard !showFirstRun else { return }
        let shows = FirstRunGate.shouldShow(
            bankResolved: store.banks.value != nil,
            isOnboarded: OnboardingState.isOnboarded(bank: store.bank),
            graphLoaded: store.graph.value != nil,
            graphIsEmpty: store.graph.value?.nodes.hasNoContentBeyondOwner ?? false,
            isDemo: DemoMode.isActive(store.banks.value),
            freshInstall: MenuBarIntro.phase() == .waiting
        )
        if shows {
            welcomeMode = .firstRun
            showFirstRun = true
        } else if store.banks.value != nil, store.graph.value != nil,
                  let mode = PermissionResume.reopensOnboarding(PermissionResume.peek(), gateShows: false) {
            // v3 — reopened from the drag helper mid-setup (a rerun, or a first run whose memory already has pages):
            // back to onboarding's Sources step, which takes the marker and ticks the browser again.
            welcomeMode = mode
            showFirstRun = true
        } else if MenuBarIntro.settlesWithoutStep(bankResolved: store.banks.value != nil,
                                                  graphLoaded: store.graph.value != nil,
                                                  gateShows: false, onboardingShowing: showFirstRun) {
            // A fresh install of this app on a memory that already has pages (or is onboarded, or is the demo): no
            // onboarding is coming, so the waiting worm is let into the menu bar now.
            menuBar?.introduce(.instant)
        }
    }

    private func consumePaletteRequest() {
        guard let request = router.consumePalette() else { return }
        // G152 — ⌘K waits during the tour, as it waits under the Settings panel (R-DS21): both are modal.
        switch PaletteToggle.outcome(for: request, isOpen: paletteOpen, firstRunShowing: showFirstRun,
                                     homeVisible: selectedTab == .home,
                                     settingsOpen: router.settingsOpen || tour.isActive) {
        case .open(let prefill, let mode):
            find.present(prefill: prefill, mode: mode)
            // DR-60: ⌘K never animates — the palette arrives in one frame (R-DS17).
            paletteOpen = true
        case .close:
            closePalette()
        case .focusHome(let prefill, let mode):
            homeSearch.focus(prefill: prefill, mode: mode)
        case .ignore:
            break
        }
    }

    private func closePalette() {
        paletteOpen = false
        find.dismissed()
    }

    /// The one place a palette row becomes navigation (design §3.3). The
    /// palette has already closed itself; only `.ask` and `.askedBefore`
    /// never arrive here (`FindPaletteModel.activate`) — a Settings row does,
    /// and opens through `AppRouter.openSettings` (R-HS20).
    private func openFind(_ destination: FindDestination) {
        switch destination {
        case .entity(let id) where PageSwitches.projectsPage && ProjectsModel.isProject(id, in: store.graph.value):
            // G141 PJ-5 (R-PP24, spec §11.1) — a project opens where it is tracked: Projects, its detail open.
            router.routeToProject(id)
        case .entity(let id), .belief(let id, _):
            // Seam (Track P): a belief should also open the card on
            // Perspectives, scrolled to the claim — the card is Track P's.
            withAnimation(CicadaMotion.standard(reduceMotion: reduceMotion)) { selectedTab = .graph }
            graphVM.revealEntity(id: id)
        case .entityInClusters(let id):
            router.pendingClustersEntity = id
            withAnimation(CicadaMotion.standard(reduceMotion: reduceMotion)) { selectedTab = .clusters }
        case .feedItem(let id):
            // R-DL16 — a saved item opens in Sleep › Saved's detail column, not a sheet.
            if store.sources.value?.contains(where: { $0.mediaEntityId == id }) == true {
                router.routeToSavedItem(id)
            } else {
                openFind(.entity(id: id))
            }
        case .openURL(let raw):
            if let url = URL(string: raw) { NSWorkspace.shared.open(url) }
        case .source(let id):
            router.routeToSourceDetail(id)
        case .conversations(let harness, let origin, let query):
            if let id = ConversationSource.sourceId(harness: harness, origin: origin,
                                                    rows: store.sourcesOverview.value ?? []) {
                router.pendingConversationQuery = query
                router.routeToSourceDetail(id)
            } else {
                withAnimation(CicadaMotion.standard(reduceMotion: reduceMotion)) { selectedTab = .sources }
            }
        case .conversation(let target):
            // R-SU18 — the Reader lands on the best passage; the source's own
            // list, filtered to the title, stays one ⌥⏎ away (`.conversations`).
            provenance.open(FindReaderRoute.target(for: target.span, title: target.title, harness: target.harness))
        case .evidence(let span):
            // A belief's "where it was said" (R-SU18); offered only while
            // `FindReaderSeam.isAvailable`.
            provenance.open(FindReaderRoute.target(for: span))
        case .inbox(let id):
            router.pendingInboxItem = id
            withAnimation(CicadaMotion.standard(reduceMotion: reduceMotion)) { selectedTab = .inbox }
        case .backlogItem(let project, let id):
            router.routeToBacklogItem(project: project, item: id)
        case .tab(let tab):
            withAnimation(CicadaMotion.standard(reduceMotion: reduceMotion)) { selectedTab = tab }
        case .action(let action):
            run(action)
        case .bank(let name):
            // `BankSwitcher.switchTo`'s own pair (R-SU13).
            Task { if await banksVM.activate(name) { await graphVM.loadGraph() } }
        case .settings(let section, let row):
            // R-HS20 — the one door (R-DS22). The palette has already closed itself; Home's field
            // (page placement) stays, under the panel.
            router.openSettings(section, row: row)
        case .addedFile(let id, let at):
            // ROR-117 — the file plays or shows in the app, at the second the hit matched (`MediaSheet`); moved or
            // gone, the sheet says so and offers the way to act. The default app stays one click in its header.
            router.openMedia(id: id, at: at)
        case .revealAddedFile(let id):
            // Meaning index 2 — ⌥⏎ shows the file where this Mac last saw it (the app's own record; the backend never
            // has a path) in Finder. Moved since: said in words, nothing opened.
            guard let url = MediaFileIndexer.shared.places.url(of: id) else {
                store.toast = Copy.mediaFileMoved
                break
            }
            NSWorkspace.shared.activateFileViewerSelecting([url])
        case .ask, .askedBefore:
            break
        }
    }

    /// The viewer's list is empty: the File menu's own door, so the roots guard and the speech rule are the drop's.
    private func addMedia() {
        let urls = IntakePicker.chooseMedia()
        guard !urls.isEmpty else { return }
        router.mediaRoute = nil
        intake.accept(urls: urls, from: .fileMenu)
    }

    /// R-SU13 — the same calls the owning pages make.
    private func run(_ action: PaletteAction) {
        switch action {
        // `SleepControlRow`'s own call: trigger, then refresh what it changed.
        case .consolidate: Task { await sleepVM.triggerManually(); await store.refresh([.status, .channels]) }
        case .stopConsolidating: Task { await sleepVM.cancel() }
        case .zoomIn: CicadaTheme.zoomIn()
        case .zoomOut: CicadaTheme.zoomOut()
        case .actualSize: CicadaTheme.resetZoom()
        case .lightMode: colorSchemeRaw = AppColorScheme.light.rawValue
        case .darkMode: colorSchemeRaw = AppColorScheme.dark.rawValue
        case .importFile: intake.present(from: .fileMenu)
        }
    }

    /// G166 — compares the links behind a login wall with the last look and toasts the ones that just got there.
    private func noteReadWalls() {
        let items = store.sources.value ?? []
        // An empty snapshot is not a first look: walls that were already there would toast when the real one lands.
        if seenWalls == nil && items.isEmpty { return }
        let result = ReadWords.newlyWalled(previous: seenWalls, items: items)
        seenWalls = result.current
        if let message = ReadWords.walledToast(result.fresh) { store.toast = message }
    }

    /// Transient capsule for `store.toast`, auto-clearing after its dwell (4 s; a copy confirmation's 1.5 s).
    /// Keyed on the store's toast serial so every toast — the same words twice included — restarts the
    /// timer instead of inheriting the last one's remaining time.
    @ViewBuilder
    private var toastBanner: some View {
        if let toast = store.toast {
            Text(toast)
                .font(CicadaTheme.metaMediumFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .padding(.horizontal, CicadaTheme.spacingLG)
                .padding(.vertical, 9)
                // DR-9/DR-10: a floating surface — the floating ring, and one soft
                // shadow in light only (`Theme/Elevation.swift`).
                .floatingSurface(in: Capsule())
                .padding(.bottom, 22)
                .transition(.move(edge: .bottom).combined(with: .opacity))
                .task(id: store.toastSerial) {
                    try? await Task.sleep(for: .seconds(store.toastDwell))
                    guard !Task.isCancelled else { return }
                    store.toast = nil
                }
        }
    }

    /// The graph view is never torn down by a tab switch (owner, 2026-09-03:
    /// "if I zoom in and change tab and go back, it should still be zoomed in
    /// to where I was"). A `switch` here rebuilt `GraphView`'s `WKWebView` on
    /// every return — a cold re-layout, the zoom reset, and the G109 "explosion
    /// on return". The graph stays mounted underneath, hidden and inert while
    /// another tab is showing; the other tabs are built on top as before.
    @ViewBuilder
    private var detailContent: some View {
        ZStack {
            GraphPage(selectedTab: $selectedTab)
                .opacity(selectedTab == .graph ? 1 : 0)
                .allowsHitTesting(selectedTab == .graph)
                .accessibilityHidden(selectedTab != .graph)
            if selectedTab != .graph {
                // DR-84: every page but the graph is a page root here, once: a pointer's switch settles it in
                // (`pageIn`), a key's lands in one frame (DR-60).
                otherTabContent.pageRoot(selectedTab)
            }
        }
    }

    @ViewBuilder
    private var otherTabContent: some View {
        switch selectedTab {
        case .home:
            // Rebuilt on a tab switch — a cheap SwiftUI tree, unlike the graph's
            // WKWebView; its field text lives in `HomeSearch`, so it survives (R-IB3).
            HomeView(open: openFind, selectedTab: $selectedTab)
        case .graph:
            EmptyView()
        case .clusters:
            // G260 S4 — a view of the Graph page: its switch leads the page's eyebrow row.
            ClustersPage(viewSwitch: AnyView(GraphPageSwitch(selectedTab: $selectedTab)))
        case .sleep:
            // An entity chip in the consolidation history's expanded detail
            // navigates the same way an Ask citation (or a Sources
            // conversation row, below) does: land on the node, then show
            // its card.
            SleepView(selectedTab: $selectedTab) { entityId in
                withAnimation(CicadaMotion.standard(reduceMotion: reduceMotion)) { selectedTab = .graph }
                graphVM.revealEntity(id: entityId)
            }
        case .inbox:
            InboxPage()
        case .chats:
            // Hidden (owner 2026-12-03, `PageSwitches.chatsPage`): `landing` already sends the selection Home; this
            // keeps the page, and its list fetch, from ever being built for the one frame before that lands.
            if PageSwitches.chatsPage { ChatsPage() }
        case .sources:
            // An entity chip on a source page's conversation row navigates the
            // same way an Ask citation does (G123): land on the node, then
            // show its card.
            SourcesPageView { entityId in
                withAnimation(CicadaMotion.standard(reduceMotion: reduceMotion)) { selectedTab = .graph }
                graphVM.revealEntity(id: entityId)
            }
        case .projects:
            ProjectsPage()
        case .skills:
            // Gone as a page (owner 2026-12-14): `landing` sends the selection to Clusters, whose Skills tab holds it.
            EmptyView()
        case .agents:
            AgentsSidebarPage()
        case .traces:
            TracesPage()
        case .recentlyDeleted:
            RecentlyDeletedPage()
        }
    }
}

/// R-SU5 — keeps the palette's instant tier current. Its own view, so the
/// inputs it watches (the graph, the inbox, Sleep's status, the theme) move
/// this empty view when they change, never `ContentView`'s whole body.
///
/// Track I part b (R-IB4): one build, two readers — the palette's model builds
/// the index and Home's field installs the same value, so Home never pays for
/// a second build or drifts from what ⌘K finds.
///
/// Built when a search is about to read it, not whenever a list moves (`FindPaletteModel.needsIndex`).
private struct FindIndexTask: View {
    private struct Wanted: Equatable { let token: String; let inUse: Bool }
    @Environment(Store.self) private var store
    @Environment(FindPaletteModel.self) private var find
    @Environment(HomeSearch.self) private var home

    var body: some View {
        Color.clear
            .frame(width: 0, height: 0)
            .accessibilityHidden(true)
            .task(id: Wanted(token: QuickIndexInputs.token(store, askHistoryCount: find.ask.history.count),
                             inUse: find.isInUse || home.model.isInUse)) {
                guard find.needsIndex(inUse: find.isInUse || home.model.isInUse) else { return }
                await find.rebuildIndex()
                home.model.install(find.index)
            }
    }
}
