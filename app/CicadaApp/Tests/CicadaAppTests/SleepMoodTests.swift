import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G106 amendment: the Sleep debt model's pure Swift-side logic —
/// SSE-vs-REST resolution, mood derivation, and the bracket-text/color
/// presentation. Every case asserts an exact value, not just "didn't throw".
final class SleepMoodTests: XCTestCase {

    // MARK: Fixtures

    /// `SleepStatusResponse` only has `init(from:)` (Codable), so fixtures
    /// round-trip through JSON — mirrors `SleepViewModelTests.sleepStatus`.
    private func status(
        status: String = "idle", stage: Int = 0,
        unprocessedCount: Int = 0, restedPct: Int? = 100,
        volumePct: Int = 0, agePct: Int = 0, hasRunBefore: Bool = true,
        hoursSinceLastCycle: Double? = 0, progressPct: Int? = nil,
        error: String? = nil
    ) throws -> SleepStatusResponse {
        let restedJSON = restedPct.map(String.init) ?? "null"
        let hoursJSON = hoursSinceLastCycle.map { String($0) } ?? "null"
        let progressJSON = progressPct.map(String.init) ?? "null"
        let errorJSON = error.map { "\"\($0)\"" } ?? "null"
        let json = """
        {"status":"\(status)","cycleId":null,"startedAt":null,"progress":null,"error":\(errorJSON),
         "indexWarning":null,"stage":\(stage),"totalStages":5,"episodesTotal":0,
         "entitiesCreated":0,"entitiesUpdated":0,"relationshipsCreated":0,"skillsDetected":0,
         "progressPct":\(progressJSON),
         "debt":{"unprocessedCount":\(unprocessedCount),"oldestUnprocessedAgeHours":null,
                 "hoursSinceLastCycle":\(hoursJSON),"hasRunBefore":\(hasRunBefore),
                 "volumePct":\(volumePct),"agePct":\(agePct),"restedPct":\(restedJSON)}}
        """
        return try JSONDecoder().decode(SleepStatusResponse.self, from: Data(json.utf8))
    }

    private func debtView(
        restedPct: Int? = 100, volumePct: Int = 0, agePct: Int = 0,
        unprocessedCount: Int = 0, hasRunBefore: Bool = true, hoursSinceLastCycle: Double? = 0
    ) -> SleepDebtView {
        SleepDebtView(restedPct: restedPct, volumePct: volumePct, agePct: agePct,
                      unprocessedCount: unprocessedCount, hasRunBefore: hasRunBefore,
                      hoursSinceLastCycle: hoursSinceLastCycle)
    }

    // MARK: resolveSleepDebt — SSE-first, REST fallback

    func test_resolveSleepDebt_prefersSSE_whenItCarriesAnUnprocessedCount() throws {
        let sse = SleepEventPayload(status: "idle", restedPct: 42, volumePct: 10, agePct: 20,
                                     unprocessedCount: 7, hasRunBefore: true, hoursSinceLastCycle: 5)
        let st = try status(unprocessedCount: 99, restedPct: 1)   // deliberately different
        let resolved = resolveSleepDebt(sse: sse, status: st)
        XCTAssertEqual(resolved?.unprocessedCount, 7, "SSE's own full reading wins, not a hybrid")
        XCTAssertEqual(resolved?.restedPct, 42)
    }

    func test_resolveSleepDebt_fallsBackToREST_whenSSEHasNoUnprocessedCount() throws {
        // An SSE payload predating this field (or mid-reconnect) decodes
        // `unprocessedCount` as nil — must not partially trust it.
        let sse = SleepEventPayload(status: "idle")
        let st = try status(unprocessedCount: 3, restedPct: 55)
        let resolved = resolveSleepDebt(sse: sse, status: st)
        XCTAssertEqual(resolved?.unprocessedCount, 3)
        XCTAssertEqual(resolved?.restedPct, 55)
    }

    func test_resolveSleepDebt_fallsBackToREST_whenSSEIsNilEntirely() throws {
        let st = try status(unprocessedCount: 9, restedPct: 12)
        let resolved = resolveSleepDebt(sse: nil, status: st)
        XCTAssertEqual(resolved?.unprocessedCount, 9)
    }

    func test_resolveSleepDebt_isNil_whenNeitherSourceHasAnything() {
        XCTAssertNil(resolveSleepDebt(sse: nil, status: nil))
    }

    func test_resolveProgressPct_prefersSSE_thenFallsBackToREST() throws {
        let sseWithProgress = SleepEventPayload(status: "running", progressPct: 33)
        let st = try status(progressPct: 80)
        XCTAssertEqual(resolveProgressPct(sse: sseWithProgress, status: st), 33)

        let sseWithout = SleepEventPayload(status: "running")
        XCTAssertEqual(resolveProgressPct(sse: sseWithout, status: st), 80)
        XCTAssertNil(resolveProgressPct(sse: nil, status: nil))
    }

    // MARK: deriveSleepPageMood

    func test_mood_isAwake_whenStatusIsNil() {
        XCTAssertEqual(deriveSleepPageMood(status: nil, debt: nil, justFinishedAt: nil), .awake)
    }

    func test_mood_isSleeping_wheneverACycleIsRunning_regardlessOfDebt() throws {
        let st = try status(status: "running", stage: 2)   // 2 COMPLETED → stage 3 active (R-Z14)
        let mood = deriveSleepPageMood(status: st, debt: debtView(restedPct: 0, unprocessedCount: 50),
                                        justFinishedAt: nil)
        XCTAssertEqual(mood, .sleeping(stage: 3))
    }

    func test_mood_sleepingStageIsClampedTo1To5() throws {
        let low = try status(status: "running", stage: 0)
        XCTAssertEqual(deriveSleepPageMood(status: low, debt: nil, justFinishedAt: nil), .sleeping(stage: 1))
        let high = try status(status: "running", stage: 9)
        XCTAssertEqual(deriveSleepPageMood(status: high, debt: nil, justFinishedAt: nil), .sleeping(stage: 5))
    }

    func test_mood_isDigesting_within6sOfJustFinished() throws {
        let st = try status(status: "idle")
        let now = Date()
        let mood = deriveSleepPageMood(status: st, debt: debtView(unprocessedCount: 0),
                                        justFinishedAt: now.addingTimeInterval(-3), now: now)
        XCTAssertEqual(mood, .digesting)
    }

    /// Track Z §6.5 / design §13.2: `SleepView` stamps `justFinishedAt` on
    /// ANY running→idle edge, so a CANCELLED cycle used to chew for six
    /// seconds and read "digesting". A cancel files nothing; it never chews.
    func test_mood_isNotDigesting_afterACancelledCycle() throws {
        let now = Date()
        let cancelled = try JSONDecoder().decode(SleepStatusResponse.self,
                                                 from: Data(#"{"status":"idle","cancelled":true}"#.utf8))
        XCTAssertEqual(deriveSleepPageMood(status: cancelled, debt: debtView(unprocessedCount: 0),
                                           justFinishedAt: now.addingTimeInterval(-1), now: now), .happy)
        let completed = try status(status: "idle")
        XCTAssertEqual(deriveSleepPageMood(status: completed, debt: debtView(unprocessedCount: 0),
                                           justFinishedAt: now.addingTimeInterval(-1), now: now), .digesting,
                       "a completed cycle still chews")
    }

    func test_mood_digestingWindowExpiresAt6Seconds() throws {
        let st = try status(status: "idle")
        let now = Date()
        let mood = deriveSleepPageMood(status: st, debt: debtView(unprocessedCount: 0),
                                        justFinishedAt: now.addingTimeInterval(-7), now: now)
        XCTAssertNotEqual(mood, .digesting)
    }

    func test_mood_isHappy_whenQueueIsEmpty() throws {
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(status: st, debt: debtView(unprocessedCount: 0),
                                        justFinishedAt: nil)
        XCTAssertEqual(mood, .happy)
    }

    func test_mood_isHungry_whenRestedPctAtOrBelow20() throws {
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(
            status: st,
            debt: debtView(restedPct: 20, unprocessedCount: 30, hoursSinceLastCycle: 1),
            justFinishedAt: nil
        )
        XCTAssertEqual(mood, .hungry)
    }

    func test_mood_isNotHungry_atRestedPct21() throws {
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(
            status: st,
            debt: debtView(restedPct: 21, unprocessedCount: 30, hoursSinceLastCycle: 1),
            justFinishedAt: nil
        )
        XCTAssertNotEqual(mood, .hungry)
    }

    func test_mood_isHungry_whenGapExceeds48HoursEvenWithHighRestedPct() throws {
        // A pathological but real case: rested% still looks fine (e.g. a
        // small queue that just arrived) but Sleep hasn't run in ages.
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(
            status: st,
            debt: debtView(restedPct: 90, unprocessedCount: 2, hoursSinceLastCycle: 49),
            justFinishedAt: nil
        )
        XCTAssertEqual(mood, .hungry)
    }

    func test_mood_isNotHungry_atExactly48Hours() throws {
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(
            status: st,
            debt: debtView(restedPct: 90, unprocessedCount: 2, hoursSinceLastCycle: 48),
            justFinishedAt: nil
        )
        XCTAssertNotEqual(mood, .hungry)
    }

    /// G125 R2: the Sleep page reads a non-empty, non-overdue queue as
    /// `.reading`, never `.curious` — `.curious` on this page would collide
    /// with the menu bar's own meaning of the case (pending inbox items).
    func test_mood_isReading_withModerateDebt_notCurious() throws {
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(
            status: st,
            debt: debtView(restedPct: 80, unprocessedCount: 3, hoursSinceLastCycle: 5),
            justFinishedAt: nil
        )
        XCTAssertEqual(mood, .reading)
        XCTAssertNotEqual(mood, .curious(count: 3))
    }

    /// G125 R2: `Store.intakeInFlight` forces `.reading` even with an
    /// as-yet-unrefreshed queue of 0 — the worm is visibly consuming what
    /// just landed, before the next `/sleep/status` fetch catches up.
    func test_mood_intakeInFlight_forcesReading_evenWithEmptyQueue() throws {
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(
            status: st, debt: debtView(unprocessedCount: 0), justFinishedAt: nil, intakeInFlight: true
        )
        XCTAssertEqual(mood, .reading)
    }

    /// G125 R2: `intakeInFlight` never outranks a cycle that is actually
    /// running — sleeping is a fact about the present, intake-in-flight is
    /// only a hint about what is about to be queued.
    func test_mood_intakeInFlight_neverOutranksARunningCycle() throws {
        let st = try status(status: "running", stage: 3)   // 3 COMPLETED → stage 4 active (R-Z14)
        let mood = deriveSleepPageMood(status: st, debt: nil, justFinishedAt: nil, intakeInFlight: true)
        XCTAssertEqual(mood, .sleeping(stage: 4))
    }

    /// Unchanged by the reading/curious swap: a large-debt or long-gap
    /// backlog still reads as `.hungry`, never `.reading`.
    func test_mood_isStillHungry_whenOverdue_notReading() throws {
        let st = try status(status: "idle")
        let mood = deriveSleepPageMood(
            status: st,
            debt: debtView(restedPct: 10, unprocessedCount: 40, hoursSinceLastCycle: 60),
            justFinishedAt: nil
        )
        XCTAssertEqual(mood, .hungry)
    }

    func test_mood_isAwake_whenIdleWithNoDebtReadingYet() throws {
        let st = try status(status: "idle")
        XCTAssertEqual(deriveSleepPageMood(status: st, debt: nil, justFinishedAt: nil), .awake)
    }

    // MARK: sleepDebtBracketText

    func test_bracketText_awake() {
        XCTAssertEqual(sleepDebtBracketText(.awake, debt: nil), "[ awake ]")
    }

    func test_bracketText_sleeping() {
        XCTAssertEqual(sleepDebtBracketText(.sleeping(stage: 2), debt: nil), "[ sleeping · stage 2 of 5 ]")
    }

    func test_bracketText_digesting() {
        XCTAssertEqual(sleepDebtBracketText(.digesting, debt: nil), "[ digesting ]")
    }

    func test_bracketText_happy() {
        XCTAssertEqual(sleepDebtBracketText(.happy, debt: nil), "[ caught up ]")
    }

    func test_bracketText_curious_pluralizesCorrectly() {
        XCTAssertEqual(sleepDebtBracketText(.curious(count: 47), debt: nil), "[ 47 conversations behind ]")
        XCTAssertEqual(sleepDebtBracketText(.curious(count: 1), debt: nil), "[ 1 conversation behind ]")
    }

    func test_bracketText_hungry_withEpisodesQueued() {
        let debt = debtView(unprocessedCount: 30)
        XCTAssertEqual(sleepDebtBracketText(.hungry, debt: debt), "[ 30 conversations behind, overdue ]")
    }

    func test_bracketText_hungry_withNoEpisodesButLongGap() {
        let debt = debtView(unprocessedCount: 0)
        XCTAssertEqual(sleepDebtBracketText(.hungry, debt: debt),
                       "[ overdue, hasn't consolidated in a while ]")
    }

    func test_bracketText_hungry_withNilDebt() {
        XCTAssertEqual(sleepDebtBracketText(.hungry, debt: nil),
                       "[ overdue, hasn't consolidated in a while ]")
    }

    func test_bracketText_error() {
        XCTAssertEqual(sleepDebtBracketText(.error, debt: nil), "[ last cycle failed ]")
    }

    func test_bracketText_reading_withCount() {
        let debt = debtView(unprocessedCount: 12)
        XCTAssertEqual(sleepDebtBracketText(.reading, debt: debt), "[ 12 to read ]")
    }

    func test_bracketText_reading_withNilDebt() {
        XCTAssertEqual(sleepDebtBracketText(.reading, debt: nil), "[ 0 to read ]")
    }

    func test_bracketColor_readingIsTextSecondary() {
        XCTAssertEqual(sleepDebtBracketColor(.reading), CicadaTheme.textSecondary)
    }

    func test_bracketColor_errorIsDanger() {
        XCTAssertEqual(sleepDebtBracketColor(.error), CicadaTheme.danger)
    }

    func test_mood_errorWhenLastCycleFailedAndIdle() throws {
        let failed = try status(status: "idle", unprocessedCount: 4, restedPct: 60, error: "RuntimeError: boom")
        XCTAssertEqual(deriveSleepPageMood(status: failed, debt: debtView(restedPct: 60, unprocessedCount: 4), justFinishedAt: nil), .error)
        XCTAssertEqual(deriveSleepPageMood(status: failed, debt: nil, justFinishedAt: Date()), .error, "error beats digesting")
        let running = try status(status: "running", stage: 1, error: "stale error from the previous cycle")
        XCTAssertEqual(deriveSleepPageMood(status: running, debt: nil, justFinishedAt: nil), .sleeping(stage: 2), "a running cycle outranks a stale error")
    }

    // MARK: sleepDebtBracketColor

    func test_bracketColor_hungryIsWarningNeverDanger() {
        XCTAssertEqual(sleepDebtBracketColor(.hungry), CicadaTheme.warning)
        XCTAssertNotEqual(sleepDebtBracketColor(.hungry), CicadaTheme.danger)
    }

    func test_bracketColor_happyIsSuccess() {
        XCTAssertEqual(sleepDebtBracketColor(.happy), CicadaTheme.success)
    }

    // MARK: resolveOriginCounts (G125 Task 7 — same SSE-first, REST-fallback
    // precedence as resolveSleepDebt/resolveProgressPct, for the desk card's
    // book pile and study list).

    func test_resolveOriginCounts_prefersSSE_whenItCarriesTheDicts() throws {
        let sse = SleepEventPayload(status: "running",
                                     queueByOrigin: ["safari-tab": 300], readByOrigin: ["safari-tab": 1])
        let st = try status(status: "running")   // no queueByOrigin/readByOrigin overrides — defaults to [:]
        let resolved = resolveOriginCounts(sse: sse, status: st)
        XCTAssertEqual(resolved.queueByOrigin, ["safari-tab": 300])
        XCTAssertEqual(resolved.readByOrigin, ["safari-tab": 1])
    }

    func test_resolveOriginCounts_fallsBackToREST_whenSSEHasNilDicts() throws {
        // An SSE payload predating G125 R3 (or mid-reconnect) decodes both
        // dicts as nil — must fall back to the REST snapshot, not read as
        // "nothing queued".
        let sse = SleepEventPayload(status: "running")
        let st = try status(status: "running")
        XCTAssertEqual(resolveOriginCounts(sse: sse, status: st).queueByOrigin, [:])
    }

    func test_resolveOriginCounts_isEmpty_whenNeitherSourceHasAnything() {
        let resolved = resolveOriginCounts(sse: nil, status: nil)
        XCTAssertEqual(resolved.queueByOrigin, [:])
        XCTAssertEqual(resolved.readByOrigin, [:])
    }
}
