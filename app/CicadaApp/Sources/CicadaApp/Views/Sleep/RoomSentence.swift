import SwiftUI
import CicadaUI

// MARK: - The sentence slot's value (Track Z R-Z5, R-Z13, design §5)

/// How a line is tinted. With a `qualifier`, only that word takes the tone;
/// without one, the whole lead does. Colour is never the only carrier (§11):
/// the qualifier IS a word ("overdue") and every danger lead says "failed" or
/// "can't" in words.
enum SentenceTone: Hashable { case plain, warning, danger }

/// Details' four sections, and the scroll anchor each one carries (Task 4).
enum DetailsSection: String, CaseIterable, Hashable {
    case lastCycle, waiting, readout, pastNights
    var anchorID: String { "details.\(rawValue)" }
}

/// Where a tail link goes. Every case is a destination that exists on the page
/// or one tab away (R-Z2: a link that does nothing is a lie). Z-P5 rendered an
/// action as words until its destination existed; since Task 8 all five do.
enum SentenceAction: Hashable {
    case retry
    case openInbox
    case openDetails(DetailsSection)
    case openLamp
    case whatChanged
}

/// A service a line names. The round-3 rule is that a service named in the UI
/// shows its real mark (Z-P26). The slot draws this mark beside the tail:
/// `.origin` through `OriginMark` and `.engine` through `EngineMark`. It is a
/// value on the line so a test can read it; the view never guesses one from
/// the words.
enum SentenceMark: Hashable {
    case origin(String)
    case engine(String)
}

/// One line in the slot — the status sentence, or one rung of the worm's
/// answers (Task 6).
///
/// `lead` is the WHOLE visible lead (Z-P7): `numeral` and `qualifier` name
/// substrings of it that the view draws in SF rounded digits and in the
/// tone's colour. So the ≤ 40 rule, the "!" ban and VoiceOver all read one
/// string, and a number can sit mid-sentence ("Reading 138 of 203.").
/// `Hashable` so the slot can key its cross-fade on the line shown (Task 6).
struct SentenceLine: Hashable {
    var lead: String
    var numeral: String? = nil
    var qualifier: String? = nil
    var tone: SentenceTone = .plain
    var tail: String? = nil
    var tailTone: SentenceTone = .plain
    var action: SentenceAction? = nil
    /// The service the tail names, if any, drawn beside it as its mark.
    var mark: SentenceMark? = nil

    /// R-Z13's two budgets: one line of the 30 pt display face, two of the 17 pt tail.
    static let maxLead = 40
    static let maxTail = 80

    /// What VoiceOver reads — the visible words, in order (§5).
    var spoken: String { [lead, tail].compactMap { $0 }.joined(separator: " ") }
}

enum SentenceRunKind: Equatable { case plain, numeral, qualifier }

struct SentenceRun: Equatable {
    let text: String
    let kind: SentenceRunKind
}

/// The lead cut into the runs the view draws differently — the numeral in SF
/// rounded digits (never the display face's digits), the qualifier in the
/// tone's colour, everything else in the display face. The runs always concatenate back to `lead`.
func sentenceRuns(_ line: SentenceLine) -> [SentenceRun] {
    var runs = [SentenceRun(text: line.lead, kind: .plain)]
    func carve(_ needle: String?, as kind: SentenceRunKind) {
        guard let needle, !needle.isEmpty else { return }
        var out: [SentenceRun] = []
        var carved = false
        for run in runs {
            guard !carved, run.kind == .plain, let range = run.text.range(of: needle) else {
                out.append(run)
                continue
            }
            let before = String(run.text[..<range.lowerBound])
            let after = String(run.text[range.upperBound...])
            if !before.isEmpty { out.append(SentenceRun(text: before, kind: .plain)) }
            out.append(SentenceRun(text: needle, kind: kind))
            if !after.isEmpty { out.append(SentenceRun(text: after, kind: .plain)) }
            carved = true
        }
        runs = out
    }
    carve(line.numeral, as: .numeral)
    carve(line.qualifier, as: .qualifier)
    return runs
}

/// Z-P8 — "a tail action renders its last words as a link", defined: the text
/// after the tail's last ": " (an em dash before 2026-12-01), else the whole tail.
func tailLink(_ tail: String) -> String {
    guard let range = tail.range(of: ": ", options: .backwards) else { return tail }
    return String(tail[range.upperBound...])
}

/// The first line of `text`, cut on a word at `limit` with "…" — a tail is a
/// line, not a log. `nil` when there is nothing to say.
func sentenceClause(_ text: String?, limit: Int = SentenceLine.maxTail) -> String? {
    guard let first = text?.split(whereSeparator: \.isNewline).first
            .map({ String($0).trimmingCharacters(in: .whitespaces) }),
          !first.isEmpty else { return nil }
    guard first.count > limit else { return first }
    let cut = first.prefix(limit - 1)
    let onWord = cut.lastIndex(of: " ").map { cut[..<$0] } ?? cut
    return onWord.trimmingCharacters(in: CharacterSet(charactersIn: " ,;:\u{2014}-")) + "…"
}

/// A backend sentence shown as the page's own (Z-P26): first letter up, a
/// closing stop if it has none — never reworded.
func sentenceCase(_ text: String?) -> String? {
    guard let trimmed = text?.trimmingCharacters(in: .whitespacesAndNewlines),
          let first = trimmed.first else { return nil }
    let cased = first.uppercased() + trimmed.dropFirst()
    return ".?…".contains(cased.last!) ? cased : cased + "."
}

// MARK: - What the sentence reads

/// Every fact the sentence and the answers read, resolved by the page
/// (`SleepPageModel.roomContext`). Nothing here reaches for a clock (R8).
struct RoomContext: Equatable {
    var mood: BookwormState = .awake
    var debt: SleepDebtView? = nil
    var queueLoad: StudyListCard.LoadState = .loaded(count: 0)
    /// 1…5 while running (R-Z14).
    var activeStage: Int? = nil
    var read: Int = 0
    var total: Int = 0
    var cycleError: String? = nil
    var cancelled: Bool = false
    var capped: Bool = false
    /// "Consolidate reads everything" (G163): a person-started run's measured progress
    /// and stop, `nil` when the last cycle was not one. Counts and one reason only.
    var drain: SleepDrainInfo? = nil
    /// The plan pause's reset time has passed (resolved by the page against its `now`, so the sentence stays
    /// clock-free): the pause is over, and the tail stops saying it.
    var planPauseLapsed: Bool = false
    var indexWarning: String? = nil
    var scheduleMode: String = "manual"
    var topOriginLabel: String? = nil
    /// The top row's origin id, for T12's mark.
    var topOrigin: String? = nil
    var locale: Locale = .autoupdatingCurrent

    // Task 6 — facts only the answer ladder reads (§6.3). Each is nil when
    // unknown, and a rung whose fact is nil is omitted (`wormAnswers`).
    var oldestWait: String? = nil
    var lampLit: Bool = false
    /// "Sep 24, 3:00 AM", or "after the next import settles"; nil when unknown.
    var nextRunWhen: String? = nil
    /// The scheduled engine's id, only when it differs from manual (ruling 4).
    /// An id rather than the sentence, so the rung can draw its mark.
    var scheduledEngine: String? = nil
    var lastCycle: LastCycleFacts? = nil
    var cycleCreated: Int = 0
    var cycleUpdated: Int = 0
    var lastEngine: String? = nil
    var engineDetail: String? = nil
    var inboxTotal: Int? = nil
    /// Task 8 (T7) — the commit the last real completion produced, while its
    /// "See what changed ›" link lives (`RoomModel.recentCycleCommit`).
    var recentCycleCommit: String? = nil

    // Sleep page v5 — the run's own facts (G163; rulings 13, 15, 16). Each nil when unknown.
    /// The paused run; its rungs outrank every idle rung (news before state).
    var paused: SleepPausedRun? = nil
    /// How often a run saves — the first night's tail says it.
    var batchSize: Int = 25
    /// The paused run's reset time in words ("after 3:40 PM"), resolved by the page (clock-free); nil once it has passed.
    var resetWhen: String? = nil
    /// The paused run's limit has reset, resolved by the page: the lead and tail stop naming the limit (ROR-96).
    var planIsBack: Bool = false
    /// When an armed automatic continue fires, in words; nil unless armed.
    var autoContinueWhen: String? = nil
    /// Pause was asked for and the run has not stopped yet.
    var pausing: Bool = false
    /// An update waits and goes in at the run's next step.
    var updateWaiting: Bool = false
}

/// The status sentence (design §5): the first matching lead row, then the
/// first matching tail row, so news always outranks state.
func roomSentence(_ ctx: RoomContext) -> SentenceLine {
    var line = sentenceLead(ctx)
    if let tail = sentenceTail(ctx) {
        line.tail = tail.text
        line.tailTone = tail.tone
        line.action = tail.action
        line.mark = tail.mark
    }
    return line
}

private struct SentenceTail {
    let text: String
    var tone: SentenceTone = .plain
    var action: SentenceAction? = nil
    var mark: SentenceMark? = nil
}

private func stage(_ ctx: RoomContext) -> SleepStage {
    SleepStages.all[max(1, min(SleepStages.all.count, ctx.activeStage ?? 1)) - 1]
}

private func sentenceLead(_ ctx: RoomContext) -> SentenceLine {
    switch ctx.queueLoad {
    case .failed: return SentenceLine(lead: "I can't see the queue.", tone: .danger)          // L1
    case .loading: return SentenceLine(lead: "Checking what's waiting…")                        // L2
    case .loaded: break
    }
    let count = { (n: Int) in UsageFormat.count(n, locale: ctx.locale) }
    if case .sleeping = ctx.mood, ctx.pausing { return SentenceLine(lead: Copy.SleepV5.pausingLead) }   // V1
    if let paused = ctx.paused { return pausedLead(paused, planIsBack: ctx.planIsBack) }                                       // V2
    switch ctx.mood {
    case .sleeping:
        if ctx.drain?.waiting != nil {                                                           // V8 (2026-11-03)
            return SentenceLine(lead: Copy.SleepV5.waitingForNetworkLead)
        }
        let running = stage(ctx)
        if let counted = countedStageLead(ctx, stage: running.number) { return counted }        // V3 (P15)
        if running.number == SleepStages.all.count, ctx.drain?.stages != nil {                  // V4
            return SentenceLine(lead: Copy.SleepV5.filingLead)
        }
        guard running.number == 1 else { return SentenceLine(lead: "\(running.progressive)…") }  // L5
        // A run that reads in batches counts the batch it is on ("Reading 14 of 25."); the tail carries the run's.
        if let batch = ctx.drain?.batchState, ctx.drain?.active == true, batch.total > 0 {      // V7
            let numeral = "\(count(min(batch.read, batch.total))) of \(count(batch.total))"
            return SentenceLine(lead: "Reading \(numeral).", numeral: numeral)
        }
        guard ctx.total > 0 else { return SentenceLine(lead: "Reading…") }                       // L4
        let numeral = "\(count(ctx.read)) of \(count(ctx.total))"
        return SentenceLine(lead: "Reading \(numeral).", numeral: numeral)                      // L3
    case .error:
        return SentenceLine(lead: Copy.SleepV5.readingStoppedLead, tone: .warning)               // L6 (DR-7, DR-59)
    case .digesting:
        if let drain = ctx.drain, drain.finished, drain.filed > 0 {                              // V5
            let numeral = count(drain.filed)
            return SentenceLine(lead: Copy.SleepV5.filedLead(drain.filed, ctx.locale), numeral: numeral)
        }
        return SentenceLine(lead: "Filed.")                                                     // L7
    case .reading, .hungry, .curious:
        if let n = heroCount(ctx.mood, debt: ctx.debt), n > 0 {                                  // L8
            let numeral = count(n)
            // `heroQualifier` is asked, not re-derived: "first run" (P9) outranks
            // "overdue", and the tail says it in words (T8).
            guard heroQualifier(ctx.mood, debt: ctx.debt) == "overdue" else {
                return SentenceLine(lead: "\(numeral) to read.", numeral: numeral)
            }
            // Said plainly (owner 2026-10-16): the word carries "overdue", in the lead's own colour — DR-7 keeps
            // `warning` for the gear's dot and a failed source, never body text. The worm and the pile show it too.
            return SentenceLine(lead: "\(numeral) to read, overdue.", numeral: numeral, qualifier: "overdue")
        }
        if case .hungry = ctx.mood { return SentenceLine(lead: "Nothing new to read.") }        // L9
        return SentenceLine(lead: "Something new just arrived.")                                // L8b, Z-P6
    case .happy:
        // L10b (looks pass 2026-10-23): a bank Sleep has never read is not "caught up" — nothing has arrived yet.
        if ctx.debt?.hasRunBefore == false { return SentenceLine(lead: "Nothing to read yet.") }
        return SentenceLine(lead: "All caught up.")                                             // L10
    case .awake:
        return SentenceLine(lead: "Listening.")                                                 // L11
    }
}

private func sentenceTail(_ ctx: RoomContext) -> SentenceTail? {
    if case .failed(let message) = ctx.queueLoad {                                               // T1
        return SentenceTail(text: sentenceClause(message) ?? "Try again.", tone: .danger, action: .retry)
    }
    if case .sleeping = ctx.mood, ctx.pausing {                                                  // V1
        return SentenceTail(text: Copy.SleepV5.pausingTail)
    }
    if let paused = ctx.paused { return pausedTail(paused, ctx) }                                 // V2
    if case .sleeping = ctx.mood {                                                               // T2 (P16)
        if let waiting = ctx.drain?.waiting {                                                    // V8 (2026-11-03)
            return SentenceTail(text: Copy.SleepV5.waitingForNetworkTail(waiting))
        }
        if ctx.updateWaiting { return SentenceTail(text: Copy.SleepV5.updateWaitingTail) }       // V9 (G294)
        if let drain = ctx.drain, drain.active, drain.firstRun == true, drain.committedBatches == 1,
           let owner = drain.ownerPage {                                                          // V6 (first save)
            let firstBatch = min(drain.batchSize > 0 ? drain.batchSize : ctx.batchSize, drain.filed)
            return SentenceTail(text: Copy.SleepV5.firstSaveTail(filed: firstBatch, beliefs: owner.beliefs,
                                                                 ctx.locale))
        }
        let number = stage(ctx).number
        if number == 2, countedStageLead(ctx, stage: 2) != nil {                                  // V3 tails
            return SentenceTail(text: Copy.SleepV5.sortingTail)
        }
        if number == 3, countedStageLead(ctx, stage: 3) != nil {
            return SentenceTail(text: Copy.SleepV5.decidingTail)
        }
        // T2b retired (2026-10-16): "Batch 3 of 12 · 62 of 287 filed." repeated the legend under the bar, which now
        // leads with the batch; the one secondary line says what the stage does.
        return SentenceTail(text: stage(ctx).detail)
    }
    if case .error = ctx.mood {                                                                 // T3
        return SentenceTail(text: Copy.SleepV5.readingStoppedTail, tone: .warning,
                            action: .openDetails(.lastCycle))
    }
    if ctx.cancelled {                                                                           // T4
        if let drain = ctx.drain {                                                               // T4b (G163)
            // A cancel in batch 1 filed nothing, and the batch that was reading is dropped: not "nothing was lost".
            let text = drain.filed > 0 ? drainCancelledClause(drain, locale: ctx.locale)
                : "Stopped: nothing filed; the batch being read is read again."
            return SentenceTail(text: text, action: .openDetails(.lastCycle))
        }
        return SentenceTail(text: "Stopped early: nothing was lost.", action: .openDetails(.lastCycle))
    }
    if let drain = ctx.drain, !drain.active, drain.stop?.reason == "plan_limit", !ctx.planPauseLapsed {  // T4c (G163)
        // The vendor's own sentence carries the reset time, so it is never clipped: one too long for the tail
        // points at Details, where the paused row shows it whole.
        let vendor = drain.stop?.sentence.flatMap { $0.split(whereSeparator: \.isNewline).first }
            .map { String($0).trimmingCharacters(in: .whitespaces) }
        // G237: a key's limit is the key's, never the person's plan.
        let keyLimit = drain.stop?.limit == "key_limit"
        let text = vendor.flatMap { !$0.isEmpty && $0.count <= SentenceLine.maxTail ? $0 : nil }
            ?? (keyLimit ? Copy.SleepV5.keyLimitTail
                : vendor == nil ? "Stopped at your plan's limit: the rest wait."
                              : "Stopped at your plan's limit: the reset time is in Past sleeps.")
        return SentenceTail(text: text, tone: .warning, action: .openDetails(.lastCycle))
    }
    if ctx.capped {                                                                              // T5
        return SentenceTail(text: "The rest wait for the next cycle.", action: .openDetails(.lastCycle))
    }
    // T6 retired (coordinator review, 2026-12-03): the index warning (search by meaning not updated) is minor, so the
    // sentence no longer says it in warning colours; Past sleeps' last cycle still lists it.
    if ctx.recentCycleCommit != nil {                                                             // T7
        return SentenceTail(text: "See what changed ›", action: .whatChanged)
    }
    let count = ctx.debt?.unprocessedCount ?? 0
    if ctx.debt?.hasRunBefore == false {                                                         // T8 / T9
        return SentenceTail(text: count > 0 ? Copy.SleepV5.firstNightTail
                                            : Copy.SleepV5.firstRunEmptyTail)
    }
    if case .hungry = ctx.mood, let hours = ctx.debt?.hoursSinceLastCycle, hours >= 48 {         // T10
        return SentenceTail(text: "It's been \(Int(hours / 24)) days.")
    }
    // T11 and T12 retired (owner 2026-10-16, the Sleep page at rest: one headline, one row of controls, one schedule
    // sentence; DR-38). "The lamp is off — I read when you ask." is the schedule sentence under the controls now, said
    // once; "The <source> pile is the big one." repeated the pile the room draws.
    // T13 (Z9, Z-B19) — only once the queue has loaded: "Checking what's
    // waiting…" never carries an invitation.
    if case .happy = ctx.mood, case .loaded = ctx.queueLoad {                                    // T13
        return SentenceTail(text: "Drop a file on me to add it to the pile.")
    }
    return nil                                                                                   // T14
}

// MARK: Sleep page v5 rungs

/// "Sorting 31 of 86." / "Deciding 4 of 12." — only from a stage that counts something finished and whose total is
/// fixed (P15 as amended): Read keeps its own rung (L3), Notice and File never carry a fraction.
private func countedStageLead(_ ctx: RoomContext, stage number: Int) -> SentenceLine? {
    let id: String
    switch number {
    case 2: id = "sort"
    case 3: id = "decide"
    default: return nil
    }
    guard let counted = ctx.drain?.stages?.first(where: { $0.id == id }), let total = counted.total, total > 0 else {
        return nil
    }
    let done = min(counted.done, total)
    let numeral = "\(UsageFormat.count(done, locale: ctx.locale)) of \(UsageFormat.count(total, locale: ctx.locale))"
    let lead = id == "sort" ? Copy.SleepV5.sortingLead(done, total, ctx.locale)
                            : Copy.SleepV5.decidingLead(done, total, ctx.locale)
    return SentenceLine(lead: lead, numeral: numeral)
}

/// The paused run's lead, by why it paused. Never a failure's tone: a pause is a fact about a run, and it waits.
private func pausedLead(_ paused: SleepPausedRun, planIsBack: Bool) -> SentenceLine {
    if planIsBack { return SentenceLine(lead: Copy.SleepV5.planBackLead) }
    return switch paused.reason {
    case "reserve": SentenceLine(lead: Copy.SleepV5.pausedReserveLead)
    case "plan_window": SentenceLine(lead: Copy.SleepV5.pausedPlanWindowLead)
    case "plan_weekly": SentenceLine(lead: Copy.SleepV5.pausedPlanWeeklyLead)
    case "overage": SentenceLine(lead: Copy.SleepV5.pausedOverageLead)
    // The network left (2026-11-03): a fact about the Mac, nothing to fix — plain, never the warning tone.
    case "engine" where paused.engineKind == "offline":
        SentenceLine(lead: paused.networkBack == true ? Copy.SleepV5.pausedWhileLead(cause: paused.offlineCause)
                                                      : Copy.SleepV5.pausedOfflineLead(cause: paused.offlineCause))
    case "engine": SentenceLine(lead: paused.engineKind == "transient"
                               ? Copy.SleepV5.pausedEngineLead : Copy.SleepV5.pausedEngineFixLead, tone: .warning)
    case "restart": SentenceLine(lead: Copy.SleepV5.restartLead)
    case "update": SentenceLine(lead: paused.goesOnAfterUpdate ? Copy.SleepV5.updateLead : Copy.SleepV5.updateStoppedLead)
    case "bank_switched": SentenceLine(lead: Copy.SleepV5.bankSwitchedLead)
    default: SentenceLine(lead: Copy.SleepV5.pausedLead)
    }
}

/// The paused run's tail: what is filed, and when it can go on. Never "read and kept" — there is no journal, so the
/// part a Pause interrupted is read again (G163 SL-1).
private func pausedTail(_ paused: SleepPausedRun, _ ctx: RoomContext) -> SentenceTail {
    let (filed, frozen, locale) = (paused.filed, paused.frozen, ctx.locale)
    if ctx.planIsBack, ctx.autoContinueWhen == nil {
        return SentenceTail(text: Copy.SleepV5.continueWhenYouLike(filed: filed, frozen: frozen, locale),
                            action: .openDetails(.lastCycle))
    }
    switch paused.reason {
    case "user":
        return SentenceTail(text: Copy.SleepV5.pausedByYouTail(filed: filed, frozen: frozen, locale))
    case "reserve":
        if let when = ctx.autoContinueWhen {
            return SentenceTail(text: Copy.SleepV5.continuesAfter(when, filed: filed, frozen: frozen, locale),
                                action: .openDetails(.lastCycle))
        }
        return SentenceTail(text: Copy.SleepV5.continueWhenYouLike(filed: filed, frozen: frozen, locale),
                            action: .openDetails(.lastCycle))
    case "plan_window", "overage":
        if let when = ctx.autoContinueWhen {
            return SentenceTail(text: Copy.SleepV5.continuesAfter(when, filed: filed, frozen: frozen, locale),
                                action: .openDetails(.lastCycle))
        }
        return SentenceTail(text: ctx.resetWhen.map(Copy.SleepV5.resetsContinue) ?? Copy.SleepV5.continueWhenItResets,
                            action: .openDetails(.lastCycle))
    case "plan_weekly":
        return SentenceTail(text: ctx.resetWhen.map(Copy.SleepV5.resetsThenContinue) ?? Copy.SleepV5.continueWhenItResets,
                            action: .openDetails(.lastCycle))
    case "key_limit":
        // What the limit was and what to do about it: the backend's own sentence ("add credit"), whole or from Details.
        let said = paused.sentence.flatMap { $0.count <= SentenceLine.maxTail ? sentenceClause($0) : nil }
        return SentenceTail(text: said ?? Copy.SleepV5.keyLimitTail, tone: .warning, action: .openDetails(.lastCycle))
    case "spend":
        // The person's own line doing its job: said plainly (every such sentence fits, `sleep_spend`).
        return SentenceTail(text: sentenceClause(paused.sentence) ?? Copy.SleepV5.continueWhenYouLike(filed: filed, frozen: frozen, locale),
                            action: .openDetails(.lastCycle))
    case "engine" where paused.engineKind == "offline":
        // Back online (2026-11-30): what happens next. A scheduled run goes on by itself with Caffeinate on; else the
        // next scheduled time picks a scheduled run up, and a person's run waits for their Continue.
        if paused.networkBack == true {
            if paused.resumesByItself == true {
                return SentenceTail(text: Copy.SleepV5.backGoesOn(filed: filed, frozen: frozen, locale),
                                    action: .openDetails(.lastCycle))
            }
            let next = paused.startedBy == "schedule" && ctx.lampLit ? ctx.nextRunWhen : nil
            return SentenceTail(text: Copy.SleepV5.backContinue(next: next, filed: filed, frozen: frozen, locale),
                                action: .openDetails(.lastCycle))
        }
        // A dropping connection with a network present is tried again; no network (or asleep) waits to be online.
        let text = paused.offlineCause == "connection"
            ? Copy.SleepV5.continueToTryAgain(filed: filed, frozen: frozen, locale)
            : Copy.SleepV5.continueWhenOnline(filed: filed, frozen: frozen, locale)
        return SentenceTail(text: text, action: .openDetails(.lastCycle))
    case "engine":
        let text = paused.engineKind == "transient"
            ? Copy.SleepV5.continueToTryAgain(filed: filed, frozen: frozen, locale)
            : Copy.SleepV5.continueWhenFixed(filed: filed, frozen: frozen, locale)
        return SentenceTail(text: text,
                            tone: .warning, action: .openDetails(.lastCycle))
    case "restart":
        return SentenceTail(text: Copy.SleepV5.restartTail(filed: filed, frozen: frozen, locale))
    case "update" where paused.goesOnAfterUpdate:
        return SentenceTail(text: Copy.SleepV5.updateTail(filed: filed, frozen: frozen, locale))
    case "bank_switched":
        return SentenceTail(text: Copy.SleepV5.bankSwitchedTail)
    default:
        return SentenceTail(text: Copy.SleepV5.continueWhenYouLike(filed: filed, frozen: frozen, locale))
    }
}

/// After a cancel of a person-started run: what earlier batches filed stays filed. The batch that
/// was still reading is dropped (its reads are paid again next time), so this never says
/// "nothing was lost".
func drainCancelledClause(_ drain: SleepDrainInfo, locale: Locale) -> String {
    let filed = UsageFormat.count(drain.filed, locale: locale)
    return "Stopped: \(filed) filed stay filed; the rest wait."
}

/// The lamp's twin in words (§7.2), and the page's one schedule sentence (owner 2026-10-16): the schedule, then when
/// the next run is — or, with the lamp off, that it reads when asked. The lamp-off fact is said here and nowhere else
/// on the page (T11, which said it again above the controls, retired; DR-38).
func whisperLine(scheduleText: String, nextRunText: String, lampLit: Bool) -> String {
    lampLit ? "\(scheduleText) · \(nextRunText)" : Copy.lampOffSentence
}

// MARK: - The slot

/// The one place the worm speaks (R-Z5), directly under the room. Its height
/// is reserved — one lead line and ONE tail line (2026-10-16) — so a tail, an
/// answer or no tail at all never reflows what sits below it. Two reserved tail
/// lines were sized for the old 480 pt card; in the 760 pt column the second
/// one stood empty above the control on almost every line (the live capture:
/// ≈ 70 pt between "1 to read — overdue." and Consolidate). A tail takes one
/// line at 17 pt, else one line at 15 pt, and only a tail
/// too long for even that wraps to a second line (`SentenceSlot.tailForm`) —
/// never cut: R-Z13's 80-character budget still holds.
///
/// Meadow's faces (Z10, Z-B12; F1 R-FX13): the lead in the display face — SF
/// Pro Display semibold at 30 pt with `displayTracking`, shrinking only to the
/// display floor; the tail in SF regular at 17 pt (2026-10-16, it was a 22 pt italic) —
/// the owner asked for a minimal sans, so the sentence no longer uses the
/// quote face.
struct RoomSentenceView: View {
    static let leadSize: CGFloat = 30
    /// The one secondary line (2026-10-16): 17 pt regular — the heading step of the ladder (DR-16), not the display
    /// face. At 22 pt it read as a second headline under "Filing…" (the owner's live capture). No italic (owner
    /// 2026-10-16, the page at rest): it is a sentence in `textSecondary`, set like every other line.
    static let tailSize: CGFloat = 17
    /// The size a tail steps down to before it wraps: the detail-body step of the ladder.
    static let tailFloorSize: CGFloat = 15

    /// The tail's face at a size — SF regular through the ladder, so it scales with `uiScale` (DR-70).
    static func tailFont(size: CGFloat) -> Font { CicadaTheme.font(size: size) }
    /// The lead fits one line by shrinking no further than the display
    /// face's own floor (R-M3) — the old 0.7 would have reached 21 pt.
    static var leadMinimumScale: CGFloat { CicadaTheme.displayMinimumSize / leadSize }

    /// The status sentence — what the slot shows whenever no answer is up.
    let line: SentenceLine
    /// Task 6 — the worm's answer ladder (`wormAnswers`). An answer REPLACES
    /// the status in this one slot (R-Z5, R-Z7): the worm never speaks in a
    /// second place.
    var answers: [SentenceLine] = []
    /// The room's interaction state; `nil` shows the status only.
    var room: RoomModel? = nil
    /// Track Z Z9 — whether the worm is asleep: all a feed line needs besides
    /// the router's phase (a sleeping worm reads it "after this nap").
    var feedAsleep = false
    /// Every `SentenceAction` has a destination since Task 8 built the last
    /// one (`.whatChanged`), so a tail with an action always renders as a
    /// link — Z-P5's `canPerform` seam existed only while some did not.
    var perform: (SentenceAction) -> Void = { _ in }
    /// ROR-118 — the page sets the sentence on the leading edge beside the room's rectangle; the offscreen layouts keep
    /// the centred column.
    var leading = false
    /// 2026-11-26 — a run on the page (reading, paused, stopped, failed, just finished): its one quiet object takes the
    /// status slot, in place of the chip, the lead and the tail. An answer or a feed line still replaces it (R-Z5, R-Z7).
    var run: RunLine? = nil
    /// The run's object at the room's smallest size (`RunObjectView.compact`).
    var compactRun = false
    /// The first run's link to the person's own page.
    var openOwnerPage: () -> Void = {}

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(IntakeRouter.self) private var intake

    /// What the slot shows — `RoomModel.slot`'s ranking (final review,
    /// finding 1): a drag's "Is that for me?", then the answer rung the
    /// person asked for, then the drop's line driven by the router's own
    /// phase (Z-B9), then the status. The cross-fade keys on THIS, never on
    /// the line's words (Task 6 review r1): keyed on the whole line, every
    /// status tick ("Read a of b" during a cycle) rebuilt the slot and its
    /// tail Button, dropping keyboard focus off the link. A status change
    /// updates in place; only a change of kind or rung fades.
    private var slot: RoomSlot {
        guard let room else { return .status }
        return RoomModel.slot(drag: room.drag, result: room.feedResult, intakePhase: intake.phase,
                              answerIndex: room.answerIndex, answerCount: answers.count)
    }

    /// The line on show. Every read is the slot's, so what VoiceOver says and
    /// what a poke announces are what the slot shows.
    private func line(for slot: RoomSlot) -> SentenceLine {
        switch slot {
        case .status: line
        case .rung(let index): answers[index]
        case .feed(let feed): feedLine(feed, asleep: feedAsleep)
        }
    }

    var body: some View {
        let slot = slot
        let shown = line(for: slot)
        ZStack {
            if let run, slot == .status {
                // The run object carries its own accessibility (a word, a bar with a value, one note).
                RunObjectView(run: run, perform: perform, openOwnerPage: openOwnerPage, compact: compactRun)
                    .id(slot)
                    .transition(.opacity)
            } else {
                sentence(shown, slot: slot)
                    .id(slot)
                    .transition(.opacity)
            }
        }
        .animation(SleepMotion.sentence(reduceMotion: reduceMotion), value: slot)
        .multilineTextAlignment(leading ? .leading : .center)
        .frame(maxWidth: .infinity, alignment: leading ? .leading : .center)
        .onHover { room?.pointerInSentence = $0 }
        .accessibilitySortPriority(RoomA11yOrder.sentence)
        .task(id: DwellKey(slot: slot,
                           inside: (room?.pointerInRoom ?? false) || (room?.pointerInSentence ?? false))) {
            // I4 / Z-B11 — an answer or a finished feed line returns to the
            // status after `answerDwell` with the pointer outside the room and
            // the sentence; any re-entry restarts this task.
            guard let room, room.answerIndex != nil || room.feedResult?.isTerminal == true,
                  !room.pointerInRoom, !room.pointerInSentence else { return }
            try? await Task.sleep(for: SleepMotion.answerDwell)
            guard !Task.isCancelled else { return }
            room.dismissSlot()
        }
        // Z-B9 — the room's drop follows the router's phase; a landing is
        // announced because the person pressed Done (§11).
        .onChange(of: intake.phase) { old, new in
            guard let ended = room?.intakeChanged(from: old, to: new,
                                                  overlayPresented: intake.isOverlayPresented) else { return }
            AccessibilityNotification.Announcement(feedLine(ended, asleep: feedAsleep).spoken).post()
        }
    }

    /// The status sentence: a chip beside the room, else the display lead, and its one secondary line.
    private func sentence(_ shown: SentenceLine, slot: RoomSlot) -> some View {
        VStack(alignment: leading ? .leading : .center, spacing: CicadaTheme.spacingXS) {
            if leading {
                // ROR-118 (2026-11-06) - beside the room the lead is a small status chip, not a headline.
                SleepStatusChip(line: shown)
            } else {
                leadText(shown)
                    .font(CicadaTheme.displayFont(size: Self.leadSize))
                    .tracking(CicadaTheme.displayTracking(size: Self.leadSize))
                    .lineLimit(1)
                    .minimumScaleFactor(CicadaTheme.displayMinimumSize / Self.leadSize)
            }
            // A line with no tail is the lead alone: no empty line is held under the headline (owner QA
            // 2026-10-17, amending R-Z5's one reserved tail line). A tail the worm adds on a poke takes its line
            // as the answer comes up, and gives it back once the answer's cross-fade has finished (the outgoing
            // line holds its place while it fades); the control row steps, never slides (DR-60: a key can poke).
            if SentenceSlot.drawsTail(shown) { tailView(shown) }
        }
        // Every read below is `shown`, never `line`: VoiceOver reads what is
        // on screen, and the action follows the link that is on screen.
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(shown.spoken)
        .accessibilityActions {
            if let action = shown.action, let tail = shown.tail {
                Button(tailLink(tail)) { perform(action) }
            }
        }
    }

    private func color(_ tone: SentenceTone, plain: Color) -> Color {
        switch tone {
        case .plain: plain
        case .warning: CicadaTheme.warning
        case .danger: CicadaTheme.danger
        }
    }

    private func leadText(_ line: SentenceLine) -> Text {
        // The numeral takes the lead's own size and weight (ROR-118 round 4: two sizes read as two voices).
        let numeralSize = Self.leadSize
        let plainColor = line.qualifier == nil ? color(line.tone, plain: CicadaTheme.textPrimary) : CicadaTheme.textPrimary
        return sentenceRuns(line).reduce(Text(verbatim: "")) { text, run in
            switch run.kind {
            case .plain:
                return text + Text(verbatim: run.text).foregroundStyle(plainColor)
            case .numeral:
                return text + Text(verbatim: run.text)
                    .font(CicadaTheme.font(size: numeralSize, weight: .semibold, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(plainColor)
            case .qualifier:
                return text + Text(verbatim: run.text).foregroundStyle(color(line.tone, plain: CicadaTheme.textPrimary))
            }
        }
    }

    /// The tail, with the mark of the service it names beside it (Z-P26). The
    /// slot is one ignored-children element, so the mark adds nothing to what
    /// VoiceOver reads. The words already name the service.
    private func tailView(_ line: SentenceLine) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingXS) {
            if let mark = line.mark {
                SentenceMarkView(mark: mark)
            }
            tailText(line)
        }
    }

    /// The first form that fits the column: one line at 17 pt, one line at 15 pt, else two lines at 17 pt.
    /// `ViewThatFits` measures each form's ideal width, which for a one-line text is its unwrapped width, so a form is
    /// picked only when the whole tail fits it.
    private func tailText(_ line: SentenceLine) -> some View {
        // In `SentenceSlot.TailForm`'s order.
        ViewThatFits(in: .horizontal) {
            tailForm(line, .oneLine)
            tailForm(line, .oneLineAtFloor)
            tailForm(line, .twoLines)
        }
    }

    @ViewBuilder
    private func tailForm(_ line: SentenceLine, _ form: SentenceSlot.TailForm) -> some View {
        let tail = line.tail ?? " "
        let tailFont = Self.tailFont(size: form.size)
        let tailColor = color(line.tailTone, plain: CicadaTheme.textSecondary)
        if let action = line.action, line.tail != nil {
            let link = tailLink(tail)
            let prefix = String(tail.dropLast(link.count))
            Button { perform(action) } label: {
                (Text(verbatim: prefix).foregroundStyle(tailColor)
                 + Text(verbatim: link).foregroundStyle(CicadaTheme.accent))
                    .font(tailFont)
                    .lineLimit(form.lines)
            }
            .buttonStyle(.cicadaPlain)
        } else {
            Text(verbatim: tail)
                .font(tailFont)
                .foregroundStyle(tailColor)
                .lineLimit(form.lines)
        }
    }
}

// MARK: - The status chip (ROR-118, 2026-11-06)

/// The lead cut for the chip: its runs without the qualifier (that becomes the tag) and without the stop and dash the
/// sentence needed and a chip does not. `tag` is the qualifier with a capital: "Overdue".
struct StatusParts: Equatable {
    var runs: [SentenceRun]
    var tag: String?
}

func statusParts(_ line: SentenceLine) -> StatusParts {
    var runs = sentenceRuns(line)
    var tag: String? = nil
    if let word = line.qualifier, let at = runs.firstIndex(where: { $0.kind == .qualifier }) {
        tag = word.prefix(1).uppercased() + word.dropFirst()
        runs.remove(at: at)
    }
    // "21 to read — ." / "Reading 14 of 25." : the chip ends on its last word. An ellipsis is a word ("Filing…").
    while let last = runs.last, last.kind == .plain {
        var text = last.text
        while let end = text.last, end == "." || end == "," || end == " " { text.removeLast() }
        if text.isEmpty { runs.removeLast(); continue }
        runs[runs.count - 1] = SentenceRun(text: text, kind: .plain)
        break
    }
    return StatusParts(runs: runs, tag: tag)
}

/// The Sleep page's status, small: the count (or the stage) as plain text beside the room, and, when it is true, the
/// lateness as a state — an attention dot and one word ("Overdue"), never a pill (owner 2026-12-01: "the 5 to read
/// overdue pill is horrible UI design"). No capsule and no ring: the room beside it is the page's one framed object,
/// and the run bar under it is the one block. The words are the sentence's lead, which VoiceOver still reads whole
/// (`RoomSentenceView`'s label is `SentenceLine.spoken`): "21 to read — overdue." is heard, count and all. The dot is
/// `warning`, the attention dot's one use (DR-7), the word stays secondary ink; no accent (DR-5). It never animates
/// (DR-60).
struct SleepStatusChip: View {
    let line: SentenceLine

    private func ink(_ tone: SentenceTone, plain: Color) -> Color {
        switch tone {
        case .plain: plain
        case .warning: CicadaTheme.warning
        case .danger: CicadaTheme.danger
        }
    }

    private func label(_ parts: StatusParts) -> Text {
        let counted = parts.runs.contains { $0.kind == .numeral }
        let wordInk = ink(line.tone, plain: counted ? CicadaTheme.textSecondary : CicadaTheme.textPrimary)
        let numeralInk = ink(line.tone, plain: CicadaTheme.textPrimary)
        return parts.runs.reduce(Text(verbatim: "")) { text, run in
            switch run.kind {
            case .numeral:
                return text + Text(verbatim: run.text)
                    .font(CicadaTheme.font(size: 24, weight: .semibold, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(numeralInk)
            case .plain, .qualifier:
                return text + Text(verbatim: run.text)
                    .font(CicadaTheme.font(size: 15, weight: counted ? .regular : .medium))
                    .foregroundStyle(wordInk)
            }
        }
    }

    var body: some View {
        let parts = statusParts(line)
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingMD) {
            label(parts)
                .lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
            if let tag = parts.tag {
                HStack(spacing: CicadaTheme.scaled(6)) {
                    Circle()
                        .fill(CicadaTheme.warning)
                        .frame(width: CicadaTheme.scaled(6), height: CicadaTheme.scaled(6))
                        .alignmentGuide(.firstTextBaseline) { $0[.bottom] + CicadaTheme.scaled(1) }
                    Text(verbatim: tag)
                        .font(CicadaTheme.metaMediumFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                }
            }
        }
    }
}

/// The sentence slot's geometry (R-Z5 as amended 2026-10-16 and 2026-10-17): the forms a tail may take, in the order
/// the slot tries them. The slot reserves nothing: it is as tall as the line it shows.
enum SentenceSlot {
    /// Whether the line under the lead is drawn: only when there is a tail to put in it (a mark rides a tail).
    static func drawsTail(_ line: SentenceLine) -> Bool {
        guard let tail = line.tail else { return false }
        return !tail.trimmingCharacters(in: .whitespaces).isEmpty
    }

    enum TailForm: CaseIterable, Hashable {
        /// One line at the tail's own 17 pt.
        case oneLine
        /// One line at the tail's floor (15 pt), before anything wraps.
        case oneLineAtFloor
        /// Two lines at 17 pt — the last resort, for a tail near R-Z13's 80-character budget.
        case twoLines

        var size: CGFloat { self == .oneLineAtFloor ? RoomSentenceView.tailFloorSize : RoomSentenceView.tailSize }
        var lines: Int { self == .twoLines ? 2 : 1 }
    }
}

/// What the dwell task restarts on: the line on show, and whether the pointer
/// is inside the room or the sentence.
private struct DwellKey: Equatable {
    let slot: RoomSlot
    let inside: Bool
}

/// A `SentenceMark`, drawn. At 15 pt it sits beside the 17 pt tail
/// without out-weighing it.
private struct SentenceMarkView: View {
    let mark: SentenceMark

    var body: some View {
        switch mark {
        case .origin(let origin): OriginMark(origin: origin, size: 15)
        case .engine(let engine): EngineMark(engine: engine, size: 15)
        }
    }
}
