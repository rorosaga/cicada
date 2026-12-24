import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Rules a rendered view cannot show, held as source checks (the `HomeF09Tests` pattern).
final class OnboardingSourceTests: XCTestCase {
    func source(_ suffix: String) throws -> String {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix(suffix) }, suffix)
        return try String(contentsOf: file, encoding: .utf8)
    }

    /// Ruling 58 — a new memory still starts from an export, and nothing in the app asks for another one or looks for it.
    func testANewMemoryIsOfferedAnImportAndExportsAreOneTime() throws {
        // Ruling 124: Home's one card brings another AI app's memory in; a dropped export still starts on Hello.
        XCTAssertTrue(try source("Views/Home/HomeStartCard.swift").contains("MemoryImportFlow(model: model)"))
        XCTAssertTrue(try source("Views/Onboarding/OnboardingView.swift").contains("runner.start(.dropped(id)"))
        for file in try ThemeTokenTests.swiftSources() {
            let text = try String(contentsOf: file, encoding: .utf8)
            for gone in ["ExportHabit", "ExportArrivalWatcher", "WeeklyReminderItems", "offerArrival"] {
                XCTAssertFalse(text.contains(gone), "\(gone) in \(file.lastPathComponent)")
            }
            let isReminders = file.lastPathComponent == "Reminders.swift"
            if !isReminders { XCTAssertFalse(text.contains("cicada.exportWeekly"), file.lastPathComponent) }
            XCTAssertFalse(text.contains("FSEventStream") && text.contains("Downloads"), file.lastPathComponent)
        }
    }

    /// R-OB5 (kept by v2) — an untouched step keeps the configured engine: the Intelligence step writes only from a
    /// click inside a row (`IntelligenceRow`'s Sign in / Verify / Use), never on appear, Continue or Skip.
    func testTheIntelligenceStepWritesOnlyFromARowsClick() throws {
        let text = try source("Views/Onboarding/IntelligenceStep.swift")
        XCTAssertTrue(text.contains("IntelligenceRow("), "Settings → Intelligence's own row")
        XCTAssertEqual(text.components(separatedBy: "engineVM.apply(").count - 1, 1, "only Use writes")
        XCTAssertTrue(text.contains("private func use("))
        XCTAssertFalse(text.contains("kind == \"local\""), "D1: a local model is never pitched")
        for write in [".set(mode:", "saveEngine", "PUT"] { XCTAssertFalse(text.contains(write), write) }
    }

    /// R-OB12 — onboarding's Connect bundles Remembers automatically; Settings' Agents never does (R-H11). Connect for
    /// me runs only through `AgentConnect.run` with the one wiring answer's binaries (R-FA15), its commands shown first.
    func testOnlyOnboardingBundlesRecallAndConnectRunsSettingsOwnPath() throws {
        XCTAssertTrue(try source("Support/OnboardingSteps.swift").contains("AgentSteps.recallSteps(for: wiring)"))
        let step = try source("Views/Onboarding/AgentsStep.swift")
        XCTAssertTrue(step.contains("AgentConnect.run(steps, runtime: runtime, binaries: binaries)"))
        XCTAssertTrue(step.contains("CommandBox(command:"), "the commands are shown before Run")
        XCTAssertFalse(try source("Views/Connect/ConnectView.swift").contains("bundleAutoRecall"))
    }

    /// Seam 1 — the one door opens the paged flow; the demo is still `SetupRunner.demoPlan` (seam 2).
    func testTheGateAndTheDoorsRaiseThePagedFlow() throws {
        let content = try source("/ContentView.swift")
        XCTAssertTrue(content.contains("OnboardingView(mode: welcomeMode"))
        XCTAssertFalse(content.contains("WelcomeView("))
        XCTAssertTrue(try source("Views/Onboarding/OnboardingView.swift").contains("SetupRunner.demoPlan"))
    }

    /// R-OB2 — Get started runs the owner PUT alone and first; nothing else before it.
    func testGetStartedRunsTheOwnerSaveBeforeAnythingStarts() throws {
        let text = try source("Views/Onboarding/OnboardingView.swift")
        XCTAssertTrue(text.contains("OnboardingFlow.beginSteps(name:"))
        let tick = try XCTUnwrap(text.range(of: "private func startDrops(")).upperBound
        XCTAssertTrue(text[tick...].prefix(200).contains("guard ownerSaved"), "no drop starts before the owner is saved")
    }

    /// DR-60 — ⏎ never animates.
    func testReturnAdvancesWithTheKeyboardInput() throws {
        let text = try source("Views/Onboarding/OnboardingView.swift")
        XCTAssertTrue(text.contains(".onKeyPress(.return)"))
        XCTAssertTrue(text.contains("advance(.keyboard)"))
    }

    /// Owner 2026-10-16 — onboarding's illustration is the study room, not a painting (R-OB20's pane retired).
    func testTheOnboardingIllustrationIsTheRoom() throws {
        XCTAssertTrue(try source("Views/Onboarding/OnboardingRoom.swift").contains("SceneryRoomArt("))
        XCTAssertFalse(try source("Views/Onboarding/OnboardingView.swift").contains("PaintedScene"))
    }
}
