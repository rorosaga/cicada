import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Onboarding v2 (G217, G92, ruling 36; 2026-10-22) — what each working step shows, as data.
@MainActor
final class OnboardingStepsTests: XCTestCase {
    // MARK: Intelligence (ruling 36 D1)

    private func response(selected: String, engine: String) -> SleepEngineResponse {
        let candidates = [
            SleepEngineCandidate(id: "auto", label: "Auto", available: true, connected: true, models: [], detail: nil),
            SleepEngineCandidate(id: "agent", label: "Claude plan", available: true, connected: true, models: [], detail: nil),
            SleepEngineCandidate(id: "codex", label: "ChatGPT plan", available: true, connected: true, models: [], detail: nil),
            SleepEngineCandidate(id: "byok", label: "API key", available: true, connected: true, models: [], detail: nil),
        ]
        let preview = SleepEnginePreview(engine: engine, model: "", why: "")
        return SleepEngineResponse(mode: selected, model: "", disambiguationModel: "", source: "prefs",
                                   candidates: candidates,
                                   preview: SleepEnginePreviews(manual: preview, scheduled: preview), selected: selected)
    }

    func testASignedInPlanIsPreselectedAndSaysWhatRuns() {
        XCTAssertEqual(IntelligenceStepState.of(response(selected: "auto", engine: "claude-cli")),
                       .plan(line: "Using your Claude plan",
                             runs: "Cicada runs your own Claude Code.", mark: "claude"))
        XCTAssertEqual(IntelligenceStepState.of(response(selected: "auto", engine: "codex-cli")),
                       .plan(line: "Using your ChatGPT plan",
                             runs: "Cicada runs your own Codex.", mark: "openai"))
    }

    /// Ruling 39 (2026-10-24, "avoid repetition"): the card names the plan once, across both of its lines.
    func testThePlanCardSaysThePlanOnce() {
        for (selected, engine) in [("auto", "claude-cli"), ("auto", "codex-cli"), ("agent", "claude-cli"),
                                   ("codex", "codex-cli")] {
            guard case let .plan(line, runs, _) = IntelligenceStepState.of(response(selected: selected, engine: engine))
            else { return XCTFail("\(selected)/\(engine) is the person's plan") }
            let card = "\(line) \(runs)".lowercased()
            XCTAssertEqual(card.components(separatedBy: "plan").count - 1, 1, card)
            XCTAssertFalse(card.contains("signed in"), "in use already says signed in: \(card)")
        }
    }

    func testNothingToReadWithShowsPlansAndKeysAsEquals() {
        XCTAssertEqual(IntelligenceStepState.of(nil), .nothing, "unknown is never a plan")
        XCTAssertEqual(IntelligenceStepState.of(response(selected: "auto", engine: "none")), .nothing)
    }

    func testAChosenPlanReadsAsThePlanAndAKeyByItsOwnName() {
        XCTAssertEqual(IntelligenceStepState.of(response(selected: "codex", engine: "codex-cli")),
                       .plan(line: "Using your ChatGPT plan",
                             runs: "Cicada runs your own Codex.", mark: "openai"))
        guard case let .chosen(title, _, _) = IntelligenceStepState.of(response(selected: "byok", engine: "litellm"))
        else { return XCTFail("a chosen key is shown by its own words") }
        XCTAssertEqual(title, "API key")
    }

    // MARK: Agents

    private func wiring(_ id: String, installed: Bool = true, recall: String = "off", autosave: String = "off",
                        connect: [AgentWiringStep] = [], autorecall: String = "n/a",
                        autorecallOn: [AgentWiringStep] = []) -> AgentWiring {
        AgentWiring(id: id, installed: installed, binary: installed ? "/bin/\(id)" : nil, recall: recall,
                    autosave: autosave, connect: connect, detail: nil, autorecall: autorecall, autorecallOn: autorecallOn)
    }

    private func setup(_ harness: String, prompt: String) throws -> AgentSetupPrompt {
        let json = #"{"harness": "\#(harness)", "kind": "prompt", "title": "t", "prompt": "\#(prompt)", "argv": [], "display": []}"#
        return try JSONDecoder().decode(AgentSetupPrompt.self, from: Data(json.utf8))
    }

    func testOnlyAgentsFoundOnThisMachineAreRowsInCatalogOrder() throws {
        let add = AgentWiringStep(step: "mcp", display: "claude mcp add cicada", argv: ["claude"], touches: [])
        let recall = AgentWiringStep(step: "recall", display: "recall on", argv: ["claude"], touches: [])
        let answer = AgentWiringResponse(agents: [
            wiring("codex", recall: "on", autosave: "on"),
            wiring("claude-code", connect: [add], autorecall: "off", autorecallOn: [recall]),
            wiring("opencode", installed: false),
            wiring("hermes"),
        ], python: "", repo: "", memory: "")
        let rows = AgentStepRows.rows(wiring: answer, live: ["codex": AgentLiveRow(id: "codex", connected: true)],
                                      setups: ["hermes": try setup("hermes", prompt: "Add Cicada")],
                                      claudeAppInstalled: false)
        XCTAssertEqual(rows.map(\.id), ["claude-code", "codex", "hermes"], "OpenCode is not installed; the Claude app is absent")
        XCTAssertEqual(rows[0].action, .connect([add, recall]), "Connect for me plus Remembers automatically (R-OB12)")
        XCTAssertEqual(rows[1].action, .none, "already calling Cicada")
        XCTAssertTrue(rows[1].connected)
        XCTAssertEqual(rows[2].action, .copy("Add Cicada"))
        XCTAssertEqual(AgentStepRows.status(rows[1], started: false).on, true)
        XCTAssertEqual(AgentStepRows.status(rows[0], started: false).word, "Not connected",
                       "the Agents page's word for the same state, never \"Found\" (ruling 39)")
        XCTAssertFalse(AgentStepRows.status(rows[0], started: false).on)
        XCTAssertEqual(AgentStepRows.status(rows[0], started: true).word, Copy.Status.waiting)
    }

    /// The plugin is the canonical Claude Code door: a plugin-wired Claude Code answers no argv, so nothing is run.
    func testAPluginWiredClaudeCodeIsOfferedNothingToRun() {
        let plugin = AgentWiring(id: "claude-code", installed: true, binary: "/bin/claude", recall: "on", autosave: "on",
                                 connect: [], detail: nil, autorecall: "on", capabilities: ["via": "plugin"])
        let action = AgentStepRows.action(for: AgentCatalog.entry(for: "claude-code")!, wiring: plugin, setups: [:])
        XCTAssertEqual(action, .preparing)
    }

    func testTheClaudeAppIsARowWhenInstalledAndCloudAgentsNever() {
        let rows = AgentStepRows.rows(wiring: AgentWiringResponse(agents: [], python: "", repo: "", memory: ""),
                                      live: [:], setups: [:], claudeAppInstalled: true)
        XCTAssertEqual(rows.map(\.id), ["claude"])
        XCTAssertEqual(rows[0].action, .setUpClaude)
        let cloud = AgentStepRows.rows(wiring: nil, live: ["grok": AgentLiveRow(id: "grok", connected: true)],
                                       setups: [:], claudeAppInstalled: false)
        XCTAssertTrue(cloud.isEmpty, "cloud agents reach Cicada through the step's own rows below the list")
    }

    /// Ruling 39: with no Claude Desktop on this Mac, a Claude seen calling came through the connector: never offered the
    /// Mac app's setup. A row wears its vendor's mark, never a product badge.
    func testAConnectorOnlyClaudeIsConnectedAndEveryRowWearsItsVendorsMark() {
        let rows = AgentStepRows.rows(wiring: AgentWiringResponse(agents: [], python: "", repo: "", memory: ""),
                                      live: ["claude": AgentLiveRow(id: "claude", connected: true, via: "remote")],
                                      setups: [:], claudeAppInstalled: false)
        XCTAssertEqual(rows.map(\.action), [.none])
        XCTAssertTrue(rows.allSatisfy(\.viaRemote))
        XCTAssertEqual(["claude-code", "claude", "codex", "chatgpt"].map(AgentStepRows.umbrellaLogo),
                       ["claude", "claude", "openai", "openai"])
    }

    /// Item 2: no `claude-code` / `codex` mark anywhere in onboarding — only umbrella logos.
    func testOnboardingDrawsNoProductBadge() throws {
        for file in ["Views/Onboarding/AgentsStep.swift", "Views/Onboarding/OnboardingView.swift"] {
            let url = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix(file) })
            let text = try String(contentsOf: url, encoding: .utf8)
            XCTAssertFalse(text.contains("entry.mark"), file)
            XCTAssertFalse(text.contains("AgentMark("), file)
        }
    }

    // MARK: Home's Getting started

    func testHomesGettingStartedFoldsWhatOnboardingCovered() {
        let rows = [GettingStartedRow(id: .browser("chrome"), title: "Chrome", detail: "", state: .on),
                    GettingStartedRow(id: .agent("codex"), title: "Codex", detail: "", state: .working("…")),
                    GettingStartedRow(id: .app("calendar-local"), title: "Calendar", detail: "", state: .off)]
        let before = GettingStartedFold.of(rows: rows, onboarded: false, showsPastChats: true, showsAlsoFound: true)
        XCTAssertEqual(before.openRows.count, 3)
        XCTAssertEqual(before.covered, 0)
        XCTAssertTrue(before.showsPastChats && before.showsAlsoFound)
        let after = GettingStartedFold.of(rows: rows, onboarded: true, showsPastChats: true, showsAlsoFound: true)
        XCTAssertEqual(after.openRows.map(\.title), ["Calendar"], "only open rows stay")
        XCTAssertEqual(after.covered, 2)
        XCTAssertFalse(after.showsPastChats, "Home's first card asked")
        XCTAssertTrue(after.showsAlsoFound, "ruling 124: setup asks about no source, so Home offers them")
        func item(_ id: FoundItemID, _ group: FoundGroup, _ title: String) -> FoundItem {
            FoundItem(id: id, group: group, title: title, isPresent: true, content: .ownArchive, readiness: .ready,
                      opensAnotherApp: false)
        }
        let found = [item(.browser("chrome"), .browsers, "Chrome"), item(.agent("codex"), .agents, "Codex")]
        XCTAssertEqual(GettingStartedFold.offers(found, onboarded: true).map(\.title), ["Chrome"], "setup listed the agents")
        XCTAssertEqual(GettingStartedFold.offers(found, onboarded: false).count, 2)
        XCTAssertEqual(Copy.gsCoveredInSetup(2), "2 things already set up")
    }

    // MARK: The one read as setup closes

    func testItReadsNowOnlyForWhatCameInAndOnlyWhenSomethingCanRead() {
        func dropped(_ state: FoundRowState) -> [SetupRowSnapshot] {
            SetupProgress.snapshots([GettingStartedRow(id: .dropped("a"), title: "ChatGPT history", detail: "", state: state)],
                                    facts: SetupFacts())
        }
        let plan = response(selected: "auto", engine: "claude-cli")
        XCTAssertTrue(FirstRead.readsNow(dropped(.on), plan))
        XCTAssertTrue(FirstRead.readsNow(dropped(.working("…")), plan))
        XCTAssertFalse(FirstRead.readsNow([], plan), "nothing came in: no read")
        XCTAssertFalse(FirstRead.readsNow(dropped(.failed("no")), plan))
        XCTAssertFalse(FirstRead.readsNow(dropped(.on), response(selected: "auto", engine: "none")))
        XCTAssertFalse(FirstRead.readsNow(dropped(.on), nil), "unknown is never an engine")
    }

    // MARK: Words (the brief's bar: under 40 words a step; Agents and Sources add one name per row or tile)

    func testEachStepsFixedWordsStayUnderForty() {
        func words(_ parts: [String]) -> Int {
            // A word has a letter: "—" and a step number are not words.
            parts.joined(separator: " ").split { $0.isWhitespace }.filter { $0.contains { $0.isLetter } }.count
        }
        let welcome = words([Copy.welcomeHello("Verify"), Copy.welcomeLine, Copy.welcomeEditName,
                             Copy.onboardingContinue, Copy.welcomeTryTheDemo, Copy.welcomeSetUpLater])
        let agents = words([Copy.agentsTitle, Copy.FirstMinutes.agentsSubline, Copy.FirstMinutes.whatConnectRuns,
                            Copy.FirstMinutes.nobodyReads, Copy.FirstMinutes.nobodyReadsDetail, Copy.FirstMinutes.choose,
                            Copy.onboardingBack, Copy.onboardingContinue])
        let notch = words([Copy.FirstMinutes.topTitle, Copy.FirstMinutes.notchSubline, Copy.onboardingBack,
                           Copy.FirstMinutes.showMe, Copy.FirstMinutes.notNow, Copy.FirstMinutes.turnOn])
        for (name, n) in [("welcome", welcome), ("agents", agents), ("notch", notch)] {
            XCTAssertLessThan(n, 40, "\(name): \(n) words")
        }
    }

    /// D3 (owner 2026-12-03, amends R-OB1): the topbar's segments say where the person is; "Step n of N" stays only as
    /// their accessibility label, never drawn text.
    func testTheStepCounterIsTheSegmentsLabelNotText() throws {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("Views/Onboarding/OnboardingView.swift") })
        let view = try String(contentsOf: file, encoding: .utf8)
        XCTAssertFalse(view.contains("Text(Copy.onboardingStepOf"), "never drawn")
        XCTAssertTrue(view.contains(".accessibilityLabel(Copy.onboardingStepOf(page.number, of: total))"), "VoiceOver still hears it")
    }
}
