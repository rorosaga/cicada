import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Track Z, Z2 — the sentence slot (R-Z5, R-Z13, design §5). Every row of the
/// lead table (L1–L11, plus this plan's L8b) and the tail table (T1–T14) is
/// a case, then the rules that cut across all of them.
final class RoomSentenceTests: XCTestCase {

    private let en = Locale(identifier: "en_US")

    private func debt(_ unprocessed: Int, hasRunBefore: Bool = true, hours: Double? = 2,
                      rested: Int? = 60) -> SleepDebtView {
        SleepDebtView(restedPct: rested, volumePct: 0, agePct: 0, unprocessedCount: unprocessed,
                      hasRunBefore: hasRunBefore, hoursSinceLastCycle: hours)
    }

    private func ctx(_ mood: BookwormState, debt: SleepDebtView? = nil,
                     _ edit: (inout RoomContext) -> Void = { _ in }) -> RoomContext {
        var c = RoomContext(mood: mood, debt: debt, scheduleMode: "daily", locale: en)
        edit(&c)
        return c
    }

    // MARK: The lead (§5, first matching row wins)

    func test_L1_theQueueCouldNotLoad() {
        let line = roomSentence(ctx(.happy) { $0.queueLoad = .failed("Couldn't load status") })
        XCTAssertEqual(line.lead, "I can't see the queue.")
        XCTAssertEqual(line.tone, .danger)
        XCTAssertEqual(line.tail, "Couldn't load status")
        XCTAssertEqual(line.action, .retry, "T1")
    }

    func test_L2_theQueueIsLoading() {
        let line = roomSentence(ctx(.happy) { $0.queueLoad = .loading })
        XCTAssertEqual(line.lead, "Checking what's waiting…")
        XCTAssertNil(line.tail)
    }

    func test_L3_L4_readingNamesItsTwoNumbersOnlyWhenItHasThem() {
        let counted = roomSentence(ctx(.sleeping(stage: 1)) { $0.activeStage = 1; $0.read = 138; $0.total = 203 })
        XCTAssertEqual(counted.lead, "Reading 138 of 203.")
        XCTAssertEqual(counted.numeral, "138 of 203")
        XCTAssertEqual(counted.tail, SleepStages.all[0].detail, "T2 — the stage's own detail (P16)")
        XCTAssertEqual(roomSentence(ctx(.sleeping(stage: 1)) { $0.activeStage = 1 }).lead, "Reading…")
    }

    func test_L5_laterStagesSayWhatTheyAreDoing() {
        for (stage, lead) in [(2, "Sorting…"), (3, "Deciding…"), (4, "Noticing…"), (5, "Filing…")] {
            let line = roomSentence(ctx(.sleeping(stage: stage)) { $0.activeStage = stage })
            XCTAssertEqual(line.lead, lead)
            XCTAssertEqual(line.tail, SleepStages.all[stage - 1].detail)
        }
        XCTAssertEqual(SleepStages.all.map(\.progressive), ["Reading", "Sorting", "Deciding", "Noticing", "Filing"])
    }

    // MARK: An update goes in between two steps (G294)

    func test_V9_aRunSaysAnUpdateGoesInAfterThisStep() {
        let line = roomSentence(ctx(.sleeping(stage: 1)) {
            $0.activeStage = 1; $0.read = 138; $0.total = 203; $0.updateWaiting = true
        })
        XCTAssertEqual(line.lead, "Reading 138 of 203.")
        XCTAssertEqual(line.tail, "An update goes in after this step, then Sleep goes on.")
    }

    func test_V2_aRunStoppedForAnUpdateSaysItGoesOnOrWhyNot() throws {
        func paused(_ json: String) throws -> SleepPausedRun {
            try JSONDecoder().decode(SleepPausedRun.self, from: Data(json.utf8))
        }
        let goes = try paused(#"{"reason":"update","filed":74,"frozen":287,"update":{"goesOn":true,"blocked":null}}"#)
        XCTAssertTrue(goes.goesOnAfterUpdate)
        let line = roomSentence(ctx(.happy) { $0.paused = goes })
        XCTAssertEqual(line.lead, "Letting an update in.")
        XCTAssertEqual(line.tail, "Sleep goes on by itself. 74 of 287 filed.")
        XCTAssertNotEqual(line.tone, .warning)

        let held = try paused(#"{"reason":"update","filed":74,"frozen":287,"update":{"goesOn":false,"blocked":"too_late"}}"#)
        XCTAssertFalse(held.goesOnAfterUpdate)
        let stopped = roomSentence(ctx(.happy) { $0.paused = held })
        XCTAssertEqual(stopped.lead, "Stopped for an update.")
        XCTAssertEqual(stopped.tail, Copy.SleepV5.continueWhenYouLike(filed: 74, frozen: 287, en))
        let row = LastCycleRow.runRows(drain: nil, paused: held, run: nil, detail: nil, parkedCount: 0,
                                       runBilling: nil, reserveValue: nil).first { $0.kind == .paused }
        XCTAssertTrue(row?.text.hasSuffix("It waited too long to go on by itself.") == true, row?.text ?? "no row")

        for why in ["format", "kept_failing", "too_late", "bank_changed", "moved", "engine_changed", "no_scheduler"] {
            XCTAssertNotNil(Copy.SleepV5.updateBlocked(why), why)
        }
        XCTAssertFalse(try paused(#"{"reason":"update"}"#).goesOnAfterUpdate, "no word on it is never a promise")
    }

    func test_L6_T3_aFailureKeepsItsDiagnosisInDetails() {
        let line = roomSentence(ctx(.error) { $0.cycleError = "claude exited 1: rate limited\nTraceback (most recent call last)" })
        XCTAssertEqual(line.lead, "Reading stopped.")
        XCTAssertEqual(line.tone, .warning)
        XCTAssertEqual(line.tail, "See what needs a fix in Past sleeps, then try again.")
        XCTAssertEqual(line.tailTone, .warning)
        XCTAssertEqual(line.action, .openDetails(.lastCycle))
    }

    func test_L7_digesting() {
        XCTAssertEqual(roomSentence(ctx(.digesting)).lead, "Filed.")
    }

    func test_L8_theCountIsTheNumeral_andOverdueIsAWord() {
        let reading = roomSentence(ctx(.reading, debt: debt(47)))
        XCTAssertEqual(reading.lead, "47 to read.")
        XCTAssertEqual(reading.numeral, "47")
        XCTAssertNil(reading.qualifier)
        let hungry = roomSentence(ctx(.hungry, debt: debt(1234, rested: 10)))
        XCTAssertEqual(hungry.lead, "1,234 to read, overdue.")
        XCTAssertEqual(hungry.numeral, "1,234")
        XCTAssertEqual(hungry.qualifier, "overdue")
        XCTAssertEqual(hungry.tone, .plain, "said plainly, never in warning orange (owner 2026-10-16; DR-7)")
        // P9: a bank that has never consolidated is not "overdue" — T8 says why.
        let firstNight = roomSentence(ctx(.hungry, debt: debt(12, hasRunBefore: false, rested: 10)))
        XCTAssertEqual(firstNight.lead, "12 to read.")
        XCTAssertEqual(firstNight.tail, "My first night. I'll read all of them.")
    }

    /// Z-P6 — the design's table has no row for `.reading` with nothing
    /// counted yet, which is exactly an import landing (`intakeInFlight`).
    func test_L8b_somethingJustArrived() {
        XCTAssertEqual(roomSentence(ctx(.reading, debt: debt(0))).lead, "Something new just arrived.")
    }

    func test_L9_L10_L11() {
        XCTAssertEqual(roomSentence(ctx(.hungry, debt: debt(0, hours: 80))).lead, "Nothing new to read.")
        XCTAssertEqual(roomSentence(ctx(.happy, debt: debt(0))).lead, "All caught up.")
        XCTAssertEqual(roomSentence(ctx(.happy, debt: debt(0, hasRunBefore: false))).lead, "Nothing to read yet.",
                       "L10b — a bank never read is not caught up")
        XCTAssertEqual(roomSentence(ctx(.happy, debt: nil)).lead, "All caught up.", "an unloaded debt is no first run")
        XCTAssertEqual(roomSentence(ctx(.awake)).lead, "Listening.")
    }

    // MARK: The tail (§5, first matching row wins — news outranks everything)

    func test_T4_T5_T6_theNewsTails() {
        let cancelled = roomSentence(ctx(.happy, debt: debt(0)) { $0.cancelled = true })
        XCTAssertEqual(cancelled.tail, "Stopped early: nothing was lost.")
        XCTAssertEqual(cancelled.action, .openDetails(.lastCycle))
        let capped = roomSentence(ctx(.reading, debt: debt(40)) { $0.capped = true })
        XCTAssertEqual(capped.tail, "The rest wait for the next cycle.")
        // Coordinator review (2026-12-03): the minor index warning no longer colours the sentence (T6 retired).
        let warned = roomSentence(ctx(.happy, debt: debt(0)) { $0.indexWarning = "index rebuild failed" })
        XCTAssertNotEqual(warned.tailTone, .warning)
        XCTAssertFalse(warned.tail?.contains("warning") ?? false)
    }

    func test_newsOutranksTheStateTails() {
        let failedAndCancelled = roomSentence(ctx(.error) { $0.cycleError = "boom"; $0.cancelled = true })
        XCTAssertEqual(failedAndCancelled.tail, "See what needs a fix in Past sleeps, then try again.", "T3 before T4")
        let runningAndCancelled = roomSentence(ctx(.sleeping(stage: 2)) { $0.activeStage = 2; $0.cancelled = true })
        XCTAssertEqual(runningAndCancelled.tail, SleepStages.all[1].detail, "T2 before T4")
        let cancelledFirstNight = roomSentence(ctx(.reading, debt: debt(3, hasRunBefore: false)) { $0.cancelled = true })
        XCTAssertEqual(cancelledFirstNight.tail, "Stopped early: nothing was lost.", "T4 before T8")
    }

    /// T7 — below the news (T3–T6), above the first-night and state tails.
    func test_T7_seeWhatChanged() {
        let line = roomSentence(ctx(.digesting, debt: debt(0)) { $0.recentCycleCommit = "c0ffee" })
        XCTAssertEqual(line.tail, "See what changed ›")
        XCTAssertEqual(line.action, .whatChanged)
        let warned = roomSentence(ctx(.happy, debt: debt(0)) { $0.recentCycleCommit = "c0ffee"; $0.indexWarning = "w" })
        XCTAssertEqual(warned.tail, "See what changed ›", "no T6, so what changed shows")
        let firstNight = roomSentence(ctx(.happy, debt: debt(0, hasRunBefore: false)) { $0.recentCycleCommit = "c0ffee" })
        XCTAssertEqual(firstNight.tail, "See what changed ›", "T7 before T9")
    }

    func test_T8_T9_theFirstNight() {
        XCTAssertEqual(roomSentence(ctx(.reading, debt: debt(3, hasRunBefore: false))).tail,
                       "My first night. I'll read all of them.")
        XCTAssertEqual(roomSentence(ctx(.happy, debt: debt(0, hasRunBefore: false))).tail,
                       Copy.SleepV5.firstRunEmptyTail)
        XCTAssertNotEqual(roomSentence(ctx(.happy, debt: nil)).tail, Copy.SleepV5.firstRunEmptyTail,
                          "an unloaded debt is never reported as a first night")
    }

    func test_T10_theDaysOnlyWhenTheGapIsLong() {
        XCTAssertEqual(roomSentence(ctx(.hungry, debt: debt(9, hours: 72, rested: 10))).tail, "It's been 3 days.")
        XCTAssertNil(roomSentence(ctx(.hungry, debt: debt(9, hours: 47, rested: 10))).tail, "under two days, no day count")
    }

    /// T11 and T12 retired (owner 2026-10-16, the page at rest): the lamp-off sentence is the schedule line under the
    /// controls, said once, and the biggest pile is what the room already draws (DR-38). Nothing ambient takes their
    /// place above the controls.
    func test_T11_T12_retired_theLampAndThePileAreNotSaidAboveTheControls() {
        let off = roomSentence(ctx(.reading, debt: debt(5)) { $0.scheduleMode = "manual" })
        XCTAssertNil(off.tail)
        XCTAssertNil(off.action)
        let pile = roomSentence(ctx(.reading, debt: debt(5)) { $0.topOriginLabel = "Claude Code"; $0.topOrigin = "claude-code" })
        XCTAssertNil(pile.tail)
        XCTAssertNil(pile.mark)
        XCTAssertEqual(roomSentence(ctx(.happy, debt: debt(0)) { $0.scheduleMode = "manual" }).tail,
                       "Drop a file on me to add it to the pile.", "T13 still invites a file")
    }

    /// T13 (Z-B19) — feeding shipped, so a happy worm invites a file.
    func test_T13_aHappyWormInvitesAFile() {
        XCTAssertEqual(roomSentence(ctx(.happy, debt: debt(0))).tail, "Drop a file on me to add it to the pile.")
        XCTAssertNil(roomSentence(ctx(.happy, debt: debt(0))).mark)
        XCTAssertEqual(roomSentence(ctx(.happy, debt: debt(0, hasRunBefore: false))).tail,
                       Copy.SleepV5.firstRunEmptyTail, "T9 before T13")
        XCTAssertNil(roomSentence(ctx(.happy, debt: debt(0)) { $0.queueLoad = .loading }).tail,
                     "no invitation while the queue is still loading")
    }

    /// T14 — the no-tail case moved to `.digesting` once T13 claimed `.happy`'s (Z-B19).
    func test_T14_nothingToAdd() {
        XCTAssertNil(roomSentence(ctx(.digesting, debt: debt(0))).tail)
        XCTAssertNil(roomSentence(ctx(.digesting, debt: debt(0))).mark, "no service named, no mark")
    }

    // MARK: The rules across every row (R-Z13)

    private var matrix: [RoomContext] {
        var out: [RoomContext] = []
        let moods: [BookwormState] = [.awake, .happy, .reading, .hungry, .digesting, .error,
                                      .sleeping(stage: 1), .sleeping(stage: 3), .sleeping(stage: 5)]
        for mood in moods {
            for count in [0, 1, 47, 1_234_567] {
                for firstRun in [false, true] {
                    out.append(ctx(mood, debt: debt(count, hasRunBefore: !firstRun, hours: 96, rested: 5)) {
                        $0.activeStage = mood.stageNumber == 0 ? nil : mood.stageNumber
                        $0.read = count / 2; $0.total = count
                        $0.cycleError = mood == .error ? String(repeating: "error text ", count: 20) : nil
                        $0.scheduleMode = firstRun ? "manual" : "daily"
                        $0.topOriginLabel = "Safari bookmarks"
                    })
                }
            }
        }
        return out
    }

    func test_everyLineFitsItsBudget_andSaysNothingItMayNot() {
        let banned = ["est", "cluster", "insight"]
        for c in matrix {
            let line = roomSentence(c)
            XCTAssertFalse(line.lead.isEmpty, "\(c.mood.caseName) has no lead")
            XCTAssertLessThanOrEqual(line.lead.count, SentenceLine.maxLead, line.lead)
            XCTAssertLessThanOrEqual(line.tail?.count ?? 0, SentenceLine.maxTail, line.tail ?? "")
            for text in [line.lead, line.tail ?? ""] {
                XCTAssertFalse(text.contains("!"), text)
                XCTAssertFalse(text.contains("%"), text)
                XCTAssertFalse(text.contains("~"), text)
                let words = text.lowercased().split { !$0.isLetter }.map(String.init)
                for word in banned { XCTAssertFalse(words.contains(word), "'\(word)' in \(text)") }
            }
        }
    }

    /// The numeral is `heroCount`, formatted — the hero and the sentence can
    /// never disagree because the sentence asks the same function.
    func test_theNumeralIsHeroCount() {
        for mood in [BookwormState.reading, .hungry] {
            for count in [1, 47, 1234] {
                let d = debt(count, rested: 10)
                XCTAssertEqual(roomSentence(ctx(mood, debt: d)).numeral,
                               heroCount(mood, debt: d).map { UsageFormat.count($0, locale: en) })
            }
        }
    }

    func test_isDeterministic_R8() {
        for c in matrix { XCTAssertEqual(roomSentence(c), roomSentence(c)) }
    }

    // MARK: Rendering helpers

    func test_sentenceRuns_splitTheLeadIntoWhatTheViewDrawsDifferently() {
        let line = SentenceLine(lead: "47 to read, overdue.", numeral: "47", qualifier: "overdue", tone: .warning)
        XCTAssertEqual(sentenceRuns(line), [SentenceRun(text: "47", kind: .numeral),
                                            SentenceRun(text: " to read, ", kind: .plain),
                                            SentenceRun(text: "overdue", kind: .qualifier),
                                            SentenceRun(text: ".", kind: .plain)])
        XCTAssertEqual(sentenceRuns(line).map(\.text).joined(), line.lead)
        XCTAssertEqual(sentenceRuns(SentenceLine(lead: "Filed.")), [SentenceRun(text: "Filed.", kind: .plain)])
    }

    /// Z-P8 — the link is the words after the tail's last " — ", else the whole tail.
    func test_tailLink_isTheLastWords() {
        XCTAssertEqual(tailLink("Stopped early: nothing was lost."), "nothing was lost.")
        XCTAssertEqual(tailLink("See what changed ›"), "See what changed ›")
    }

    func test_sentenceClause_isOneLineCutOnAWord() {
        XCTAssertEqual(sentenceClause("a\nb"), "a")
        XCTAssertNil(sentenceClause("  \n"))
        let long = sentenceClause(String(repeating: "word ", count: 40))!
        XCTAssertLessThanOrEqual(long.count, SentenceLine.maxTail)
        XCTAssertTrue(long.hasSuffix("word…"), long)
    }

    func test_sentenceCase_capitalisesAndCloses() {
        XCTAssertEqual(sentenceCase("scheduled cycle — using the configured API model"),
                       "Scheduled cycle — using the configured API model.")
        XCTAssertEqual(sentenceCase("Already a sentence."), "Already a sentence.")
        XCTAssertNil(sentenceCase(" "))
    }

    // MARK: The control row and the whisper line

    func test_whisperLine_isTheLampsTwinInWords() {
        XCTAssertEqual(whisperLine(scheduleText: "Every day at 03:00", nextRunText: "Next run Sep 24th, 3:00 AM", lampLit: true),
                       "Every day at 03:00 · Next run Sep 24th, 3:00 AM")
        // The page's one lamp-off sentence (owner 2026-10-16): said here, not again above the controls.
        XCTAssertEqual(whisperLine(scheduleText: Copy.nextRunManual, nextRunText: Copy.nextRunManual, lampLit: false),
                       "The lamp is off. I read when you ask.")
    }

    /// R-Z5 — the bubble is retired from the page.
    func test_theSpeechBubbleIsGone() throws {
        for file in try SleepNumbersLintTests.sleepSources() {
            let text = try String(contentsOf: file, encoding: .utf8)
            XCTAssertFalse(text.contains("SpeechBubbleView"), file.lastPathComponent)
        }
    }
}

/// 2026-11-30 — a run paused while the Mac slept, read once the Mac is back: past tense and the next step, never
/// "once it's online" while it is.
final class PausedWhileAsleepSentenceTests: XCTestCase {
    private let en = Locale(identifier: "en_US")

    private func line(back: Bool?, resumes: Bool? = false, startedBy: String = "schedule", lampLit: Bool = true) -> SentenceLine {
        var paused = SleepPausedRun(startedBy: startedBy, reason: "engine", filed: 1, frozen: 107, engineKind: "offline")
        paused.offlineCause = "asleep"
        paused.networkBack = back
        paused.resumesByItself = resumes
        var c = RoomContext(mood: .awake, scheduleMode: "daily", locale: en)
        c.paused = paused
        c.lampLit = lampLit
        c.nextRunWhen = "Dec 1st, 3:00 AM"
        return roomSentence(c)
    }

    func testBackOnlineItSaysWhatHappenedAndWhatIsNext() {
        let scheduled = line(back: true)
        XCTAssertEqual(scheduled.lead, "Paused while this Mac slept.")
        XCTAssertEqual(scheduled.tail, "Continue now, or it picks up at Dec 1st, 3:00 AM. 1 of 107 filed.")
        XCTAssertEqual(line(back: true, resumes: true).tail,
                       "It goes on by itself in a few minutes, or Continue now. 1 of 107 filed.")
        XCTAssertEqual(line(back: true, startedBy: "user").tail, "Continue now. 1 of 107 filed.",
                       "a person's run waits for their Continue; the schedule does not pick it up")
        XCTAssertEqual(line(back: true, lampLit: false).tail, "Continue now. 1 of 107 filed.")
        for l in [scheduled, line(back: true, resumes: true)] {
            XCTAssertFalse(l.spoken.contains("once it's online"))
            XCTAssertLessThanOrEqual(l.lead.count, SentenceLine.maxLead)
            XCTAssertLessThanOrEqual(l.tail?.count ?? 0, SentenceLine.maxTail)
        }
    }

    func testStillOfflineOrAnOlderBackendKeepsTheOldWords() {
        XCTAssertEqual(line(back: false).lead, "Paused. This Mac was asleep.")
        XCTAssertEqual(line(back: nil).tail, "Continue once it's online. 1 of 107 filed.")
    }
}
