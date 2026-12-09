"""The Writer shadow for "write a page's article only when it is read": which pages a lazy rule would skip, and whether
they were read soon after. Measurement only; nothing here changes what Sleep writes.

Why: the Writer (Stage 3's article and synthesis calls) is about half of every night's spend, and almost none of the
pages it rewrites are ever read. Writing an article only when a page is read could cut that by half or more, but only
the miss rate says what it would cost: how often a page the rule skipped is opened within a week. The change itself
would amend ruling 70 (the read counter orders the inbox and nothing else) and weighs against "accuracy over model
price" (owner 2026-11-23), so it waits for these numbers and the owner.

**What is kept, and where.** ``$CICADA_HOME/lazy-articles/<bank id>.db`` (0700 dir, 0600 file), one per memory, named by
the bank's id as ``page_reads`` names its own. Page ids, days, a run id and enums; never a word of a page, a query or a
name. Outside every bank, never in git, never served by any route, tool, ``/v1``, export, sync or replica.

- ``nights``: one row per page the Writer called a model for on a night (``night`` the run's day, ``run`` its id,
  ``kind`` create or update) and the rules that would have skipped it (:data:`RULES`, possibly none, so the share of the
  Writer's calls each rule saves is in the same table).
- ``reads``: a read of a logged page, by day and how: ``opened`` (the app's card, ``cicada_recall_detail``,
  ``cicada_project``), ``shown`` (recall listed it, Ask read it) or ``hook`` (the recall hook put it in a prompt).

**The rules**, side by side, each read from ``page_reads`` as it stood before the night (today's reads left out, as the
inbox order leaves them out): ``never_read`` no counted read since the counter began; ``unread_30d`` none in the 30 days
before the night; ``faint`` a decayed count under :data:`FAINT` (half an opened day: a page recall or Ask showed once or
twice and no one opened, or one opened more than 30 days ago).

**Hook injections are their own column.** ``page_reads`` does not count them (no one chose the page). Here they are
kept apart and the readout gives the miss rate both without and with them: the hook's note carries a page's summary,
which is cut from the article (``search_index`` summarises the prose), so a page used only through the hook does read
the Writer's output, a line of it. Without the hook is the rate under ruling 70's own definition of a read; with it is
the bound.

**Bounded.** It logs :data:`MAX_NIGHTS` distinct nights per memory, then stops logging; reads are recorded for a logged
page only up to :data:`WINDOW_DAYS` after the last logged night. Deleting the file starts a new measurement. The same
gates as ``page_reads`` (recording off, Cicada's own spawns, a demo bank, a replica: nothing is kept), and only inside a
Sleep run (a run id) so a test or a benchmark never logs. Deleting a bank deletes its file; a hard delete (ruling 98)
removes its pages' rows. Nothing here raises into Sleep or a read; a failure logs its class name, never a page id.

``api/scripts/lazy_articles_readout.py`` prints the miss rate per rule.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from loguru import logger

from api.services.auth import cicada_home

DIRNAME = "lazy-articles"
MAX_NIGHTS = 7
#: How long after a night a read counts as a miss of that night's skip.
WINDOW_DAYS = 7
UNREAD_DAYS = 30
FAINT = 0.5
RULES = ("never_read", "unread_30d", "faint")
HOWS = ("opened", "shown", "hook")

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS nights (
        night TEXT NOT NULL, run TEXT NOT NULL, page TEXT NOT NULL, kind TEXT NOT NULL, rules TEXT NOT NULL,
        PRIMARY KEY (night, page))""",
    """CREATE TABLE IF NOT EXISTS reads (
        page TEXT NOT NULL, day TEXT NOT NULL, how TEXT NOT NULL, PRIMARY KEY (page, day, how))""",
    "CREATE INDEX IF NOT EXISTS nights_page ON nights (page)",
)

_LOCK = threading.Lock()
#: ``(bank id, page, day, how)`` already written by this process. Only a write is remembered: a page found unlogged may be
#: logged by a run in another process later the same day.
_NOTED: set[tuple[str, str, str, str]] = set()


def path_for(key: str) -> Path:
    return cicada_home() / DIRNAME / f"{key}.db"


@contextmanager
def _db(key: str, create: bool):
    target = path_for(key)
    if not create and not target.is_file():
        yield None
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target.parent, 0o700)
    except OSError:
        pass
    conn = sqlite3.connect(str(target), timeout=0.5)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        for statement in _SCHEMA:
            conn.execute(statement)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        yield conn
        conn.commit()
    finally:
        conn.close()


def rules_for(page: str, last: dict[str, tuple[str, float]], night: date) -> list[str]:
    """The rules that would skip ``page``'s article tonight, from ``page_reads.last_read`` (days before ``night``)."""
    seen = last.get(page)
    if seen is None:
        return list(RULES)
    day, r = seen
    out = []
    try:
        if (night - date.fromisoformat(day)).days > UNREAD_DAYS:
            out.append("unread_30d")
    except ValueError:
        pass
    if r < FAINT:
        out.append("faint")
    return out


#: The live rule (G256 step 3, ruling 70 amended 2026-12-09): the shadow's ``faint``, which skipped the most Writer calls at the same miss
#: rate. A page someone opened in about the last month, or that recall or Ask showed more than once, gets its article
#: at Sleep as before; any other page keeps the deterministic merge and the ``prose_owed`` stamp (`prose_owed`) until
#: a read brings it back. Nothing the record holds waits: only the lead and the Article are written later.
LIVE_RULE = "faint"


def live_reads(memory_path, night: date) -> dict[str, tuple[str, float]] | None:
    """What the live rule reads: ``page_reads.last_read`` up to and INCLUDING ``night`` (a page opened today is
    written tonight), or ``None`` when nothing waits here: the counter is off for this bank (recording off, a demo
    bank, a replica), so every page would look unread. Never raises."""
    try:
        from api.services import page_reads

        if memory_path is None:
            return None
        return page_reads.last_read(Path(memory_path), today=night + timedelta(days=1))
    except Exception as exc:  # noqa: BLE001 - a failure writes every page, as before
        logger.warning(f"lazy articles: reads skipped ({type(exc).__name__})")
        return None


def waits(page: str, reads: dict[str, tuple[str, float]] | None, night: date) -> bool:
    """Whether ``page``'s article waits for a read tonight (``reads`` from :func:`live_reads`; ``None`` never waits)."""
    return reads is not None and LIVE_RULE in rules_for(page, reads, night + timedelta(days=1))


def _run_id() -> str | None:
    from api.services import agent_engine, sleep_drain

    cycle_id = agent_engine.cycle_id_from_scope(agent_engine.current_scope())
    return sleep_drain.drain_id_for(cycle_id) or cycle_id or None


def log_night(memory_path, jobs: list[dict], *, night: date | None = None, run_id: str | None = None) -> int:
    """Stage 3's pages tonight: one row per page the Writer calls a model for, with the rules that would skip it.
    Returns the rows written. Only inside a Sleep run, only while fewer than :data:`MAX_NIGHTS` nights are kept. Never
    raises."""
    try:
        from api.services import page_reads

        if memory_path is None:
            return 0
        run = run_id or _run_id()
        if not run:
            return 0
        pages = [(str(job["change"]["id"]), "create" if job["change"].get("action") == "create" else "update")
                 for job in jobs if job.get("article") or not job.get("no_rewrite")]
        if not pages:
            return 0
        night = night or date.today()
        last = page_reads.last_read(Path(memory_path), today=night)
        if last is None:   # the counter is off here: every page would look unread
            return 0
        key = page_reads.bank_key(Path(memory_path))
        if key is None:
            return 0
        iso = night.isoformat()
        with _db(key, create=True) as conn:
            nights = {row[0] for row in conn.execute("SELECT DISTINCT night FROM nights")}
            if iso not in nights and len(nights) >= MAX_NIGHTS:
                return 0
            wrote = 0
            for page, kind in pages:
                cur = conn.execute("INSERT OR IGNORE INTO nights (night, run, page, kind, rules) VALUES (?, ?, ?, ?, ?)",
                                   (iso, run, page, kind, ",".join(rules_for(page, last, night))))
                wrote += max(cur.rowcount, 0)
        return wrote
    except Exception as exc:  # noqa: BLE001 - a measurement never costs a night
        logger.warning(f"lazy articles: night skipped ({type(exc).__name__})")
        return 0


def note_read(key: str | None, page: str, day: str, how: str) -> None:
    """A read of ``page`` on ``day`` (``page_reads``'s choke point, after its own gates, or the hook). Kept only for a
    page a night logged, up to :data:`WINDOW_DAYS` after the last night. Never raises."""
    if not key or not page or how not in HOWS:
        return
    slot = (key, page, day, how)
    with _LOCK:
        if slot in _NOTED:
            return
    try:
        target = path_for(key)
        if target.is_file():
            with _db(key, create=False) as conn:
                if conn is not None:
                    row = conn.execute("SELECT MAX(night) FROM nights").fetchone()
                    last = row[0] if row else None
                    if (last and day >= last
                            and day <= (date.fromisoformat(last) + timedelta(days=WINDOW_DAYS)).isoformat()
                            and conn.execute("SELECT 1 FROM nights WHERE page = ? LIMIT 1", (page,)).fetchone()):
                        conn.execute("INSERT OR IGNORE INTO reads (page, day, how) VALUES (?, ?, ?)", (page, day, how))
                        with _LOCK:
                            _NOTED.add(slot)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"lazy articles: read skipped ({type(exc).__name__})")


def note_hook(memory_path, pages, *, today: date | None = None) -> None:
    """The recall hook put ``pages`` in a prompt. The same gates as ``page_reads`` (it is the one that checks them)."""
    try:
        from api.services import page_reads

        if memory_path is None or not pages:
            return
        key = page_reads.active_key(Path(memory_path))
        if key is None:
            return
        day = (today or date.today()).isoformat()
        for page in pages:
            note_read(key, str(page), day, "hook")
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"lazy articles: hook skipped ({type(exc).__name__})")


# ----------------------------------------------------------------------------------------------------------- readout

def readout(memory_path, *, today: date | None = None, window: int = WINDOW_DAYS) -> dict | None:
    """Per rule: the page-nights it would have skipped, the share of the Writer's calls that is, and how many of them
    were read within ``window`` days of their night (opened; opened or shown; any, the hook included). Only nights whose
    window has closed count toward a rate; the rest are listed as open. ``None`` when there is no store."""
    from api.services import page_reads

    key = page_reads.bank_key(Path(memory_path))
    if key is None or not path_for(key).is_file():
        return None
    today = today or date.today()
    with _db(key, create=False) as conn:
        if conn is None:
            return None
        nights = conn.execute("SELECT night, page, kind, rules FROM nights").fetchall()
        reads = conn.execute("SELECT page, day, how FROM reads").fetchall()
    by_page: dict[str, list[tuple[str, str]]] = {}
    for page, day, how in reads:
        by_page.setdefault(page, []).append((day, how))
    closed = sorted({n for n, *_ in nights if (date.fromisoformat(n) + timedelta(days=window)) < today})
    open_ = sorted({n for n, *_ in nights} - set(closed))

    def read_within(page: str, night: str) -> set[str]:
        end = (date.fromisoformat(night) + timedelta(days=window)).isoformat()
        return {how for day, how in by_page.get(page, ()) if night <= day <= end}

    calls = [row for row in nights if row[0] in closed]
    out = {"nights_closed": closed, "nights_open": open_, "window_days": window, "writer_calls": len(calls),
           "rules": {}}
    for rule in RULES:
        skipped = [row for row in calls if rule in row[3].split(",")]
        hit = [read_within(page, night) for night, page, _kind, _rules in skipped]
        n = len(skipped)
        opened = sum(1 for h in hit if "opened" in h)
        real = sum(1 for h in hit if h & {"opened", "shown"})
        anyh = sum(1 for h in hit if h)
        out["rules"][rule] = {
            "skipped": n,
            "skipped_new": sum(1 for row in skipped if row[2] == "create"),
            "share_of_calls": round(n / len(calls), 3) if calls else None,
            "unique_pages": len({row[1] for row in skipped}),
            "read_opened": opened,
            "read_real": real,
            "read_with_hook": anyh,
            "miss_rate_opened": round(opened / n, 4) if n else None,
            "miss_rate": round(real / n, 4) if n else None,
            "miss_rate_with_hook": round(anyh / n, 4) if n else None,
        }
    return out


def forget_bank(bank_id: str | None) -> None:
    """Deleting a bank deletes its store. Never raises."""
    key = str(bank_id or "").strip()
    if not key or "/" in key or "\\" in key or key.startswith("."):
        return
    base = path_for(key)
    for f in (base, base.with_name(base.name + "-wal"), base.with_name(base.name + "-shm")):
        try:
            f.unlink()
        except OSError:
            pass
    reset()


def forget_pages(memory_path, pages) -> int:
    """Ruling 98 (2): a hard delete's pages leave the store, vacuumed. Returns the rows removed. Never raises."""
    from api.services import page_reads

    key = page_reads.bank_key(Path(memory_path))
    wanted = sorted({str(p) for p in pages or () if p})
    if not key or not wanted or not path_for(key).is_file():
        return 0
    try:
        with _db(key, create=False) as conn:
            if conn is None:
                return 0
            gone = 0
            for p in wanted:
                gone += max(conn.execute("DELETE FROM nights WHERE page = ?", (p,)).rowcount, 0)
                gone += max(conn.execute("DELETE FROM reads WHERE page = ?", (p,)).rowcount, 0)
        with _db(key, create=False) as conn:
            if conn is not None:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.execute("VACUUM")
        reset()
        return gone
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"lazy articles: forget skipped ({type(exc).__name__})")
        return 0


def reset() -> None:
    with _LOCK:
        _NOTED.clear()
