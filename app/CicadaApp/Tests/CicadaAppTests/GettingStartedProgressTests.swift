import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Track I part b (design §4.2, R-IB18–R-IB20) — the card as pure functions.
final class GettingStartedProgressTests: XCTestCase {
    private let en = Locale(identifier: "en_US")

    private func item(_ id: FoundItemID, _ readiness: FoundItem.Readiness, group: FoundGroup = .agents) -> FoundItem {
        FoundItem(id: id, group: group, title: id.key, isPresent: true, content: .ownIntentionalAct,
                  readiness: readiness, opensAnotherApp: false)
    }

    private func inputs(_ enabled: [FoundItemID], items: [FoundItem] = [], runner: [FoundItemID: FoundRowState] = [:],
                        browserOn: Set<String> = [], settled: Set<FoundItemID> = []) -> GettingStartedInputs {
        GettingStartedInputs(record: GettingStartedRecord(enabled: enabled, settled: settled), items: items,
                             runnerRows: runner, browserOn: browserOn, wiringLoaded: true)
    }

    func testAfterARelaunchRowsComeFromTheMachineNotFromMemory() {
        let rows = GettingStartedProgress.rows(inputs(
            [.agent("claude-code"), .agent("codex"), .browser("chrome-bookmarks"), .browser("safari-bookmarks")],
            items: [item(.agent("claude-code"), .alreadyOn), item(.agent("codex"), .ready),
                    item(.browser("chrome-bookmarks"), .ready, group: .browsers),
                    item(.browser("safari-bookmarks"), .needsPermission, group: .browsers)],
            browserOn: ["chrome-bookmarks"]))
        XCTAssertEqual(rows.map(\.state), [.on, .off, .on, .needsAction(Copy.foundAllow)])
    }

    func testARunningRowOutranksWhatTheProbeLastSaid() {
        let rows = GettingStartedProgress.rows(inputs([.agent("codex")], items: [item(.agent("codex"), .alreadyOn)],
                                                      runner: [.agent("codex"): .working(Copy.foundConnecting)]))
        XCTAssertEqual(rows.first?.state, .working(Copy.foundConnecting))
    }

    func testClaudeDesktopFinishesInSettingsAndCursorOnceSettled() {
        let rows = GettingStartedProgress.rows(inputs([.agent("claude-desktop"), .agent("cursor")],
                                                      items: [item(.agent("claude-desktop"), .ready)],
                                                      settled: [.agent("cursor")]))
        XCTAssertEqual(rows[0].state, .needsAction(Copy.foundClaudeDesktopDetail))
        XCTAssertEqual(rows[0].settingsLink, .page(.agents))
        XCTAssertEqual(rows[1].state, .on, "Cursor owns its config; the opened confirm is all Cicada can know")
    }

    func testADismissedRowIsSettledEvenOverAFailureThisSession() {
        let rows = GettingStartedProgress.rows(inputs([.agent("codex")], items: [item(.agent("codex"), .ready)],
                                                      runner: [.agent("codex"): .failed("x")],
                                                      settled: [.agent("codex")]))
        XCTAssertEqual(rows.first?.state, .on, "✕ settles any row (R-IB18)")
    }

    func testADroppedExportThisSessionIsARowAfterTheEnabledOnes() {
        let rows = GettingStartedProgress.rows(inputs([.agent("codex")], items: [item(.agent("codex"), .alreadyOn)],
                                                      runner: [.dropped("d1"): .on]))
        XCTAssertEqual(rows.map(\.id), [.agent("codex"), .dropped("d1")])
    }

    func testAlsoFoundIsWhatIsHereButNotYetOn() {
        let found = GettingStartedProgress.alsoFound(inputs([.agent("codex")],
            items: [item(.agent("codex"), .ready), item(.agent("claude-code"), .alreadyOn),
                    item(.browser("chrome-bookmarks"), .ready, group: .browsers)]))
        XCTAssertEqual(found.map(\.id), [.browser("chrome-bookmarks")])
    }

    func testDoneNeedsEveryRowOnTheFirstReadAndTheScheduleAnswer() {
        let on = [GettingStartedRow(id: .agent("codex"), title: "Codex", detail: "", state: .on)]
        let off = [GettingStartedRow(id: .agent("codex"), title: "Codex", detail: "", state: .off)]
        XCTAssertTrue(GettingStartedProgress.isDone(rows: on, hasRunBefore: true, scheduleAnswered: true))
        XCTAssertFalse(GettingStartedProgress.isDone(rows: off, hasRunBefore: true, scheduleAnswered: true))
        XCTAssertFalse(GettingStartedProgress.isDone(rows: on, hasRunBefore: false, scheduleAnswered: true))
        XCTAssertFalse(GettingStartedProgress.isDone(rows: on, hasRunBefore: true, scheduleAnswered: false))
    }

    /// I-b final review, finding 4 — *Show setup checklist* records no rows; on
    /// an established bank that must list Also found, not declare itself done.
    func testAnEmptyChecklistIsNotDoneWhileSomethingIsStillOffered() {
        XCTAssertFalse(GettingStartedProgress.isDone(rows: [], hasRunBefore: true, scheduleAnswered: true,
                                                     alsoFoundIsEmpty: false))
        XCTAssertTrue(GettingStartedProgress.isDone(rows: [], hasRunBefore: true, scheduleAnswered: true,
                                                    alsoFoundIsEmpty: true, inventoryLoaded: true),
                      "nothing offered and nothing ticked: set up")
        let on = [GettingStartedRow(id: .agent("codex"), title: "Codex", detail: "", state: .on)]
        XCTAssertTrue(GettingStartedProgress.isDone(rows: on, hasRunBefore: true, scheduleAnswered: true,
                                                    alsoFoundIsEmpty: false),
                      "a checklist someone saw through is done; an untouched offer does not hold it open")
    }

    /// I-b final re-review, finding 4 — the inventory is app-level and empty
    /// until its first scan, so on the card's first render after *Show setup
    /// checklist* an empty Also found means "not asked yet", not "nothing here".
    /// Deciding done then persisted the hide before the scan could answer.
    func testAnEmptyChecklistWaitsForTheInventoryToAnswer() {
        XCTAssertFalse(GettingStartedProgress.isDone(rows: [], hasRunBefore: true, scheduleAnswered: true,
                                                     alsoFoundIsEmpty: true, inventoryLoaded: false),
                       "an inventory that has not answered is never an empty one")
        XCTAssertFalse(GettingStartedProgress.isDone(rows: [], hasRunBefore: true, scheduleAnswered: true),
                       "the default is not loaded — unknown is never empty")
        XCTAssertTrue(GettingStartedProgress.isDone(rows: [], hasRunBefore: true, scheduleAnswered: true,
                                                    alsoFoundIsEmpty: true, inventoryLoaded: true),
                      "once loaded with nothing also found: set up")
        let on = [GettingStartedRow(id: .agent("codex"), title: "Codex", detail: "", state: .on)]
        XCTAssertTrue(GettingStartedProgress.isDone(rows: on, hasRunBefore: true, scheduleAnswered: true,
                                                    inventoryLoaded: false),
                      "recorded rows are the machine's answer already; the scan does not gate them")
    }

    func testTheCardShowsOnlyForARecordedUnhiddenBank() {
        XCTAssertFalse(GettingStartedProgress.visible(record: nil))
        XCTAssertTrue(GettingStartedProgress.visible(record: GettingStartedRecord()))
        XCTAssertFalse(GettingStartedProgress.visible(record: GettingStartedRecord(hidden: true)))
    }

    // MARK: The first read (design §4.2's table)

    private func read(_ edit: (inout FirstReadInputs) -> Void) -> FirstReadStep {
        var i = FirstReadInputs()
        edit(&i)
        return FirstReadStep.of(i)
    }

    func testTheFirstReadTable() {
        XCTAssertEqual(read { $0.unprocessed = 0 }, .nothingYet)
        XCTAssertEqual(read { $0.unprocessed = nil }, .nothingYet, "unknown is never a number")
        XCTAssertEqual(read { $0.unprocessed = 61 }, .waiting(61))
        XCTAssertEqual(read { $0.running = true; $0.stage = 0; $0.read = 12; $0.total = 61 },
                       .running(read: 12, total: 61, stage: 1), "R-Z14: the wire counts completed stages")
        XCTAssertEqual(read { $0.hasRunBefore = true; $0.pages = 146; $0.unprocessed = 0 }, .finished(pages: 146))
        XCTAssertEqual(read { $0.hasRunBefore = true; $0.episodesTotal = 50; $0.episodesQueued = 379; $0.unprocessed = 329 },
                       .capped(read: 50, left: 329))
        XCTAssertEqual(read { $0.error = "No engine could run. Add a key." }, .failed)
    }

    func testEveryStepHasItsTextTwinAndNeverAGuess() {
        XCTAssertEqual(FirstReadStep.running(read: 0, total: 0, stage: 2).line(locale: en), Copy.gsReading,
                       "past Stage 1 there is no per-item count — never 'Read 0 of 0'")
        XCTAssertEqual(FirstReadStep.running(read: 12, total: 1_061, stage: 1).line(locale: en), "Reading · Read 12 of 1,061")
        XCTAssertEqual(FirstReadStep.waiting(61).line(locale: en), "61 waiting to be read.")
        XCTAssertEqual(FirstReadStep.finished(pages: 146).line(locale: en), "Your memory has 146 pages now.")
        XCTAssertEqual(FirstReadStep.finished(pages: nil).line(locale: en), Copy.gsFinishedNoCount)
        // G246: the saved items kept in lists are said once, from the graph's bubbles.
        XCTAssertEqual(FirstReadStep.finished(pages: 9_500, inLists: SavedInLists(items: 4_700, lists: 77)).line(locale: en),
                       "Your memory has 9,500 pages now, 4,700 saved in 77 lists.")
        XCTAssertEqual(Copy.gsFinished(pages: 20, inLists: SavedInLists(items: 6, lists: 1), locale: en),
                       "Your memory has 20 pages now, 6 saved in 1 list.")
        let bubbles = [GraphBubble(id: "a", key: "a", name: "A", members: ["x", "y", "gone"]),
                       GraphBubble(id: "b", key: "b", name: "B", members: ["y", "z"]),
                       GraphBubble(id: "c", key: "c", name: "C", members: ["gone"])]
        XCTAssertEqual(SavedInLists.of(counted: ["x", "y", "z", "p"], bubbles: bubbles), SavedInLists(items: 3, lists: 2),
                       "a page in two lists counts once; a list with no counted page is no list")
        XCTAssertNil(SavedInLists.of(counted: ["p"], bubbles: bubbles))
        XCTAssertEqual(FirstReadStep.capped(read: 50, left: 329).line(locale: en), "Read 50 this round. 329 still waiting.")
    }

    func testFirstReadFailureKeepsRawDiagnosisInSleepDetails() {
        for diagnosis in ["EngineFailed: `codex exec` failed: your prompt was flagged",
                          "EngineUnavailable: authentication failed", "ValueError: bad config"] {
            let step = read { $0.error = diagnosis }
            XCTAssertEqual(step.line(locale: en),
                           "Reading stopped. See what needs a fix in Past sleeps, then try again.")
            XCTAssertFalse(step.line(locale: en).contains(diagnosis))
            XCTAssertEqual(step.action, .seeDetails)
        }
    }

    func testTheWormAndTheOneActionFollowTheStep() {
        XCTAssertEqual(FirstReadStep.waiting(3).worm, .reading)
        XCTAssertEqual(FirstReadStep.running(read: 1, total: 3, stage: 2).worm, .sleeping(stage: 2))
        XCTAssertEqual(FirstReadStep.failed.worm, .error)
        XCTAssertEqual(FirstReadStep.waiting(3).action, .readNow)
        XCTAssertEqual(FirstReadStep.running(read: 1, total: 3, stage: 1).action, .watchSleep)
        XCTAssertEqual(FirstReadStep.finished(pages: 2).action, .openGraph)
        XCTAssertEqual(FirstReadStep.capped(read: 50, left: 9).action, .keepReading)
        XCTAssertNil(FirstReadStep.nothingYet.action)
    }

    // MARK: The schedule question (R-IB20)

    func testOnlyAPersonStillOnManualIsAsked() {
        XCTAssertTrue(ScheduleChoice.asks(ScheduleConfig(mode: "manual", hour: 3, minute: 0)))
        for mode in ["daily", "interval", "after_import"] {
            XCTAssertFalse(ScheduleChoice.asks(ScheduleConfig(mode: mode, hour: 3, minute: 0)),
                           "\(mode) was set in Settings — an answer, never downgraded (Track P R4)")
        }
    }

    func testEachAnswerWritesOnlyWhatItSays() {
        let current = ScheduleConfig(mode: "manual", hour: 9, minute: 15, intervalHours: 4)
        let nightly = ScheduleChoice.config(for: .daily, current: current)
        XCTAssertEqual([nightly.mode, "\(nightly.hour):\(nightly.minute)"], ["daily", "3:0"])
        XCTAssertEqual(ScheduleChoice.config(for: .afterImport, current: current).mode, "after_import")
        XCTAssertEqual(ScheduleChoice.config(for: .manual, current: current), current)
    }

    /// Round 4 (decision 3) — a browser row says when it last synced; an agent row keeps its own words.
    func testABrowserRowSaysItsLastSyncAndAnAgentRowKeepsItsWords() {
        let synced = SourceChannel(id: "chrome-bookmarks", label: "Chrome bookmarks", connected: true, count: 2104,
                                   lastSync: "2026-09-24T21:38:00Z", countNoun: "bookmark", actions: ["sync"])
        let chrome = GettingStartedRow(id: .browser("chrome-bookmarks"), title: "Chrome", detail: "Bookmarks you save",
                                       state: .on)
        let model = GettingStartedSourceRows.model(chrome, origin: "chrome-bookmark", channel: synced, watch: .watching,
                                                   run: nil)
        XCTAssertEqual(model.status, .synced(ISO8601DateFormatter().date(from: "2026-09-24T21:38:00Z")!))
        XCTAssertEqual(model.line, SourceRowText.countLine(synced))
        let codex = GettingStartedRow(id: .agent("codex"), title: "Codex", detail: "Connected", state: .on)
        let agent = GettingStartedSourceRows.model(codex, origin: "codex", channel: nil, watch: nil, run: nil)
        XCTAssertEqual(agent.status, .idle)
        XCTAssertEqual(agent.line, "Connected")
        let failed = GettingStartedRow(id: .browser("safari-bookmarks"), title: "Safari", detail: "", state: .failed("No luck"))
        XCTAssertEqual(GettingStartedSourceRows.model(failed, origin: "safari-bookmark", channel: nil, watch: nil, run: nil).status,
                       .problem("No luck"))
        let connecting = GettingStartedRow(id: .agent("codex"), title: "Codex", detail: "", state: .working("Connecting Codex…"))
        let wiring = GettingStartedSourceRows.model(connecting, origin: "codex", channel: nil, watch: nil, run: nil)
        XCTAssertEqual(wiring.status, .idle, "connecting an agent is never 'Syncing now'")
        XCTAssertEqual(wiring.line, "Connecting Codex…")
    }

    /// R-OB9 — an app source reads its real state: on, off, or (unregistered) finish in Integrations.
    func testAnAppRowIsOnOffOrFinishInIntegrations() {
        var i = GettingStartedInputs(record: GettingStartedRecord(enabled: [.app("calendar-local"), .app("notes"),
                                                                            .app("pinterest")]))
        i.appsOn = ["calendar-local"]
        i.appsKnown = ["calendar-local", "notes"]
        let rows = GettingStartedProgress.rows(i)
        XCTAssertEqual(rows.map(\.state), [.on, .off, .needsAction(Copy.gsFinishInIntegrations)])
        XCTAssertEqual(rows.map(\.title), ["Calendar", "Apple Notes", "app:pinterest"])
    }

    func testAnAppRowShowsItsLastSyncAndADropItsImportTime() {
        XCTAssertEqual(GettingStartedSourceRows.channelId(.app("calendar-local")), "calendar-local")
        XCTAssertEqual(GettingStartedSourceRows.runKey(.dropped("d1")), IntakeRouter.runKey("d1"))
        let at = Date(timeIntervalSince1970: 1_790_000_000)
        let row = GettingStartedRow(id: .dropped("d1"), title: "Claude history", detail: "", state: .on)
        XCTAssertEqual(GettingStartedSourceRows.model(row, origin: "claude-export", channel: nil, watch: nil, run: nil,
                                                      finishedAt: at).status, .imported(at),
                       "an import is not a sync (R-SR12)")
    }
}
