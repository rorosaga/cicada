import AppKit
import SwiftUI
import CicadaUI

/// Onboarding v2 (G217, G92, ruling 36; 2026-10-22; built on round 4 phase B, G145) — one full-window layer over the
/// shell (R-IB11's placement kept), seven steps of one verb each: Welcome and Done are the study room over a card, and
/// *Meet your bookworm* (owner 2026-10-23) the menu-bar worm over a card (`MenuBarStep`); the
/// three working steps (Intelligence, Agents, Sources) are the split frame — the room in its pane (`OnboardingRoom`,
/// the one illustration, DR-13), then the column: the topbar ("Step n of 5 · k still coming in", Set up later), the
/// step, the foot (Back, a visible Skip, the one primary Continue with ⏎). It decides nothing itself: steps are
/// `OnboardingPage`, what each shows `OnboardingSteps`, geometry `OnboardingLayout`, button plans `OnboardingFlow` run
/// by `SetupRunner`, every source row and count `SetupProgress` (R-OB4). Continue on Welcome is the owner PUT alone
/// (R-OB2); after it a tick or a drop starts at once. The step reached is kept per bank (`OnboardingState.saveStep`),
/// so quitting mid-way resumes there. Esc closes See how, then — on a rerun only — the flow (R-OB19).
struct OnboardingView: View {
    let mode: OnboardingMode
    let dropTargeted: Bool
    let onShowHome: () -> Void
    let onClose: () -> Void

    @Environment(Store.self) private var store
    @Environment(SetupRunner.self) private var runner
    @Environment(LocalInventory.self) private var inventory
    @Environment(BrowserWatcher.self) private var watcher
    @Environment(IntakeRouter.self) private var intake
    @Environment(SyncActivity.self) private var activity
    @Environment(LocalSourceWatcher.self) private var local
    @Environment(CalendarReader.self) private var calendar: CalendarReader?
    /// Seam 4 — the Contacts row and Chrome's open tab-group sub-row start through their readers; optional like the
    /// calendar, so a host without them registers no driver and the row finishes in Integrations.
    @Environment(ContactsReader.self) private var contacts: ContactsReader?
    @Environment(TabGroupWatcher.self) private var tabGroups: TabGroupWatcher?
    @Environment(SleepEngineViewModel.self) private var engineVM
    @Environment(SleepViewModel.self) private var sleepVM
    /// The menu-bar worm, introduced by *Meet your bookworm* (`MenuBarIntro`); optional, so a host without it (a test,
    /// a preview) still draws the step.
    @Environment(MenuBarManager.self) private var menuBar: MenuBarManager?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var page: OnboardingPage = .welcome
    @State private var furthest: OnboardingPage = .welcome
    @State private var ownerSaved = false
    /// ROR-126 — staged exports waiting on the chooser, and whether it shows.
    @State private var choosingDrops = false
    @State private var heldForChoice: Set<String> = []
    @State private var name = ""
    @State private var owner: OwnerSettings?
    @State private var editingName = false
    /// The Mac account's name, offered in the field when nothing is saved (`WelcomeName.suggestion`); nil otherwise.
    @State private var nameSuggestion: String?
    @State private var busy = false
    @State private var failure: String?
    @State private var seeHow: ChatVendor?
    /// Held here, not by the Agents step, so Open Cicada records the agents it saw connect (R-OB13).
    @State private var live = AgentLiveProbe()
    /// This run's two sounds, each at most once (owner 2026-10-24, DESIGN_RULES §9): a permission landing, the first
    /// agent call.
    @State private var sound = OnboardingSound()
    @State private var browsers = BrowserInventory.empty
    @State private var allowRequested: Set<FoundItemID> = []
    @State private var pageShownAt = Date()
    /// *Saved lists* (owner 2026-10-26): pre-ticked from the person's reading settings (an off they chose stays off).
    @State private var savedTicks: Set<SavedListItem> = []   // owner 2026-12-03: the lists start unticked
    /// Agent reading is already allowed (a rerun): only then do the ticks describe lists that are on.
    @State private var readingConsented = false
    @State private var savedFailure: String?
    /// *Bring your memory* (owner 2026-12-01): held here so Back and Continue keep where the person was.
    @State private var memoryModel = MemoryImportModel()
    /// A memory an agent made before this app first ran (`FoundMemory`).
    @State private var found: FoundMemory?
    @Environment(SaveWhyCenter.self) private var saveWhy: SaveWhyCenter?
    @FocusState private var rootFocused: Bool

    private var apps: [String: AppSourceDriver] {
        AppSourceDrivers.live(calendar: calendar, local: local, store: store, contacts: contacts, tabGroups: tabGroups)
    }

    private var entries: [ImportEntry] {
        ImportCatalog.entries(ImportContext(browsers: browsers, wisprInstalled: SourceCatalog.wisprOffered && local.wisprInstalled,
                                            wisprDictation: local.wisprSettings.includeDictation))
    }

    private var effects: LiveSetupEffects {
        LiveSetupEffects(store: store,
                         deps: .live(inventory: inventory, watcher: watcher, intake: intake, calendar: calendar,
                                     local: local, store: store, contacts: contacts, tabGroups: tabGroups,
                                     permissionPlace: { [mode] browser in
                                         mode == .rerun ? .onboardingRerun(browser: browser) : .onboarding(browser: browser)
                                     },
                                     onPermissionGranted: { [sound, store] in
                                         sound.moment(.permissionGranted, inDemo: DemoMode.isActive(store.banks.value))
                                     }),
                         owner: owner, onShowHome: onShowHome, onClose: onClose,
                         onChecklistChanged: runner.checklistChanged)
    }

    /// Every Import row and every drop, through the one projection (R-OB4).
    private var snapshots: [SetupRowSnapshot] {
        let inputs = GettingStartedInputs.live(record: GettingStartedRecord(enabled: entries.map(\.id)),
                                               inventory: inventory, runner: runner, watcher: watcher, apps: apps)
        let channels = store.channels.value ?? []
        let ids = Set(channels.map(\.id) + entries.compactMap { GettingStartedSourceRows.channelId($0.id) })
        let facts = SetupFacts(channels: channels,
                               watches: Dictionary(uniqueKeysWithValues: ids.compactMap { id in
                                   watcher.state(for: id).map { (id, $0) } }),
                               runs: activity.runs, origins: runner.origins, finishedAt: runner.finishedAt)
        return SetupProgress.snapshots(GettingStartedProgress.rows(inputs), facts: facts)
    }

    var body: some View {
        GeometryReader { geo in
            let scale = CGFloat(CicadaTheme.uiScale)
            let paneWidth = page.isSplit ? OnboardingLayout.paneWidth(windowWidth: geo.size.width, scale: scale)
                                         : geo.size.width
            ZStack(alignment: .topLeading) {
                CicadaTheme.bgBase.ignoresSafeArea()
                if page.isSplit, paneWidth > 0 {
                    pane(width: paneWidth, height: geo.size.height + geo.safeAreaInsets.top, windowWidth: geo.size.width)
                }
                if page.isSplit {
                    column(width: geo.size.width - paneWidth)
                        .frame(width: geo.size.width - paneWidth, height: geo.size.height)
                        .background(CicadaTheme.bgBase)
                        .offset(x: paneWidth)
                } else {
                    card(size: geo.size)
                }
                if page == .welcome || mode == .rerun {
                    // Round 4: the way out of the whole flow, in the window's top corner on Welcome and every working
                    // step, level with the progress; Skip this step (the foot) only moves on.
                    OnboardingLeaveLink(title: mode == .rerun ? Copy.welcomeClose : Copy.welcomeSetUpLater,
                                        action: mode == .rerun ? closeRerun : setUpLater)
                        .disabled(busy)
                        .frame(height: CicadaTheme.scaled(OnboardingLayout.topbarHeight))
                        .padding(.trailing, CicadaTheme.scaled(OnboardingLayout.columnPadding) - CicadaTheme.spacingSM)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
                }
                if let vendor = seeHow {
                    // CIC8 — the Welcome's own picker (`welcomeChooseRequest`), which stages what is picked here.
                    ExportWalkthroughSheet(vendor: vendor, onClose: { seeHow = nil },
                                           onHaveFile: { seeHow = nil; intake.present(from: .welcome) })
                }
            }
        }
        .focusable()
        .focusEffectDisabled()
        .focused($rootFocused)
        .defaultFocus($rootFocused, true)
        .onAppear { Task { @MainActor in if !editingName { rootFocused = true } } }
        // DR-60 — ⏎ advances with no animation. A text field (the name, a key) takes its own Return first.
        .onKeyPress(.return) {
            guard seeHow == nil, !busy else { return .ignored }
            advance(.keyboard)
            return .handled
        }
        .onExitCommand(perform: exit)
        .task { await load() }
        // R-OB2 — a drop starts at once once the owner is saved; before that it waits, staged.
        // ROR-126: an export with chats to choose from opens the chooser first; it is read in only after Done.
        .onChange(of: intake.welcomeDrops.map(\.id)) { old, new in
            let arrived = new.filter { !old.contains($0) }
            let choosable = arrived.filter { id in intake.welcomeDrops.first { $0.id == id }?.preview.offersChoice == true }
            if !choosable.isEmpty { heldForChoice.formUnion(choosable); choosingDrops = true }
            startDrops(arrived.filter { !choosable.contains($0) })
        }
        .sheet(isPresented: $choosingDrops) { WelcomeExportChoiceSheet { choosingDrops = false } }
        .onChange(of: choosingDrops) { _, open in
            guard !open else { return }
            let ids = Array(heldForChoice)
            heldForChoice = []
            startDrops(ids)
        }
        // ⌘⇧I and the menu bar's Import Chats or Files… while onboarding shows (R-IB15), a turn later: a modal panel must
        // not run inside a view update.
        .onChange(of: intake.welcomeChooseRequest) { _, _ in Task { @MainActor in SourcesStep.chooseFile(intake) } }
        // R-OB7 — a Full Disk Access grant lands while Cicada is in the background.
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            Task { await inventory.refresh() }
        }
        .onChange(of: inventory.items) { _, items in startGranted(items) }
        // The Agents step's first call lands: its sound, once (`OnboardingSound`). An event from the person's agent,
        // never a key in Cicada.
        .onChange(of: live.firstCall) { old, new in
            if old == nil, new != nil, page == .agents { playSound(.firstAgentCall) }
        }
        .onChange(of: page) { _, next in
            furthest = max(furthest, next)
            pageShownAt = Date()
            if next == .done { Task { await refreshReveal() } }
            // Resume where the person was if they quit mid-way — only once the name is saved (R-OB2).
            if ownerSaved, next != .welcome { OnboardingState.saveStep(next, bank: store.bank) }
        }
        // The name field took focus and gave it back on ⏎: return it to the root, so the next ⏎ is Get started.
        .onChange(of: editingName) { _, editing in if !editing { rootFocused = true } }
    }

    // MARK: The split frame

    /// The room in the working pages' pane: cropped a little top and bottom and centred (ROR-118 round 6),
    /// the page ground above and below it. Art only: it rests while See how covers it, and no word sits on it
    /// (DR-13). A hairline on its trailing edge is the seam with the column (DR-9, a ring, not a shadow).
    private func pane(width: CGFloat, height: CGFloat, windowWidth: CGFloat) -> some View {
        let cell = OnboardingRoomLayout.paneCell(windowWidth: windowWidth, scale: CGFloat(CicadaTheme.uiScale))
        return OnboardingRoom(mood: page.roomMood, cell: cell, fill: CGSize(width: width, height: height))
            .frame(width: width, height: height)
            .overlay(alignment: .trailing) { Rectangle().fill(CicadaTheme.ring(.resting)).frame(width: 1) }
            .background(CicadaTheme.bgPane)
            .ignoresSafeArea(edges: .top)
            .environment(\.scenePaused, seeHow != nil)
    }

    /// The column (ROR-118 round 2): the topbar, then the step, then the foot — and each at one fixed place on every
    /// step. The headline starts `stepTop` under the topbar, the foot sits on the bottom margin, so Back, Skip and
    /// Continue never move between steps and stay as near the progress bar's frame as the window allows. A long step
    /// scrolls inside the space between and the foot stays pinned (the G130 lesson: the way forward is never the first
    /// thing to clip).
    private func column(width: CGFloat) -> some View {
        let s = snapshots
        return VStack(spacing: 0) {
            OnboardingTopbar(page: page, furthest: furthest, ownerSaved: ownerSaved,
                             comingIn: SetupProgress.stillComingIn(s), agentConnected: agentConnected, onJump: { go($0, .pointer) })
            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                    // The newest arrival, with its source's own mark (DR-52) — the design's "2,104 bookmarks in".
                    if let arrival = SetupProgress.arrival(s, finishedAt: runner.finishedAt, since: pageShownAt) {
                        HStack(spacing: CicadaTheme.spacingXS) {
                            OriginMark(origin: arrival.model.origin, size: CicadaTheme.scaled(14))
                            Text(Copy.onboardingArrival(title: arrival.model.title, line: arrival.model.line))
                                .font(CicadaTheme.captionFont)
                                .foregroundStyle(CicadaTheme.textSecondary)
                        }
                    }
                    pageContent(width: width, snapshots: s)
                }
                .padding(.horizontal, CicadaTheme.scaled(OnboardingLayout.columnPadding))
                .padding(.top, CicadaTheme.scaled(OnboardingLayout.stepTop))
                .padding(.bottom, CicadaTheme.spacingLG)
            }
            .scrollBounceBehavior(.basedOnSize)
            // One scroll per step: the frame's single ScrollView kept the last step's offset, so the next step (and
            // Back) opened part-way down with its headline cut off under the topbar (QA 2026-10-16).
            .id(page)
            // The foot is a band of its own (ROR-118 round 3): a hairline over it, so the quiet ground a short step
            // leaves between its rows and Continue reads as a page above a toolbar, not as a gap.
            Rectangle().fill(CicadaTheme.ring(.resting)).frame(height: 1)
            foot
                .padding(.horizontal, CicadaTheme.scaled(OnboardingLayout.columnPadding))
                .frame(height: CicadaTheme.scaled(OnboardingLayout.footHeight))
        }
    }

    @ViewBuilder
    private func pageContent(width: CGFloat, snapshots s: [SetupRowSnapshot]) -> some View {
        switch page {
        case .intelligence: IntelligenceStep()
        case .agents: AgentsStep(live: live)
        case .sources:
            // D2 (owner 2026-12-03): Your Mac — what Cicada may read, then what macOS asks for, on one page.
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXL) {
                SourcesStep(imports: entries, snapshots: Dictionary(uniqueKeysWithValues: s.map { ($0.id, $0) }),
                            needsAccess: Set(inventory.items.filter { $0.readiness == .needsPermission }.map(\.id)),
                            denied: deniedByMacOS, localAgent: live.connectedLocally,
                            onTick: tick)
                PermissionsSection(place: .onboardingPermissions(rerun: mode == .rerun)) { _ in
                    playSound(.permissionGranted)
                    Task { await inventory.refresh() }
                }
            }
        case .memory:
            MemoryStep(model: memoryModel, droppedPhases: droppedPhases(s), dropTargeted: dropTargeted,
                       onSeeHow: { seeHow = $0 })
        case .savedLists: SavedListsStep(ticked: $savedTicks, failure: savedFailure,
                                         agentConnected: live.connectedLocally)
        case .welcome, .notch, .done: EmptyView()
        }
    }

    /// The foot (ROR-118 rounds 3 and 4): what moves between steps and nothing else — Back on the leading side, *Skip
    /// this step* and the one filled Continue on the trailing side, no key chip (⏎ still advances). Skip and Continue
    /// both move on and write nothing of their own: what a step changed, a click inside it already wrote. The exit
    /// from the whole flow (Set up later, Close on a rerun) is the top corner's (`OnboardingLeaveLink`), a different
    /// place for a different act.
    private var foot: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            OnboardingLink(title: Copy.onboardingBack, leadingChevron: true) {
                if let previous = page.previous(agentConnected: agentConnected) { go(previous, .pointer) }
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            if page.skippable, page != .agents {   // Continue asks nothing on Agents, so a Skip beside it said the same
                OnboardingLink(title: SavedListsStepModel.skipTitle(onSavedLists: page == .savedLists,
                                                                    consented: readingConsented)) { skip() }
            }
            if page == .memory, memoryModel.holdsPrimary {
                // Owner 2026-12-01: one primary per screen — the memory flow's own step button holds it meanwhile. Still a
                // button, never words that look like Skip (D5, owner 2026-12-03).
                OnboardingOutlinedButton(title: Copy.onboardingContinue) { advance(.pointer) }
            } else {
                PrimaryActionButton(title: page == .savedLists ? SavedListsStepModel.primaryTitle(savedTicks)
                                                               : Copy.onboardingContinue, large: true) { advance(.pointer) }
            }
        }
    }

    /// Every dropped export's phase, for *Bring your memory*'s Advanced fold.
    private func droppedPhases(_ snapshots: [SetupRowSnapshot]) -> [SetupRowPhase] {
        snapshots.compactMap { snapshot in
            if case .dropped = snapshot.id { return snapshot.phase }
            return nil
        }
    }

    /// Calendar and Contacts refused in macOS's own prompt (read from their readers' status — never asked again here).
    private var deniedByMacOS: Set<FoundItemID> {
        var out: Set<FoundItemID> = []
        if case .denied? = calendar?.status { out.insert(.app(AppSourceDrivers.calendar)) }
        if case .denied? = contacts?.status { out.insert(.app(AppSourceDrivers.contacts)) }
        return out
    }

    /// Done's reveal: the pages this memory already holds and the conversations waiting to be read, from the Store's
    /// live graph and the Sleep page's own queue — the person's own, never an example.
    private var reveal: DoneReveal {
        DoneReveal.of(pages: DoneReveal.pages(store.graph.value?.nodes ?? []),
                      waiting: sleepVM.queuedEpisodes.map { DoneReveal.Conversation(id: $0.id, title: $0.title,
                                                                                    origin: $0.origin) },
                      reading: sleepVM.isRunning)
    }

    /// Done shows what is there now: one read of the graph, the status and the queue. It starts nothing.
    private func refreshReveal() async {
        await store.refresh([.graph, .status])
        await sleepVM.load()
    }

    /// Something came in during setup: a ticked source, a dropped export, or a memory pasted from another AI app.
    private func brought(_ snapshots: [SetupRowSnapshot]) -> Bool {
        DoneLine.brought(snapshots) || !memoryModel.addedEpisodes.isEmpty
    }

    /// Done's one line (`DoneLine`) from the real schedule, both previews and what is still coming in — a rerun after
    /// a schedule was chosen reads that schedule, and a first run is never told "tonight" on a manual schedule.
    private func doneLine(_ snapshots: [SetupRowSnapshot]) -> String {
        let honesty = HonestyInputs.from(schedule: sleepVM.schedule, response: engineVM.response,
                                         connections: store.connections.value ?? [])
        return DoneLine.line(brought: brought(snapshots), canReadNow: DoneLine.canReadNow(engineVM.response),
                             scheduleLoaded: sleepVM.scheduleLoaded, honesty: honesty,
                             nowKey: DoneLine.nowKey(engineVM.response))
    }

    // MARK: Welcome and Done

    private func card(size: CGSize) -> some View {
        let scale = CGFloat(CicadaTheme.uiScale)
        // Welcome is the wide one (ROR-118): the room is its picture, 800 pt over a card of the same width.
        let width = page == .welcome || page == .notch ? OnboardingLayout.welcomeWidth(windowWidth: size.width, scale: scale)
                                     : OnboardingLayout.cardWidth(windowWidth: size.width, scale: scale)
        let content = Group {
            if page == .welcome {
                WelcomePage(mode: mode, name: $name, editingName: $editingName,
                            found: found,
                            busy: busy, failure: failure,
                            waitingDrops: ownerSaved ? 0 : intake.welcomeDrops.count,
                            onChooseDrops: intake.welcomeDrops.contains { $0.preview.offersChoice }
                                ? { choosingDrops = true } : nil,
                            onGetStarted: { advance(.pointer) }, onTryDemo: tryDemo)
            } else if page == .notch {
                NotchStep(width: width, hasNotch: NSScreen.screens.contains { $0.safeAreaInsets.top > 0 },
                          browsers: notchBrowsers.map(\.name), waiting: store.status.value?.waitingForSleep,
                          alreadyOn: SaveWhyPrefs(defaults: .standard).enabled && NotchSwitch.isOn(.standard),
                          busy: busy, failure: failure,
                          onBack: { go(skipsAgents ? .welcome : .agents, .pointer) },
                          onShow: { Task { await saveWhy?.preview(channel: "chrome-bookmarks") } },
                          onNotNow: { NotchTurnOn.notNow(.standard); openCicada(.openCicadaByPointer, from: $0) },
                          onTurnOn: { turnOnNotch(); openCicada(.openCicadaByPointer, from: $0) })
            } else {
                DonePage(line: doneLine(snapshots), reveal: reveal, waiting: store.status.value?.waitingForSleep,
                         busy: busy, onBack: { if let back = page.previous(agentConnected: agentConnected) { go(back, .pointer) } },
                         onOpen: { frame in openCicada(.openCicadaByPointer, from: frame) })
            }
        }
        .frame(width: width)
        // The room over the card (owner 2026-10-16), as wide as the card allows; a whole number of points per cell.
        // The picture is framed (a ring and the card's radius), so its own right-hand trim reads as the edge of a
        // picture, never a clipped one (ROR-118, DR-9: depth is a ring).
        let room = OnboardingRoom(mood: page.roomMood, cell: OnboardingRoomLayout.heroCell(cardWidth: width))
            .environment(\.scenePaused, seeHow != nil)
            .clipShape(CicadaTheme.shape(CicadaTheme.radiusLarge))
            .ringed(in: CicadaTheme.shape(CicadaTheme.radiusLarge))
        return VStack {
            Spacer(minLength: CicadaTheme.spacingLG)
            // A short window first drops the room (art only, DR-13), then scrolls the card with its actions inside it —
            // never clipped (G130).
            if page == .done || page == .notch {
                // The menu-bar worm stands where the room stands (`DonePage` draws it over its own card): no room on
                // Done, so the worm is never one picture among two.
                ViewThatFits(in: .vertical) {
                    content
                    ScrollView { content }.scrollBounceBehavior(.basedOnSize)
                }
            } else {
                ViewThatFits(in: .vertical) {
                    VStack(spacing: CicadaTheme.scaled(OnboardingRoomLayout.cardGap)) { room; content }
                    content
                    ScrollView { content }.scrollBounceBehavior(.basedOnSize)
                }
            }
            Spacer(minLength: CicadaTheme.spacingLG)
        }
        .frame(maxWidth: .infinity)
        .padding(.bottom, page == .welcome || page == .notch ? 0 : CicadaTheme.scaled(OnboardingLayout.cardBottom))
    }

    // MARK: What the buttons do

    /// D2: Saved lists is a step only with an agent connected on this Mac, the one thing that reads them.
    private var agentConnected: Bool { live.connectedLocally }

    private func advance(_ input: OnboardingInput) {
        guard !busy, seeHow == nil else { return }
        switch page {
        case .welcome: getStarted(input)
        // ⏎ on Done: the worm is simply there, never flown (DR-60).
        case .notch: turnOnNotch(); openCicada(input == .keyboard ? .openCicadaByKey : .openCicadaByPointer, from: nil)
        case .done: openCicada(input == .keyboard ? .openCicadaByKey : .openCicadaByPointer, from: nil)
        case .savedLists where SavedListsStepModel.writes(on: .primary): saveLists(input)
        default: if let next = page.next(agentConnected: agentConnected) { go(next, input) }
        }
    }

    /// Skip moves on and writes nothing of its own (review of #474: on *Saved lists* it ran the consent button's PUT).
    /// Only the primary sends a step's answer (`SavedListsStepModel.writes(on:)`).
    /// An agent on this Mac already uses the memory it made: there is nothing to connect.
    private var skipsAgents: Bool { found != nil && live.connectedLocally }

    /// Browsers whose bookmarks can be read without a permission.
    private var notchBrowsers: [BrowserSpec] {
        NotchTurnOn.browsers(browsers) { id in inventory.items.first { $0.id == .browser(id) }?.readiness == .ready }
    }

    private func turnOnNotch() {
        NotchTurnOn.turnOn(prefs: SaveWhyPrefs(defaults: .standard), browsers: notchBrowsers,
                           isEnabled: watcher.isEnabled, enable: { watcher.enable($0) })
    }

    private func skip() {
        guard !busy, seeHow == nil else { return }
        // The ticks are an offer until the primary answers it: leaving without it leaves nothing on, so Back must not
        // show them ticked.
        if page == .savedLists { savedTicks = SavedListsStepModel.ticksAfterSkip(savedTicks, consented: readingConsented) }
        if let next = page.next(agentConnected: agentConnected) { go(next, .pointer) }
    }

    private func go(_ target: OnboardingPage, _ input: OnboardingInput) {
        if let animation = OnboardingNav.animation(input, reduceMotion: reduceMotion) {
            withAnimation(animation) { page = target }
        } else {
            page = target
        }
    }

    /// R-OB2 — the owner PUT alone and first; its failure keeps Welcome up with the reason (G117 R1). A file dropped on
    /// Welcome waited for this and starts now.
    private func getStarted(_ input: OnboardingInput) {
        guard OnboardingFlow.canStart(name: name) else { editingName = true; return }
        busy = true
        failure = nil
        let effects = self.effects
        Task {
            await runner.run(OnboardingFlow.beginSteps(name: name), effects: effects)
            busy = false
            if case .failed(let why) = runner.phase { failure = why; return }
            ownerSaved = true
            startDrops(intake.welcomeDrops.map(\.id))
            go(skipsAgents ? .notch : .agents, input)
        }
    }

    /// A tick starts that source now; an untick stops it keeping up (R-OB8). A blocked browser's tick opens System
    /// Settings and is remembered, so the grant starts it (R-OB7).
    private func tick(_ entry: ImportEntry, _ on: Bool) {
        guard ownerSaved else { return }
        let effects = self.effects
        if on {
            if inventory.items.first(where: { $0.id == entry.id })?.readiness == .needsPermission {
                allowRequested.insert(entry.id)
            }
            Task { await runner.start(entry.id, effects: effects) }
        } else {
            allowRequested.remove(entry.id)
            Task { await runner.stop(entry.id, effects: effects) }
        }
    }

    private func startDrops(_ ids: [String]) {
        guard ownerSaved else { return }
        let effects = self.effects
        for id in ids {
            guard let drop = intake.welcomeDrops.first(where: { $0.id == id }) else { continue }
            Task {
                await runner.start(.dropped(id), title: IntakeSummary.previewTitle(drop.preview),
                                   origin: drop.preview.origin ?? "", effects: effects)
            }
        }
    }

    private func startGranted(_ items: [FoundItem]) {
        let running = Set(runner.rows.filter { row in
            switch row.value {
            case .working, .on: true
            case .off, .needsAction, .failed: false
            }
        }.keys)
        let granted = ImportTicks.startsAfterGrant(items: items, allowRequested: allowRequested, started: running)
        // A preflight saw the grant the person was asked for: the permission sound, once.
        if !granted.isEmpty { playSound(.permissionGranted) }
        for id in granted {
            if let entry = entries.first(where: { $0.id == id }) { tick(entry, true) }
            allowRequested.remove(id)
        }
    }

    /// *Saved lists*' one button: the answer is the consent (owner 2026-10-26). The ticked lists turn on with agent
    /// reading and its acknowledgement in one call; the unticked are recorded off, so no later default turns them on.
    /// A failure stays on the step with the reason. Skip never comes here.
    private func saveLists(_ input: OnboardingInput) {
        let write = SavedListsStepModel.write(savedTicks)
        busy = true
        savedFailure = nil
        Task {
            do {
                _ = try await APIClient.shared.setReadingSettings(
                    agentEnabled: write.consent ? true : nil, acknowledge: write.consent,
                    youtubeLists: write.youtubeLists, savedLists: write.savedLists)
                busy = false
                go(.done, input)
            } catch {
                busy = false
                savedFailure = Copy.savedListsSaveFailed
            }
        }
    }

    private func playSound(_ moment: OnboardingSoundMoment) {
        sound.moment(moment, inDemo: DemoMode.isActive(store.banks.value))
    }

    private func setUpLater() {
        guard ownerSaved || OnboardingFlow.canStart(name: name) else { editingName = true; return }
        // The untouched Mac-account suggestion is not the person's answer: Set up later saves no name for it.
        let unconfirmed = WelcomeName.unconfirmed(name: name, suggestion: nameSuggestion, editing: editingName)
        if mode != .rerun { HomeStart.arm(bank: store.bank, holdsSomething: found != nil) }
        run(OnboardingFlow.laterSteps(name: unconfirmed ? nil : name, ownerSaved: ownerSaved))
    }

    /// Seam 2 — the demo is `SetupRunner.demoPlan`, unchanged; T-Demo makes it richer.
    private func tryDemo() { run(SetupRunner.demoPlan) }

    /// R-OB15 — mark, record the agents Cicada saw connect, offer the tour (seam 3), Home. v3: the worm goes into the
    /// menu bar first — flown from Done by a pointer's Open Cicada, faded under Reduce Motion, simply there on ⏎
    /// (`OnboardingExit`); the window's close then finds it already introduced.
    private func openCicada(_ exit: OnboardingExit, from frame: CGRect?) {
        guard !busy else { return }
        menuBar?.introduce(exit.reveal(from: frame, reduceMotion: reduceMotion))
        // Owner 2026-10-22: once right after onboarding when the person brought something in — a run they started.
        if DoneLine.readsNow(brought: brought(snapshots), canReadNow: DoneLine.canReadNow(engineVM.response)) {
            let vm = sleepVM
            Task { await vm.triggerManually() }
        }
        if mode != .rerun { HomeStart.arm(bank: store.bank, holdsSomething: found != nil) }
        run(OnboardingFlow.finishSteps(recorded: OnboardingFlow.recordedAgents(connected: live.connected)))
    }

    private func run(_ plan: [StartStep]) {
        guard !busy else { return }
        busy = true
        failure = nil
        let effects = self.effects
        Task {
            await runner.run(plan, effects: effects)
            busy = false
            if case .failed(let why) = runner.phase { failure = why }
        }
    }

    private func exit() {
        if seeHow != nil { seeHow = nil; return }
        if mode == .rerun { closeRerun() }
    }

    /// R-OB19 — a rerun's Close marks the bank again once something changed (`OnboardingFlow.closeSteps`).
    private func closeRerun() { run(OnboardingFlow.closeSteps(ownerSaved: ownerSaved)) }

    /// What was here before the app. Unknown (no answer yet) is never a found memory; the Welcome then reads as today.
    private func findMemory() async {
        guard mode != .rerun else { return }
        async let health = try? APIClient.shared.fetchHealth()
        async let agents = try? APIClient.shared.fetchAgentLive()
        let (h, a) = await (health, agents)
        if let a { live.apply(a) }
        found = FoundMemory.of(entities: h?.entityCount, episodes: h?.episodeCount, record: SetupRecord.load(),
                               live: a?.agents ?? [])
    }

    private func load() async {
        Task { await findMemory() }
        owner = try? await APIClient.shared.fetchOwnerSettings()
        // A name typed while the GET was in flight wins over the prefill.
        if name.isEmpty {
            // Tester readiness (2026-10-26): the Mac account's name is a suggestion in the open field, never a greeting
            // the person did not confirm — Continue (or ⏎) confirms it, an edit replaces it.
            nameSuggestion = WelcomeName.suggestion(saved: owner?.name, fullUserName: NSFullUserName())
            name = WelcomeName.initial(saved: owner?.name, fullUserName: NSFullUserName())
        }
        editingName = nameSuggestion != nil || !OnboardingFlow.canStart(name: name)
        if engineVM.response == nil { Task { await engineVM.load() } }
        // The schedule line (`OnboardingScheduleLine`) shows nothing until the schedule is known — Home's guard.
        if !sleepVM.scheduleLoaded { Task { await sleepVM.load() } }
        // A person who quit mid-way resumes on the step they reached, once their name is saved (Hyrum mode B:
        // `OnboardingPage(stored:)` maps every name a build stored). Welcome is never a resume point.
        if mode != .rerun, let saved = OnboardingState.savedStep(bank: store.bank).map(OnboardingPage.resume),
           let savedName = owner?.name, OnboardingFlow.canStart(name: savedName) {
            ownerSaved = true
            furthest = saved
            page = saved
        }
        if let reading = try? await APIClient.shared.fetchReadingSettings() {
            savedTicks = SavedListsStepModel.initialTicks(reading)
            readingConsented = reading.agentEnabled && reading.ackCurrent
        }
        browsers = await Task.detached(priority: .userInitiated) { BrowserInventory.live() }.value
        await inventory.refresh()
        if page == .done { await refreshReveal() }
        resumePermissionTick()
    }

    /// v3 — Cicada was reopened from the drag helper (Full Disk Access waits for a fresh process): back on Sources,
    /// the browser whose tick asked is ticked again — it starts if the grant took, or shows the helper again.
    /// A rerun's marker reopens the rerun (`ContentView` raised it); either mode lands on Sources once the person's
    /// name is known — a rerun's owner is already saved.
    private func resumePermissionTick() {
        guard let savedName = owner?.name, OnboardingFlow.canStart(name: savedName),
              let marker = PermissionResume.take(matching: \.isOnboarding) else { return }
        ownerSaved = true
        if marker.place.isPermissionsStep { resumePermissionsStep(marker); return }
        furthest = max(furthest, .agents)
        go(.agents, .keyboard)
        guard let browser = marker.place.browser,
              let entry = entries.first(where: { $0.id == .browser(browser) }) else { return }
        // Back from the relaunch a grant needed, and the fresh process's preflight sees it: the permission sound.
        if inventory.items.first(where: { $0.id == entry.id })?.readiness == .ready { playSound(.permissionGranted) }
        tick(entry, true)
    }

    /// The Permissions step's own relaunch lands back on it, and the helper looks again by preflight: it closes at once
    /// when the grant took (the sound with it), or asks again.
    private func resumePermissionsStep(_ marker: PermissionResume) {
        furthest = max(furthest, .agents)
        go(.agents, .keyboard)
        PermissionDragHelper.present(kind: marker.kind, place: marker.place) { playSound(.permissionGranted) }
    }
}

/// "k still coming in" and Set up later (R-OB1). D3 (owner 2026-12-03): the segments say where the person is, so "Step n of
/// N" is no longer drawn; it stays the segments' accessibility label. The segments link to any page already reached, never
/// past Get started (`OnboardingNav.canJump`). Below the titlebar band, never in it (R-OB23).
private struct OnboardingTopbar: View {
    let page: OnboardingPage
    let furthest: OnboardingPage
    let ownerSaved: Bool
    let comingIn: Int
    let agentConnected: Bool
    let onJump: (OnboardingPage) -> Void

    private var total: Int { OnboardingPage.stepCount(agentConnected: agentConnected) }

    var body: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.scaled(5)) {
                ForEach(OnboardingPage.shown(agentConnected: agentConnected), id: \.self) { p in
                    Button { onJump(p) } label: {
                        // ROR-118 round 5: 22 × 5 pt (round 4: 18 × 4, round 3: 36 × 6); every step reached reads in the secondary
                        // ink and the steps still to come in the tertiary one (the text ladder, §3.2), no longer a ring-strength
                        // track that all but vanished.
                        Capsule()
                            .fill(p == page ? CicadaTheme.textPrimary
                                  : (p <= furthest ? CicadaTheme.textSecondary : CicadaTheme.textTertiary))
                            .frame(width: CicadaTheme.scaled(22), height: CicadaTheme.scaled(5))
                            .frame(height: CicadaTheme.scaled(20))
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.cicadaPlain)
                    .disabled(!OnboardingNav.canJump(to: p, furthest: furthest, ownerSaved: ownerSaved))
                    .accessibilityLabel(Copy.onboardingStepOf(p.step(agentConnected: agentConnected), of: total))
                    .accessibilityAddTraits(p == page ? .isSelected : [])
                }
            }
            // D3: the group reads "Step n of N" to VoiceOver, the one place the words remain.
            .accessibilityElement(children: .contain)
            .accessibilityLabel(Copy.onboardingStepOf(page.step(agentConnected: agentConnected), of: total))
            if comingIn > 0 {
                // DR-43 (round 3, 2026-10-20): what is still arriving is said in words alone, never a spinner beside them.
                Text(Copy.onboardingComingIn(comingIn)).font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textSecondary).monospacedDigit()
            }
            Spacer()
        }
        .frame(height: CicadaTheme.scaled(OnboardingLayout.topbarHeight))
        .padding(.leading, CicadaTheme.scaled(OnboardingLayout.columnPadding))
        .padding(.trailing, CicadaTheme.spacingLG)
        .accessibilityElement(children: .contain)
    }
}
