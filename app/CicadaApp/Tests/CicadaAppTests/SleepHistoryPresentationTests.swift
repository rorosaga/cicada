import XCTest
@testable import CicadaApp

/// G125 Task 7 — the consolidation history card's pure presentation layer:
/// how long a cycle took, its one-line summary, and its date, each a static
/// function so the exact wording is asserted without standing up a view.
final class SleepHistoryPresentationTests: XCTestCase {
    private let us = Locale(identifier: "en_US")
    private let december = ISO8601DateFormatter().date(from: "2026-12-01T12:00:00Z")!

    // MARK: durationText

    func testDurationTextIsAnEmDashWhenNoLedgerRowJoined() {
        XCTAssertEqual(SleepHistoryPresentation.durationText(ms: nil), "Unknown")
    }

    func testDurationTextUnderAMinuteIsWholeSeconds() {
        XCTAssertEqual(SleepHistoryPresentation.durationText(ms: 4_200), "4 s")
    }

    func testDurationTextUnderAnHourIsMinutesAndSeconds() {
        XCTAssertEqual(SleepHistoryPresentation.durationText(ms: 252_000), "4 m 12 s")
    }

    func testDurationTextOverAnHourIsHoursAndMinutes() {
        XCTAssertEqual(SleepHistoryPresentation.durationText(ms: 3_700_000), "1 h 2 m")
    }

    // MARK: summaryLine

    private func entry(kind: String = "sleep", created: Int = 0, updated: Int = 0,
                       episodes: Int = 0, engine: String? = nil,
                       authors: [String] = []) throws -> SleepHistoryEntry {
        let engineField = engine.map { "\"engine\":\"\($0)\"," } ?? ""
        let authorsField = authors.map { "\"\($0)\"" }.joined(separator: ",")
        let json = """
        {"commitHash":"abc123","date":"2026-09-01","message":"Sleep cycle 2026-09-01",
         "filesChanged":[],\(engineField)"kind":"\(kind)","entitiesCreated":\(created),
         "entitiesUpdated":\(updated),"episodes":\(episodes),"authors":[\(authorsField)]}
        """
        return try JSONDecoder().decode(SleepHistoryEntry.self, from: Data(json.utf8))
    }

    func testSummaryLineNamesNewAndUpdatedCounts() throws {
        let e = try entry(created: 12, updated: 8)
        XCTAssertEqual(SleepHistoryPresentation.summaryLine(e), "+12 new · 8 updated")
    }

    func testSummaryLineForADecayCommitNamesItAPass() throws {
        // A G85-split decay commit touches entities too, but it is arithmetic,
        // not extraction — the summary must say so rather than claiming "new"/
        // "updated" work an LLM never did.
        let e = try entry(kind: "decay", created: 0, updated: 5)
        XCTAssertEqual(SleepHistoryPresentation.summaryLine(e), "decay pass")
    }

    /// G125 v3 Task 7 (budget row #18) — a cycle's row leads with what it READ
    /// before what it wrote: "2 conversations → +12 new · 8 updated" answers "where
    /// did those entities come from" in the same glance.
    func testSummaryLineLeadsWithTheEpisodeCount() throws {
        XCTAssertEqual(SleepHistoryPresentation.summaryLine(try entry(created: 12, updated: 8, episodes: 2)),
                       "2 conversations → +12 new · 8 updated")
        XCTAssertEqual(SleepHistoryPresentation.summaryLine(try entry(created: 3, updated: 0, episodes: 1)),
                       "1 conversation → +3 new · 0 updated")
    }

    /// P18, and the reason this is not the plan's unconditional prefix: a
    /// commit whose manifest carries no episode count (an older backend, a
    /// cached snapshot, an inbox commit) decodes `episodes` as the field's
    /// DEFAULT zero, and "0 episodes →" would be a fabricated zero standing in
    /// for an unknown. The prefix is drawn only where there is a count.
    func testSummaryLineOmitsAnAbsentEpisodeCountRatherThanDrawingAZero() throws {
        XCTAssertEqual(SleepHistoryPresentation.summaryLine(try entry(created: 12, updated: 8)),
                       "+12 new · 8 updated")
    }

    /// A decay pass reads no episodes at all — the prefix must not appear on it
    /// under any count (G85: it claims no extraction credit).
    func testSummaryLineForADecayCommitStaysAPassEvenWithEpisodes() throws {
        XCTAssertEqual(SleepHistoryPresentation.summaryLine(try entry(kind: "decay", updated: 5, episodes: 3)),
                       "decay pass")
    }

    // MARK: headlineLines — the row never truncates a count (round-2 live check)

    /// The table: what each kind of row says at each width. The live check
    /// caught "18 episodes → +5 new · 929 updat…" in the right column, which
    /// is the row losing precisely the counts it exists to report (R-A11), so
    /// the compact form breaks at the arrow instead of at whichever glyph the
    /// column runs out on.
    func testHeadlineLinesTable() throws {
        let cases: [(name: String, entry: SleepHistoryEntry, wide: [String], compact: [String])] = [
            ("a real cycle",
             try entry(created: 5, updated: 929, episodes: 18),
             ["18 conversations → +5 new · 929 updated"],
             ["18 conversations →", "+5 new · 929 updated"]),
            ("one episode, singular either way",
             try entry(created: 3, updated: 0, episodes: 1),
             ["1 conversation → +3 new · 0 updated"],
             ["1 conversation →", "+3 new · 0 updated"]),
            // Nothing to break: the written half IS the whole headline.
            ("no episode count recorded",
             try entry(created: 12, updated: 8),
             ["+12 new · 8 updated"],
             ["+12 new · 8 updated"]),
            // G85 — arithmetic, not extraction, and two words at any width.
            ("a decay pass",
             try entry(kind: "decay", updated: 5, episodes: 3),
             ["decay pass"],
             ["decay pass"]),
        ]
        for c in cases {
            XCTAssertEqual(SleepHistoryPresentation.headlineLines(c.entry, compact: false), c.wide, c.name)
            XCTAssertEqual(SleepHistoryPresentation.headlineLines(c.entry, compact: true), c.compact, c.name)
        }
    }

    /// The wide form IS `summaryLine` — one wording, so the row, the
    /// VoiceOver sentence (`rowAccessibilityLabel`) and this helper can never
    /// describe the same commit differently.
    func testTheWideHeadlineIsTheSummaryLine() throws {
        for e in [try entry(created: 5, updated: 929, episodes: 18),
                  try entry(created: 12, updated: 8),
                  try entry(kind: "decay", updated: 5)] {
            XCTAssertEqual(SleepHistoryPresentation.headlineLines(e, compact: false),
                           [SleepHistoryPresentation.summaryLine(e)])
        }
    }

    /// Whatever the width, every number the row knows survives into the text —
    /// the property the `.lineLimit(1)` truncation broke. Never an empty line
    /// either: a blank second row would read as a missing value.
    func testNoCountIsLostAtEitherWidth() throws {
        for e in [try entry(created: 5, updated: 929, episodes: 18),
                  try entry(created: 0, updated: 0, episodes: 1),
                  try entry(created: 12, updated: 8)] {
            for compact in [false, true] {
                let lines = SleepHistoryPresentation.headlineLines(e, compact: compact)
                XCTAssertFalse(lines.contains { $0.isEmpty }, "an empty line reads as a missing value")
                let joined = lines.joined(separator: " ")
                XCTAssertTrue(joined.contains("+\(e.entitiesCreated) new"), joined)
                XCTAssertTrue(joined.contains("\(e.entitiesUpdated) updated"), joined)
                if e.episodes > 0 {
                    XCTAssertTrue(joined.contains("\(e.episodes) conversation"), joined)
                }
            }
        }
    }

    // MARK: enginePill

    /// The row's badge slot: which engine ran the cycle, and who authored the
    /// writes. Both are already parsed server-side; neither is invented.
    func testEnginePillNamesTheEngineAndTheAuthor() throws {
        let e = try entry(engine: "claude-cli", authors: ["gpt-5.4-mini"])
        XCTAssertEqual(SleepHistoryPresentation.enginePill(e), "Claude Code (your plan) · gpt-5.4-mini")
    }

    /// A decay or state-snapshot commit legitimately carries no
    /// `Cicada-Engine:` trailer (CLAUDE.md: "omitted entirely rather than
    /// guessed"), so the pill drops its left half rather than defaulting to
    /// whichever engine happens to be configured.
    func testEnginePillDropsItsLeftHalfWhenNoEngineRan() throws {
        XCTAssertEqual(SleepHistoryPresentation.enginePill(try entry(kind: "decay", authors: ["cicada"])),
                       "cicada")
    }

    /// `user` is shown as "you" here for the same reason it is in the expanded
    /// detail — a person reads the raw literal as a model that ran.
    func testEnginePillCallsTheUserYou() throws {
        XCTAssertEqual(SleepHistoryPresentation.enginePill(try entry(authors: ["user"])), "you")
    }

    /// Nothing to say → no pill, never an empty badge.
    func testEnginePillIsNilWhenNeitherHalfIsKnown() throws {
        XCTAssertNil(SleepHistoryPresentation.enginePill(try entry()))
    }

    // MARK: dateText

    func testDateTextFormatsTheGitShortDate() {
        XCTAssertEqual(SleepHistoryPresentation.dateText("2026-09-01", now: december, locale: us), "Sep 1st")
    }

    func testDateTextFallsBackToTheRawStringWhenUnparseable() {
        XCTAssertEqual(SleepHistoryPresentation.dateText("not-a-date"), "not-a-date")
    }

    /// P4: git renders `--date=iso-strict` in the COMMIT's zone. The parser reads
    /// the offset for real and displays in the reader's zone; the tests pin a zone
    /// so they never depend on the runner's locale.
    func testDateAndTimeReadAnIsoStrictStampInTheGivenZone() {
        let utc = TimeZone(identifier: "UTC")!
        XCTAssertEqual(SleepHistoryPresentation.dateText("2026-09-05T21:41:00+00:00", now: december, locale: us, timeZone: utc), "Sep 5th")
        XCTAssertEqual(SleepHistoryPresentation.timeText("2026-09-05T21:41:00+00:00", locale: us, timeZone: utc), "9:41 PM")
        let plus2 = TimeZone(secondsFromGMT: 7200)!
        XCTAssertEqual(SleepHistoryPresentation.timeText("2026-09-05T21:41:00+00:00", locale: us, timeZone: plus2), "11:41 PM")
    }

    /// A legacy `--date=short` value (a cached snapshot, or an older backend) has
    /// no time — `—`, never a fabricated midnight (R-A14).
    func testTimeTextIsADashForALegacyDateOnlyValue() {
        XCTAssertEqual(SleepHistoryPresentation.timeText("2026-09-01"), "")
        XCTAssertEqual(SleepHistoryPresentation.timeText("not-a-date"), "")
    }
}
