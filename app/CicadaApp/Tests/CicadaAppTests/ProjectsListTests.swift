import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 119 — what the Projects list shows, pure, on the demo's real wire at T = 2026-09-23, plus made-up rows for a
/// list the demo is too small to be.
@MainActor
final class ProjectsListTests: XCTestCase {
    private let today = ProjectFixtures.today
    private let us = Locale(identifier: "en_US")
    private func rows() throws -> [ProjectRow] { try ProjectFixtures.load().projects.projects }

    /// Made-up projects, one per dictionary, over the wire's own decoder.
    private func made(_ objects: [[String: Any]]) throws -> [ProjectRow] {
        let data = try JSONSerialization.data(withJSONObject: ["projects": objects])
        return try JSONDecoder().decode(ProjectsResponse.self, from: data).projects
    }

    /// `count` projects heard from one per day back from `from` days ago; finished ones say when.
    private func many(_ count: Int, _ id: String, from: Int, finished: Bool = false) throws -> [ProjectRow] {
        try made((0..<count).map { i in
            let day = today.adding(-from - i).description
            var row: [String: Any] = ["id": "\(id)-\(i)", "name": "\(id.capitalized) Example \(i)", "status": "active", "lastMomentDay": day]
            if finished { row["finishedOn"] = day }
            return row
        })
    }

    /// In motion is the word an agent is told (`ProjectState`); a project resting as well as one gone quiet is Quiet; only
    /// the person finishes one, and then it is finished whatever its work says.
    func testTheThreeShelves() throws {
        let rows = try rows()
        let now = ProjectsModel.shelves(rows, today: today)
        XCTAssertEqual(now.moving.map(\.id), ["rover-arm-project", "garden-sensor-project"], "a part is on its project's page")
        XCTAssertTrue(now.quiet.isEmpty && now.finished.isEmpty)
        // Heard from every three weeks, the garden is in motion for 43 days: a project is quiet by its own pace.
        XCTAssertEqual(ProjectsModel.shelves(rows, today: today.adding(30)).moving.map(\.id), ["garden-sensor-project"])
        for later in [60, 400] {
            let then = ProjectsModel.shelves(rows, today: today.adding(later))
            XCTAssertTrue(then.moving.isEmpty)
            XCTAssertEqual(then.quiet.map(\.id), ["rover-arm-project", "garden-sensor-project"], "newest line first")
        }
        var done = rows
        let rover = try XCTUnwrap(done.firstIndex { $0.id == "rover-arm-project" })
        done[rover].finishedOn = today.description
        let after = ProjectsModel.shelves(done, today: today)
        XCTAssertEqual(after.finished.map(\.id), ["rover-arm-project"])
        XCTAssertEqual(after.moving.map(\.id), ["garden-sensor-project"])
    }

    /// One he has just started has nothing to say yet; it is not quiet until two weeks have passed with nothing.
    func testAProjectJustStartedIsInMotion() throws {
        let new = try made([["id": "bike-trailer", "name": "Bike Trailer", "status": "active", "created": today.description]])
        XCTAssertEqual(ProjectsModel.shelves(new, today: today).moving.map(\.id), ["bike-trailer"])
        XCTAssertEqual(ProjectsModel.shelves(new, today: today.adding(15)).quiet.map(\.id), ["bike-trailer"])
    }

    /// Finding looks at every project, a part too, and one whose parent is not the person's is never lost.
    func testFindReachesPartsAndNothingIsLost() throws {
        let rows = try rows()
        XCTAssertEqual(ProjectsModel.shelves(rows, query: "And Place", today: today).ids(chosen: nil), ["pick-and-place-demo"])
        XCTAssertEqual(ProjectsModel.shelves(rows, query: "zzz", today: today).count, 0)
        let alone = rows.filter { $0.id == "pick-and-place-demo" }
        XCTAssertEqual(ProjectsModel.shelves(alone, today: today).count, 1)
    }

    /// Forty projects: the ones in motion in full, five of the others and a way to all of them, never a row hidden alone.
    func testManyProjects() throws {
        let rows = try many(8, "moving", from: 0) + many(26, "quiet", from: 120) + many(6, "done", from: 200, finished: true)
        let all = ProjectsModel.shelves(rows, today: today)
        XCTAssertEqual([all.moving.count, all.quiet.count, all.finished.count], [8, 26, 6])
        XCTAssertGreaterThan(all.count, ProjectShelves.many)
        XCTAssertEqual(all.shown(.moving, chosen: nil).count, 8)
        XCTAssertEqual(all.shown(.quiet, chosen: nil).map(\.id), (0..<5).map { "quiet-\($0)" })
        XCTAssertEqual(all.shown(.finished, chosen: nil).count, 6, "\"All 6\" would hide one row")
        XCTAssertEqual(all.shown(.quiet, chosen: .quiet).count, 26)
        XCTAssertTrue(all.shown(.moving, chosen: .quiet).isEmpty)
    }

    /// DR-68 — the arrow keys walk what is on screen, shelf after shelf, and stop at the ends.
    func testTheArrowKeysWalkTheRowsOnScreen() throws {
        let all = ProjectsModel.shelves(try many(2, "moving", from: 0) + many(9, "quiet", from: 120), today: today)
        let ids = all.ids(chosen: nil)
        XCTAssertEqual(ids.count, 7)
        XCTAssertEqual(ProjectsModel.step(1, from: nil, in: ids), "moving-0")
        XCTAssertEqual(ProjectsModel.step(-1, from: nil, in: ids), "quiet-4")
        XCTAssertEqual(ProjectsModel.step(1, from: "moving-1", in: ids), "quiet-0")
        XCTAssertEqual(ProjectsModel.step(1, from: "quiet-4", in: ids), "quiet-4")
        XCTAssertEqual(ProjectsModel.step(1, from: "gone", in: ids), "moving-0")
        XCTAssertNil(ProjectsModel.step(1, from: nil, in: []))
    }

    /// A row reads as its project's page does: the newest line of its Work, and the goal the page calls next.
    func testARowSaysItsNewestLineAndWhatIsNext() throws {
        let rover = try ProjectFixtures.row("rover-arm-project")
        XCTAssertEqual(ProjectsModel.sentence(rover, today: today, locale: us),
                       "Bob is connecting to Lab Cluster Example to run the Pick And Place Demo")
        let next = try XCTUnwrap(ProjectsModel.next(rover, today: today, locale: us))
        XCTAssertEqual(next.name, "First grasp")
        XCTAssertEqual(next.due, "Oct 1st, in 8 days")
        XCTAssertFalse(next.late)
        let late = try XCTUnwrap(ProjectsModel.next(rover, today: ISODay(year: 2026, month: 10, day: 3), locale: us))
        XCTAssertEqual(late.due, "2 days late")
        XCTAssertTrue(late.late)
        XCTAssertNil(ProjectsModel.next(try ProjectFixtures.row("garden-sensor-project"), today: today))

        var done = rover
        done.finishedOn = today.description
        XCTAssertNil(ProjectsModel.next(done, today: today), "nothing is next on a finished project")
        var silent = rover
        silent.last = nil
        XCTAssertEqual(ProjectsModel.sentence(silent, today: today), "A small arm that picks parts off a tray.")
    }

    /// VoiceOver hears one sentence per row, in the row's own order.
    func testARowIsReadAloudAsOneSentence() throws {
        let rover = try ProjectFixtures.row("rover-arm-project")
        XCTAssertEqual(ProjectsModel.accessibilityLabel(rover, today: today, isNew: true, locale: us),
                       "Rover Arm Project, New since you last looked, Bob is connecting to Lab Cluster Example to run the Pick And Place Demo, "
                       + "\(RelativeDay.phrase(today, today: today, locale: us)), Next: First grasp, Oct 1st, in 8 days")
        var done = rover
        done.finishedOn = "2026-09-20"
        XCTAssertTrue(ProjectsModel.accessibilityLabel(done, today: today, locale: us).contains("Finished "))
        XCTAssertFalse(ProjectsModel.accessibilityLabel(done, today: today, locale: us).contains("Next"))
    }

    /// A goal named after its own project says only its day.
    func testAGoalNeverRepeatsItsProjectsName() throws {
        XCTAssertNil(ProjectsModel.milestoneName("pick and place demo ", project: "Pick And Place Demo"))
        XCTAssertEqual(ProjectsModel.milestoneName("First grasp", project: "Rover Arm Project"), "First grasp")
        let pick = try XCTUnwrap(ProjectsModel.next(ProjectFixtures.row("pick-and-place-demo"), today: today, locale: us))
        XCTAssertNil(pick.name)
        XCTAssertEqual(pick.due, "Oct 5th, in 12 days")
    }

    /// Finishing paints the list and the open page at once, asks nobody, and opening again takes the day away.
    func testFinishingAProject() async throws {
        let id = "rover-arm-project"
        let reads = FakeProjectsAPI()
        reads.timelineReplies[id] = [.success(Conditional(value: try ProjectFixtures.timeline(id), etag: "t", notModified: false))]
        reads.listReplies = [.success(Conditional(value: try ProjectFixtures.load().projects, etag: "l", notModified: false))]
        let cache = ProjectsCache(api: reads)
        await cache.refreshList()
        await cache.refreshTimeline(id)
        cache.paint(.finish(id: id, day: today.description), id: UUID())
        XCTAssertEqual(cache.displayList?.projects.first { $0.id == id }?.finishedOn, today.description)
        XCTAssertEqual(cache.display(id)?.project.finishedOn, today.description)
        cache.paint(.finish(id: id, day: nil), id: UUID())
        XCTAssertNil(cache.displayList?.projects.first { $0.id == id }?.finishedOn)

        let finish = ProjectChange.finish(id: id, day: today.description).route
        XCTAssertEqual(finish.method, "PATCH")
        XCTAssertEqual(finish.path, "/projects/\(id)")
        XCTAssertEqual(finish.body["finished"] as? Bool, true)
        XCTAssertEqual(ProjectChange.finish(id: id, day: nil).route.body["finished"] as? Bool, false)
    }

    func testTheListSaysWhatItHasBeforeItHasRows() {
        XCTAssertEqual(ProjectsListState.of(phase: .loading, hasList: false, rows: 0, shown: 0), .loading)
        XCTAssertEqual(ProjectsListState.of(phase: .failed("x"), hasList: false, rows: 0, shown: 0), .failed("x"))
        XCTAssertEqual(ProjectsListState.of(phase: .loaded, hasList: true, rows: 0, shown: 0), .empty)
        XCTAssertEqual(ProjectsListState.of(phase: .loaded, hasList: true, rows: 5, shown: 0), .noMatch)
        XCTAssertEqual(ProjectsListState.of(phase: .loaded, hasList: true, rows: 5, shown: 2), .list)
    }

    /// R-PP24 — ⌘8 and the palette's page row come from `AppTab`; a project row, a follow-up, and the rail's second
    /// click hand off.
    func testTheEighthPageAndItsHandOffs() {
        XCTAssertEqual(RailItem.shortcut(for: .projects), "⌘8")
        XCTAssertEqual(RailItem.tooltipTitle(.projects, busy: false), "Projects", "the tooltip reads \"Projects ⌘8\"")
        XCTAssertEqual(AppTab.projects.icon, "point.topleft.down.to.point.bottomright.curvepath")
        XCTAssertTrue(AppTab.projects.hostsOwnReader)
        XCTAssertEqual(AppTab.restored(from: "Projects"), .projects)
        // Ruling 45 (2026-10-27): the page is back behind `PageSwitches.projectsPage`.
        let row = PaletteActions.docs(QuickIndexInputs()).first { $0.row.key.id == "tab.Projects" }?.row
        XCTAssertEqual(row?.title, "Go to Projects")
        XCTAssertEqual(row?.trailing, "⌘8")
        let router = AppRouter()
        router.routeToProject("rover-arm-project")
        XCTAssertEqual(router.pendingTab, .projects)
        XCTAssertEqual(router.consumeProject(), "rover-arm-project")
        XCTAssertNil(router.consumeProject(), "read-then-clear")
        router.routeToInboxItem("inbox-007")
        XCTAssertEqual(router.pendingTab, .inbox)
        XCTAssertEqual(router.consumeInboxItem(), "inbox-007")
        XCTAssertTrue(RailReselect.isReselect(current: .projects, tapped: .projects))
        router.reselect(.projects)
        XCTAssertEqual(router.reselections(of: .projects), 1, "Projects clicked again asks the page for its root")
        XCTAssertEqual(router.reselections(of: .sources), 0)
    }

    func testAProjectNodeLandsOnProjects() {
        let graph = GraphResponse(nodes: [
            GraphNode(id: "rover-arm-project", name: "Rover Arm Project", type: .project),
            GraphNode(id: "hana-example", name: "Hana Example", type: .person, degree: 3),
        ], links: [])
        XCTAssertTrue(ProjectsModel.isProject("rover-arm-project", in: graph))
        XCTAssertFalse(ProjectsModel.isProject("hana-example", in: graph))
    }
}
