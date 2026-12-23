import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Proposal 2026-12-22, the first minutes: a memory an agent made is found and opened (never a second one beside it), the
/// notch's Turn on never leads to Full Disk Access, and Home's one card.
final class FirstMinutesTests: XCTestCase {
    private let agentName: (String) -> String? = { ["claude-code": "Claude Code", "codex": "Codex"][$0] }

    func testNothingHereIsNotAFoundMemory() {
        XCTAssertNil(FoundMemory.of(entities: 0, episodes: 0, record: nil, live: [], name: agentName))
        XCTAssertNil(FoundMemory.of(entities: 1, episodes: 0, record: nil, live: [], name: agentName), "the owner's page alone")
        XCTAssertNil(FoundMemory.of(entities: nil, episodes: 4, record: nil, live: [], name: agentName), "unknown is never found")
    }

    func testAFoundMemorySaysWhatItHoldsAndWhoMadeIt() throws {
        let record = try XCTUnwrap(SetupRecord.parse(Data(#"{"made_by":"claude-code","at":"2026-12-20T15:00:00Z"}"#.utf8)))
        let found = try XCTUnwrap(FoundMemory.of(entities: 6, episodes: 12, record: record, live: [], name: agentName))
        XCTAssertEqual(found.holds, "12 conversations · 5 pages")
        XCTAssertTrue(try XCTUnwrap(found.who).hasPrefix("Claude Code set it up on December"))
        let used = FoundMemory.of(entities: 0, episodes: 1, record: nil,
                                  live: [AgentLiveRow(id: "codex", connected: true, via: "mcp"),
                                         AgentLiveRow(id: "claude-code", connected: true, via: "remote")], name: agentName)
        XCTAssertEqual(used?.who, "Codex uses it already.", "an agent on another computer did not make this one")
        XCTAssertEqual(used?.holds, "1 conversation")
    }

    func testABrokenSetupRecordIsNoRecord() {
        for raw in ["", "[]", "{}", #"{"made_by":""}"#, #"{"made_by":3}"#] { XCTAssertNil(SetupRecord.parse(Data(raw.utf8)), raw) }
    }

    func testAMemoryInAnotherFolderIsUsedInsteadOfANewOne() {
        let places = Data(#"{"default":"/Users/x/notes/memory/banks/default","work":"/Users/x/notes/memory/banks/work"}"#.utf8)
        let real: (String) -> Bool = { $0.hasPrefix("/Users/x/notes/memory/banks/") }
        func root(_ env: [String: String] = [:], _ data: Data? = nil, _ exists: @escaping (String) -> Bool) -> String {
            CicadaRuntime.releaseMemoryDefault(environment: env, bundlePath: "/none.app",
                                               homeDirectory: URL(fileURLWithPath: "/Users/x"), places: data, fileExists: exists)
        }
        XCTAssertEqual(root([:], places, real), "/Users/x/notes/memory")
        XCTAssertEqual(root([:], places, { $0.hasPrefix("/Users/x/") }), "/Users/x/cicada/memory", "the usual folder wins when it is a memory")
        XCTAssertEqual(root([:], places, { _ in false }), "/Users/x/cicada/memory", "a folder that is gone is not used")
        XCTAssertEqual(root([:], nil, { _ in false }), "/Users/x/cicada/memory")
        let two = Data(#"{"a":"/a/memory/banks/a","b":"/b/memory/banks/b"}"#.utf8)
        XCTAssertNil(MemoryPlaces.root(two, fileExists: { _ in true }), "two memories: nothing is guessed")
    }

    func testTheGateShowsAFoundMemoryOnlyToAFreshApp() {
        func shows(fresh: Bool, onboarded: Bool = false, demo: Bool = false) -> Bool {
            FirstRunGate.shouldShow(bankResolved: true, isOnboarded: onboarded, graphLoaded: true, graphIsEmpty: false,
                                    isDemo: demo, freshInstall: fresh)
        }
        XCTAssertTrue(shows(fresh: true))
        XCTAssertFalse(shows(fresh: false), "a person who ran the app before never sees the welcome over their pages")
        XCTAssertFalse(shows(fresh: true, onboarded: true))
        XCTAssertFalse(shows(fresh: true, demo: true))
    }

    func testThreeScreensAndEveryOldStepStillResumes() {
        XCTAssertEqual(OnboardingPage.shown(agentConnected: true), [.welcome, .agents, .notch])
        for stored in ["intelligence", "agents"] {
            XCTAssertEqual(OnboardingPage(stored: stored).map(OnboardingPage.resume), .agents, stored)
        }
        for stored in ["sources", "memory", "savedLists", "notch", "done"] {
            XCTAssertEqual(OnboardingPage(stored: stored).map(OnboardingPage.resume), .notch, stored)
        }
    }

    @MainActor
    func testTurnOnReadsOnlyBrowsersThatNeedNoPermission() throws {
        let defaults = try XCTUnwrap(TestDefaults.suite("first-minutes"))
        let inventory = BrowserInventory(installed: BrowserInventory.catalog.filter { ["chrome", "safari"].contains($0.id) })
        let browsers = NotchTurnOn.browsers(inventory)
        XCTAssertEqual(browsers.map(\.id), ["chrome"])
        XCTAssertEqual(NotchTurnOn.browsers(inventory, ready: { $0 == "safari" }).map(\.id), ["chrome", "safari"])
        var enabled: [String] = []
        NotchTurnOn.notNow(defaults)
        XCTAssertFalse(NotchSwitch.isOn(defaults))
        NotchTurnOn.turnOn(prefs: SaveWhyPrefs(defaults: defaults), browsers: browsers, isEnabled: { _ in false }) { enabled.append($0) }
        XCTAssertTrue(NotchSwitch.isOn(defaults))
        XCTAssertTrue(SaveWhyPrefs(defaults: defaults).enabled)
        XCTAssertEqual(enabled, ["chrome-bookmarks"])
    }

    func testHomesCardIsPerBankAndGoneForGood() throws {
        let defaults = try XCTUnwrap(TestDefaults.suite("first-minutes"))
        XCTAssertNil(HomeStart.load(bank: "a", defaults: defaults), "nobody from before this build sees it")
        HomeStart.arm(bank: "a", holdsSomething: false, defaults: defaults)
        HomeStart.arm(bank: "b", holdsSomething: true, defaults: defaults)
        XCTAssertEqual(HomeStart.load(bank: "a", defaults: defaults), .bring)
        XCTAssertEqual(HomeStart.load(bank: "b", defaults: defaults), .ask)
        HomeStart.save(nil, bank: "a", defaults: defaults)
        XCTAssertNil(HomeStart.load(bank: "a", defaults: defaults))
    }

    func testTheQuestionsAreAboutWhatIsReallyThere() {
        func section(_ kind: String, _ title: String) -> MemoryImportSection {
            MemoryImportSection(kind: kind, title: title, page: nil, items: [])
        }
        XCTAssertEqual(HomeStart.questions(sections: [section("profile", "Profile"), section("person", "Bob Example"),
                                                      section("topic", "Tides"), section("project", "Alpha Project"),
                                                      section("project", "alpha project"), section("topic", "Maps")], nodes: []),
                       ["What do you know about Alpha Project?", "Who is Bob Example?", "What do you know about Tides?"])
        XCTAssertEqual(HomeStart.questions(sections: [section("profile", "Profile")], nodes: []), [], "no name, no question")
    }

    func testCopyIsShort() {
        for label in Copy.FirstMinutes.labels {
            XCTAssertLessThanOrEqual(label.count, 60, label)
            XCTAssertFalse(label.contains("—"), label)
        }
    }
}
