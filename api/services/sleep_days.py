"""The Sleep page's year (G125, owner 2026-12-22): what each day brought in and from where, whether Sleep ran, and what
one day changed and cost.

A day is the person's own day (``when.local_day`` in the machine's zone), as on a project's page. What came in counts
each conversation or save on the day it is from; a save with no date of its own carries the day it arrived. Whether Sleep
ran is read from its commits, so it is known only since this memory began: an earlier day is *unknown*, never "did not
run". Cost is the ledger's own rows on that day, a stopped run's included: what was charged, and apart from it
that a plan covered some. A plan has no price per call, so none is said; a call billed by use and answered with no price
on record makes the figure *partial*. Engine-free; ids, counts and enums only.
"""
from __future__ import annotations

import asyncio
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

from loguru import logger

from api.models.schemas import SleepDay, SleepDayCost, SleepDaySource, SleepDays, SleepDaySquare
from api.services import bank_index, git_service, telemetry, when

#: Bumped when either answer changes shape for the same files (folded into their ETags).
SHAPE = "sleep-days-1"
#: Conversations Cicada writes itself are not something that came in.
OWN_ORIGINS = frozenset({"sleep"})

#: ``(bank, zone) -> (episodes' generation, {day: {origin: count}})``: a click on a day never folds the episodes again.
_counts: dict[tuple[str, str], tuple[int, dict[date, Counter]]] = {}
#: ``bank -> (head, [(commit, instant, batch)], began)``, newest first. A capture commits every few minutes, so a new head reads only its own
#: commits; a history that was rewritten (a hard delete) is walked again whole.
_walks: dict[str, tuple[str, list["Commit"], datetime | None]] = {}
_BATCH = re.compile(r"\(batch (\d+) of \d+\)", re.I)
#: One Sleep commit: its hash, its instant and, for a run that saves as it reads, which save it was.
Commit = tuple[str, datetime, int | None]


def episode_day(fm: dict, tz: tzinfo) -> date | None:
    instant = when.parse_instant(fm.get("timestamp"))
    return when.local_day(instant, tz) if instant else None


def episodes_on(memory_path: Path, day: date, tz: tzinfo, origins: frozenset[str]) -> list[bank_index.IndexedFile]:
    """The day's episodes from these origins, newest first, by the same rule the year counts them."""
    from api.services import sleep_cycle

    out = []
    for f in sleep_cycle.episode_headers(memory_path):
        came_from = sleep_cycle.queue_origin(f.frontmatter)
        if came_from in OWN_ORIGINS or came_from not in origins or episode_day(f.frontmatter, tz) != day:
            continue
        out.append(f)
    return out[::-1]


def _came_in(memory_path: Path, tz: tzinfo) -> dict[date, Counter]:
    from api.services import sleep_cycle

    key, generation = (str(memory_path), str(tz)), bank_index.generation(memory_path, "episodes")
    kept = _counts.get(key)
    if kept and kept[0] == generation:
        return kept[1]
    days: dict[date, Counter] = defaultdict(Counter)
    for f in sleep_cycle.episode_headers(memory_path):
        origin = sleep_cycle.queue_origin(f.frontmatter)
        if origin not in OWN_ORIGINS and (day := episode_day(f.frontmatter, tz)):
            days[day][origin] += 1
    _counts[key] = (generation, dict(days))
    return _counts[key][1]


def runs_by_day(commits: list[Commit], tz: tzinfo) -> dict[date, int]:
    """How many times Sleep ran on each day. A run's saves count up, so one that does not begins another run; a run that
    crosses midnight ran on both days."""
    runs: dict[date, set[int]] = defaultdict(set)
    run, last = 0, None
    for _, at, batch in reversed(commits):
        if batch is None or last is None or batch <= last:
            run += 1
        last = batch
        runs[when.local_day(at, tz)].add(run)
    return {day: len(ids) for day, ids in runs.items()}


async def _log(memory_path: Path, *args: str) -> list[Commit]:
    out = await git_service._run_git(memory_path, "log", "--regexp-ignore-case", "--grep=^Sleep cycle",
                                     "--format=%H%x1f%aI%x1f%s", *args)
    rows = []
    for line in out.splitlines():
        commit, at, subject = (line.split("\x1f", 2) + ["", ""])[:3]
        if git_service._cycle_kind(subject.strip()) == "sleep" and (instant := when.parse_instant(at)):
            batch = _BATCH.search(subject)
            rows.append((commit, instant, int(batch[1]) if batch else None))
    return rows


async def sleep_commits(memory_path: Path) -> tuple[list[Commit], datetime | None]:
    """Every Sleep commit that read something, with its instant, and when this memory's history begins."""
    from api.services import sync_service

    head = await asyncio.to_thread(sync_service.git_head, memory_path)
    if not head or not (Path(memory_path) / ".git").exists():
        return [], None
    key = str(memory_path)
    kept = _walks.get(key)
    if kept and kept[0] == head:
        return kept[1], kept[2]
    try:
        if kept:
            try:
                await git_service._run_git(memory_path, "merge-base", "--is-ancestor", kept[0], head)
                rows, began = await _log(memory_path, f"{kept[0]}..{head}") + kept[1], kept[2]
                _walks[key] = (head, rows, began)
                return rows, began
            except git_service.GitError:
                pass
        rows = await _log(memory_path, head)
        roots = await git_service._run_git(memory_path, "log", "--max-parents=0", "--format=%aI", head)
        began = min((i for i in map(when.parse_instant, roots.split()) if i), default=None)
    except git_service.GitError:
        return [], None
    _walks[key] = (head, rows, began)
    return rows, began


async def year(memory_path: Path, *, end: date, weeks: int, tz: tzinfo) -> SleepDays:
    """``GET /sleep/days``: only the days with something on them; the client lays the empty ones."""
    start = end - timedelta(days=weeks * 7 - 1)
    came, (commits, began) = await asyncio.gather(asyncio.to_thread(_came_in, memory_path, tz),
                                                  sleep_commits(memory_path))
    ran = runs_by_day(commits, tz)
    lit = sorted(d for d in set(came) | set(ran) if start <= d <= end)
    totals: Counter = Counter()
    for d in lit:
        totals.update(came.get(d) or {})
    return SleepDays(
        start=start.isoformat(), end=end.isoformat(), began=when.local_day(began, tz).isoformat() if began else None,
        first=min(came).isoformat() if came else None,
        sources=[SleepDaySource(origin=o, count=n) for o, n in totals.most_common()],
        days=[SleepDaySquare(day=d.isoformat(), count=sum((came.get(d) or {}).values()), runs=ran.get(d, 0),
                             sources=dict(came.get(d) or {})) for d in lit])


def _cost(day: date, tz: tzinfo, bank: str) -> SleepDayCost | None:
    """What Sleep's own calls of that local day cost. ``None`` when the ledger holds none (telemetry off, or no call)."""
    # The ledger's days are UTC, so a local day touches up to three of them.
    calls = [e for e in telemetry.read_events(start=day - timedelta(days=1), end=day + timedelta(days=1))
             if e.kind == "llm_call" and e.bank == bank and isinstance(e.refs, dict) and e.refs.get("cycle_id")
             and (at := when.parse_instant(e.ts)) and when.local_day(at, tz) == day]
    if not calls:
        return None
    charged = [e.cost_usd for e in calls if e.billing == "usage" and e.cost_usd is not None]
    return SleepDayCost(charged_usd=round(sum(charged), 6) if charged else None,
                        on_plan=any(e.billing == "subscription" for e in calls),
                        on_this_mac=any(e.billing == "free" for e in calls),
                        # Answered (it has tokens) and billed by use, with no price on record.
                        unpriced=sum(1 for e in calls if e.billing == "usage" and e.cost_usd is None and e.tokens))


async def one(memory_path: Path, day: date, tz: tzinfo, bank: str) -> SleepDay:
    """``GET /sleep/days/{day}``."""
    came, (commits, began), cost = await asyncio.gather(
        asyncio.to_thread(_came_in, memory_path, tz), sleep_commits(memory_path),
        asyncio.to_thread(_cost, day, tz, bank))
    here = came.get(day) or Counter()
    hashes = [commit for commit, at, _ in commits if when.local_day(at, tz) == day]
    return SleepDay(
        day=day.isoformat(), count=sum(here.values()),
        sources=[SleepDaySource(origin=o, count=n) for o, n in here.most_common()],
        known=began is not None and day >= when.local_day(began, tz),
        began=when.local_day(began, tz).isoformat() if began else None,
        history=await git_service.get_sleep_commits(memory_path, hashes), cost=cost)


_warming: dict[str, asyncio.Task] = {}
#: The pass rests this many times as long as it works, so it takes about a fifth of one core.
REST = 4


def start_warm(memory_path: Path) -> None:
    """Classify every Sleep commit nobody has opened yet, newest first, in the background: what one did is two seconds of
    work, once, and a day may hold eighty (`commit_changes` remembers it; a hard delete drops it all). One pass a bank."""
    key = str(memory_path)
    if (task := _warming.get(key)) is None or task.done():
        _warming[key] = asyncio.get_running_loop().create_task(warm(memory_path))


async def warm(memory_path: Path) -> int:
    from api.services import sleep_consolidated, sleep_cycle

    done = 0
    try:
        for commit, _, _ in (await sleep_commits(memory_path))[0]:
            if await sleep_consolidated.remembered(memory_path, commit):
                continue
            while sleep_cycle.get_sleep_state().status == "running":
                await asyncio.sleep(60)
            began = asyncio.get_running_loop().time()
            await sleep_consolidated.remember(memory_path, commit)
            done += 1
            await asyncio.sleep(REST * (asyncio.get_running_loop().time() - began))
    except Exception as exc:  # noqa: BLE001 - work done ahead; whoever opens the day does what is left
        logger.debug(f"sleep days: warm pass stopped: {type(exc).__name__}")
    return done
