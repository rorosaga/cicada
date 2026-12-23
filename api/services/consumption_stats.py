"""Aggregations for the Usage page (G51).

Two sources: the telemetry ledger (LLM calls, sleep runs, agentic writes) and
the memory repo's git log (``Cicada-Author``-trailered commits = memory
writes), so the calendar shows history from before the ledger existed.
"""
from __future__ import annotations

import asyncio
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from api.services import episode_ids, git_service, telemetry
from api.services.telemetry import UsageEvent

_RANGE_RE = re.compile(r"^(\d+)d$")


def resolve_range(range_: str, today: date) -> date | None:
    if range_ == "all":
        return None
    if range_ == "month":
        return today.replace(day=1)
    m = _RANGE_RE.match(range_ or "30d")
    days = int(m.group(1)) if m else 30
    return today - timedelta(days=days - 1)


async def _commit_days(memory_path: Path) -> list[tuple[str, list[str]]]:
    """Kept per git head (:func:`git_service.head_memo`): the walk is the whole history, and four reads shared it."""
    return await git_service.head_memo("commit_days", memory_path, lambda: _walk_commit_days(memory_path),
                                       extra=episode_ids.zone_tag())


async def _walk_commit_days(memory_path: Path) -> list[tuple[str, list[str]]]:
    """``(day, authors)`` for every commit in the memory repo.

    ``authors`` is the parsed ``Cicada-Author`` trailer list — EMPTY for a
    legacy untrailered commit, so callers decide what counts: the repo-wide
    calendar keeps only attributed commits (a memory write is a trailered
    write), the per-author calendar (G124 R14) selects one author, and the
    ``"unknown"`` bucket selects exactly the empty lists. One walk, one rule,
    so the three can never disagree on what a "write" is.

    Buckets by the person's own calendar day (ruling 34's zone), like every
    ledger row (``telemetry.own_moment``): never by the commit's recorded
    offset (``git log --date=short``), which would put one evening's commits
    from two machines on two days.
    """
    if not (memory_path / ".git").exists():
        return []
    sep, rec = "\x1f", "\x1e"
    try:
        out = await git_service._run_git(memory_path, "log", f"--format=%aI{sep}%b{rec}")
    except git_service.GitError:
        return []
    # The whole history's records, parsed in a worker thread: tens of thousands of dates on the loop held every poll.
    return await asyncio.to_thread(_parse_commit_days, out, sep, rec)


def _parse_commit_days(out: str, sep: str, rec: str) -> list[tuple[str, list[str]]]:
    commits: list[tuple[str, list[str]]] = []
    for record in out.split(rec):
        if sep not in record:
            continue
        iso_date, body = record.strip("\n").split(sep, 1)
        iso_date = iso_date.strip()
        if not iso_date:
            continue
        try:
            day = datetime.fromisoformat(iso_date).astimezone().date().isoformat()
        except ValueError:
            continue
        commits.append((day, git_service._parse_authors(body)))
    return commits


async def memory_write_days(memory_path: Path) -> dict[str, int]:
    """ISO-day -> attributed-commit count (every author). See ``_commit_days``
    for the day rule; an untrailered commit is not a memory write."""
    days: Counter[str] = Counter(
        day for day, authors in await _commit_days(memory_path) if authors)
    return dict(days)


async def memory_write_days_by_author(memory_path: Path, author: str) -> dict[str, int]:
    """ISO-day -> commit count for ONE ``Cicada-Author`` (G124 R14).

    ``"unknown"`` selects legacy untrailered commits, matching
    ``git_service.get_contributors``' bucket for them — the same walk, just
    the commits whose parsed author list is empty.
    """
    if author == git_service.UNKNOWN_AUTHOR:
        days = Counter(day for day, authors in await _commit_days(memory_path) if not authors)
    else:
        days = Counter(day for day, authors in await _commit_days(memory_path) if author in authors)
    return dict(days)


def streaks(active_days: set[str], today: date) -> tuple[int, int]:
    if not active_days:
        return 0, 0
    days = sorted(date.fromisoformat(d) for d in active_days)
    best = run = 1
    for prev, cur in zip(days, days[1:]):
        run = run + 1 if (cur - prev).days == 1 else 1
        best = max(best, run)
    cursor = today if today.isoformat() in active_days else today - timedelta(days=1)
    current = 0
    while cursor.isoformat() in active_days:
        current += 1
        cursor -= timedelta(days=1)
    return current, best


def _events_in(range_: str, today: date) -> list[UsageEvent]:
    start = resolve_range(range_, today)
    return [e for _, e in telemetry.read_own_days(start, today)]


def _sum_cost(events: list[UsageEvent], attr: str) -> float | None:
    """The known figures summed; ``None`` when no event carried one. A call litellm could not price (a model its
    bundled table does not list) records ``None``, and a range of only such calls is unknown, never ``0.0``."""
    vals = [getattr(e, attr) for e in events if getattr(e, attr) is not None]
    return round(sum(vals), 6) if vals else None


def _add_cost(row: dict, key: str, value: float | None) -> None:
    """Add a figure to a bucket that starts unknown (``None``); an unknown figure leaves it as it was."""
    if value is not None:
        row[key] = (row[key] or 0.0) + value


# Off the event loop (event_loop, 2026-12-06): the app polls these every few seconds, and each reads the month's ledger
# and folds every event in it (100 ms to a second at the owner's scale) — on the loop, that held every other request.
# Each public reader awaits the git walk, then hands the ledger and the arithmetic to a worker thread.


async def summary(memory_path: Path, *, range_: str, today: date) -> dict:
    return await asyncio.to_thread(_summary, await memory_write_days(memory_path), range_, today)


def _summary(write_days: dict[str, int], range_: str, today: date) -> dict:
    events = _events_in(range_, today)
    start = resolve_range(range_, today)
    writes = {d: n for d, n in write_days.items() if start is None or d >= start.isoformat()}
    active = set(writes) | {telemetry.own_moment(e.ts)[0] for e in events}
    cur, best = streaks(active, today)
    return {
        "cost_usd": _sum_cost(events, "cost_usd"),
        "equiv_cost_usd": _sum_cost(events, "equiv_cost_usd"),
        "invocations": sum(e.invocations for e in events if e.kind in ("llm_call", "ask")),
        "tokens": sum(e.tokens for e in events),
        "memory_writes": sum(writes.values()),
        "sleep_runs": sum(1 for e in events if e.kind == "sleep_run"),
        # G61 S3-a: a source write files as `agentic_write` too (ids and enums only) but is not a claim write.
        "agentic_writes": sum(1 for e in events if e.kind == "agentic_write"
                              and not str((e.refs or {}).get("action") or "").startswith("source_")),
        "streak_current": cur,
        "streak_best": best,
        "range": range_,
        "since": start.isoformat() if start else None,
    }


def _levels(values: dict[str, float]) -> dict[str, int]:
    """Map each day's activity score to a 0-4 heatmap level.

    0 = no activity. Nonzero scores are min-max normalized against the
    range's own nonzero min/max and bucketed into levels 1-4, so the busiest
    day in view is always level 4 and the quietest nonzero day is level 1,
    regardless of the absolute scale of the range being viewed.
    """
    nonzero = [v for v in values.values() if v > 0]
    if not nonzero:
        return {d: 0 for d in values}
    lo, hi = min(nonzero), max(nonzero)
    out: dict[str, int] = {}
    for d, v in values.items():
        if v <= 0:
            out[d] = 0
        elif hi == lo:
            out[d] = 4
        else:
            frac = (v - lo) / (hi - lo)
            out[d] = 1 + min(3, int(frac * 4))
    return out


async def calendar(memory_path: Path, *, weeks: int, today: date) -> list[dict]:
    return await asyncio.to_thread(_calendar, await memory_write_days(memory_path), weeks, today)


def _calendar(writes: dict[str, int], weeks: int, today: date) -> list[dict]:
    start = today - timedelta(days=weeks * 7 - 1)
    events = _activity([e for _, e in telemetry.read_own_days(start, today)])
    per_day: dict[str, dict] = {}
    for i in range(weeks * 7):
        d = (start + timedelta(days=i)).isoformat()
        per_day[d] = {"date": d, "memory_writes": writes.get(d, 0), "events": 0, "tokens": 0,
                      "cost_usd": None, "equiv_cost_usd": None}
    for e in events:
        row = per_day.get(telemetry.own_moment(e.ts)[0])
        if row is None:
            continue
        row["events"] += 1
        row["tokens"] += e.tokens
        _add_cost(row, "cost_usd", e.cost_usd)
        _add_cost(row, "equiv_cost_usd", e.equiv_cost_usd)
    # Activity score for the colour level: memory writes, ledger events, and
    # token volume all contribute — tokens dominate at typical scale (a
    # single sizeable LLM call outweighs a couple of memory-write commits),
    # so a heavy-usage day reads as "busier" than a light memory-only day.
    score = {d: r["memory_writes"] + r["events"] + r["tokens"] / 1000 for d, r in per_day.items()}
    levels = _levels(score)
    for d, r in per_day.items():
        r["level"] = levels[d]
        for key in ("cost_usd", "equiv_cost_usd"):
            if r[key] is not None:
                r[key] = round(r[key], 6)
    return list(per_day.values())


async def contributor_calendar(memory_path: Path, *, author: str, weeks: int, today: date) -> list[dict]:
    """The ``/consumption/calendar`` shape for ONE contributor (G124 R14):
    memory writes per day (the person's own), level from writes alone, every other counter
    zero (cost unknown, ``None``) so ``HeatmapView`` renders it with no new cell type."""
    start = today - timedelta(days=weeks * 7 - 1)
    writes = await memory_write_days_by_author(memory_path, author)
    rows: dict[str, dict] = {}
    for i in range(weeks * 7):
        d = (start + timedelta(days=i)).isoformat()
        rows[d] = {"date": d, "memory_writes": writes.get(d, 0), "events": 0, "tokens": 0,
                   "cost_usd": None, "equiv_cost_usd": None}
    levels = _levels({d: float(r["memory_writes"]) for d, r in rows.items()})
    for d, r in rows.items():
        r["level"] = levels[d]
    return list(rows.values())


def top_read_entities(*, range_: str, today: date, limit: int) -> list[dict]:
    """Most-read entity ids from the ``read`` ledger kind (G124 R11) — every
    surface counted (the surface stays in ``refs`` for a later split, G120),
    ids only, newest ``last_read`` kept per id."""
    counts: Counter[str] = Counter()
    last: dict[str, str] = {}
    for e in _events_in(range_, today):
        if e.kind != "read" or not isinstance(e.refs, dict):
            continue
        entity_id = str(e.refs.get("entity_id") or "").strip()
        if not entity_id:
            continue
        counts[entity_id] += 1
        last[entity_id] = max(last.get(entity_id, ""), e.ts)
    return [{"entity_id": eid, "reads": n, "last_read": last[eid]}
            for eid, n in counts.most_common(max(1, limit))]


def _group(events: list[UsageEvent], key: str, label: str) -> list[dict]:
    groups: dict[str, list[UsageEvent]] = defaultdict(list)
    for e in events:
        groups[getattr(e, key) or "unknown"].append(e)
    rows = []
    for name, evs in groups.items():
        rows.append({
            label: name,
            "invocations": sum(e.invocations for e in evs),
            "input_tokens": sum(e.input_tokens for e in evs),
            "output_tokens": sum(e.output_tokens for e in evs),
            "cache_read_tokens": sum(e.cache_read_tokens for e in evs),
            "cache_write_tokens": sum(e.cache_write_tokens for e in evs),
            "tokens": sum(e.tokens for e in evs),
            "cost_usd": _sum_cost(evs, "cost_usd"),
            "equiv_cost_usd": _sum_cost(evs, "equiv_cost_usd"),
        })
    rows.sort(key=lambda r: -r["tokens"])
    return rows


#: Per-turn receipts: one row per reply of every session (G105's `capture`) or
#: per prompt (G149's `hook_recall`). Counting them charts the person's chat
#: cadence, not Cicada's work (G105 final review F1), and `read_events` reads
#: the sibling file `hook_recall` is filed in, so filing it apart is not enough.
PER_TURN_KINDS = frozenset({"capture", telemetry.HOOK_RECALL_KIND, telemetry.READ_AGENT_KIND,
                            telemetry.VIDEO_QUEUE_KIND, telemetry.CHECK_AGENT_KIND})


def _activity(events: list[UsageEvent]) -> list[UsageEvent]:
    """G105 final review F1: a ``capture`` row is a Stop-hook receipt — one per
    reply of every Claude Code/Codex session, zero tokens, zero invocations.
    Counting it as activity made the Usage page's hour-of-day chart, daily
    series, per-bank invocations and (via ``stage=<harness>``) a spurious
    ``by_stage`` row track the person's chat cadence instead of Cicada's own
    work. Feedback kinds (G113 R7) stay — a ``feedback`` stage row is a real
    user action on the graph; a capture row is not an action on anything.
    G149's `hook_recall` row (one per prompt) is the same class."""
    return [e for e in events if e.kind not in PER_TURN_KINDS]


async def stats(memory_path: Path, *, range_: str, today: date) -> dict:
    return await asyncio.to_thread(_stats, range_, today)


def _stats(range_: str, today: date) -> dict:
    events = _activity(_events_in(range_, today))
    calls = [e for e in events if e.kind in ("llm_call", "ask")]
    hours = [0] * 24
    for e in events:
        hour = telemetry.own_moment(e.ts)[1]
        if hour is not None:
            hours[hour] += 1
    by_day: dict[str, dict] = defaultdict(lambda: {"tokens": 0, "cost_usd": None, "equiv_cost_usd": None, "events": 0})
    for e in events:
        d = by_day[telemetry.own_moment(e.ts)[0]]
        d["tokens"] += e.tokens
        _add_cost(d, "cost_usd", e.cost_usd)
        _add_cost(d, "equiv_cost_usd", e.equiv_cost_usd)
        d["events"] += 1
    series = [{"date": d, **{k: (round(v, 6) if isinstance(v, float) else v) for k, v in row.items()}}
              for d, row in sorted(by_day.items())]
    peak = max(series, key=lambda r: r["tokens"], default=None)
    runs = [e for e in events if e.kind == "sleep_run" and e.duration_ms is not None]
    longest = max(runs, key=lambda e: e.duration_ms, default=None)
    by_model = _group(calls, "model", "model")
    # R7 (G113): feedback rows (and `handshake`, G75; `read`, G124 R12) carry no
    # connection and no spend, so grouping them here would invent an "unknown"
    # connection. ``by_stage``/``by_bank`` keep them — a `feedback`, `handshake`
    # or `recall` stage row is informative there. G105 R10 adds the counts-only
    # `capture` row to the same exclusion (``NON_SPEND_KINDS``); ``_activity``
    # above already dropped it from every other view.
    spend = [e for e in events if e.kind not in telemetry.NON_SPEND_KINDS]
    all_events = _activity(telemetry.read_events())
    return {
        "by_model": by_model,
        "by_stage": _group(events, "stage", "stage"),
        "by_connection": _group(spend, "connection", "connection"),
        "by_bank": _group(events, "bank", "bank"),
        "hour_histogram": hours,
        "peak_day": {"date": peak["date"], "tokens": peak["tokens"]} if peak else None,
        "longest_sleep_run": (
            {"cycle_id": longest.refs.get("cycle_id"), "duration_ms": longest.duration_ms,
             "episodes_processed": longest.refs.get("episodes_processed"), "date": telemetry.own_moment(longest.ts)[0]}
            if longest else None
        ),
        "favorite_model": by_model[0]["model"] if by_model else None,
        "lifetime_tokens": sum(e.tokens for e in all_events),
        "first_event": telemetry.own_moment(min(e.ts for e in all_events))[0] if all_events else None,
        "series": series,
        "range": range_,
    }


def per_connection(events: list[UsageEvent], connection_statuses: list[dict]) -> list[dict]:
    by_conn: dict[str, list[UsageEvent]] = defaultdict(list)
    for e in events:
        by_conn[e.connection or "unknown"].append(e)
    rows = []
    for st in connection_statuses:
        evs = by_conn.get(st["id"], [])
        billing = st.get("billing", "usage")
        rows.append({
            "id": st["id"],
            "label": st.get("label", st["id"]),
            "billing": billing,
            "connected": bool(st.get("connected")),
            "price_usd_month": st.get("priceUsdMonth") if billing == "subscription" else None,
            "cost_usd": _sum_cost(evs, "cost_usd") if billing == "usage" else None,
            "equiv_cost_usd": _sum_cost(evs, "equiv_cost_usd"),
            "invocations": sum(e.invocations for e in evs),
            "tokens": sum(e.tokens for e in evs),
            "throttle_events": sum(1 for e in evs if e.throttled or e.kind == "throttle"),
            "by_model": _group([e for e in evs if e.kind in ("llm_call", "ask")], "model", "model"),
        })
    return rows


_CAL_BUCKETS: tuple[tuple[str, float, float], ...] = (
    ("<0.5", 0.0, 0.5), ("0.5–0.7", 0.5, 0.7), ("0.7–0.9", 0.7, 0.9), ("≥0.9", 0.9, 1.01),
)


def _rate(agreed: int, overruled: int) -> float | None:
    judged = agreed + overruled
    return round(agreed / judged, 4) if judged else None


async def feedback(memory_path: Path, *, range_: str, today: date) -> dict:
    """The grounded-reward ledger (G113) as numbers.

    Reads only the three ``telemetry.FEEDBACK_KINDS`` events. A ``neutral``
    verdict (defer / skip / "both") counts toward ``resolutions`` — it is
    engagement — but never toward a rate: a deferral is not a judgement on
    the extractor. Calibration buckets use the ``extractor_confidence`` ref
    the resolution event carried; events without one (decay, clarification)
    are simply absent from that table. ``memory_path`` is accepted for
    signature parity with the other aggregators; nothing here reads the bank.
    """
    return await asyncio.to_thread(_feedback, range_, today)


def _feedback(range_: str, today: date) -> dict:
    start = resolve_range(range_, today)
    events = [e for e in _events_in(range_, today) if e.kind in telemetry.FEEDBACK_KINDS]
    # Ruling 29: Sleep's own settles and the person's undo of one are not the person's verdict on the extractor;
    # they are counted apart (`sleep_settles`) — an undo is the grounded reward against the rule that settled it.
    def _sleeps(e) -> bool:
        refs = e.refs or {}
        return refs.get("by") == "sleep" or refs.get("settled_by") == "sleep"

    sleep_rows = [e for e in events if e.kind == "resolution" and _sleeps(e)]
    resolutions = [e for e in events if e.kind == "resolution" and not _sleeps(e)]

    per_kind: dict[str, dict] = defaultdict(lambda: {"total": 0, "agreed": 0, "overruled": 0})
    actions: Counter[str] = Counter()
    cal: dict[str, dict] = {name: {"n": 0, "agreed": 0} for name, _, _ in _CAL_BUCKETS}
    agreed = overruled = 0
    for e in resolutions:
        refs = e.refs or {}
        verdict = refs.get("verdict")
        kind = str(refs.get("kind") or "unknown")
        row = per_kind[kind]
        row["total"] += 1
        actions[str(refs.get("action") or "unknown")] += 1
        if verdict not in ("agreed", "overruled"):
            continue
        row[verdict] += 1
        if verdict == "agreed":
            agreed += 1
        else:
            overruled += 1
        conf = refs.get("extractor_confidence")
        if isinstance(conf, (int, float)):
            for name, lo, hi in _CAL_BUCKETS:
                if lo <= float(conf) < hi:
                    cal[name]["n"] += 1
                    cal[name]["agreed"] += verdict == "agreed"
                    break

    agreement = [
        {"kind": k, "total": r["total"], "agreed": r["agreed"], "overruled": r["overruled"],
         "rate": _rate(r["agreed"], r["overruled"])}
        for k, r in per_kind.items()
    ]
    agreement.sort(key=lambda r: (-r["total"], r["kind"]))
    calibration = [
        {"bucket": name, "n": cal[name]["n"],
         "agreed_rate": round(cal[name]["agreed"] / cal[name]["n"], 4) if cal[name]["n"] else None}
        for name, _, _ in _CAL_BUCKETS
    ]
    by_action = [{"action": a, "n": n} for a, n in actions.most_common()]

    audits = Counter(str((e.refs or {}).get("action")) for e in events if e.kind == "audit")
    dedup_events = [e for e in events if e.kind == "dedup_verdict"]
    dedup_verdicts = Counter(str((e.refs or {}).get("verdict")) for e in dedup_events)
    settled_rows = [e for e in sleep_rows if (e.refs or {}).get("by") == "sleep"]
    undone_rows = [e for e in sleep_rows if (e.refs or {}).get("settled_by") == "sleep"]
    by_rule: dict[str, dict[str, int]] = defaultdict(lambda: {"settled": 0, "undone": 0})
    for e in settled_rows:
        by_rule[str((e.refs or {}).get("rule") or "unknown")]["settled"] += 1
    for e in undone_rows:
        by_rule[str((e.refs or {}).get("rule") or "unknown")]["undone"] += 1
    return {
        "range": range_,
        "since": start.isoformat() if start else None,
        "sleep_settles": {"settled": len(settled_rows), "undone": len(undone_rows),
                          "by_rule": {k: dict(v) for k, v in sorted(by_rule.items())}},
        "resolutions": len(resolutions),
        "corrections": overruled,
        "rate": _rate(agreed, overruled),
        "agreement": agreement,
        "calibration": calibration,
        "by_action": by_action,
        "audits": {"supersede": audits.get("supersede", 0), "rejected": audits.get("rejected", 0)},
        "dedup": {
            "same": dedup_verdicts.get("same", 0),
            "different": dedup_verdicts.get("different", 0),
            "unsure": dedup_verdicts.get("unsure", 0),
            "merged": sum(1 for e in dedup_events if (e.refs or {}).get("applied") == "merged"),
        },
    }
