import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// The project page (ruling 119), rendered offscreen (an `NSHostingView` in a never-shown window, never the running app)
/// from the demo scenario's wire and made-up busy, one-line and empty projects. Skipped unless `PROJECT_PAGE_RENDER_DIR`
/// names a folder; the PNGs land there, light and dark.
@MainActor
final class ProjectPageRenderTests: XCTestCase {
    private let today = ProjectFixtures.today

    /// Every day of eight months, up to six rows each: what a year-long project's page has to hold.
    private func busy() -> ProjectWork {
        let said = ["The ablation runs finished, two of the five seeds diverged", "Rewrote the related work section, four pages to two",
                    "Checked the licence of the grasp dataset: fine for release", "The baseline is the 2025 version now, not the 2023 one"]
        let apps = ["claude-code", "chatgpt", "telegram", "gemini-cli"]
        var rows: [ProjectWorkRow] = []
        for back in 0..<240 where back % 7 != 3 {
            for i in 0..<(1 + back * 5 % 6) {
                let day = today.adding(-back)
                let mine = (back + i) % 9 == 4
                rows.append(ProjectWorkRow(id: "\(back)-\(i)", kind: mine ? "line" : "conversation", day: day.description,
                                           at: "\(day)T\(20 - i):12:00Z", text: mine ? "I dropped the user study, there is no time" : said[(back + i) % 4],
                                           said: mine ? "person" : "sleep", app: mine ? "companion_app" : apps[(back + i) % 4],
                                           chat: (back + i) % 4 == 2 ? "Dana Example" : nil, conversations: i == 1 ? 5 : 1, minutes: 40 * i,
                                           conversation: .init(id: "c", episodeId: "ep-\(back)-\(i)", title: "x", resumable: true)))
            }
        }
        let counts = Dictionary(grouping: rows, by: \.day).mapValues(\.count)
        let json = "[" + counts.map { #"{"day":"\#($0.key)","n":\#($0.value)}"# }.joined(separator: ",") + "]"
        let days = (try? JSONDecoder().decode([ProjectActivityDay].self, from: Data(json.utf8))) ?? []
        return ProjectWork(project: "p", total: 812, conversations: 790, days: days, rows: rows, resume: rows.first)
    }

    func testRenderTheProjectPage() async throws {
        guard let dir = ProcessInfo.processInfo.environment["PROJECT_PAGE_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set PROJECT_PAGE_RENDER_DIR to render the project page")
        }
        let base = URL(fileURLWithPath: dir)
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        CicadaTheme.uiScale = 1.0
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }

        let rover = try ProjectFixtures.timeline("rover-arm-project")
        var many = rover
        many.now.threads = (0..<4).map {
            ProjectOpenThread(claimId: "t\($0)", text: "Chapter \($0 + 1) is with Dana Example", since: today.adding(-9 * $0 - 2).description,
                              lastHeard: today.adding(-9 * $0 - 2).description)
        }
        many.milestones = [(-31, "done"), (-2, "planned"), (12, "planned"), (26, "planned"), (42, "planned"), (67, "planned"), (95, "planned"), (120, "planned")]
            .enumerated().map { i, m in
                ProjectMilestone(slug: "m\(i)", name: ["Chapter 2", "Chapter 4 draft", "Full draft to supervisors", "Comments in", "Submit", "Defence", "Code released", "Talk"][i],
                                 status: m.1, target: today.adding(m.0).description, doneOn: m.1 == "done" ? today.adding(m.0).description : nil)
            }
        var empty = rover
        empty.project.name = "Bike Trailer"
        empty.project.oneLiner = ""
        empty.project.description = nil
        empty.milestones = []
        empty.now.threads = []
        empty.items = []
        empty.pages = []
        empty.pagesTotal = 0
        empty.influences = []
        var one = empty
        one.project.name = "Kite Camera"
        let kite = ProjectWorkRow(id: "k", day: today.adding(-2).description, at: "\(today.adding(-2))T18:22:00Z",
                                  text: "Wants pictures from a kite, with a camera under 60 g", app: "telegram",
                                  conversation: .init(id: "k", episodeId: "ep-k", title: "Kite"))
        let json = #"[{"day":"\#(today.adding(-2))","n":1}]"#
        let oneWork = ProjectWork(project: "p", total: 1, days: try JSONDecoder().decode([ProjectActivityDay].self, from: Data(json.utf8)), rows: [kite])

        var working = busy()
        working.working = [ProjectWorking(app: "claude-code", since: "\(today)T13:12:00Z", conversation: working.rows.first?.conversation),
                           ProjectWorking(app: "codex", since: "\(today)T13:02:00Z")]
        var tied = rover
        tied.calendars = [ProjectCalendar(id: "lab", title: "Robotics lab", account: "Google", ticked: true),
                          ProjectCalendar(id: "old", title: "Old lab", account: "Exchange", ticked: true, missing: true)]
        tied.events = [ProjectEvent(id: "e0", title: "Lab closed", day: today.adding(3).description, calendar: "lab")]
            + stride(from: 6, through: 55, by: 7).map { ProjectEvent(id: "s\($0)", title: "Lab slot", day: today.adding($0).description,
                                                   at: "\(today.adding($0))T19:00:00Z", calendar: "lab", series: "slot") }
        var kept = rover
        kept.pages += [("talk", "Global-shutter cameras under 100 €", "saves", "youtube", "user", nil, nil),
                       ("post", "Diffusion policy, explained", "saves", "chrome", "agent", "claude-code", "The gripper learns from it."),
                       ("tear", "gripper-teardown.pdf", "files", nil, "user", nil, nil)].map { id, name, group, origin, tie, by, reason in
            var p = ProjectPageRow(id: id, name: name, type: "media", tie: tie, by: by)
            p.group = ProjectMemoryGroup(rawValue: group) ?? .pages; p.origin = origin; p.reason = reason
            return p
        }
        kept.pages += (0..<9).map { i in
            var p = ProjectPageRow(id: "ep-\(i)", name: ["tray-sizes", "camera", "servo-order"][i % 3] + "-\(i + 1).md", type: nil,
                                   lastSeen: today.adding(-i * 3).description, by: i == 1 ? "claude-code" : nil)
            p.group = .files; p.episodeId = p.id; p.folder = "Bench notes"
            return p
        }
        kept.pagesTotal = kept.pages.count
        let shots: [(String, ProjectTimeline, ProjectWork, ProjectPageTab, ISODay?, CGFloat)] = [
            ("now", rover, try ProjectFixtures.work("rover-arm-project"), .now, nil, 1216), ("hundreds", many, busy(), .now, nil, 1216),
            ("day", many, busy(), .now, today.adding(-1), 1216), ("work", many, busy(), .work, nil, 1216),
            ("plan", many, busy(), .plan, nil, 1216),
            ("one", one, oneWork, .now, nil, 1216), ("none", empty, ProjectWork(project: "p"), .now, nil, 1216),
            ("narrow", many, busy(), .now, nil, 696), ("working", many, working, .now, nil, 1216),
            ("memories", kept, try ProjectFixtures.work("rover-arm-project"), .memories, nil, 1216),
            ("memories-narrow", kept, try ProjectFixtures.work("rover-arm-project"), .memories, nil, 696),
            ("calendars", tied, try ProjectFixtures.work("rover-arm-project"), .now, nil, 1216),
            ("calendars-day", tied, try ProjectFixtures.work("rover-arm-project"), .now, today, 1216),
            ("calendars-narrow", tied, try ProjectFixtures.work("rover-arm-project"), .now, nil, 696),
        ]
        for (name, timeline, work, tab, day, width) in shots {
            for dark in [false, true] {
                CicadaTheme.mode = dark ? .dark : .light
                let id = "rover-arm-project"
                let reads = FakeProjectsAPI()
                reads.timelineReplies[id] = Array(repeating: .success(Conditional(value: timeline, etag: "t", notModified: false)), count: 4)
                reads.workReplies = [id: work]
                if let day { reads.workReplies["\(id)?day=\(day)"] = ProjectWork(project: "p", rows: work.rows.filter { $0.day == day.description }) }
                let cache = ProjectsCache(api: reads)
                await cache.refreshTimeline(id)
                await cache.refreshWork(id)
                let page = ProjectPageView(projectId: id, row: nil, parentName: nil, today: today, width: width, openCard: nil, openItemId: nil,
                                           onClose: {}, onEscape: {}, openProject: { _ in }, openEntity: { _ in }, openItem: { _ in },
                                           tab: tab, day: day)
                try await write(page, size: CGSize(width: width, height: 848), scheme: dark ? .dark : .light, store: store, cache: cache,
                                backlog: BacklogCache(api: FakeBacklogAPI()), to: base.appendingPathComponent("\(name)-\(dark ? "dark" : "light").png"))
            }
        }
    }

    /// Forty made-up projects: eight in motion, twenty-six quiet, six finished.
    private func forty() throws -> [ProjectRow] {
        let said = ["The ablation runs finished, two of the five seeds diverged", "Moved the slides to the new template",
                    "The enclosure print failed at the third hour, the bed was cold", "Asked the lab for the second camera"]
        return try (0..<40).map { i in
            let back = i < 8 ? i * 2 : i < 34 ? 100 + i * 9 : 60 + i * 5
            let day = today.adding(-back)
            var row = try ProjectFixtures.row(i % 3 == 0 && i < 8 ? "rover-arm-project" : "garden-sensor-project")
            row.id = "p\(i)"; row.name = ["Rover Arm", "Garden Sensors", "Thesis Draft", "Kitchen Shelf"][i % 4] + " \(i + 1)"
            row.lastMomentDay = day.description; row.parent = nil
            row.last = ProjectWorkRow(id: "w\(i)", day: day.description, text: said[i % 4], said: "sleep", app: "claude-code")
            row.finishedOn = i >= 34 ? day.description : nil
            return row
        }
    }

    func testRenderTheList() async throws {
        guard let dir = ProcessInfo.processInfo.environment["PROJECT_PAGE_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set PROJECT_PAGE_RENDER_DIR to render the list")
        }
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        CicadaTheme.uiScale = 1.0
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        let few = try ProjectFixtures.load().projects.projects
        let shots: [(String, [ProjectRow], ProjectsShelf?, CGFloat)] = [
            ("list", few, nil, 1216), ("list-40", try forty(), nil, 1216), ("list-quiet", try forty(), .quiet, 1216), ("list-narrow", try forty(), nil, 560),
        ]
        for (name, rows, shelf, width) in shots {
            for dark in [false, true] {
                CicadaTheme.mode = dark ? .dark : .light
                let shelves = ProjectsModel.shelves(rows, today: today)
                let list = ProjectsHome(shelves: shelves, state: .list, today: today, query: "", width: width, cursor: shelves.moving.dropFirst().first?.id,
                                        shelf: .constant(shelf), isNew: { $0.id == rows.first?.id }, open: { _ in }, retry: {})
                try await write(list, size: CGSize(width: width, height: 848), scheme: dark ? .dark : .light, store: store,
                                cache: ProjectsCache(api: FakeProjectsAPI()), backlog: BacklogCache(api: FakeBacklogAPI()),
                                to: URL(fileURLWithPath: dir).appendingPathComponent("\(name)-\(dark ? "dark" : "light").png"))
            }
        }
    }

    func testRenderTheCalendarPicker() async throws {
        guard let dir = ProcessInfo.processInfo.environment["PROJECT_PAGE_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set PROJECT_PAGE_RENDER_DIR to render the project page")
        }
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let some = ProjectCalendars(synced: true, calendars: [
            ProjectCalendar(id: "a", title: "Robotics lab", account: "Google", ticked: true), ProjectCalendar(id: "b", title: "Personal", account: "iCloud"),
            ProjectCalendar(id: "c", title: "Old lab", account: "Exchange", ticked: true, missing: true)])
        for (name, listed) in [("some", some), ("off", ProjectCalendars()), ("none", ProjectCalendars(synced: true))] {
            for dark in [false, true] {
                CicadaTheme.mode = dark ? .dark : .light
                let picker = ProjectCalendarPicker(name: "Rover Arm", blocked: false, load: { nil }, save: { _ in true }, openSources: {}, listed: listed)
                try await write(picker, size: CGSize(width: 300, height: 260), scheme: dark ? .dark : .light, store: store,
                                cache: ProjectsCache(api: FakeProjectsAPI()), backlog: BacklogCache(api: FakeBacklogAPI()),
                                to: URL(fileURLWithPath: dir).appendingPathComponent("picker-\(name)-\(dark ? "dark" : "light").png"))
            }
        }
    }

    private func write<V: View>(_ view: V, size: CGSize, scheme: ColorScheme, store: Store, cache: ProjectsCache,
                                backlog: BacklogCache, to url: URL) async throws {
        let root = view
            .frame(width: size.width, height: size.height, alignment: .topLeading)
            .background(CicadaTheme.bgBase)
            .environment(store)
            .environment(cache)
            .environment(backlog)
            .environment(AppRouter())
            .environment(ProvenanceRouter())
            .environment(\.colorScheme, scheme)
        let host = NSHostingView(rootView: root)
        host.frame = CGRect(origin: .zero, size: size)
        host.appearance = NSAppearance(named: scheme == .dark ? .darkAqua : .aqua)
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = host.appearance
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        for _ in 0..<3 {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            try await Task.sleep(nanoseconds: 150_000_000)
            host.layoutSubtreeIfNeeded()
        }
        let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: rep)
        let png = try XCTUnwrap(rep.representation(using: .png, properties: [:]))
        try png.write(to: url)
    }
}
