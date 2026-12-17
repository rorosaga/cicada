import SwiftUI
import CicadaUI

// MARK: - Sleep debt resolution (SSE-first, REST fallback)

/// A merged, presentation-ready read of "how far behind is Sleep" — Rested %
/// and its components. `resolveSleepDebt` prefers the continuously-updating
/// SSE `sleep` event (so the number moves even while idle, with no separate
/// poll loop) and falls back to whatever the last `/sleep/status` fetch
/// returned whenever the SSE stream hasn't produced a debt block yet (cold
/// start, or momentarily reconnecting) — same "never blank, last-known-good"
/// posture the rest of the Store already has.
struct SleepDebtView: Equatable {
    var restedPct: Int?
    var volumePct: Int
    var agePct: Int
    var unprocessedCount: Int
    var hasRunBefore: Bool
    var hoursSinceLastCycle: Double?
}

/// Pure so the SSE-vs-REST precedence is unit-testable without a live
/// connection. `sse` wins field-by-field only when it actually carries a
/// value (an SSE payload predating this field, or one that hasn't ticked
/// since reconnect, decodes those as `nil`) — never a partial merge that
/// mixes a stale SSE `unprocessedCount` with a fresher REST `restedPct`, so
/// this returns SSE's own full reading or REST's, never a hybrid of both.
func resolveSleepDebt(sse: SleepEventPayload?, status: SleepStatusResponse?) -> SleepDebtView? {
    if let sse, let unprocessedCount = sse.unprocessedCount {
        return SleepDebtView(
            restedPct: sse.restedPct,
            volumePct: sse.volumePct ?? 0,
            agePct: sse.agePct ?? 0,
            unprocessedCount: unprocessedCount,
            hasRunBefore: sse.hasRunBefore ?? false,
            hoursSinceLastCycle: sse.hoursSinceLastCycle
        )
    }
    guard let debt = status?.debt else { return nil }
    return SleepDebtView(
        restedPct: debt.restedPct,
        volumePct: debt.volumePct,
        agePct: debt.agePct,
        unprocessedCount: debt.unprocessedCount,
        hasRunBefore: debt.hasRunBefore,
        hoursSinceLastCycle: debt.hoursSinceLastCycle
    )
}

/// Same SSE-first, REST-fallback precedence as `resolveSleepDebt`, for the
/// single Progress % scalar.
func resolveProgressPct(sse: SleepEventPayload?, status: SleepStatusResponse?) -> Int? {
    sse?.progressPct ?? status?.progressPct
}

/// Same SSE-first, REST-fallback precedence again (G125 Task 7), for the two
/// per-origin dicts the desk card's book pile and study list both read.
/// `sse`'s own dict wins only when it is non-nil — an SSE payload predating
/// G125 R3, or one that hasn't ticked since reconnect, decodes both as `nil`
/// and must fall back to the last REST `/sleep/status` fetch rather than
/// being read as "nothing queued". Neither source ever returns `nil` itself
/// (both `SleepStatusResponse` fields default to `[:]` on decode), so the
/// only genuinely empty result is "no status has loaded yet at all".
func resolveOriginCounts(
    sse: SleepEventPayload?,
    status: SleepStatusResponse?
) -> (queueByOrigin: [String: Int], readByOrigin: [String: Int]) {
    let queue = sse?.queueByOrigin ?? status?.queueByOrigin ?? [:]
    let read = sse?.readByOrigin ?? status?.readByOrigin ?? [:]
    return (queue, read)
}

/// SSE-first, REST-fallback for the person-started run's progress (G163, the H1 rule again). The status
/// carries the whole block (the stop's sentence, requeued, skipped); the SSE event carries the moving
/// counts, so it overlays them when both describe the same run (same frozen total) and stands in for
/// the status before that has landed. Never a hybrid of two different runs.
func resolveDrain(sse: SleepEventPayload?, status: SleepStatusResponse?) -> SleepDrainInfo? {
    let live = sse?.drain
    guard var base = status?.drain else {
        return live.map { SleepDrainInfo(frozen: $0.frozen, batch: $0.batch, batches: $0.batches, filed: $0.filed,
                                         active: $0.active, finished: !$0.active && $0.stop == nil,
                                         stop: $0.stop.map { SleepDrainInfo.Stop(reason: $0) }) }
    }
    guard let live, live.frozen == base.frozen else { return base }
    base.batch = live.batch; base.batches = live.batches; base.filed = live.filed; base.active = live.active
    if base.stop == nil, let reason = live.stop { base.stop = SleepDrainInfo.Stop(reason: reason) }
    // Sleep page v5 — the live counters, only where the event carries them (never a fabricated 0).
    if let calls = live.calls { base.calls = max(base.calls ?? 0, calls) }
    if let parked = live.parked { base.parked = parked }
    if let arrived = live.arrived { base.arrivedSince = arrived }
    if var state = base.batchState, state.index == live.batch {
        if let read = live.read { state.read = read }
        if let failed = live.failed { state.failed = failed }
        base.batchState = state
    }
    if var stages = base.stages {
        for i in stages.indices {
            if stages[i].id == "read", let read = live.read { stages[i].done = read }
            if stages[i].id == "sort", let sort = live.sort { stages[i].done = sort }
            if stages[i].id == "decide", let decide = live.decide { stages[i].done = decide }
        }
        base.stages = stages
    }
    return base
}

// MARK: - Mood derivation (reuses BookwormState — see MenuBar/BookwormState.swift)

/// The Sleep page's OWN mood derivation. Reuses the same `BookwormState`
/// cases the menu-bar bookworm derives to, but from DIFFERENT inputs: Sleep
/// debt (unprocessed queue + time since Sleep last ran), not the menu bar's
/// inbox-item count + capture staleness (`deriveBookwormState` in
/// `MenuBar/BookwormState.swift`, untouched by this — different question,
/// different derivation, same vocabulary of states).
///
/// Precedence (highest wins), mirroring `deriveBookwormState`'s own stated
/// order: sleeping > error > digesting > hungry > curious > happy > awake.
///
/// - `justFinishedAt`: set by the caller the moment its own poll observes a
///   running -> idle transition (mirrors `MenuBarManager`'s own tracking);
///   `.digesting` shows for 6s after, matching the menu bar's window.
/// - a cancelled cycle never reads as `.digesting` (Track Z §6.5), nor does a person-started run that
///   stopped at the plan's limit (G163): it filed batches, but it did not finish
/// - `intakeInFlight`: `Store.intakeInFlight` (G125 R2) — the upload overlay
///   sets this while an import/upload is landing. It forces `.reading` ahead
///   of happy/hungry (the worm is visibly busy consuming what just arrived,
///   even if the queue reads 0 because the fetch hasn't caught up yet) but
///   never ahead of sleeping/error/digesting — those three are already-true
///   facts about the LAST or CURRENT cycle, and intake-in-flight is only a
///   hint about what is about to be queued.
func deriveSleepPageMood(
    status: SleepStatusResponse?,
    debt: SleepDebtView?,
    justFinishedAt: Date?,
    intakeInFlight: Bool = false,
    paused: Bool = false,
    now: Date = .now
) -> BookwormState {
    guard let status else { return .awake }
    if status.status == "running" {
        return .sleeping(stage: activeStage(completed: status.stage))
    }
    // Sleep page v5 — a paused run is the worm at its desk with the pile still there: never a failure (the engine
    // stop's sentence lives on the paused record), never a chew, never a cheer.
    if paused { return .reading }
    if let err = status.error, !err.isEmpty {
        return .error   // R6: the failure is the news, not the six-second chew
    }
    // Track Z §6.5: a CANCELLED cycle filed nothing, so it never chews. The
    // caller stamps `justFinishedAt` on any running→idle edge (SleepView), and
    // this is the one place that edge becomes a mood.
    if !status.cancelled, status.drain?.stop == nil, let f = justFinishedAt, now.timeIntervalSince(f) < 6 {
        return .digesting
    }
    if intakeInFlight {
        return .reading
    }
    guard let debt else { return .awake }
    if debt.unprocessedCount == 0 {
        return .happy
    }
    // "Large debt" — rested has fallen to a fifth or less — OR "long gap"
    // — Sleep hasn't run in two days — either is enough to read as hungry,
    // matching the OR the spec asked for (not requiring both at once).
    let largeDebt = (debt.restedPct ?? 100) <= 20
    let longGap = (debt.hoursSinceLastCycle ?? 0) > 48
    if largeDebt || longGap {
        return .hungry
    }
    // R2: the Sleep page reads a non-empty, non-overdue queue as "reading",
    // never "curious" — `.curious` on this page would collide with the menu
    // bar's own meaning of the same case (inbox items), and the study desk's
    // whole point is showing the worm at work on what's queued.
    return .reading
}

// MARK: - Bracket caption (G107: rendered under the page mascot)

/// The bracketed, monospaced status line is the caption `BookwormView` shows
/// beneath the 24×24 colour sprite on the Sleep page (ruling R9). From
/// 2026-09-01 until the art shipped on 2026-09-02 it was the WHOLE mascot —
/// the old ~16×16 template glyph could not show mood at page scale, so the
/// interim ruling was one line of plain text; the 2026-09-02 ask superseded
/// that, and the text survived as the caption rather than the character.
/// It still reuses the SAME `BookwormState` `deriveSleepPageMood` produces,
/// so the worm and its caption can never disagree about the mood.
///
/// Since G125 v3 (R-A4/P8) the sprite has no visible caption at all — the
/// study room positions the worm by its own box, and a VStack'd caption would
/// move it off the cushion — so this line survives as the hero group's
/// VoiceOver label. It is **re-composed, never rewritten**: the numeral is
/// `heroCount`, the phrase after it is `bracketTail`, and both live in
/// `SleepHero.swift` beside `heroQualifier`, which the visible chip renders.
/// One switch, three readers, so the chip and the caption cannot drift apart.
/// The twelve strings `SleepMoodTests.test_bracketText_*` asserts must
/// survive this composition byte-for-byte — `SleepHeroTests` re-asserts every
/// one of them from the other side for exactly that reason.
func sleepDebtBracketText(_ state: BookwormState, debt: SleepDebtView?) -> String {
    let numeral = heroCount(state, debt: debt).map(String.init)
    let parts = [numeral, bracketTail(state, debt: debt)]
        .compactMap { $0 }
        .filter { !$0.isEmpty }
    return "[ " + parts.joined(separator: " ") + " ]"
}

/// Semantic color per mood, drawn entirely from `CicadaTheme` — no new
/// palette. Deliberately calm: `hungry` (the worst backlog state) tops out at
/// `.warning`, never `.danger` — a backlog is information, not an alarm
/// (UX principle 4: "non-intrusive nudging"). `error` is the one state
/// allowed `.danger` — a failed cycle is an alarm, a backlog is not (G107, R9).
func sleepDebtBracketColor(_ state: BookwormState) -> Color {
    switch state {
    case .awake: CicadaTheme.textTertiary
    case .sleeping, .digesting: CicadaTheme.accent
    case .happy: CicadaTheme.success
    case .curious: CicadaTheme.textSecondary
    case .reading: CicadaTheme.textSecondary
    case .hungry: CicadaTheme.warning
    case .error: CicadaTheme.danger
    }
}
