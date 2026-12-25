import AppKit
import SwiftUI
import CicadaUI

/// The first launch (ruling 124, owner 2026-12-22: "keep it as short and sweet as possible"; G92, G145, G217) — one
/// full-window layer over the shell (R-IB11's placement kept), three screens (`OnboardingPage`): Hello, the study room over
/// a card; Connect your agents, the split frame (the room in its pane, `OnboardingRoom`, the one illustration, DR-13; the
/// column with topbar, step and foot); the notch, its picture over a card. Then Home with one card (`HomeStart`). It decides
/// nothing itself: what a step shows is `OnboardingSteps`, geometry `OnboardingLayout`, button plans `OnboardingFlow` run by
/// `SetupRunner`. Continue on Hello is the owner PUT alone (R-OB2); a dropped export starts after it. Nothing else on this
/// Mac is asked for or read here: each source asks when it is first used. The step reached is kept per bank
/// (`OnboardingState.saveStep`), so quitting mid-way resumes there. Esc closes a rerun (R-OB19).
struct OnboardingView: View {
    let mode: OnboardingMode
    let onShowHome: () -> Void
    let onClose: () -> Void

    @Environment(Store.self) private var store
    @Environment(SetupRunner.self) private var runner
    @Environment(LocalInventory.self) private var inventory
    @Environment(BrowserWatcher.self) private var watcher
    @Environment(IntakeRouter.self) private var intake
    @Environment(SyncActivity.self) private var activity
    @Environment(SleepEngineViewModel.self) private var engineVM
    @Environment(SleepViewModel.self) private var sleepVM
    /// The menu-bar worm, let in as setup closes (`MenuBarIntro`); optional, so a host without it (a test, a preview) still
    /// draws the step.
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
    /// Held here, not by the Agents step, so Open Cicada records the agents it saw connect (R-OB13).
    @State private var live = AgentLiveProbe()
    /// The first agent call's sound, once (owner 2026-10-24, DESIGN_RULES §9).
    @State private var sound = OnboardingSound()
    @State private var pageShownAt = Date()
    /// A memory that was here before this app first ran (`FoundMemory`).
    @State private var found: FoundMemory?
    @Environment(SaveWhyCenter.self) private var saveWhy: SaveWhyCenter?
    /// Where the drawn worm is on the screen, so the real one flies from there.
    @State private var wormAnchor = ScreenFrameAnchor.Holder()
    @FocusState private var rootFocused: Bool

    private var effects: LiveSetupEffects {
        LiveSetupEffects(store: store,
                         deps: .live(inventory: inventory, watcher: watcher, intake: intake),
                         owner: owner, onShowHome: onShowHome, onClose: onClose,
                         onChecklistChanged: runner.checklistChanged)
    }

    /// Every dropped export, through the one projection Home's Getting started draws too (R-OB4).
    private var snapshots: [SetupRowSnapshot] {
        let inputs = GettingStartedInputs.live(record: GettingStartedRecord(enabled: []), inventory: inventory,
                                               runner: runner, watcher: watcher, apps: [:])
        return SetupProgress.snapshots(GettingStartedProgress.rows(inputs),
                                       facts: SetupFacts(runs: activity.runs, origins: runner.origins,
                                                         finishedAt: runner.finishedAt))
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
                    column
                        .frame(width: geo.size.width - paneWidth, height: geo.size.height)
                        .background(CicadaTheme.bgBase)
                        .offset(x: paneWidth)
                } else {
                    card(size: geo.size)
                }
                if page == .welcome || mode == .rerun {
                    // Round 4: the way out of the whole flow, in the window's top corner.
                    OnboardingLeaveLink(title: mode == .rerun ? Copy.welcomeClose : Copy.welcomeSetUpLater,
                                        action: mode == .rerun ? closeRerun : setUpLater)
                        .disabled(busy)
                        .frame(height: CicadaTheme.scaled(OnboardingLayout.topbarHeight))
                        .padding(.trailing, CicadaTheme.scaled(OnboardingLayout.columnPadding) - CicadaTheme.spacingSM)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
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
            guard !busy else { return .ignored }
            advance(.keyboard)
            return .handled
        }
        .onExitCommand { if mode == .rerun { closeRerun() } }
        .task { await load() }
        // G279: a memory opened from its file on the first screen is a memory that is here: say so, with its own name.
        .onChange(of: store.bank) { _, _ in
            guard mode != .rerun, page == .welcome, !busy else { return }
            name = ""
            Task { await load() }
        }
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
        .onChange(of: intake.welcomeChooseRequest) { _, _ in Task { @MainActor in chooseFile() } }
        // The Agents step's first call lands: its sound, once (`OnboardingSound`). An event from the person's agent,
        // never a key in Cicada.
        .onChange(of: live.firstCall) { old, new in
            guard old == nil, new != nil, page == .agents else { return }
            sound.moment(.firstAgentCall, inDemo: DemoMode.isActive(store.banks.value))
        }
        .onChange(of: page) { _, next in
            furthest = max(furthest, next)
            pageShownAt = Date()
            // Resume where the person was if they quit mid-way — only once the name is saved (R-OB2).
            if ownerSaved, next != .welcome { OnboardingState.saveStep(next, bank: store.bank) }
        }
        // The name field took focus and gave it back on ⏎: return it to the root, so the next ⏎ is Get started.
        .onChange(of: editingName) { _, editing in if !editing { rootFocused = true } }
    }

    // MARK: The split frame

    /// The room in the working page's pane: cropped a little top and bottom and centred (ROR-118 round 6), the page ground
    /// above and below it. Art only: no word sits on it (DR-13). A hairline on its trailing edge is the seam with the
    /// column (DR-9, a ring, not a shadow).
    private func pane(width: CGFloat, height: CGFloat, windowWidth: CGFloat) -> some View {
        let cell = OnboardingRoomLayout.paneCell(windowWidth: windowWidth, scale: CGFloat(CicadaTheme.uiScale))
        return OnboardingRoom(mood: page.roomMood, cell: cell, fill: CGSize(width: width, height: height))
            .frame(width: width, height: height)
            .overlay(alignment: .trailing) { Rectangle().fill(CicadaTheme.ring(.resting)).frame(width: 1) }
            .background(CicadaTheme.bgPane)
            .ignoresSafeArea(edges: .top)
    }

    /// The column (ROR-118 round 2): the topbar, then the step, then the foot, each at its fixed place: the headline
    /// starts `stepTop` under the topbar, the foot sits on the bottom margin. A long step scrolls
    /// inside the space between and the foot stays pinned (G130: the way forward is never the first thing to clip).
    private var column: some View {
        let s = snapshots
        return VStack(spacing: 0) {
            OnboardingTopbar(page: page, furthest: furthest, ownerSaved: ownerSaved,
                             comingIn: SetupProgress.stillComingIn(s), onJump: { go($0, .pointer) })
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
                    AgentsStep(live: live)
                }
                .padding(.horizontal, CicadaTheme.scaled(OnboardingLayout.columnPadding))
                .padding(.top, CicadaTheme.scaled(OnboardingLayout.stepTop))
                .padding(.bottom, CicadaTheme.spacingLG)
            }
            .scrollBounceBehavior(.basedOnSize)
            // The foot is a band of its own (ROR-118 round 3): a hairline over it, so the quiet ground a short step
            // leaves between its rows and Continue reads as a page above a toolbar, not as a gap.
            Rectangle().fill(CicadaTheme.ring(.resting)).frame(height: 1)
            foot
                .padding(.horizontal, CicadaTheme.scaled(OnboardingLayout.columnPadding))
                .frame(height: CicadaTheme.scaled(OnboardingLayout.footHeight))
        }
    }

    /// The foot (ROR-118 rounds 3 and 4): Back on the leading side, the one filled Continue on the trailing side, no key
    /// chip (⏎ still advances). Continue asks nothing here, so there is no Skip beside it saying the same.
    private var foot: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            OnboardingLink(title: Copy.onboardingBack, leadingChevron: true) { go(.welcome, .pointer) }
            Spacer(minLength: CicadaTheme.spacingSM)
            PrimaryActionButton(title: Copy.onboardingContinue, large: true) { advance(.pointer) }
        }
    }

    // MARK: Hello and the notch: a picture over a card

    /// A short window first drops the picture (art only, DR-13), then scrolls the card with its actions inside it, never
    /// clipped (G130).
    private func card(size: CGSize) -> some View {
        let width = OnboardingLayout.welcomeWidth(windowWidth: size.width, scale: CGFloat(CicadaTheme.uiScale))
        return VStack(spacing: 0) {
            // Set up later has the top corner to itself: the picture never comes up under it.
            if page == .welcome || mode == .rerun {
                Color.clear.frame(height: CicadaTheme.scaled(OnboardingLayout.topbarHeight))
            }
            Spacer(minLength: page == .welcome ? 0 : CicadaTheme.spacingLG)
            ViewThatFits(in: .vertical) {
                VStack(spacing: CicadaTheme.scaled(OnboardingRoomLayout.cardGap)) { picture(width: width); words }
                words
                ScrollView { words }.scrollBounceBehavior(.basedOnSize)
            }
            .frame(width: width)
            Spacer(minLength: CicadaTheme.spacingLG)
        }
        .frame(maxWidth: .infinity)
    }

    /// The room over Hello (owner 2026-10-16), a whole number of points per cell, or the top of a screen over the notch's
    /// words. Both are framed (a ring and the card's radius), so an edge reads as a picture's, never a clipped one (DR-9).
    @ViewBuilder
    private func picture(width: CGFloat) -> some View {
        if page == .notch {
            NotchPicture(width: width, worm: wormAnchor)
        } else {
            // A memory that is already here has a line more to say, so its room gives a few rows of wall and floor back.
            OnboardingRoom(mood: page.roomMood, cell: OnboardingRoomLayout.heroCell(cardWidth: width), trimsRows: found != nil)
                .clipShape(CicadaTheme.shape(CicadaTheme.radiusLarge))
                .ringed(in: CicadaTheme.shape(CicadaTheme.radiusLarge))
        }
    }

    @ViewBuilder
    private var words: some View {
        if page == .notch {
            NotchStep(hasNotch: NSScreen.screens.contains { $0.safeAreaInsets.top > 0 },
                      alreadyOn: SaveWhyPrefs(defaults: .standard).enabled && NotchSwitch.isOn(.standard),
                      busy: busy, failure: failure,
                      onBack: { go(skipsAgents ? .welcome : .agents, .pointer) },
                      onShow: { Task { await saveWhy?.preview(channel: "chrome-bookmarks") } },
                      onNotNow: { NotchTurnOn.notNow(.standard); openCicada(.openCicadaByPointer) },
                      onTurnOn: { turnOnNotch(); openCicada(.openCicadaByPointer) })
        } else {
            WelcomePage(mode: mode, name: $name, editingName: $editingName, found: found, busy: busy, failure: failure,
                        waitingDrops: ownerSaved ? 0 : intake.welcomeDrops.count,
                        onChooseDrops: intake.welcomeDrops.contains { $0.preview.offersChoice } ? { choosingDrops = true } : nil,
                        onGetStarted: { advance(.pointer) }, onTryDemo: tryDemo,
                        onOpenExported: { MemoryFileCenter.shared.choose() })
        }
    }

    // MARK: What the buttons do

    private func advance(_ input: OnboardingInput) {
        guard !busy else { return }
        switch page {
        case .welcome: getStarted(input)
        case .agents: go(.notch, input)
        // ⏎: the worm is simply there, never flown (DR-60).
        case .notch: turnOnNotch(); openCicada(input == .keyboard ? .openCicadaByKey : .openCicadaByPointer)
        }
    }

    /// An agent on this Mac already uses this memory: there is nothing to connect.
    private var skipsAgents: Bool { found != nil && live.connectedLocally }

    private func turnOnNotch() { NotchTurnOn.turnOn(SaveWhyPrefs(defaults: .standard)) }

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

    /// ⌘⇧I and the menu bar's Import Chats or Files…: the intake's one picker (CIC8), staged like a drop.
    private func chooseFile() {
        let urls = IntakePicker.choose()
        if !urls.isEmpty { intake.accept(urls: urls, from: .welcome) }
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

    private func setUpLater() {
        guard ownerSaved || OnboardingFlow.canStart(name: name) else { editingName = true; return }
        // The untouched Mac-account suggestion is not the person's answer: Set up later saves no name for it.
        let unconfirmed = WelcomeName.unconfirmed(name: name, suggestion: nameSuggestion, editing: editingName)
        if mode != .rerun { HomeStart.arm(bank: store.bank, holdsSomething: found != nil) }
        run(OnboardingFlow.laterSteps(name: unconfirmed ? nil : name, ownerSaved: ownerSaved))
    }

    /// Seam 2 — the demo is `SetupRunner.demoPlan`, unchanged; T-Demo makes it richer.
    private func tryDemo() { run(SetupRunner.demoPlan) }

    /// R-OB15 — mark, record the agents Cicada saw connect, Home. The worm goes into the menu bar first: flown from the
    /// picture's by a pointer, faded under Reduce Motion, simply there on ⏎ (`OnboardingExit`); the window's close then
    /// finds it already introduced.
    private func openCicada(_ exit: OnboardingExit) {
        guard !busy else { return }
        menuBar?.introduce(exit.reveal(from: wormAnchor.screenFrame(), reduceMotion: reduceMotion))
        if FirstRead.readsNow(snapshots, engineVM.response) {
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

    /// R-OB19 — a rerun's Close marks the bank again once something changed (`OnboardingFlow.closeSteps`).
    private func closeRerun() { run(OnboardingFlow.closeSteps(ownerSaved: ownerSaved)) }

    /// What was here before the app. Unknown (no answer yet) is never a found memory; the Welcome then reads as today.
    private func findMemory() async {
        guard mode != .rerun else { return }
        async let health = try? APIClient.shared.fetchHealth()
        async let agents = try? APIClient.shared.fetchAgentLive()
        let (h, a) = await (health, agents)
        if let a { live.apply(a) }
        found = FoundMemory.of(entities: h?.entityCount, episodes: h?.episodeCount, live: a?.agents ?? [])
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
        // Who reads says when only once the schedule is known (`WhoReadsRow`).
        if !sleepVM.scheduleLoaded { Task { await sleepVM.load() } }
        // A person who quit mid-way resumes on the step they reached, once their name is saved (Hyrum mode B:
        // `OnboardingPage(stored:)` maps every name a build stored). Welcome is never a resume point.
        if mode != .rerun, let saved = OnboardingState.savedStep(bank: store.bank),
           let savedName = owner?.name, OnboardingFlow.canStart(name: savedName) {
            ownerSaved = true
            furthest = saved
            page = saved
        }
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
    let onJump: (OnboardingPage) -> Void

    private var total: Int { OnboardingPage.allCases.count }

    var body: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.scaled(5)) {
                ForEach(OnboardingPage.allCases, id: \.self) { p in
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
                    .accessibilityLabel(Copy.onboardingStepOf(p.number, of: total))
                    .accessibilityAddTraits(p == page ? .isSelected : [])
                }
            }
            // D3: the group reads "Step n of N" to VoiceOver, the one place the words remain.
            .accessibilityElement(children: .contain)
            .accessibilityLabel(Copy.onboardingStepOf(page.number, of: total))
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
