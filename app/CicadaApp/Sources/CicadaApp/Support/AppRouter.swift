import AppKit
import Foundation
import SwiftUI
import CicadaUI

/// G126 R9 — the import hand-off (the Feed's, until it folded into Sleep). CLAUDE.md's Companion App section confirms
/// "The app has no NotificationCenter-based cross-window messaging today";
/// this is a small `@Observable` class injected via `.environment`, matching
/// how every other cross-view-model coordination in this app already works
/// (thin observed classes, not notifications), so an Integrations row's
/// "Import →" can switch the page to Sleep AND stage that tile for the
/// `+` sheet without either view knowing about the other directly.
///
/// Settings is a panel in the main window now (DR-33); the hand-offs remain
/// because a panel page still routes to a page, and every hand-off closes the
/// panel (R-DS24).
@Observable
@MainActor
final class AppRouter {
    var pendingTab: AppTab?
    /// Set with `pendingTab` when a key asked for the switch, so it lands in one frame (DR-60).
    var pendingTabByKey = false
    /// G117 — Settings → General's "Run setup again" hand-off. The panel's
    /// pages cannot flip `showFirstRun` on `ContentView` themselves (same
    /// reason `pendingTab` exists for G126 R9's import hand-off), so they stage a
    /// flag here and `ContentView` is the one that actually presents the
    /// Welcome.
    var pendingFirstRun = false
    /// Track Z §7.1 — a Sleep spine's "Open in Sources ›". The source id rides
    /// with the tab switch, like the import hand-off, and `SourcesPageView`
    /// consumes it once it is on screen.
    var pendingSourceDetail: String?

    /// Sources v3 (owner 2026-10-19: "Clicking again on Sources takes me back to the main Sources page") — a rail cell
    /// clicked while its page already shows, counted per page so the page can return to its root like a tab bar does.
    /// A page that has no root to return to ignores it.
    private(set) var reselectCounts: [AppTab: Int] = [:]
    /// Whether the last reselect came from the ⌘ shortcut — a keyboard action never animates (DR-60).
    private(set) var lastReselectByKey = false

    func reselect(_ tab: AppTab, byKey: Bool = false) {
        lastReselectByKey = byKey
        reselectCounts[tab, default: 0] += 1
    }

    func reselections(of tab: AppTab) -> Int { reselectCounts[tab] ?? 0 }

    /// Say it once (owner 2026-10-19: "For every page in the app, if I press the button in the side panel again, it
    /// should take me to the main page of that page") — the one way a page applies its return to the root: instant
    /// for the ⌘ shortcut (DR-60), on the columns' curve for a click (DR-61). Every page calls it from
    /// `onRailReselect`, so no page decides the motion on its own.
    func popToRoot(reduceMotion: Bool, _ change: () -> Void) {
        if let motion = Self.rootMotion(byKey: lastReselectByKey, reduceMotion: reduceMotion) {
            withAnimation(motion, change)
        } else {
            Instant.run(change)
        }
    }

    /// The motion a return to the root takes: none for the ⌘ key (DR-60), the columns' curve for a click (DR-61).
    static func rootMotion(byKey: Bool, reduceMotion: Bool) -> Animation? {
        byKey ? nil : CicadaMotion.columns(reduceMotion: reduceMotion)
    }

    /// A hand-off naming a tile (Settings' old Integrations rows, a walkthrough) opens that tile's source page on the
    /// Sources page (G245, ruling 78: nothing is "added" any more — every source is on the page). A tile no source owns
    /// opens the page itself.
    func routeToAddSource(_ tile: AddSourceTile) {
        let entries = SourceCatalog.entries(browsers: [], wisprPresent: false, hexPresent: false, overview: [])
        closeSettings()
        pendingTab = .sources
        pendingCatalogEntry = SourceCatalog.entry(for: tile, in: entries)?.id
        activateMainWindow()
    }

    /// G217 — the one catalogue of ways in is the Sources page (ruling 36 D6).
    func routeToSources() {
        closeSettings()
        pendingTab = .sources
        activateMainWindow()
    }

    /// G217 — where a chat export and an agent's conversations live: the Agents sidebar page.
    func routeToAgents() {
        routeToPage(.agents)
    }

    /// The connected apps on the Agents page (owner 2026-12-21): the group, or one provider's row, whose Connect sheet
    /// opens unless it is connected already. The page consumes it once it is on screen.
    var pendingConnectedApps: SettingsRowID?

    @discardableResult
    func routeToConnectedApps(_ row: SettingsRowID = .fromAnywhere) -> Bool {
        closeSettings()
        pendingTab = .agents
        pendingConnectedApps = row
        return activateMainWindow()
    }

    /// Read-then-clear, `consumeSourceDetail`'s reason.
    @discardableResult
    func consumeConnectedApps() -> SettingsRowID? {
        defer { pendingConnectedApps = nil }
        return pendingConnectedApps
    }

    /// Sets both fields together, for the same reason `routeToAddSource`
    /// does: a staged source with no tab switch would never be consumed.
    func routeToSourceDetail(_ sourceID: String) {
        closeSettings()
        pendingTab = .sources
        pendingSourceDetail = sourceID
        activateMainWindow()
    }

    /// R-DL16 — a saved item opened from the palette or a source's page lands in Sleep › Saved's detail column (DR-30's
    /// landing rule), by media entity id — the key both of them hold.
    var pendingSavedItem: String?

    func routeToSavedItem(_ mediaEntityId: String) {
        closeSettings()
        pendingTab = .sleep
        pendingSavedItem = mediaEntityId
        activateMainWindow()
    }

    /// G191 v3 — a row of the menu bar's bookmark history: the app comes forward on that bookmark's page in Sleep ›
    /// Saved's detail column, opening the window when it was closed (the Store is warm either way).
    func routeToBookmark(_ mediaEntityId: String) {
        closeSettings()
        pendingTab = .sleep
        pendingSavedItem = mediaEntityId
        showMainWindow()
    }

    @discardableResult
    func consumeSavedItem() -> String? {
        defer { pendingSavedItem = nil }
        return pendingSavedItem
    }

    /// G162 — anything that asks for the video picker: Sleep's Videos tab, with the picker open. `true` stages the
    /// picker; the Sleep page consumes it once it is on screen, like `pendingSavedItem`.
    var pendingVideoChooser = false

    func routeToVideos(choose: Bool) {
        closeSettings()
        pendingTab = .sleep
        pendingVideoChooser = choose
        activateMainWindow()
    }

    /// True once per hand-off.
    func consumeVideoChooser() -> Bool {
        defer { pendingVideoChooser = false }
        return pendingVideoChooser
    }

    /// R-DL15 — a saved item's "About" name opens that page's card in Clusters; the tab and the entity move together,
    /// for `routeToAddSource`'s reason.
    func routeToClustersEntity(_ id: String) {
        closeSettings()
        pendingTab = .clusters
        pendingClustersEntity = id
        activateMainWindow()
    }

    /// G235 — a run's line about what may be sensitive opens the one review.
    func routeToInbox() {
        closeSettings()
        pendingTab = .inbox
        activateMainWindow()
    }

    /// Sleep page v5 — every door but the Sleep page lands here while a run is paused (`SleepViewModel.onPausedDoor`):
    /// the page holds the reason for the pause and the one Continue.
    func routeToSleep() {
        closeSettings()
        pendingTab = .sleep
        activateMainWindow()
    }

    /// Home's first-read failure opens the diagnosis instead of promising a retry.
    var pendingSleepDetails: DetailsSection?

    func routeToSleepDetails(_ section: DetailsSection) {
        pendingSleepDetails = section
        routeToSleep()
    }

    func consumeSleepDetails() -> DetailsSection? {
        defer { pendingSleepDetails = nil }
        return pendingSleepDetails
    }

    /// G141 PJ-5 (R-PP24) — a project opened from elsewhere (a ⌘K entity row) lands in the Projects page's detail
    /// column; the tab and the id move together, `routeToSavedItem`'s reason.
    var pendingProject: String?

    func routeToProject(_ id: String) {
        // Owner 2026-10-26 — while the Projects page is hidden, a project opens as the page it is (`PageSwitches`).
        guard PageSwitches.projectsPage else { routeToEntity(id); return }
        closeSettings()
        pendingTab = .projects
        pendingProject = id
        activateMainWindow()
    }

    /// Where skills are managed: Clusters' Skills tab (owner 2026-12-14: no Skills page; skills are pages like any
    /// other type). Installing, updating and sharing hand off here.
    func routeToSkills() {
        closeSettings()
        pendingClustersType = .skill
        pendingTab = .clusters
        activateMainWindow()
    }

    /// Read-then-clear, like `consumeClustersEntity`: Clusters opens on this type's tab.
    var pendingClustersType: EntityType?

    func consumeClustersType() -> EntityType? {
        defer { pendingClustersType = nil }
        return pendingClustersType
    }

    /// Read-then-clear, for the double-firing reason (`onAppear` and `onChange` can both see it).
    @discardableResult
    func consumeProject() -> String? {
        defer { pendingProject = nil }
        return pendingProject
    }

    /// G150 (R-B25) — a backlog item opened from ⌘K: Projects, its project open, the item in the third column. The
    /// item is set before the project, so the page's `pendingProject` observer finds both.
    var pendingBacklogItem: String?

    func routeToBacklogItem(project: String, item: String) {
        // The item's column lives on the Projects page; hidden, the project's own page opens instead.
        if PageSwitches.projectsPage { pendingBacklogItem = item }
        routeToProject(project)
    }

    /// Read-then-clear, `consumeProject`'s reason.
    @discardableResult
    func consumeBacklogItem() -> String? {
        defer { pendingBacklogItem = nil }
        return pendingBacklogItem
    }

    /// R-PP18 — a quiet thread's "How did it go? ›" opens its follow-up's card in the Inbox; the Inbox owns answering
    /// and its Undo (DR-42). The tab and the item move together.
    func routeToInboxItem(_ id: String) {
        closeSettings()
        pendingTab = .inbox
        pendingInboxItem = id
        activateMainWindow()
    }

    /// Track P R7 — every hand-off to a page goes through the router, so no
    /// view can stage a flag and forget to bring the window forward. Staging
    /// alone left the person looking at another window while the tab switched
    /// on one behind it, and the button read as broken.
    ///
    /// Returns whether a main window was found: ⌘, (R-DS23) opens one when
    /// the app is living in the menu bar with none open.
    @discardableResult
    func activateMainWindow() -> Bool {
        // `AppRouterTests.testRouteToAddSourceStagesTileAndTab` and
        // `testConsumeClearsAfterOneRead` already call
        // `routeToAddSource`, which now reaches this method — and
        // `NSApplication.shared` INSTANTIATES NSApp on first touch, which a
        // headless `swift test` process must never be made to do. Reading the
        // `NSApp` global does not create it, so this guard makes the method a
        // no-op in the suite while staying a straight-line call in the app,
        // where the launch path has already brought NSApp up.
        guard let app = NSApp else { return false }
        app.activate(ignoringOtherApps: true)
        let target = app.windows.first {
            Self.isMainWindow(identifier: $0.identifier?.rawValue, title: $0.title,
                              canBecomeKey: $0.canBecomeKey, isPanel: $0 is NSPanel)
        }
        if let target { AppScreen.makeKeyAndOrderFront(target) }
        return target != nil
    }

    /// SwiftUI's own `openWindow(id: CicadaApp.mainWindowID)`, handed over by `ShellCommands` — the one SwiftUI
    /// context that exists with no window open (R-DS23 already opens the window from there for ⌘,).
    @ObservationIgnored private var openMainWindowAction: (@MainActor () -> Void)?

    func adoptOpenMainWindow(_ action: @escaping @MainActor () -> Void) { openMainWindowAction = action }

    /// R-OB18 — the menu bar's Open Cicada, a Dock open and a reminder tap: the window forward, or a new one when a
    /// quiet login start (or the person) closed it. Marks the person's ask first, so a login record that lands late
    /// never closes the window they just asked for.
    /// `nil` means `LaunchState.shared`, resolved inside: a `.shared` default argument is evaluated in a
    /// nonisolated context, which Swift 6 refuses for a main-actor static.
    func showMainWindow(launch: LaunchState? = nil) {
        (launch ?? .shared).userAskedForWindow()
        if !activateMainWindow() { openMainWindowAction?() }
    }

    /// Pure so it can be tested — an `NSWindow` cannot be stood up in the
    /// XCTest target. SwiftUI stamped its old Settings scene's window with the
    /// `com_apple_SwiftUI_Settings_window` identifier and the localised title
    /// "Settings"; both are still refused because neither was contractual and
    /// the check costs nothing.
    ///
    /// No Settings window exists since DR-33. A menu-bar popover's window is an
    /// `NSPanel` that can linger in `NSApp.windows`, and it must never pass for
    /// the main window, or ⌘, would "find" it instead of reopening the window
    /// (R-DS23).
    static func isMainWindow(identifier: String?, title: String, canBecomeKey: Bool, isPanel: Bool = false) -> Bool {
        guard canBecomeKey, !isPanel else { return false }
        if (identifier ?? "").localizedCaseInsensitiveContains("settings") { return false }
        if title.localizedCaseInsensitiveCompare("settings") == .orderedSame { return false }
        return true
    }

    /// G117's "Run setup again" hand-off, paired with its activation for the
    /// same reason `routeToAddSource` is: `ContentView` presents the sheet
    /// on the MAIN window, so staging the flag from Settings without ordering
    /// that window front shows the sheet behind the window you are looking at.
    func requestFirstRun() {
        closeSettings()
        pendingFirstRun = true
        activateMainWindow()
    }

    // MARK: Ruling 98 — Delete, wherever a conversation shows

    /// The Delete confirm `ContentView` presents (one sheet for every place a conversation shows: a page's sources, a
    /// fact's citation, a search result, Chats, Sleep's waiting cards). Set by `requestDelete`.
    var deleteRequest: ConversationDeleteRequest?
    /// Counts the Deletes that went through, so a page showing what the conversation taught reads itself again.
    private(set) var deletedSerial = 0

    func requestDelete(_ request: ConversationDeleteRequest) {
        var request = request
        let inner = request.done
        request.done = { [weak self] in
            inner()
            self?.deletedSerial &+= 1
        }
        deleteRequest = request
    }

    // MARK: DR-33 — the Settings panel (R-DS21 … R-DS24)

    /// Whether the panel covers the main window. `ContentView` draws it; the shell goes inert
    /// under it (R-DS21).
    var settingsOpen = false
    /// A section (and row) to land on, carried by a nonce so the same link twice re-lands.
    var pendingSettings: SettingsRequest?

    /// The ONE door into Settings (R-DS22): `SettingsSectionLink`, the rail's gear and ⌘, all
    /// call this. Returns whether a main window was found to show it in — ⌘, opens one when not.
    @discardableResult
    func openSettings(_ section: SettingsSection? = nil, row: SettingsRowID? = nil) -> Bool {
        // Connected apps left Settings → Devices for the Agents page (owner 2026-12-21): every older link lands there.
        if let row, row.isConnectedApps { return routeToConnectedApps(row) }
        pendingSettings = SettingsRequest(section: section, row: row)
        settingsOpen = true
        return activateMainWindow()
    }

    /// The menu bar's *Settings…* (owner 2026-12-04): the panel, in a window opened first when none is (the app living
    /// in the menu bar), as ⌘, does from the app menu.
    func showSettings(_ section: SettingsSection? = nil, row: SettingsRowID? = nil) {
        if !openSettings(section, row: row) { showMainWindow() }
    }

    /// D6 — a retired Settings page's new home: a row in the panel, or the sidebar page it became (Settings closes).
    func open(_ home: SettingsHome) {
        switch home {
        case let .settings(section, row): openSettings(section, row: row)
        case let .page(tab): routeToPage(tab)
        case .readingInBrowser: routeToReadingInBrowser()
        }
    }

    /// Report a problem… (tester readiness 2026-10-26) — Help menu and Settings → General open the one sheet the main
    /// window presents (`ReportProblemSheet`); with no window open, the window that opens shows it.
    var reportProblemOpen = false

    func openReportProblem() {
        reportProblemOpen = true
    }

    /// ROR-117 — the in-app viewer for an added recording, video or photo, or the list of them (`MediaSheet`): the
    /// find palette's hit and File → Added Files… set it, `ContentView` presents it.
    var mediaRoute: MediaRoute?

    func openMedia(id: String, at: Double?) { mediaRoute = .file(id: id, at: at) }
    func openAddedFiles() { mediaRoute = .list }

    /// The Sources page with its *Reading in your browser* sheet open (Reading the web's switches since D6).
    var pendingReadingSheet = false

    func routeToReadingInBrowser() {
        closeSettings()
        pendingTab = .sources
        pendingReadingSheet = true
        activateMainWindow()
    }

    /// Close Settings and show a sidebar page — Sources, Agents or Skills, where three retired Settings pages went.
    /// The menu bar's way to a page: like `routeToPage`, but it opens the window when it was closed.
    func showPage(_ tab: AppTab) {
        if tab == .skills { pendingClustersType = .skill }   // owner 2026-12-14: Skills is a tab of Clusters now
        closeSettings()
        pendingTab = tab
        showMainWindow()
    }

    func routeToPage(_ tab: AppTab) {
        if tab == .skills { pendingClustersType = .skill }   // owner 2026-12-14: Skills is a tab of Clusters now
        closeSettings()
        pendingTab = tab
        activateMainWindow()
    }

    func closeSettings() {
        settingsOpen = false
        pendingSettings = nil
    }

    /// Read-then-clear, for the double-firing reason `consumeSourceDetail` states.
    @discardableResult
    func consumeSettings() -> SettingsRequest? {
        defer { pendingSettings = nil }
        return pendingSettings
    }

    // MARK: G136 — the find palette's hand-offs

    /// ⌘K (from any window, through `FindCommands`) and every "Search all of
    /// memory for …" row stage a request; `ContentView` opens or closes the
    /// palette (round-3 design §1.4). The request carries a nonce, so two ⌘K
    /// presses are two changes.
    var pendingPalette: PaletteRequest?
    /// A palette inbox row lands on its card, expanded (design §3.3).
    var pendingInboxItem: String?
    /// A palette entity row's ⌥⏎ opens it in Clusters (design §3.3).
    var pendingClustersEntity: String?
    /// Until the Reader lands (R-SU18), a conversation row opens its source's
    /// conversations filtered to its title; `HarnessConversationsView` reads this.
    var pendingConversationQuery: String?

    func requestPalette(prefill: String = "", mode: FindMode = .find) {
        pendingPalette = PaletteRequest(prefill: prefill, mode: mode)
        activateMainWindow()
    }

    @discardableResult
    func consumePalette() -> PaletteRequest? {
        defer { pendingPalette = nil }
        return pendingPalette
    }

    @discardableResult
    func consumeInboxItem() -> String? {
        defer { pendingInboxItem = nil }
        return pendingInboxItem
    }

    @discardableResult
    func consumeClustersEntity() -> String? {
        defer { pendingClustersEntity = nil }
        return pendingClustersEntity
    }

    @discardableResult
    func consumeConversationQuery() -> String? {
        defer { pendingConversationQuery = nil }
        return pendingConversationQuery
    }

    /// G139 — Settings → You → "Show on graph". Stages the entity with the
    /// tab switch, like the import hand-off; `ContentView` reveals it (G123).
    var pendingRevealEntity: String?

    func routeToEntity(_ id: String) {
        closeSettings()
        pendingTab = .graph
        pendingRevealEntity = id
        activateMainWindow()
    }

    /// Read-then-clear, for the reason `consumeSourceDetail` is.
    @discardableResult
    func consumeRevealEntity() -> String? {
        defer { pendingRevealEntity = nil }
        return pendingRevealEntity
    }

    /// G231 — the notch's Yes: the Sources page on that source's catalogue entry (`SourceCatalogEntry.id`), where its
    /// own connect control and any permission row live — the same place a click on its row opens. The window comes
    /// forward, opening one when the app lives in the menu bar with none.
    var pendingCatalogEntry: String?

    func routeToCatalogEntry(_ entryId: String) {
        closeSettings()
        pendingTab = .sources
        pendingCatalogEntry = entryId
        showMainWindow()
    }

    /// G245 (plan 7, critic app2) — a list's first-use acknowledgement asked for by a caller outside the source's page:
    /// the card's Connect, the notch's Yes. The notch's panel never becomes key and cannot hold the sheet, so the page
    /// does: this stages the source's entry (like `routeToCatalogEntry`) and the consent, and the page raises the sheet
    /// and clears it. Nothing is turned on until the sheet's own Turn on.
    var pendingConsent: ReadingConsent?

    func routeToConsent(_ consent: ReadingConsent) {
        closeSettings()
        pendingTab = .sources
        pendingCatalogEntry = consent.entryId
        pendingConsent = consent
        showMainWindow()
    }

    /// Read-then-clear, for the same double-firing reason as `consumeSourceDetail`.
    @discardableResult
    func consumeConsent() -> ReadingConsent? {
        defer { pendingConsent = nil }
        return pendingConsent
    }

    /// Read-then-clear, for the same double-firing reason as `consumeSourceDetail`
    /// (`SourcesPageView.onAppear` and its `onChange` can both see one hand-off).
    @discardableResult
    func consumeSourceDetail() -> String? {
        defer { pendingSourceDetail = nil }
        return pendingSourceDetail
    }
}

/// A request to open Settings, optionally on a section and a row (R-DS22).
struct SettingsRequest: Equatable {
    var section: SettingsSection?
    var row: SettingsRowID?
    var nonce = UUID()
}
