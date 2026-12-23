import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 124, the first minutes: a memory that is already here is found and opened (never a second one beside it), the
/// notch's Turn on writes the notch alone, and Home's one card.
final class FirstMinutesTests: XCTestCase {
    private func found(_ entities: Int?, _ episodes: Int?, live: [AgentLiveRow] = []) -> FoundMemory? {
        FoundMemory.of(entities: entities, episodes: episodes, live: live,
                       name: { ["claude-code": "Claude Code", "codex": "Codex"][$0] })
    }

    func testNothingHereIsNotAFoundMemory() {
        XCTAssertNil(found(0, 0))
        XCTAssertNil(found(1, 0), "the owner's page alone")
        XCTAssertNil(found(nil, 4), "unknown is never found")
    }

    /// Nothing records who made it, so it says what it holds and, when Cicada knows, who uses it; never who set it up.
    func testAFoundMemorySaysWhatItHoldsAndOnlyWhoIsKnownToUseIt() throws {
        let quiet = try XCTUnwrap(found(6, 12))
        XCTAssertEqual(quiet.holds, "12 conversations · 5 pages")
        XCTAssertNil(quiet.who)
        XCTAssertEqual(found(6, 0)?.holds, "5 pages", "no conversation is not said as a zero")
        XCTAssertEqual(found(2, 0)?.holds, "1 page")
        let used = found(0, 1, live: [AgentLiveRow(id: "codex", connected: true, via: "mcp"),
                                      AgentLiveRow(id: "claude-code", connected: true, via: "remote")])
        XCTAssertEqual(used?.who, "Codex uses it already.", "an agent on another computer is not on this Mac")
        XCTAssertEqual(used?.holds, "1 conversation")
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

    /// 2026-12-22, from the review of the pictures: *Turn on* is about the notch alone. No browser's bookmarks start being read by it.
    func testTurnOnAndNotNowWriteOnlyTheNotch() throws {
        let defaults = try XCTUnwrap(TestDefaults.suite("first-minutes-notch"))
        let path = TestDefaults.path("first-minutes-notch")
        func written() -> Set<String> { Set((defaults.persistentDomain(forName: path) ?? [:]).keys) }
        NotchTurnOn.notNow(defaults)
        XCTAssertFalse(NotchSwitch.isOn(defaults))
        XCTAssertEqual(written(), [NotchSwitch.key])
        NotchTurnOn.turnOn(SaveWhyPrefs(defaults: defaults))
        XCTAssertTrue(NotchSwitch.isOn(defaults))
        XCTAssertTrue(SaveWhyPrefs(defaults: defaults).enabled)
        XCTAssertEqual(written(), [NotchSwitch.key, SaveWhyPrefs.enabledKey])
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
        let sections = [section("profile", "Profile"), section("person", "Bob Example"), section("topic", "Tides"),
                        section("project", "Alpha Project"), section("project", "alpha project"), section("topic", "Maps")]
        XCTAssertEqual(HomeStart.questions(sections: sections, nodes: [], aboutMe: false),
                       ["What do you know about Alpha Project?", "Who is Bob Example?", "What do you know about Tides?"])
        XCTAssertEqual(HomeStart.questions(sections: sections, nodes: [], aboutMe: true),
                       ["What do you know about me?", "What do you know about Alpha Project?", "Who is Bob Example?"])
        let nameless = [section("profile", "Profile")]
        XCTAssertEqual(HomeStart.questions(sections: nameless, nodes: [], aboutMe: false), [], "no name, no question")
        XCTAssertEqual(HomeStart.questions(sections: nameless, nodes: [], aboutMe: true), ["What do you know about me?"])
    }

    /// Ask finds nothing for "about me" with a model on this Mac, which answers from one search (G257).
    func testAboutMeIsAskedOnlyOfAnEngineThatLooksThingsUp() {
        func can(_ engine: String, _ model: String = "") -> Bool {
            let preview = SleepEnginePreview(engine: engine, model: model, why: "")
            return HomeStart.canAskAboutMe(SleepEngineResponse(
                mode: "auto", model: model, disambiguationModel: "", source: "prefs", candidates: [],
                preview: SleepEnginePreviews(manual: preview, scheduled: preview), selected: "auto"))
        }
        XCTAssertTrue(can("claude-cli"))
        XCTAssertTrue(can("litellm", "openai/gpt-x"))
        XCTAssertFalse(can("ollama"))
        XCTAssertFalse(can("litellm", "ollama/some-model"))
        XCTAssertFalse(can("none"))
        XCTAssertFalse(HomeStart.canAskAboutMe(nil), "unknown is never yes")
    }

    func testCopyIsShort() {
        for label in Copy.FirstMinutes.labels {
            XCTAssertLessThanOrEqual(label.count, 60, label)
            XCTAssertFalse(label.contains("—"), label)
        }
    }
}
