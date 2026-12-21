import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// F-09 (round-4 decision 8; R-HO6, R-HO11–R-HO15) — Home's numbers, words and first-time inset as pure rules and
/// source checks, the `HomeLayoutTests` pattern.
@MainActor
final class HomeF09Tests: XCTestCase {
    private func source(_ suffix: String) throws -> String {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix(suffix) }, suffix)
        return try String(contentsOf: file, encoding: .utf8)
    }

    func testTheTipShowsOnlyAfterStartAndNeverAfterItIsHidden() throws {
        XCTAssertFalse(AppearanceTipPolicy.visible(armed: false, dismissed: false))
        XCTAssertTrue(AppearanceTipPolicy.visible(armed: true, dismissed: false))
        XCTAssertFalse(AppearanceTipPolicy.visible(armed: true, dismissed: true), "once hidden it lives only in Settings")
        XCTAssertEqual(AppearanceTipPolicy.dismissedKey, "cicada.home.appearanceTipDismissed")
        let defaults = try XCTUnwrap(TestDefaults.suite("cicada.test.tip.\(UUID().uuidString)"))
        AppearanceTipPolicy.arm(defaults)
        XCTAssertTrue(defaults.bool(forKey: AppearanceTipPolicy.armedKey))
    }

    /// Runs the plans through the spy rather than grepping a source file: the r4-home final review found the arm
    /// folded into the shared `recordGettingStarted` effect, which Home's card also calls, and a string check passed.
    func testTheWelcomesStartArmsTheTipAndTheDemoDoesNot() async {
        for plan in [OnboardingFlow.finishSteps(recorded: []), OnboardingFlow.laterSteps(name: "Ada", ownerSaved: false),
                     OnboardingFlow.laterSteps(name: "Ada", ownerSaved: true)] {
            let fx = FakeSetupEffects()
            await SetupRunner().run(plan, effects: fx)
            XCTAssertEqual(fx.calls.filter { $0 == "armTip" }.count, 1, "\(plan)")
        }
        let demo = FakeSetupEffects()
        await SetupRunner().run(SetupRunner.demoPlan, effects: demo)
        XCTAssertFalse(demo.calls.contains("armTip"), "the demo never arms the tip")
        XCTAssertTrue(demo.calls.contains("createDemoBank"))
    }

    /// Home's *Also found* row calls the effect directly; it records the row and never arms the tip.
    func testTheCardsDirectRecordNeverArmsTheTip() throws {
        let live = try source("Support/LiveSetupEffects.swift")
        let body = try XCTUnwrap(live.range(of: "func recordGettingStarted").map { live[$0.lowerBound...] })
        let record = body.prefix(while: { $0 != "}" })
        XCTAssertFalse(record.contains("AppearanceTipPolicy"), "arming lives in armAppearanceTip, called by SetupRunner")
    }

    /// Owner 2026-10-14 (Home review #4) — the tip is a row of the column, after Needs you, never beside the headline:
    /// that spot sat above everything on a wide window.
    func testTheTipIsARowOfTheColumnNeverBesideIt() throws {
        let home = try source("Views/Home/HomeView.swift")
        XCTAssertFalse(home.contains("AppearanceTipLayout.placement"), "the side placement retired")
        XCTAssertFalse(home.contains(".overlay(alignment: .topTrailing)"))
        XCTAssertTrue(home.contains("if tipShown { AppearanceTip() }"))
    }

    /// Its pickers still fit the narrowest column the tip can sit in (1200 × 800 at 1.4×: the 760 pt column scaled).
    func testTheTipsPickersFitItsCard() throws {
        let saved = CicadaTheme.uiScale
        defer { CicadaTheme.uiScale = saved }
        for scale in [1.0, 1.4] {
            CicadaTheme.uiScale = scale
            let room = CicadaTheme.scaled(264 - 2 * AppearanceTipLayout.padding)
            let pickers: [AnyView] = [
                AnyView(PillPicker(title: Copy.appearance, selection: .constant(AppearancePreference.system),
                                   options: AppearancePreference.allCases.map { PillOption(value: $0, label: $0.label) },
                                   compact: true)),
            ]
            for picker in pickers {
                let width = try XCTUnwrap(ImageRenderer(content: picker.fixedSize()).nsImage).size.width
                XCTAssertLessThanOrEqual(width, room + 0.5, "at \(scale)× the pills need \(width) of \(room) pt")
            }
        }
    }

    func testTodayAndNeedsYouSayF09sWords() {
        let us = Locale(identifier: "en_US")
        XCTAssertEqual(Copy.homeOriginCount("Chrome", 2_104, locale: us), "Chrome 2,104")
        XCTAssertEqual(Copy.homeNeedsYouCount(3, locale: us), "Needs you · 3")
        XCTAssertEqual(Copy.homeNeedsYouCount(0, locale: us), "Needs you")
        XCTAssertEqual(Copy.homeTodayAccessibility(2_540, origins: [("Chrome", 2_104), ("Calendar", 312)], locale: us),
                       "2,540 captured today, mostly Chrome 2,104, Calendar 312")
        for text in Copy.sceneLabels {
            XCTAssertLessThanOrEqual(text.count, 60, text)
        }
        for text in Copy.sceneLabels + Copy.sceneSentences {
            XCTAssertFalse(text.lowercased().contains("claim"), text)
            XCTAssertFalse(text.contains("$"), text)
            XCTAssertFalse(text.lowercased().contains("token"), text)
        }
    }

    func testTodayIsOneRowToSourcesAndNeedsYouIsTheInboxsIconRows() throws {
        let sections = try source("Views/Home/HomeSections.swift")
        XCTAssertTrue(sections.contains("selectedTab = .sources"), "R-HO11 — Today opens Sources")
        XCTAssertFalse(sections.contains("routeToSourceDetail"), "R-HO11 — one row, one link")
        // Ruling 48 (1) superseded R-HO12's glyph rows: a row leads with its page's picture, the plain question, its
        // reason and the page as a link; *All N questions* replaced *Open Inbox*.
        XCTAssertTrue(sections.contains("EntityPicture(id: row.entityId"), "ruling 48 (1) — the page leads the row")
        // ROR-118 (round 1, Home): ONE question leads in one card; Catch me up and *All N questions* are its foot.
        XCTAssertFalse(sections.contains("QuietLink(title: Copy.Catchup.allQuestions(total)"), "round 4 — Answer lands in the list")
        // Round 5 — Answer is the surface's one accent primary (DR-5 (2)); the neutral twin stays for the first week, when
        // Getting started's own read pill is the primary.
        XCTAssertTrue(sections.contains("PrimaryActionButton(title: Copy.Catchup.answer"), "round 5 — the next act of a question that has to be opened")
        XCTAssertTrue(sections.contains("InPlaceAnswerButtons("), "owner 2026-12-21 — a question's own answers take Answer's place")
        XCTAssertTrue(sections.contains("NeutralButton(title: Copy.Catchup.answer"), "round 5 — never two primaries while setup is up")
        XCTAssertTrue(sections.contains("LeadQuestionCard("), "ROR-118 — one question leads, Catch me up in its foot")
        XCTAssertTrue(sections.contains("NeutralButton(title: Copy.Catchup.title"), "ruling 48 (1) — Catch me up stays, a button beside Answer (round 5)")
        XCTAssertTrue(sections.contains("leading: AnyView(WormFace(mood: .idle, size: 18))"), "2026-11-06 — the small worm head is Catch me up's mark, never a bubble")
        XCTAssertFalse(sections.contains("bubble.left"), "no chat bubble on Home")
        XCTAssertFalse(sections.contains("struct CatchupBlock"), "the second card is gone: nothing says the same thing twice")
        XCTAssertFalse(sections.contains("OriginMark(origin: chip.mark, size: CicadaTheme.scaled(14))"))
        XCTAssertTrue(try source("Views/Home/HomeView.swift").contains("LastReadSection("), "R-HO13 — Last read stays")
    }
}
