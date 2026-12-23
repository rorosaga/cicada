import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 119: a project's days, its work, and what is new. The strip and the list read one answer.
@MainActor
final class ProjectWorkTests: XCTestCase {
    private let us = Locale(identifier: "en_US")
    private let today = ProjectFixtures.today
    private var calendar: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "UTC")!
        c.firstWeekday = 2
        return c
    }

    private func activity(_ days: [(Int, Int)]) throws -> [ProjectActivityDay] {
        let json = "[" + days.map { #"{"day":"\#(today.adding($0.0))","n":\#($0.1)}"# }.joined(separator: ",") + "]"
        return try JSONDecoder().decode([ProjectActivityDay].self, from: Data(json.utf8))
    }

    private func strip(_ width: CGFloat = 1136, split: CGFloat? = 744, days: [(Int, Int)] = [],
                       goals: [ProjectMilestone] = []) throws -> ProjectDays.Layout {
        ProjectDays.layout(width: width, split: split, side: 15, today: today, days: try activity(days),
                           milestones: goals, calendar: calendar, locale: us)
    }

    private func goal(_ name: String, _ offset: Int, status: String = "planned", done: Int? = nil) -> ProjectMilestone {
        ProjectMilestone(slug: name, name: name, status: status, target: today.adding(offset).description,
                         doneOn: done.map { today.adding($0).description })
    }

    // MARK: Days

    func testTodayStandsWhereTheColumnsMeet() throws {
        for (width, split) in [(1136.0, 744.0), (1296, 904), (860, 468)] as [(CGFloat, CGFloat)] {
            let layout = try strip(width, split: split)
            let now = try XCTUnwrap(layout.squares.first(where: \.isToday))
            XCTAssertLessThanOrEqual(now.x + layout.side, split, "today is still on the left column")
            XCTAssertGreaterThan(now.x + 2 * (layout.side + 9), split, "and the last thing on it")
            XCTAssertEqual(layout.squares.first?.x, 0)
            XCTAssertLessThanOrEqual(try XCTUnwrap(layout.squares.last).x + layout.side, width + 0.5)
        }
    }

    func testEveryDayIsThereOnceWithAGapBeforeEachWeek() throws {
        let squares = try strip().squares
        XCTAssertGreaterThan(squares.count, 40)
        for (a, b) in zip(squares, squares.dropFirst()) {
            XCTAssertEqual(b.day, a.day.adding(1))
            let monday = calendar.component(.weekday, from: b.day.date(in: calendar)) == 2
            XCTAssertEqual(b.x - a.x, monday ? 24 : 19)
        }
    }

    func testOneHugeDayDoesNotTurnTheRestPale() {
        XCTAssertEqual(ProjectDays.busy([]), 4)
        XCTAssertEqual(ProjectDays.busy([1, 1, 2]), 4, "a quiet project's one conversation stays the palest green")
        XCTAssertEqual(ProjectDays.busy([1, 2, 3, 4, 5, 6, 6, 6, 6, 6, 6, 90]), 6)
        XCTAssertEqual([0, 1, 2, 3, 4, 9].map { ProjectDays.level($0, peak: 4) }, [0, 1, 2, 3, 4, 4])
        XCTAssertEqual([1, 6, 12].map { ProjectDays.level($0, peak: 12) }, [1, 2, 4])
    }

    func testADeadlineIsAShapeAndASentenceNotOnlyAColour() throws {
        let layout = try strip(days: [(-1, 3)], goals: [goal("First grasp", 8), goal("Draft", -2), goal("Assembled", -40, status: "done", done: -5),
                                                      goal("Let go", 3, status: "dropped"), goal("Showcase", 90)])
        func square(_ offset: Int) throws -> ProjectDays.Square { try XCTUnwrap(layout.squares.first { $0.day == today.adding(offset) }) }
        XCTAssertEqual(try square(8).mark, .goal)
        XCTAssertEqual(try square(-2).mark, .late)
        XCTAssertEqual(try square(-5).mark, .met, "a reached goal stands on the day it was reached")
        XCTAssertEqual(try square(3).mark, .none)
        XCTAssertEqual(try square(8).spoken, "Oct 1st, First grasp")
        XCTAssertEqual(try square(-1).spoken, "Yesterday, 3 in Work")
        XCTAssertEqual(layout.later, 1)
        XCTAssertTrue(layout.labels.contains { $0.isToday && $0.text == "Today" })
        XCTAssertTrue(layout.labels.contains { $0.text == "Oct" })
    }

    /// The rule of the page: a lit day never opens empty.
    func testEveryLitDayHasRows() throws {
        for id in ["rover-arm-project", "pick-and-place-demo", "garden-sensor-project"] {
            let work = try ProjectFixtures.work(id)
            XCTAssertFalse(work.rows.isEmpty)
            XCTAssertNil(work.nextBefore)
            XCTAssertEqual(Set(work.days.map(\.day)), Set(work.rows.map(\.day)), id)
        }
    }

    // MARK: Work

    /// DR-58: `DayWords` spells every day here; only a person's own quoted sentence keeps its digits.
    func testADayReadsInWordsExceptInsideTheirOwnSentence() {
        let us = Locale(identifier: "en_US")
        func text(_ row: ProjectWorkRow) -> String { ProjectWorkWords.text(row, today: today, locale: us) }
        let year = Calendar(identifier: .gregorian).component(.year, from: Date())
        let told = text(.init(id: "a", day: "2026-09-22", text: "The demo is on \(year)-10-05", app: "telegram"))
        XCTAssertFalse(told.contains("\(year)-10-05"), told)
        XCTAssertTrue(text(.init(id: "a", day: "2026-09-22", text: "The demo is on \(year)-10-05", said: "person")).contains("\(year)-10-05"))
        XCTAssertEqual(ProjectWhen.goalDay(ISODay(year: 2027, month: 1, day: 31), today: today, locale: us), "Jan 31st, 2027")
        XCTAssertEqual(ProjectWhen.goalDay(ISODay(year: 2026, month: 10, day: 5), today: today, locale: us), "Oct 5th")
    }

    func testARowSaysTheAppAndTheOneThingThatTellsItApart() {
        func meta(_ row: ProjectWorkRow) -> String? { ProjectWorkWords.meta(row) }
        XCTAssertEqual(meta(.init(id: "a", day: "2026-09-22", text: "x", app: "claude-code", minutes: 118)), "Claude Code, 2 h")
        XCTAssertEqual(meta(.init(id: "a", day: "2026-09-22", text: "x", app: "claude-code", minutes: 45)), "Claude Code, 45 min")
        XCTAssertEqual(meta(.init(id: "a", day: "2026-09-22", text: "x", app: "claude-code", minutes: 12)), "Claude Code")
        XCTAssertEqual(meta(.init(id: "a", day: "2026-09-22", text: "x", app: "claude-code", conversations: 5, minutes: 300)),
                       "Claude Code, 5 conversations")
        XCTAssertEqual(meta(.init(id: "a", day: "2026-09-22", text: "x", app: "telegram", chat: "Hana Example", lines: 3, minutes: 300)),
                       "Telegram, Hana Example, 2 more")
        XCTAssertEqual(meta(.init(id: "a", day: "2026-09-22", text: "x", app: "apple-notes", conversations: 2)), "Apple Notes, 2 notes")
        XCTAssertNil(meta(.init(id: "a", kind: "line", day: "2026-09-22", text: "x", said: "person", app: "companion_app")))
    }

    func testAMovedGoalIsWordedForTheReader() {
        func words(_ g: ProjectWorkGoal) -> String { ProjectWorkWords.goal(g, today: today, locale: us) }
        XCTAssertEqual(words(.init(name: "First grasp", target: "2026-10-01", was: "2026-09-08")), "Moved First grasp from Sep 8th to Oct 1st")
        XCTAssertEqual(words(.init(name: "First grasp", target: "2026-10-01")), "Set First grasp for Oct 1st")
        XCTAssertEqual(words(.init(name: "First grasp")), "Added First grasp")
        XCTAssertEqual(words(.init(name: "First grasp", status: "done")), "Reached First grasp")
        XCTAssertEqual(ProjectWorkWords.text(.init(id: "a", kind: "line", day: "2026-09-22", text: "it slips", said: "person"),
                                             today: today), "“it slips”")
        XCTAssertEqual(ProjectWorkWords.text(.init(id: "a", kind: "line", day: "2026-09-22", text: "Calibrating", said: "person", settled: "done"),
                                             today: today), "Calibrating", "an answer is never quoted as their sentence")
        XCTAssertNil(ProjectWorkWords.meta(.init(id: "a", kind: "line", day: "2026-09-22", text: "Calibrating", said: "person", settled: "done")))
        XCTAssertEqual(ProjectWorkWords.meta(.init(id: "a", kind: "line", day: "2026-09-22", text: "Calibrating", said: "person", settled: "dropped")),
                       Copy.Projects.stopped)
        XCTAssertEqual(ProjectWhen.inSentence(today.adding(-1), today: today, locale: us), "yesterday")
        XCTAssertEqual(ProjectWhen.inSentence(today.adding(-20), today: today, locale: us), "on Sep 3rd")
    }

    func testNowShowsWholeDaysUnlessOneIsVeryLong() {
        func rows(_ days: [Int]) -> [ProjectWorkRow] {
            days.enumerated().flatMap { d, n in (0..<n).map { ProjectWorkRow(id: "\(d)-\($0)", day: "2026-09-\(20 - d)", text: "x") } }
        }
        XCTAssertEqual(ProjectWorkDay.first(8, of: rows([3, 2])).count, 5)
        XCTAssertEqual(ProjectWorkDay.first(8, of: rows([5, 5, 4])).count, 10)
        XCTAssertEqual(ProjectWorkDay.first(8, of: rows([30])).count, 8)
        XCTAssertEqual(ProjectWorkDay.group(rows([3, 2])).map(\.rows.count), [3, 2])
    }

    func testOnlyWhatCameSinceTheLastLookIsNew() throws {
        let look = try XCTUnwrap(InboxAge.date("2026-09-22T12:00:00Z"))
        func row(_ kept: String?, said: String = "sleep") -> ProjectWorkRow { .init(id: "a", day: "2026-09-20", kept: kept, text: "x", said: said) }
        XCTAssertTrue(ProjectSeen.isNew(row("2026-09-22T12:00:01Z"), since: look))
        XCTAssertFalse(ProjectSeen.isNew(row("2026-09-22T11:59:00Z"), since: look))
        XCTAssertFalse(ProjectSeen.isNew(row("2026-09-23T12:00:00Z", said: "person"), since: look), "their own line is never new")
        XCTAssertFalse(ProjectSeen.isNew(row("2026-09-23T12:00:00Z"), since: nil), "a project never opened has nothing new")
        XCTAssertFalse(ProjectSeen.isNew(row(nil), since: look))

        let name = "ProjectWorkTests.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(TestDefaults.suite(name))
        defer { defaults.removePersistentDomain(forName: TestDefaults.path(name)) }
        ProjectSeen(defaults: defaults).mark("p", bank: "one", now: look)
        XCTAssertEqual(ProjectSeen(defaults: defaults).last("p", bank: "one"), look)
        XCTAssertNil(ProjectSeen(defaults: defaults).last("p", bank: "two"))
    }

    /// The server sends instants in UTC; a row says them on the person's clock, wherever that is (main, 2026-12-22).
    func testARowSaysItsTimeOnThePersonsClock() throws {
        let row = ProjectWorkRow(id: "a", day: "2026-09-30", at: "2026-10-01T02:30:00Z", text: "x")
        let gb = Locale(identifier: "en_GB")
        for (zone, said) in [("America/Caracas", "22:30"), ("Pacific/Auckland", "15:30"), ("Pacific/Pago_Pago", "15:30"), ("UTC", "02:30")] {
            let tz = try XCTUnwrap(TimeZone(identifier: zone))
            XCTAssertEqual(ProjectWorkWords.clock(row, locale: gb, timeZone: tz), said, zone)
        }
    }

    // MARK: Arrival and paging

    private func page(_ days: [Int], next: Int? = nil) -> ProjectWork {
        ProjectWork(project: "p", total: 9, rows: days.map { .init(id: "r\($0)", day: "2026-09-\($0)", text: "x") },
                    nextBefore: next.map { "2026-09-\($0)" })
    }

    /// Work that arrives while an older page is open moves where the newest page ends: nothing twice, nothing missing.
    func testArrivingWorkLeavesNoGapUnderTheNewestPage() async {
        let api = FakeProjectsAPI()
        api.workReplies = ["p": page([20, 19], next: 19), "p?before=2026-09-19": page([18, 17], next: 17)]
        let cache = ProjectsCache(api: api)
        await cache.refreshWork("p")
        await cache.loadMoreWork("p")
        XCTAssertEqual(cache.displayWork("p")?.rows.map(\.id), ["r20", "r19", "r18", "r17"])
        XCTAssertEqual(cache.displayWork("p")?.nextBefore, "2026-09-17")
        api.workReplies = ["p": page([21, 20], next: 20), "p?before=2026-09-20": page([19, 18], next: 18)]
        await cache.refreshWork("p")
        XCTAssertEqual(cache.displayWork("p")?.rows.map(\.id), ["r21", "r20", "r19", "r18"])
    }

    func testAFailedReadKeepsWhatWasShownAndABankSwitchForgetsIt() async {
        let api = FakeProjectsAPI()
        api.workReplies = ["p": page([20])]
        let cache = ProjectsCache(api: api)
        await cache.refreshWork("p")
        api.workReplies = [:]
        await cache.refreshWork("p")
        XCTAssertEqual(cache.displayWork("p")?.rows.count, 1)
        cache.reset()
        XCTAssertNil(cache.displayWork("p"))
    }

    /// A day shows the list's own rows at once, then every one of them unfolded.
    func testADayIsNeverBlankWhileItLoads() async {
        let api = FakeProjectsAPI()
        api.workReplies = ["p": page([20, 19])]
        let cache = ProjectsCache(api: api)
        await cache.refreshWork("p")
        XCTAssertEqual(cache.displayWork("p", day: "2026-09-19")?.rows.map(\.id), ["r19"])
        api.workReplies["p?day=2026-09-19"] = ProjectWork(project: "p", rows: [.init(id: "a", day: "2026-09-19", text: "a"),
                                                                              .init(id: "b", day: "2026-09-19", text: "b")])
        await cache.refreshWork("p", day: "2026-09-19")
        XCTAssertEqual(cache.displayWork("p", day: "2026-09-19")?.rows.map(\.id), ["a", "b"])
        XCTAssertEqual(cache.displayWork("p", day: "2026-09-20")?.rows.map(\.id), ["r20"], "the other days are the list's")
    }

    func testAWithdrawnLineLeavesAndItsConversationKeepsItsTitle() {
        let talk = ProjectWorkRow(id: "t", day: "2026-09-20", text: "It works", conversation: .init(id: "c", episodeId: "ep", title: "Tray edge"), claimId: "clm")
        let line = ProjectWorkRow(id: "l", kind: "line", day: "2026-09-20", text: "Mine", said: "person", claimId: "clm")
        let gone = ProjectOverlay(id: UUID(), projectId: "p", change: .withdrawn(claimId: "clm"), day: today)
        let out = ProjectOverlay.apply([gone], to: ProjectWork(project: "p", rows: [talk, line]))
        XCTAssertEqual(out.rows.map(\.text), ["Tray edge"])
        XCTAssertNil(out.rows.first?.claimId)
    }

    /// Under way first, and the one it asks about leads, so a short list never hides the question.
    func testAtMostOneThingAsksHowItWent() throws {
        func thread(_ id: String, _ ago: Int) -> ProjectOpenThread {
            ProjectOpenThread(claimId: id, text: id, since: today.adding(-ago).description, lastHeard: today.adding(-ago).description)
        }
        var t = try ProjectFixtures.timeline("rover-arm-project")
        t.now.threads = [thread("new", 1), thread("old", 80), thread("older", 120)]
        let state = ProjectState.state(ProjectState.Input(t), today: today)
        XCTAssertEqual(ProjectAsk.pick(t.now.threads, state), "older")
        XCTAssertEqual(ProjectAsk.order(t.now.threads, state).map(\.claimId), ["older", "new", "old"])
        t.now.threads = [thread("new", 1)]
        XCTAssertNil(ProjectAsk.pick(t.now.threads, ProjectState.state(ProjectState.Input(t), today: today)))
    }

    /// Decision 17 — the Projects page draws no fold: no disclosure header, chevron or button, anywhere in it.
    func testTheProjectsPageHasNoFolds() throws {
        let dir = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources/CicadaApp/Views/Projects")
        let files = try FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        XCTAssertGreaterThan(files.count, 10)
        var offenders: [String] = []
        for file in files {
            let lines = try String(contentsOf: file, encoding: .utf8).components(separatedBy: .newlines)
            for (n, line) in lines.enumerated() where !line.trimmingCharacters(in: .whitespaces).hasPrefix("//") {
                if ["DisclosureHeader(", "DisclosureChevron(", "DisclosureButton(", "CardDisclosure("]
                    .contains(where: line.contains) {
                    offenders.append("\(file.lastPathComponent):\(n + 1)")
                }
            }
        }
        XCTAssertEqual(offenders, [], "Projects draws open sections capped with \"All N\" (decision 17), never a fold")
    }

    // MARK: Working now

    /// The card says what today's own line says and takes its place, so the list never shows it twice.
    func testAWorkingSessionTakesTodaysLineOfItsConversation() throws {
        let json = #"{"working":[{"app":"codex","since":"2026-09-27T13:12:00Z","conversation":{"id":"s","episodeId":"ep-1","title":"Named"}},{"app":"claude-code","since":"2026-09-27T13:00:00Z"}]}"#
        let live = try JSONDecoder().decode(ProjectWork.self, from: Data(json.utf8)).working
        XCTAssertEqual(live.count, 2)
        let day = today.description
        func line(_ id: String, day: String, episode: String = "ep-1", folding: Int = 1) -> ProjectWorkRow {
            ProjectWorkRow(id: id, day: day, at: "\(day)T09:00:00Z", text: "Read the tray edge", app: "codex", conversations: folding,
                           conversation: .init(id: "s", episodeId: episode, title: "Named"))
        }
        let mine = live[0].row(today: day, among: [line("other", day: day, episode: "ep-2"), line("a", day: day)])
        XCTAssertEqual([mine.id, mine.text, mine.kind, mine.at], ["a", "Read the tray edge", "working", "2026-09-27T13:12:00Z"])
        let yesterday = live[0].row(today: day, among: [line("a", day: today.adding(-1).description), line("b", day: day, folding: 4)])
        XCTAssertEqual([yesterday.id, yesterday.text, yesterday.day], ["working:ep-1", "Named", day], "yesterday's line and a fold stay in the list")
        let unheard = live[1].row(today: day, among: [ProjectWorkRow(id: "x", day: day, text: "No conversation")])
        XCTAssertEqual(ProjectWorkWords.text(unheard, today: today), OriginIconography.label(for: "claude-code"),
                       "before its first reply it has only its app's name")
        XCTAssertNil(unheard.conversation)
        XCTAssertEqual(Copy.ProjectPages.workingNow(nil), "Working now", "and does not say that name twice")
    }

    func testAnAnswerWithNoWorkingFieldHasNothingAtWork() throws {
        XCTAssertTrue(try JSONDecoder().decode(ProjectWork.self, from: Data("{}".utf8)).working.isEmpty)
    }
}
