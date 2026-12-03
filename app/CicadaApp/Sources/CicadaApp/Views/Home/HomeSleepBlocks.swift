import SwiftUI

// D1 (owner 2026-12-03, onboarding UX review): Home and the Sleep page merged. What a person needs each morning is two
// blocks under the field: what changed (Last night) and what is next (Tonight). The rest of the Sleep page (past runs,
// their detail and cost, the study room, the queue by source) is All nights, one click away. Both blocks draw the Sleep
// page's own views from the same `SleepPageModel`, so the two places can never disagree (DESIGN_RULES §9 2026-12-03).

extension SleepPageModel {
    /// The page's reading from the app's live models: one recipe for All nights and Home's Tonight.
    @MainActor
    static func live(sleepVM: SleepViewModel, engineVM: SleepEngineViewModel, store: Store,
                     justFinishedAt: Date? = nil, now: Date = .now) -> SleepPageModel {
        resolve(
            status: sleepVM.status, sse: store.sleepEvent, queued: sleepVM.queuedEpisodes,
            schedule: sleepVM.schedule,
            enginePreview: SleepEnginePreviewSource.current(chooser: engineVM.response, page: sleepVM.enginePreview),
            history: sleepVM.history,
            storeStatus: store.status.value,
            queueLoad: StudyListCard.loadState(status: store.status.value,
                                               isLoading: store.status.isEmpty && store.status.isRefreshing,
                                               error: store.domainErrors[.status]),
            justFinishedAt: justFinishedAt, intakeInFlight: store.intakeInFlight,
            paused: sleepVM.pausedRun, batchSize: sleepVM.batchSize, pausing: sleepVM.isCancelling, now: now)
    }
}

/// Tonight: what waits and the one way to read it now. Idle, the room's sentence ("4 to read.") over the run bar (the
/// engine, the schedule with its lamp switch, Options and Read now); while a read runs, the run's one object (its word,
/// its count, one bar) over the same bar, whose primary is then Pause. The Sleep page's own column, without the room.
struct HomeTonight: View {
    @Environment(SleepViewModel.self) private var sleepVM
    @Environment(SleepEngineViewModel.self) private var engineVM
    @Environment(Store.self) private var store
    @Environment(AppRouter.self) private var router: AppRouter?
    @Binding var selectedTab: AppTab
    @State private var room = RoomModel()

    var body: some View {
        let page = SleepPageModel.live(sleepVM: sleepVM, engineVM: engineVM, store: store)
        let status = roomSentence(page.roomContext(recentCycleCommit: room.recentCycleCommit))
        // Like Last night: the label row over the Sleep page's column, whose run bar is its own surface (never a card
        // in a card).
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(HomeLayout.labelGap)) {
            HomeSleepLabel(title: Copy.homeTonight, linkTitle: Copy.homeQueue, action: { openDetails(.waiting) })
            SleepRoomColumn(page: page, status: status, answers: [], room: room,
                            perform: { action in
                                switch action {
                                case .retry: Task { await store.refresh([.status]) }
                                case .openDetails(let section): openDetails(section)
                                case .openInbox: selectedTab = .inbox
                                case .openLamp: room.lampPopover = .lamp
                                case .whatChanged: openDetails(.pastNights)
                                }
                            },
                            onSelectEntity: { router?.routeToEntity($0) },
                            openDetails: openDetails, leading: true, textInset: RunCardView.padding)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .task { await engineVM.load() }
    }

    private func openDetails(_ section: DetailsSection) {
        if let router { router.routeToSleepDetails(section) } else { selectedTab = .sleep }
    }
}

/// Last night: the newest read as the Past sleeps card it is on All nights, closed — when, who started it, one summary
/// line, its sources' marks and the pages it changed as chips. A click opens that card on All nights.
struct HomeLastNight: View {
    @Environment(SleepViewModel.self) private var sleepVM
    @Environment(AppRouter.self) private var router: AppRouter?
    @Binding var selectedTab: AppTab
    let openPage: (String) -> Void

    /// D1 review (2026-12-03): "Last night" only when the read was overnight — from 6 PM the day before to 10 AM today
    /// — and "Last read" otherwise, so the label is always true of the card under it.
    static func label(ranAt: String?, now: Date = .now, calendar: Calendar = .autoupdatingCurrent) -> String {
        guard let date = ranAt.flatMap({ InboxAge.date($0) }) else { return Copy.homeLastReadLabel }
        let today = calendar.startOfDay(for: now)
        guard let from = calendar.date(byAdding: .hour, value: -6, to: today),
              let until = calendar.date(byAdding: .hour, value: 10, to: today) else { return Copy.homeLastReadLabel }
        return date >= from && date < until && now >= date ? Copy.homeLastNight : Copy.homeLastReadLabel
    }

    /// The newest run's card, if a read ever ran (decay and inbox commits are never a card).
    static func newest(_ history: [SleepHistoryEntry]) -> RunCardModel? { RunCardModel.cards(history).first }

    var body: some View {
        if let card = Self.newest(sleepVM.history) {
            // The card is its own surface (the run card's chrome), so the block is its label row over it, never a card
            // in a card.
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(HomeLayout.labelGap)) {
                HomeSleepLabel(title: Self.label(ranAt: sleepVM.history.first { $0.kind == "sleep" }?.date),
                               linkTitle: Copy.homeAllNights, action: openAllNights)
                RunCardView(card: card, isOpen: false, items: sleepVM.consolidated[card.key],
                            itemsFailed: sleepVM.consolidatedFailed.contains(card.key),
                            runDetail: nil, cycleDetail: nil, showsUsage: false,
                            onToggle: openAllNights, onSelectEntity: openPage,
                            onAppear: {
                                if sleepVM.consolidated[card.key] == nil {
                                    Task { await sleepVM.loadConsolidated(card.key) }
                                }
                            })
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func openAllNights() {
        if let router { router.routeToSleepDetails(.pastNights) } else { selectedTab = .sleep }
    }
}

/// The two Sleep blocks' label row: the section label and its one link at the right, inset like Home's block labels.
private struct HomeSleepLabel: View {
    let title: String
    let linkTitle: String
    let action: () -> Void

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            SectionLabel(title)
            Spacer(minLength: CicadaTheme.spacingSM)
            InlineLink(title: linkTitle, action: action)
        }
        .padding(.horizontal, CicadaTheme.scaled(10))
    }
}
