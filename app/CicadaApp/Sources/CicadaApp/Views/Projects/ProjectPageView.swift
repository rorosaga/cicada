import SwiftUI
import CicadaUI

enum ProjectPageTab: Hashable, Sendable { case now, work, plan, memories }

/// One project (ruling 119). A strip of days with today where the two columns meet: behind it Work, every conversation
/// and line of the person's, newest first; ahead of it Next, To do and Memories. Everything else is one click away in the
/// tabs. It takes the whole page: the sidebar already lists the projects.
struct ProjectPageView: View {
    let projectId: String
    let row: ProjectRow?
    let parentName: String?
    let today: ISODay
    let width: CGFloat
    let openCard: String?
    let openItemId: String?
    let onClose: () -> Void
    let onEscape: () -> Void
    let openProject: (String) -> Void
    let openEntity: (String) -> Void
    let openItem: (String) -> Void

    @Environment(ProjectsCache.self) private var cache
    @Environment(BacklogCache.self) private var backlogCache
    @Environment(ProvenanceRouter.self) private var provenance
    @Environment(Store.self) private var store
    @Environment(AppRouter.self) private var router
    @State var tab: ProjectPageTab = .now
    /// The day picked on the strip: Work shows it alone.
    @State var day: ISODay?
    /// The Work row the arrow keys are on.
    @State private var cursor: String?
    @State private var look: Date?
    @State private var conversations = ConversationsViewModel()
    @State private var renaming = false
    @State private var newName = ""
    @State private var logging = false
    @State private var goalRequest = 0
    @State private var pickingCalendars = false
    @State private var eventsShown = Self.eventsAtOnce
    @State private var addingInfluence = false
    @State private var addingPage = false
    @State private var sharing: ShareModel?
    @State private var taken: [ProjectMemories.Taken] = []
    /// The one group of memories the person asked for whole.
    @State var memoryGroup: ProjectMemoryGroup?
    @FocusState private var pageFocused: Bool
    @FocusState private var logFocused: Bool
    @FocusState private var nameFocused: Bool

    static let workShown = 8
    /// DR-81: Next and To do hold at most five; Work goes past it on purpose, it is the page (ruling 119).
    static let sideShown = ProjectOpen.cap
    static let memoriesShown = 3
    static let eventsAtOnce = 30
    /// "You left off here" stops being a lead once it is this old.
    static let resumeDays = 30

    private var blocked: Bool { ProjectWriteGate.blocked(store.status.value) }
    private var narrow: Bool { width < CicadaTheme.scaled(880) }
    private var gutter: CGFloat { CicadaTheme.scaled(width < CicadaTheme.scaled(600) ? ColumnLayout.gutterNarrow : ColumnLayout.gutterWide) }
    private var sideWidth: CGFloat { CicadaTheme.scaled(340) }
    private var columnGap: CGFloat { CicadaTheme.scaled(52) }
    private var sectionGap: CGFloat { CicadaTheme.scaled(24) }
    private var contentWidth: CGFloat { max(width - 2 * gutter, 1) }

    var body: some View {
        let t = cache.display(projectId)
        let work = cache.displayWork(projectId)
        VStack(alignment: .leading, spacing: 0) {
            titleBar(t)
            if let t {
                let fresh = isEmpty(t, work)
                summary(t)
                if !fresh {
                    TextTabs(tabs: tabs(t, work), selection: Binding(get: { shownTab }, set: { new in
                        if let new { show(new) }
                    }), large: true)
                        .padding(.leading, gutter - CicadaTheme.scaled(12))
                        .padding(.top, CicadaTheme.scaled(12))
                }
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 0) {
                            if fresh {
                                emptyPage(t)
                            } else {
                                switch shownTab {
                                case .now: nowTab(t, work)
                                case .work: workTab(t, work)
                                case .plan: planTab(t)
                                case .memories: memoriesTab(t)
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, gutter)
                        .padding(.top, CicadaTheme.scaled(18))
                        .padding(.bottom, CicadaTheme.scaled(72))
                    }
                    .id(shownTab)
                    .onChange(of: cursor) { _, id in
                        if let id { Instant.run { proxy.scrollTo(id) } }
                    }
                }
            } else {
                missing.padding(.horizontal, gutter).padding(.top, CicadaTheme.spacingLG)
                Spacer(minLength: 0)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .environment(\.giveBackKeys, takeKeys)
        .focusable()
        .focused($pageFocused)
        .focusEffectDisabled()
        .onKeyPress(keys: [.leftArrow, .rightArrow, .upArrow, .downArrow, .return, "l", "m"]) { press in
            press.modifiers.subtracting([.numericPad, .function]).isEmpty && pressed(press.key) ? .handled : .ignored
        }
        .onExitCommand { back() }
        .sheet(isPresented: $addingInfluence) {
            AddInfluenceSheet(candidates: (store.graph.value?.nodes ?? []).filter { $0.id != projectId }
                .map { (id: $0.id, name: $0.name, type: $0.type.rawValue) }) { url, what, entity, how, note in
                Task { await change(.addInfluence(id: projectId, url: url, what: what, entity: entity, how: how, note: note)) }
            }
        }
        .sheet(isPresented: Binding(get: { sharing != nil }, set: { if !$0 { sharing = nil } })) {
            if let sharing { ShareSheet(model: sharing) { self.sharing = nil } }
        }
        .sheet(isPresented: $addingPage) {
            AddProjectPageSheet(candidates: attachCandidates) { c in
                Task { await change(.tiePage(id: projectId, entity: c.id, name: c.name, type: c.type.rawValue, remove: false)) }
            }
        }
        .task(id: projectId) {
            // What was new stays marked while the page is open; leaving and coming back clears it.
            look = ProjectSeen.shared.last(projectId, bank: store.bank) ?? Date()   // a first visit: what comes in from here on
            ProjectSeen.shared.mark(projectId, bank: store.bank)
            async let timeline: Void = cache.refreshTimeline(projectId)
            async let list: Void = cache.refreshWork(projectId)
            async let backlog: Void = backlogCache.refreshList(projectId)
            _ = await (timeline, list, backlog)
        }
        .task(id: day) {
            if let day { await cache.refreshWork(projectId, day: day.description) }
        }
        .onDisappear { ProjectSeen.shared.mark(projectId, bank: store.bank) }
    }

    // MARK: - Moving around (never animated: DR-60)

    private var finished: Bool { cache.display(projectId)?.project.finishedOn != nil }

    /// A finished project has no Now: it opens on what was done (ruling 119).
    private var shownTab: ProjectPageTab { finished && tab == .now ? .work : tab }

    private func show(_ new: ProjectPageTab) {
        Instant.run {
            tab = new
            day = nil
            cursor = nil
            taken = []
            memoryGroup = nil
        }
    }

    private func pick(_ new: ISODay?) {
        Instant.run {
            day = new == day ? nil : new
            cursor = nil
        }
    }

    /// DR-28 — Esc closes the rightmost open thing first; then the day or the one group, then the project.
    private func back() {
        if pickingCalendars { pickingCalendars = false; return }
        guard !provenance.isPresented, openCard == nil, openItemId == nil else { return onEscape() }
        if day != nil { pick(nil) } else if memoryGroup != nil { show(group: nil) } else { onEscape() }
    }

    private func show(group: ProjectMemoryGroup?) {
        Instant.run { memoryGroup = group; taken = [] }
    }

    private func pressed(_ key: KeyEquivalent) -> Bool {
        // A letter or an arrow in a field is the person's word, never a command.
        guard !(NSApp.keyWindow?.firstResponder is NSText), let t = cache.display(projectId) else { return false }
        switch key {
        case "l":
            guard !blocked else { return false }
            if shownTab != .now && shownTab != .work { show(.now) }
            startLogging()
        case "m":
            guard !blocked, !finished else { return false }
            if tab != .now && tab != .plan { show(.now) }
            goalRequest += 1
        case .leftArrow, .rightArrow:
            guard !finished, tab == .now || tab == .work, let last = strip(t, cache.displayWork(projectId)).squares.last?.day,
                  let first = strip(t, cache.displayWork(projectId)).squares.first?.day else { return false }
            let next = day.map { $0.adding(key == .leftArrow ? -1 : 1) } ?? today
            guard next >= first, next <= last else { return true }
            Instant.run { day = next; cursor = nil }
        case .upArrow, .downArrow:
            let ids = shownRows().map(\.id)
            guard shownTab == .now || shownTab == .work, !ids.isEmpty else { return false }
            let at = cursor.flatMap(ids.firstIndex) ?? (key == .downArrow ? -1 : ids.count)
            cursor = ids[min(max(at + (key == .downArrow ? 1 : -1), 0), ids.count - 1)]
        case .return:
            guard let row = shownRows().first(where: { $0.id == cursor }), let open = opener(row, t) else { return false }
            open()
        default: return false
        }
        return true
    }

    /// Once the closing field has left the view, or the window would take the focus after this did.
    private func takeKeys() { DispatchQueue.main.async { pageFocused = true } }

    private func startLogging() {
        logging = true
        DispatchQueue.main.async { logFocused = true }
    }

    // MARK: - Head

    private func titleBar(_ t: ProjectTimeline?) -> some View {
        let name = t?.project.name ?? row?.name ?? ""
        return EyebrowRow(eyebrow: "", horizontalPadding: gutter, lead: AnyView(title(name))) {
            HStack(spacing: CicadaTheme.spacingSM) {
                if let t, !t.project.mine {
                    NeutralButton(title: Copy.ProjectsMine.addToMine, size: .compact, isDisabled: blocked,
                                  disabledHelp: Copy.Projects.sleepBusy) {
                        Task { await change(.accept(id: projectId, name: nil)) }
                    }
                }
                Menu {
                    Button(Copy.ProjectPages.rename) { rename(name) }.disabled(blocked)
                    Button(Copy.Projects.openCard) { openEntity(projectId) }
                    Button(Copy.Share.menu) { sharing = ShareModel(pages: [projectId], calls: .live(bank: store.bank)) }
                    if let t, t.project.mine {
                        Divider()
                        Button(t.project.finishedOn == nil ? Copy.ProjectPages.markFinished : Copy.ProjectPages.reopen) {
                            let day = t.project.finishedOn == nil ? today.description : nil
                            Task { await change(.finish(id: projectId, day: day)) }
                        }
                        .disabled(blocked)
                        Button(Copy.ProjectsMine.removeFromMine) {
                            Task { if await change(.dismiss(id: projectId))?.retyped == true { onClose() } }
                        }
                        .disabled(blocked)
                    }
                } label: { Image(systemName: "ellipsis").font(CicadaTheme.icon(.list)) }
                    .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                    .help(Copy.Projects.moreHelp).accessibilityLabel(Copy.Projects.moreHelp)
            }
        }
    }

    private func rename(_ name: String) {
        newName = name
        renaming = true
    }

    @ViewBuilder
    private func title(_ name: String) -> some View {
        if renaming {
            TextField("", text: $newName)
                .focused($nameFocused)
                .cicadaField(isFocused: nameFocused, prompt: Copy.ProjectsMine.namePlaceholder, isEmpty: newName.isEmpty)
                .frame(width: CicadaTheme.scaled(320))
                .onAppear { nameFocused = true }
                .onExitCommand { renaming = false; takeKeys() }
                .onSubmit {
                    let text = newName.trimmingCharacters(in: .whitespacesAndNewlines)
                    renaming = false
                    takeKeys()
                    if !text.isEmpty, text != name {
                        Task { await change(.header(id: projectId, name: text, description: nil)) }
                    }
                }
        } else {
            Text(name).font(CicadaTheme.pageNameFont).foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(2).fixedSize(horizontal: false, vertical: true)
                .onTapGesture(count: 2) { if !blocked { rename(name) } }
                .accessibilityAddTraits(.isHeader)
        }
    }

    @ViewBuilder
    private func summary(_ t: ProjectTimeline) -> some View {
        // A page nobody described answers with its own name: the title already said it.
        let line = t.project.oneLiner.split(separator: "\n").first.map(String.init)
            .flatMap { $0.caseInsensitiveCompare(t.project.name) == .orderedSame ? nil : $0 }
        let finished = ISODay(t.project.finishedOn).map { Copy.ProjectPages.finishedOn(RelativeDay.absolute($0, today: today)) }
        if parentName != nil || finished != nil || !(line ?? "").isEmpty {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                if let parentName, let parent = t.project.parent {
                    InlineLink(title: Copy.ProjectPages.partOf(parentName), help: Copy.Projects.openHelp) { openProject(parent) }
                }
                if let line {
                    Text(DayWords.inText(line)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary).lineLimit(2)
                }
                if let finished {
                    Text(finished).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).fixedSize()
                }
            }
            .padding(.horizontal, gutter).padding(.top, -CicadaTheme.scaled(8))
        }
    }

    private func isEmpty(_ t: ProjectTimeline, _ work: ProjectWork?) -> Bool {
        guard let work, !work.partial else { return false }
        return work.total == 0 && work.working.isEmpty && work.proposed.isEmpty && t.milestones.isEmpty && t.now.threads.isEmpty
            && t.pages.isEmpty && t.calendars.isEmpty && (backlogCache.list(projectId)?.items ?? []).isEmpty
    }

    private func tabs(_ t: ProjectTimeline, _ work: ProjectWork?) -> [TextTab<ProjectPageTab>] {
        let words = Copy.ProjectPages.self
        let memories = partOf(t)
        let all = [TextTab(id: ProjectPageTab.now, label: words.now),
                   TextTab(id: .work, label: words.work, count: (work?.total).flatMap { $0 > 0 ? $0 : nil }),
                   TextTab(id: .plan, label: words.plan),
                   TextTab(id: .memories, label: words.memories, count: memories > 0 ? memories : nil)]
        guard finished else { return all }
        let planned = !t.milestones.isEmpty || !t.now.threads.isEmpty || !(backlogCache.list(projectId)?.items ?? []).isEmpty
        return all.filter { $0.id != .now && ($0.id != .plan || planned) }
    }

    private func partOf(_ t: ProjectTimeline) -> Int { max(0, t.pagesTotal - (t.pageCounts["proposed"] ?? 0)) }

    @ViewBuilder
    private var missing: some View {
        switch cache.phase(projectId) {
        case .gone:
            Text(Copy.Projects.gone).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
        case .failed(let message):
            ListErrorCard(title: Copy.Projects.projectFailedTitle, message: message) {
                Task { await cache.refreshTimeline(projectId) }
            }
        default: ListSkeleton(message: Copy.Projects.reading)
        }
    }

    @ViewBuilder
    private func twoColumns<L: View, R: View>(@ViewBuilder _ left: () -> L, @ViewBuilder _ right: () -> R) -> some View {
        if narrow {
            left()
            Color.clear.frame(height: sectionGap)
            right()
        } else {
            HStack(alignment: .top, spacing: columnGap) {
                VStack(alignment: .leading, spacing: 0) { left() }.frame(maxWidth: .infinity, alignment: .leading)
                VStack(alignment: .leading, spacing: 0) { right() }.frame(width: sideWidth, alignment: .leading)
            }
        }
    }

    // MARK: - Days

    private func strip(_ t: ProjectTimeline, _ work: ProjectWork?) -> ProjectDays.Layout {
        ProjectDays.layout(width: contentWidth, split: narrow ? nil : contentWidth - sideWidth - columnGap,
                           side: CicadaTheme.scaled(narrow ? 12 : 15), scale: CicadaTheme.scaled(1), today: today,
                           days: work?.days ?? [], milestones: t.milestones, events: t.events)
    }

    @ViewBuilder
    private func daysStrip(_ t: ProjectTimeline, _ work: ProjectWork?) -> some View {
        if !finished {
            ProjectDaysStrip(layout: strip(t, work), selected: day) { pick($0) }
                .accessibilityHint(Copy.ProjectPages.keysHint)
                .padding(.bottom, CicadaTheme.scaled(22))
        }
    }

    // MARK: - Work

    /// The rows on screen, in order: what the arrow keys walk.
    private func shownRows() -> [ProjectWorkRow] {
        guard let work = cache.displayWork(projectId) else { return [] }
        if let day { return cache.displayWork(projectId, day: day.description)?.rows ?? [] }
        let rows = listed(work)
        return onTop(work) + (shownTab == .now ? ProjectWorkDay.first(Self.workShown, of: rows) : rows)
    }

    /// The card on top: what is at work now, else where he left off.
    private func onTop(_ work: ProjectWork) -> [ProjectWorkRow] {
        let live = working(work)
        return live.isEmpty ? resumeRow(work).map { [$0] } ?? [] : live
    }

    private func working(_ work: ProjectWork) -> [ProjectWorkRow] {
        work.working.map { $0.row(today: today.description, among: work.rows) }
    }

    private func resumeRow(_ work: ProjectWork) -> ProjectWorkRow? {
        guard let row = work.resume, let last = ISODay(row.day), today - last <= Self.resumeDays else { return nil }
        return row
    }

    /// The list without what the card on top already shows.
    private func listed(_ work: ProjectWork) -> [ProjectWorkRow] {
        let top = Set(onTop(work).map(\.id))
        return work.rows.filter { !top.contains($0.id) }
    }

    @ViewBuilder
    private func workHeading(_ t: ProjectTimeline, _ work: ProjectWork?) -> some View {
        if let day {
            ProjectHeading(title: RelativeDay.phrase(day, today: today)) {
                TextButton(title: Copy.ProjectPages.everyDay, inline: true) { pick(nil) }
            }
        } else {
            ProjectHeading(title: Copy.ProjectPages.work) {
                if !logging { TextButton(title: Copy.ProjectPages.addLine, inline: true, action: startLogging).disabled(blocked) }
                if shownTab == .now, let work, ProjectWorkDay.first(Self.workShown, of: work.rows).count < work.rows.count || work.nextBefore != nil {
                    TextButton(title: Copy.ProjectPages.allOf(work.total), inline: true) { show(.work) }
                }
            }
            if logging { logField(t).padding(.bottom, CicadaTheme.scaled(8)) }
        }
    }

    private func logField(_ t: ProjectTimeline) -> some View {
        ProjectLogField(projectName: t.project.name, today: today, blocked: blocked, prompt: Copy.ProjectPages.logPrompt,
                        focus: $logFocused,
                        save: { text, status, when in await write(.log(text: text, status: status, when: when)) },
                        undo: { id in _ = await write(.withdraw(claimId: id)) })
            .onExitCommand { logging = false; takeKeys() }
    }

    @ViewBuilder
    private func workList(_ t: ProjectTimeline, _ work: ProjectWork?) -> some View {
        let owner = store.graph.value?.nodes.first(where: \.isOwner)
        workHeading(t, work)
        if let day {
            dayRows(day, t, owner)
        } else if let work {
            let live = working(work)
            if !live.isEmpty {
                topCard { ForEach(live) { workingRow($0, t, owner) } }
            } else if let row = resumeRow(work) {
                topCard { leftOff(row, t, owner) }
            }
            let rows = listed(work)
            ForEach(ProjectWorkDay.group(shownTab == .now ? ProjectWorkDay.first(Self.workShown, of: rows) : rows)) { group in
                if let day = ISODay(group.day) {
                    Text(RelativeDay.phrase(day, today: today)).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                        .help(RelativeDay.full(day)).accessibilityAddTraits(.isHeader)
                        .padding(.top, CicadaTheme.scaled(12)).padding(.bottom, CicadaTheme.scaled(2))
                }
                ForEach(group.rows) { workRow($0, t, owner) }
            }
            if work.rows.isEmpty, live.isEmpty {
                if work.partial { ListSkeleton(message: Copy.Projects.reading) } else { hint(Copy.ProjectPages.emptyHint(t.project.name)) }
            }
            if shownTab == .work, let before = work.nextBefore {
                ProgressView().controlSize(.small).frame(maxWidth: .infinity).padding(.vertical, CicadaTheme.spacingMD)
                    .id(before)
                    .task { await cache.loadMoreWork(projectId) }
            }
        } else {
            ListSkeleton(message: Copy.Projects.reading)
        }
    }

    private func hint(_ words: String) -> some View {
        Text(words).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).padding(.top, CicadaTheme.scaled(6))
    }

    @ViewBuilder
    private func dayRows(_ day: ISODay, _ t: ProjectTimeline, _ owner: GraphNode?) -> some View {
        let goals = ProjectPlan.rows(t.milestones.filter {
            $0.source != "expectedEnd" && $0.status != "dropped" && ProjectDays.goalDay($0) == day
        }, today: today)
        let rows = cache.displayWork(projectId, day: day.description)?.rows ?? []
        let events = day < today ? [] : ProjectEvents.on(day, t.events)
        ForEach(goals) { goalRow($0, t) }
        ForEach(events) { eventRow($0, t, dayTold: true) }
        ForEach(rows) { workRow($0, t, owner) }
        if goals.isEmpty && events.isEmpty && rows.isEmpty { hint(Copy.ProjectPages.nothingThatDay) }
    }

    private func workRow(_ row: ProjectWorkRow, _ t: ProjectTimeline, _ owner: GraphNode?) -> some View {
        ProjectWorkRowView(row: row, text: ProjectWorkWords.text(row, today: today, links: store.links),
                           meta: ProjectWorkWords.meta(row), clock: ProjectWorkWords.clock(row),
                           isNew: ProjectSeen.isNew(row, since: look), selected: cursor == row.id, owner: owner,
                           open: opener(row, t).map { open in { cursor = row.id; open() } },
                           trailing: { EmptyView() }, menu: { workMenu(row, t) })
            .id(row.id)
    }

    /// Where the person left off: the one conversation that can be reopened, on a card with Resume.
    private func leftOff(_ row: ProjectWorkRow, _ t: ProjectTimeline, _ owner: GraphNode?) -> some View {
        let app = OriginIconography.label(for: row.app ?? "")
        let when = ISODay(row.day).map { ProjectWhen.inSentence($0, today: today) } ?? ""
        return ProjectWorkRowView(row: row, text: ProjectWorkWords.text(row, today: today, links: store.links),
                                  meta: Copy.ProjectPages.leftOff(when, app), clock: nil,
                                  isNew: ProjectSeen.isNew(row, since: look), selected: cursor == row.id, owner: owner,
                                  open: opener(row, t).map { open in { cursor = row.id; open() } }, trailing: {
            if let id = row.conversation?.id {
                NeutralButton(title: Copy.Projects.resume, size: .compact, help: Copy.Projects.resumeHelp(app)) { resume(id) }
            }
        }, menu: { workMenu(row, t) })
            .id(row.id)
    }

    /// A session at work now: the app, a live dot, and when it was asked. No Resume, since it is running.
    private func workingRow(_ row: ProjectWorkRow, _ t: ProjectTimeline, _ owner: GraphNode?) -> some View {
        ProjectWorkRowView(row: row, text: ProjectWorkWords.text(row, today: today, links: store.links),
                           meta: Copy.ProjectPages.workingNow(row.text.isEmpty ? nil : OriginIconography.label(for: row.app ?? "")),
                           clock: ProjectWorkWords.clock(row).map(Copy.ProjectPages.since), isLive: true,
                           selected: cursor == row.id, owner: owner,
                           open: opener(row, t).map { open in { cursor = row.id; open() } },
                           trailing: { EmptyView() }, menu: { workMenu(row, t) })
            .id(row.id)
    }

    private func topCard(@ViewBuilder _ rows: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 0, content: rows)
            .padding(.horizontal, CicadaTheme.scaled(14)).padding(.vertical, CicadaTheme.scaled(2))
            .softCardGroup()
            .padding(.horizontal, -CicadaTheme.scaled(14))
            .padding(.bottom, CicadaTheme.scaled(8))
    }

    @ViewBuilder
    private func workMenu(_ row: ProjectWorkRow, _ t: ProjectTimeline) -> some View {
        if !row.folds, let episode = row.conversation?.episodeId {
            Button(Copy.ProjectPages.openConversation) { opener(row, t)?() }
            if row.kind != "working", row.conversation?.resumable == true, let id = row.conversation?.id { Button(Copy.Projects.resume) { resume(id) } }
            Divider()
            Button(Copy.ProjectsMine.notAboutThis) { Task { await change(.tie(id: projectId, episode: episode, remove: true)) } }
                .disabled(blocked)
        }
        if day == nil, let of = ISODay(row.day), row.folds || row.lines > 1 {
            Button(Copy.ProjectPages.showDay) { pick(of) }
        }
        if !row.folds, let claim = row.claimId {
            Button(Copy.ProjectPages.neverHappened) { Task { await write(.withdraw(claimId: claim)) } }.disabled(blocked)
        }
    }

    /// Several conversations open their day; one opens in the Reader, at the words behind the line when it has them.
    private func opener(_ row: ProjectWorkRow, _ t: ProjectTimeline) -> (() -> Void)? {
        if row.folds { return ISODay(row.day).map { of in { pick(of) } } }
        let words = row.claimId.flatMap { id in t.items.first { $0.id == id } }.flatMap { ProjectSource.target($0, projectId: projectId) }
        guard let episode = row.conversation?.episodeId ?? words?.episode, !episode.isEmpty else { return nil }
        let target = ReaderTarget(episode: episode, focus: words?.episode == episode ? words?.focus ?? .none : .none,
                                  subjectId: projectId, knownTitle: row.conversation?.title,
                                  knownHarness: row.conversation?.harness, fromProject: projectId)
        return { Instant.run { provenance.open(target) } }
    }

    private func resume(_ id: String) {
        Task { store.toast = await conversations.resume(id).toast }
    }

    // MARK: - Now

    @ViewBuilder
    private func nowTab(_ t: ProjectTimeline, _ work: ProjectWork?) -> some View {
        daysStrip(t, work)
        twoColumns { workList(t, work) } _: {
            goals(t, limit: Self.sideShown)
            toDos(t, limit: Self.sideShown).padding(.top, sectionGap)
            memoriesPeek(t)
        }
    }

    @ViewBuilder
    private func emptyPage(_ t: ProjectTimeline) -> some View {
        twoColumns {
            ProjectHeading(title: Copy.ProjectPages.work) { EmptyView() }
            logField(t)
            hint(Copy.ProjectPages.emptyHint(t.project.name))
        } _: {
            goals(t, limit: Self.sideShown)
            toDos(t, limit: Self.sideShown).padding(.top, sectionGap)
        }
    }

    // MARK: - Work, in full

    @ViewBuilder
    private func workTab(_ t: ProjectTimeline, _ work: ProjectWork?) -> some View {
        daysStrip(t, work)
        if day == nil { ForEach(work?.proposed ?? []) { proposed($0) } }
        Group { workList(t, work) }.frame(maxWidth: CicadaTheme.scaled(820), alignment: .leading)
    }

    /// Ruling 56: a conversation an app the person has not trusted thinks belongs here, with their two answers.
    private func proposed(_ c: ProjectConversationRow) -> some View {
        let open = {
            provenance.open(ReaderTarget(episode: c.episodeId, subjectId: projectId, knownTitle: c.title,
                                         knownHarness: c.harness, fromProject: projectId))
        }
        return HStack(spacing: CicadaTheme.spacingMD) {
            OriginMark(origin: c.harness ?? c.origin ?? "mcp", size: CicadaTheme.scaled(20))
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                Text(DayWords.inText(c.title)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                Text(Copy.ProjectsOpen.suggestedBy(c.by)).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            .modifier(ProjectLineWords(open: open))
            Spacer(minLength: CicadaTheme.spacingSM)
            TextButton(title: Copy.ProjectPages.add, inline: true) {
                Task { await change(.tie(id: projectId, episode: c.episodeId, remove: false)) }
            }
            TextButton(title: Copy.ProjectsMine.notAboutThis, inline: true) {
                Task { await change(.tie(id: projectId, episode: c.episodeId, remove: true)) }
            }
        }
        .disabled(blocked)
        .help(c.reason ?? "")
        .modifier(ProjectLineSurface(holdsButtons: true, open: open))
        .frame(maxWidth: CicadaTheme.scaled(820), alignment: .leading)
        .accessibilityElement(children: .contain)
    }

    // MARK: - Next and To do

    @ViewBuilder
    private func goals(_ t: ProjectTimeline, limit: Int?) -> some View {
        let rows = ProjectNext.rows(ProjectPlan.rows(t.milestones.filter { $0.status == "planned" && $0.source != "expectedEnd" },
                                                     today: today), t.events, today: today)
        // In full, the events come a page at a time: a calendar can hold hundreds.
        let events = rows.filter { if case .event = $0 { true } else { false } }
        let held = limit == nil ? Set(events.dropFirst(eventsShown).map(\.id)) : []
        let shown = ProjectNext.first(limit, of: rows).filter { !held.contains($0.id) }
        ProjectAddSection(title: Copy.ProjectPages.next,
                          prompt: t.milestones.isEmpty ? Copy.ProjectPages.firstGoalPrompt : Copy.ProjectPages.goalPrompt,
                          dated: true, alwaysOpen: rows.isEmpty && !finished, blocked: blocked,
                          all: limit != nil && shown.count < rows.count ? (Copy.ProjectPages.allOf(rows.count), { show(.plan) }) : nil,
                          request: goalRequest, also: AnyView(calendarsButton(t)),
                          save: { name, day in Task { await write(.addMilestone(name: name, target: day)) } }) {
            ForEach(t.calendars.filter(\.missing)) { hint(Copy.ProjectPages.calendarGone($0.title)) }
            ForEach(shown) { row in
                switch row {
                case .goal(let goal): goalRow(goal, t)
                case .event(let event, let rest): eventRow(event, t, rest: rest)
                }
            }
            if !held.isEmpty { TextButton(title: Copy.ProjectPages.moreEvents(held.count), inline: true) { eventsShown += Self.eventsAtOnce } }
        }
    }

    private func eventRow(_ event: ProjectEvent, _ t: ProjectTimeline, dayTold: Bool = false, rest: ProjectEvents.Rest? = nil) -> some View {
        ProjectEventRow(title: DayWords.inText(event.title), meta: ProjectEvents.meta(event, calendars: t.calendars, today: today, dayTold: dayTold, rest: rest)) {
            Instant.run { provenance.open(ReaderTarget(episode: event.id, subjectId: projectId, knownTitle: event.title, fromProject: projectId)) }
        }
    }

    private func calendarsButton(_ t: ProjectTimeline) -> some View {
        TextButton(title: Copy.ProjectPages.calendars, inline: true) { pickingCalendars = true }
            .popover(isPresented: $pickingCalendars, arrowEdge: .bottom) {
                ProjectCalendarPicker(name: t.project.name, blocked: blocked, load: { await cache.calendars(projectId) },
                                      save: { await change(.calendars(id: projectId, shown: $0)) != nil }) {
                    pickingCalendars = false
                    router.routeToSourceDetail("calendar-local")
                }
            }
    }

    private func goalRow(_ r: ProjectPlan.Row, _ t: ProjectTimeline) -> some View {
        let m = r.milestone
        let done = m.status == "done"
        let target = ProjectDays.goalDay(m)
        let toGo = done ? nil : target.flatMap { ProjectWhen.toGo($0, today: today) }
        let was = done ? nil : ProjectsModel.earlierTarget(m)
        let source = ProjectSource.target(m, projectId: projectId)
        return ProjectGoalRow(mark: done ? .met : toGo?.late == true ? .late : .goal, name: m.name,
                              meta: [target.map { ProjectWhen.goalDay($0, today: today) },
                                     was.map { Copy.ProjectPages.was(ProjectWhen.goalDay($0, today: today)) }]
                                  .compactMap { $0 }.joined(separator: ", ").nilIfEmpty,
                              toGo: m.status == "dropped" ? Copy.ProjectPages.dropped : toGo?.text, late: toGo?.late ?? false,
                              canFinish: ProjectPlan.canMarkDone(r) && !blocked,
                              open: source.map { s in { Instant.run { provenance.open(s) } } },
                              finish: { change(goal: m.slug, MilestoneChange(status: "done")) },
                              rename: blocked || ProjectPlan.isPending(m) ? nil : { change(goal: m.slug, MilestoneChange(name: $0)) })
    }

    private func change(goal slug: String, _ change: MilestoneChange) {
        Task { await write(.changeMilestone(slug: slug, change: change)) }
    }

    /// What is under way first (the one that asks leading), then what has not begun.
    @ViewBuilder
    private func toDos(_ t: ProjectTimeline, limit: Int?) -> some View {
        let state = ProjectState.state(ProjectState.Input(t), today: today)
        let threads = ProjectAsk.order(t.now.threads, state)
        let asked = t.project.finishedOn == nil ? ProjectAsk.pick(t.now.threads, state) : nil
        let items = (backlogCache.list(projectId)?.items ?? []).filter { $0.backlogStatus == .open || $0.backlogStatus == .doing }
        let total = threads.count + items.count
        let room = limit ?? total
        ProjectAddSection(title: Copy.ProjectPages.toDo, prompt: Copy.ProjectPages.toDoPrompt, dated: false,
                          alwaysOpen: total == 0 && !finished, blocked: blocked,
                          all: total > room ? (Copy.ProjectPages.allOf(total), { show(.plan) }) : nil,
                          save: { title, _ in backlog(.add(title: title, description: "")) }) {
            ForEach(threads.prefix(room)) { threadRow($0, t, asks: $0.claimId == asked) }
            ForEach(items.prefix(max(room - threads.count, 0))) { item in
                ProjectToDoRow(title: item.title, meta: limit == nil ? BacklogModel.addedLine(item, today: today) : nil,
                               state: item.backlogStatus == .doing ? .underWay : .open,
                               selected: openItemId == item.id, blocked: blocked,
                               toggle: { backlog(.update(item: item.id, change: BacklogChange(title: nil, status: "done"))) },
                               open: { openItem(item.id) })
            }
        }
    }

    private func threadRow(_ thread: ProjectOpenThread, _ t: ProjectTimeline, asks: Bool) -> some View {
        let target = t.items.first { $0.id == thread.claimId }.flatMap { ProjectSource.target($0, projectId: projectId) }
        let settle: (String) -> Void = { status in Task { await write(.settle(claimId: thread.claimId, status: status)) } }
        let locked = blocked || !t.holds(thread.on)
        return ProjectToDoRow(title: PageLine.plain(thread.text, links: store.links), meta: since(thread, asks: asks),
                              state: .underWay, blocked: locked, toggle: { settle("done") },
                              open: target.map { s in { Instant.run { provenance.open(s) } } }, settle: asks ? settle : nil)
            .contextMenu {
                Group {
                    Button(Copy.Projects.done) { settle("done") }
                    Button(Copy.Projects.stillGoing) { settle("ongoing") }
                    Button(Copy.Projects.stopped) { settle("dropped") }
                    Divider()
                    Button(Copy.ProjectPages.neverHappened) { Task { await write(.withdraw(claimId: thread.claimId)) } }
                }
                .disabled(locked)
            }
    }

    private func since(_ thread: ProjectOpenThread, asks: Bool) -> String? {
        guard let since = ISODay(thread.since) else { return nil }
        let day = since == today ? RelativeDay.distance(since, today: today) : RelativeDay.absolute(since, today: today)
        return asks ? Copy.ProjectPages.askSince(day) : Copy.ProjectPages.since(day, waitingOn: thread.waitingOn)
    }

    private func backlog(_ action: BacklogWrite.Action) {
        store.bankTask {
            _ = await store.perform(BacklogWrite(projectId: projectId, action: action, cache: backlogCache))
            await backlogCache.refreshList(projectId)
        }
    }

    // MARK: - Plan

    @ViewBuilder
    private func planTab(_ t: ProjectTimeline) -> some View {
        let past = ProjectPlan.rows(t.milestones.filter { $0.status != "planned" && $0.source != "expectedEnd" }, today: today)
            .sorted { ($0.milestone.doneOn ?? $0.milestone.target ?? "") > ($1.milestone.doneOn ?? $1.milestone.target ?? "") }
        let closed = (backlogCache.list(projectId)?.items ?? []).filter { $0.backlogStatus == .done }
        // Nothing asks a finished project for more: what is still open shows, an empty list does not.
        let ahead = !finished || t.milestones.contains { $0.status == "planned" }
        twoColumns {
            if ahead { goals(t, limit: nil) }
            if !past.isEmpty {
                ProjectHeading(title: Copy.Projects.done) { EmptyView() }.padding(.top, ahead ? sectionGap : 0)
                ForEach(past) { goalRow($0, t) }
            }
        } _: {
            if !finished || !t.now.threads.isEmpty || !(backlogCache.list(projectId)?.items ?? []).isEmpty { toDos(t, limit: nil) }
            ForEach(closed) { item in
                ProjectToDoRow(title: item.title, meta: nil, state: .done, selected: openItemId == item.id, blocked: blocked,
                               toggle: { backlog(.update(item: item.id, change: BacklogChange(title: nil, status: "open"))) },
                               open: { openItem(item.id) })
            }
        }
    }

    // MARK: - Memories

    @ViewBuilder
    private func memoriesPeek(_ t: ProjectTimeline) -> some View {
        let lines = ProjectMemories.lines(t.pages.filter { !$0.isProposed }, taken: taken)
        if !lines.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                ProjectHeading(title: Copy.ProjectPages.memories) {
                    TextButton(title: Copy.ProjectPages.allOf(partOf(t)), inline: true) { show(.memories) }
                }
                ForEach(Array(lines.prefix(Self.memoriesShown).enumerated()), id: \.element.id) { memory($1, at: $0, full: false) }
            }
            .padding(.top, sectionGap)
        }
    }

    private func memoriesTab(_ t: ProjectTimeline) -> some View {
        let groups = memoryGroup.map { [$0] } ?? ProjectMemoryGroup.allCases.filter { group in
            // Pages is where one is added, so it is there with nothing in it.
            group == .pages || t.pages.contains { $0.group == group } || taken.contains { $0.page.group == group }
        }
        return twoColumns {
            ForEach(groups, id: \.self) { group in
                memories(group, t).padding(.top, group == groups.first ? 0 : sectionGap)
            }
        } _: {
            about(t)
        }
    }

    private func memories(_ group: ProjectMemoryGroup, _ t: ProjectTimeline) -> some View {
        let lines = ProjectMemories.lines(t.pages.filter { $0.group == group }, taken: taken.filter { $0.page.group == group })
        let shown = ProjectMemories.shown(lines, whole: memoryGroup != nil)
        return VStack(alignment: .leading, spacing: 0) {
            ProjectHeading(title: group.title) {
                if memoryGroup != nil {
                    TextButton(title: Copy.ProjectPages.everyMemory, inline: true) { show(group: nil) }
                } else if shown.count < lines.count {
                    TextButton(title: Copy.ProjectPages.allOf(lines.count), inline: true) { show(group: group) }
                }
                if group == .pages {
                    TextButton(title: Copy.ProjectPages.add, help: Copy.ProjectsOpen.addPageHelp, inline: true) { addingPage = true }
                        .disabled(blocked)
                }
            }
            ForEach(Array(shown.enumerated()), id: \.element.id) { memory($1, at: $0, full: true) }
        }
    }

    @ViewBuilder
    private func memory(_ line: ProjectMemories.Line, at place: Int, full: Bool) -> some View {
        let p = line.page
        if line.taken {
            ProjectTakenRow(name: p.shownName, undo: blocked ? nil : { giveBack(p) })
        } else {
            ProjectMemoryRow(id: p.id, name: p.shownName, type: EntityType(rawValue: p.type ?? "") ?? .concept,
                             why: ProjectMemories.why(p, full: full, today: today), isFile: p.folder != nil, selected: openCard == p.id,
                             open: { open(p) }, takeOut: blocked ? nil : { takeOut(p, at: place) },
                             take: p.isProposed && !blocked ? {
                                 Task { await change(.tiePage(id: projectId, entity: p.id, name: p.name, type: p.type, remove: false)) }
                             } : nil)
        }
    }

    private func open(_ p: ProjectPageRow) {
        guard let episode = p.episodeId else { return openEntity(p.id) }
        Instant.run { provenance.open(ReaderTarget(episode: episode, subjectId: projectId, knownTitle: p.name, fromProject: projectId)) }
    }

    private func takeOut(_ p: ProjectPageRow, at place: Int) {
        taken.removeAll { $0.page.id == p.id }
        // A suggestion turned down was never part of the project: nothing to put back.
        if !p.isProposed { taken.append(.init(page: p, at: place)) }
        Task {
            let out: ProjectChange = p.episodeId.map { .tie(id: projectId, episode: $0, remove: true) }
                ?? .tiePage(id: projectId, entity: p.id, name: p.name, type: p.type, remove: true)
            if await change(out) == nil { taken.removeAll { $0.page.id == p.id } }
        }
    }

    private func giveBack(_ p: ProjectPageRow) {
        func mark(_ undone: Bool) {
            if let i = taken.firstIndex(where: { $0.page.id == p.id }) { taken[i].undone = undone }
        }
        mark(true)
        Task {
            if await change(.giveBack(id: projectId, page: p)) == nil { mark(false) } else { taken.removeAll { $0.page.id == p.id } }
        }
    }

    @ViewBuilder
    private func about(_ t: ProjectTimeline) -> some View {
        VStack(alignment: .leading, spacing: sectionGap) {
            VStack(alignment: .leading, spacing: 0) {
                ProjectHeading(title: Copy.ProjectPages.about) { EmptyView() }
                ProjectHeaderEditor(ref: t.project, blocked: blocked, showsName: false) { name, description in
                    Task { await change(.header(id: projectId, name: name, description: description)) }
                }
            }
            if let first = t.items.filter({ $0.kind != "created" && $0.day != nil }).min(by: { ($0.day ?? "") < ($1.day ?? "") }) {
                began(first)
            }
            if !t.project.children.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    ProjectHeading(title: Copy.ProjectPages.parts) { EmptyView() }
                    ForEach(t.project.children, id: \.self) { id in
                        plainRow(name(of: id), note: nil) { openProject(id) }
                    }
                }
            }
            VStack(alignment: .leading, spacing: 0) {
                ProjectHeading(title: Copy.ProjectPages.shapedIt) {
                    TextButton(title: Copy.ProjectPages.add, help: Copy.ProjectsMine.addInfluence, inline: true) { addingInfluence = true }
                        .disabled(blocked)
                }
                ForEach(t.influences) { influence($0) }
            }
            ForEach(t.knowledge, id: \.projectId) { k in
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                    ProjectHeading(title: Copy.ProjectsMine.fromProvider(k.provider)) { EmptyView() }
                    if let text = k.instructions, !text.isEmpty {
                        Text(DayWords.inText(text)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary).lineLimit(12)
                    }
                    ForEach(k.docs, id: \.self) { doc in
                        Label(doc, systemImage: "doc").font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary).lineLimit(1)
                    }
                }
            }
            ProjectRepositoriesSection(projectId: projectId, open: openEntity)
        }
    }

    private func began(_ item: ProjectItem) -> some View {
        let app = (item.conversation?.harness ?? item.conversation?.origin).map { OriginIconography.label(for: $0) }
        let words = PageLine.plain(item.text, links: store.links, excerpt: item.verbatim)
        return VStack(alignment: .leading, spacing: 0) {
            ProjectHeading(title: Copy.ProjectPages.howItBegan) { EmptyView() }
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                Text(item.verbatim ? Copy.ProjectPages.quoted(words) : words).font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textPrimary).fixedSize(horizontal: false, vertical: true)
                if let day = ISODay(item.day) {
                    Text(Copy.ProjectPages.when(RelativeDay.absolute(day, today: today), in: app))
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .modifier(ProjectLineSurface(open: ProjectSource.target(item, projectId: projectId).map { s in { provenance.open(s) } }))
            .accessibilityElement(children: .combine)
        }
    }

    /// A part's name before the graph has loaded: the list's, and only then its id in words.
    private func name(of id: String) -> String {
        store.entityNames.name(for: id) ?? cache.displayList?.projects.first { $0.id == id }?.name
            ?? id.replacingOccurrences(of: "-", with: " ").capitalized
    }

    private func plainRow(_ name: String, note: String?, open: @escaping () -> Void) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Text(DayWords.inText(name)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(2)
            Spacer(minLength: CicadaTheme.spacingSM)
            if let note { Text(note).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1) }
        }
        .modifier(ProjectLineSurface(open: open))
        .accessibilityElement(children: .combine)
    }

    private func influence(_ i: ProjectInfluence) -> some View {
        plainRow(i.label, note: ProjectInfluence.knownTags.contains(i.tag) ? i.tag : nil) {
            if let entity = i.entity { openEntity(entity) }
            else if let url = ProjectSource.webLink(i.url) { NSWorkspace.shared.open(url) }
        }
        .contextMenu {
            if i.by == "user", i.undoable {
                Button(Copy.ProjectsMine.undo) {
                    Task { await change(.withdrawInfluence(id: projectId, claimId: i.claimId, page: i.page,
                                                           ref: i.claimId == nil ? i.ref : nil, predicate: i.predicate)) }
                }
                .disabled(blocked)
            }
        }
    }

    // MARK: - Writes

    private var attachCandidates: [ProjectAttachCandidate] {
        let tied = Set((cache.display(projectId)?.pages ?? []).filter { !$0.isProposed }.map(\.id))
        return ProjectAttachModel.candidates(nodes: store.graph.value?.nodes ?? [], media: store.sources.value ?? [],
                                             excluding: tied.union([projectId]))
    }

    @discardableResult
    private func change(_ c: ProjectChange) async -> ProjectOwnershipResponse? {
        let w = ProjectOwnershipWrite(c, cache: cache)
        let ok = await store.perform(w)
        if ok { cache.confirmPaint(w.overlayId) }
        await cache.refreshTimeline(projectId)
        await cache.refreshWork(projectId)
        await cache.refreshList()
        return ok ? w.result : nil
    }

    /// Work answers before the timeline: the timeline's answer is what lifts a write's paint, so a withdrawn line never
    /// comes back for a moment.
    @discardableResult
    private func write(_ action: ProjectWrite.Action) async -> ProjectWriteResponse? {
        let w = ProjectWrite(projectId: projectId, action: action, cache: cache, day: today)
        let ok = await store.perform(w)
        if ok { cache.confirm(w.overlayId) }
        await cache.refreshWork(projectId)
        await cache.refreshTimeline(projectId)
        await cache.refreshList()
        return ok ? w.result : nil
    }
}

private extension String {
    var nilIfEmpty: String? { isEmpty ? nil : self }
}
