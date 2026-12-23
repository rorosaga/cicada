import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G118 slice 4: "What Cicada decided" on a page's Sources card. The wire (`decisions[]` of
/// `GET /entities/{id}/sources/overview`, `page-sources-3`, `DecisionWhy` in `api/models/schemas.py`), its words, the
/// empty case, and offscreen renders for review (written only when `PAGE_DECISIONS_RENDER_DIR` names a folder).
/// Every value here is synthetic.
final class PageDecisionsTests: DatedTestCase {
    private let en = Locale(identifier: "en_US")

    static let rowsJSON = #"""
    [
      {"what": "close", "why": "a newer conversation says the office moved to Porto in November, which replaces the older line",
       "by": "claude-sonnet-5-5", "byKind": "model", "at": "2026-12-03", "engine": "claude-plan",
       "claim": "clm_based_in_1", "text": "[[alpha-co]] is based in Lisbon"},
      {"what": "merge", "why": "both pages name the same founder and the same product; later chats use the short name",
       "by": "claude-haiku-5-5", "byKind": "model", "at": "2026-12-02", "ref": "Alpha Company"},
      {"what": "fold", "why": "said in full by: alpha-co uses sqlite-vec for search", "by": "claude-sonnet-5-5",
       "byKind": "model", "at": "2026-11-30", "rule": "fact_fold", "ref": "alpha-co uses sqlite"},
      {"what": "archive", "why": "not mentioned since 2026-06-01; its confidence fell to 0.12, under the archive line 0.15",
       "by": "cicada", "byKind": "rule", "at": "2026-11-28", "rule": "decay"}
    ]
    """#

    static func overview(decisions: String = rowsJSON) throws -> PageSourcesOverview {
        let json = #"{"entityId": "alpha-co", "entityType": "company", "decisions": \#(decisions)}"#
        return try JSONDecoder().decode(PageSourcesOverview.self, from: Data(json.utf8))
    }

    // MARK: The wire

    func testTheDecisionsDecodeWithWhoDecidedAndWhen() throws {
        let o = try Self.overview()
        XCTAssertEqual(o.decisions.map(\.kind), [.close, .merge, .fold, .archive])
        let close = o.decisions[0]
        XCTAssertEqual(close.by, "claude-sonnet-5-5")
        XCTAssertFalse(close.isRule)
        XCTAssertEqual(close.at, "2026-12-03")
        XCTAssertEqual(close.claim, "clm_based_in_1")
        XCTAssertTrue(o.decisions[3].isRule)
        XCTAssertEqual(o.decisions[1].ref, "Alpha Company")
    }

    func testAPageWithNoDecisionDrawsNothingNew() throws {
        XCTAssertFalse(PageDecisionWords.shows(try Self.overview(decisions: "[]")))
        XCTAssertFalse(PageDecisionWords.shows(PageSourcesOverview(entityId: "x")))
        XCTAssertFalse(PageDecisionWords.shows(nil))
        // An older backend's overview has no key at all.
        let old = try JSONDecoder().decode(PageSourcesOverview.self, from: Data(#"{"entityId": "x"}"#.utf8))
        XCTAssertEqual(old.decisions, [])
    }

    func testAMalformedRowCostsOnlyItself() throws {
        let rows = #"[{"what": "archive", "by": "cicada"}, 7, {"what": "archive", "why": "faded", "by": "cicada"}, {"what": "close", "why": "  "}]"#
        let o = try Self.overview(decisions: rows)
        XCTAssertEqual(o.decisions.count, 2, "a row without a why, and a number, drop; the rest stay")
        XCTAssertEqual(PageDecisionWords.rows(o).map(\.why), ["faded"], "a blank why draws no row")
    }

    func testAnOlderRowWithoutByKindReadsTheRuleFromItsAuthor() throws {
        let o = try Self.overview(decisions: #"[{"what": "archive", "why": "faded", "by": "cicada"}, {"what": "close", "why": "newer", "by": "some-model-1"}]"#)
        XCTAssertEqual(o.decisions.map(\.isRule), [true, false])
    }

    func testTheHistoryTabShowsThemUnderAllAndSleepOnly() throws {
        let d = try Self.overview().decisions
        XCTAssertTrue(EntityHistoryView.showsDecisions(d, under: nil))
        XCTAssertTrue(EntityHistoryView.showsDecisions(d, under: .sleep))
        XCTAssertFalse(EntityHistoryView.showsDecisions(d, under: .you))
        XCTAssertFalse(EntityHistoryView.showsDecisions(d, under: .agents))
        XCTAssertFalse(EntityHistoryView.showsDecisions([], under: nil), "a page with none draws nothing new")
    }

    /// A page whose only change is upkeep (All draws no change row), and one with no change at all: with decisions on
    /// screen neither says "nothing", and each chip counts what its tab draws.
    func testATabShowingDecisionsAndNoHistoryRowIsNotEmpty() throws {
        let d = try Self.overview().decisions
        let upkeep = HistoryBucket.filter(try PageHistoryTests.rows(), .upkeep)
        XCTAssertEqual(upkeep.count, 1)
        let tabs: [HistoryBucket?] = [nil] + HistoryBucket.allCases.map { Optional($0) }

        for rows in [upkeep, []] {
            XCTAssertNil(EntityHistoryView.emptyLine(rows, decisions: d, under: nil))
            XCTAssertNil(EntityHistoryView.emptyLine(rows, decisions: d, under: .sleep))
            let counts = HistoryBucket.counts(rows, decisions: d.count)
            for tab in tabs {
                let drawn = HistoryBucket.filter(rows, tab).count
                    + (EntityHistoryView.showsDecisions(d, under: tab) ? d.count : 0)
                XCTAssertEqual(counts[tab], drawn, "\(String(describing: tab))")
            }
        }
        // A tab that does not show them keeps its own line, and so does a page with no decision.
        XCTAssertEqual(EntityHistoryView.emptyLine(upkeep, decisions: d, under: .you), .noneHere)
        XCTAssertEqual(EntityHistoryView.emptyLine(upkeep, decisions: [], under: nil), .noneHere)
        XCTAssertEqual(EntityHistoryView.emptyLine([], decisions: [], under: nil), .noCommits)
        XCTAssertNil(EntityHistoryView.emptyLine(upkeep, decisions: [], under: .upkeep))
    }

    // MARK: Words

    func testEachDecisionIsSaidInWords() throws {
        let d = try Self.overview().decisions
        XCTAssertEqual(d.map { PageDecisionWords.title($0) }, [
            "Closed: [[alpha-co]] is based in Lisbon",
            "Joined Alpha Company into this page",
            "Folded a repeated line: alpha-co uses sqlite",
            "Archived this page",
        ])
        XCTAssertEqual(PageDecisionWords.title(PageDecision(what: "merge", why: "w", by: "m")),
                       "Joined another page into this one")
        XCTAssertEqual(PageDecisionWords.title(PageDecision(what: "close", why: "w", by: "m")), "Closed a belief")
        XCTAssertEqual(PageDecisionWords.title(PageDecision(what: "rename", why: "w", by: "m")), "Changed this page")
    }

    func testTheDetailNamesTheModelOrARuleAndTheDay() throws {
        let d = try Self.overview().decisions
        XCTAssertEqual(PageDecisionWords.detail(d[0], locale: en), "claude-sonnet-5-5 · Dec 3rd")
        XCTAssertEqual(PageDecisionWords.detail(d[3], locale: en), "By a rule · Nov 28th")
        XCTAssertEqual(PageDecisionWords.avatarKind(d[0]), "model")
        XCTAssertEqual(PageDecisionWords.avatarKind(d[3]), "system")
        XCTAssertEqual(PageDecisionWords.detail(PageDecision(what: "close", why: "w", by: "m"), locale: en), "m")
    }

    func testTheCopyKeepsTheHouseRules() throws {
        let words = [Copy.PageSources.decidedLabel, Copy.PageSources.decidedNote, Copy.PageSources.decidedHelp,
                     Copy.PageSources.decidedArchived, Copy.PageSources.decidedByRule]
            + (try Self.overview().decisions.map { PageDecisionWords.title($0) })
        for w in words {
            XCTAssertFalse(w.contains("—"), w)
            XCTAssertFalse(w.contains("!"), w)
        }
    }

    // MARK: Layout

    /// DR-36 / DR-70: at the column floor, at every zoom, the section never wants more than its column.
    @MainActor
    func testTheSectionNeverWantsMoreThanItsColumn() throws {
        defer { CicadaTheme.uiScale = 1.0 }
        let decisions = try Self.overview().decisions
        for scale in [0.8, 1.0, 1.4] {
            CicadaTheme.uiScale = scale
            let width = GraphColumns.entityMin * CGFloat(scale)
            let renderer = ImageRenderer(content: WhatCicadaDecidedSection(decisions: decisions)
                .frame(width: width, alignment: .leading).environment(Self.store()))
            renderer.proposedSize = ProposedViewSize(width: width, height: nil)
            let size = try XCTUnwrap(renderer.nsImage).size
            XCTAssertLessThanOrEqual(size.width, width + 0.5, "\(scale): \(size.width)")
        }
    }

    /// Offscreen review renders (never the app): the whole Sources card of a synthetic page with decisions, in light
    /// and dark, and the same page with six decisions (five shown).
    @MainActor
    func testRenderTheSectionForReview() throws {
        guard let dir = ProcessInfo.processInfo.environment["PAGE_DECISIONS_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set PAGE_DECISIONS_RENDER_DIR to write the review renders")
        }
        try FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        defer { CicadaTheme.mode = .dark; CicadaTheme.uiScale = 1.0 }
        CicadaTheme.uiScale = 1.0
        let width: CGFloat = 560
        let more = String(Self.rowsJSON.trimmingCharacters(in: .whitespacesAndNewlines).dropLast())
            + #", {"what": "close", "why": "the person said the trial ended", "by": "claude-haiku-5-5", "at": "2026-11-20", "text": "alpha-co is on a trial plan"},"#
            + #" {"what": "close", "why": "a later chat says the team grew to twelve", "by": "claude-haiku-5-5", "at": "2026-11-18", "text": "alpha-co has eight people"}]"#
        for mode in [AppColorScheme.light, .dark] {
            CicadaTheme.mode = mode
            for (name, overview) in [("four", try Self.overview()), ("six", try Self.overview(decisions: more))] {
                let card = PageSourcesSection(entityId: overview.entityId, entityType: .company, overview: overview,
                                              sourcesLoaded: true, sources: .constant([]),
                                              provenance: .loaded(EntityProvenance(entityId: overview.entityId)))
                    .frame(width: width, alignment: .leading)
                    .padding(16)
                    .background(CicadaTheme.bgBase)
                    .environment(\.colorScheme, mode == .dark ? .dark : .light)
                    .environment(Self.store())
                    .environment(AppRouter())
                    .environment(ProvenanceRouter())
                let renderer = ImageRenderer(content: card)
                renderer.proposedSize = ProposedViewSize(width: width + 32, height: nil)
                renderer.scale = 2
                let image = try XCTUnwrap(renderer.nsImage)
                let png = try XCTUnwrap(NSBitmapImageRep(data: try XCTUnwrap(image.tiffRepresentation))?
                    .representation(using: .png, properties: [:]))
                try png.write(to: URL(fileURLWithPath: dir)
                    .appendingPathComponent("what-cicada-decided-\(name)-\(mode == .dark ? "dark" : "light").png"))
            }
        }
    }

    @MainActor private static func store() -> Store {
        Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)),
              api: FakeSyncAPI())
    }
}
