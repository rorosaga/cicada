"""Read/watch-later, brought back kindly (G272, slice c): a few saves a week, never a reminder per save.

The person saves far more than they come back to: in the owner's bank about one "Watch later" a day for four years,
most of it older than a year, and almost never a "remind me to watch this". A reminder per save would be a nag per
save. So the phone's Reminders page and always-on assistants get a short, quiet list instead: :data:`PICK` saves a
week, never alerted.

* **Which saves.** Saved in the last :data:`FRESH_DAYS` days; a save older than that lapses out of the pick (it stays
  in the bank and in Saved, untouched). One in a later-style folder ("Watch later", "Read later", "Reading list")
  comes first, then the rest of the recent saves.
* **Not again.** A video the person has watched since (their own watch history, not an agent's watch) leaves the
  pick; so does one they marked done or dropped from the pick, and one they put off ("not this week") until its day.
  Those taps are the person's, kept in the bank by the reminders writer (``reminders.later_mark``).
* **Stable for a week.** The order within a group is a hash of the ISO week and the save's id, so the pick does not
  reshuffle on every open and changes on Monday.

No model, no fetch, nothing written here. The work is one pass over cached frontmatter plus the bodies of the last
months' watch-history days; it is cached per week and per change of the person's taps.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from loguru import logger

PICK = 3
FRESH_DAYS = 180
LATER_FOLDER = re.compile(r"\b(?:watch|read)\s*later\b|\breading\s*list\b|\bto\s+(?:read|watch)\b|\blater\b", re.I)
_VIDEO_ID = re.compile(r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)([\w-]{11})")
_EP_DAY = re.compile(r"^ep_(\d{4}-\d{2}-\d{2})_")
_CACHE: dict[str, tuple[tuple, list[dict]]] = {}


def video_id(url: str) -> str | None:
    m = _VIDEO_ID.search(url or "")
    return m.group(1) if m else None


def _week(day: date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def _watched(memory_path: Path, since: date) -> set[str]:
    """Video ids in the person's own watch history since ``since`` (the history's day episodes, bodies read)."""
    from api.services import bank_index

    out: set[str] = set()
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter or {}
        if not str(fm.get("source_id") or "").startswith("watch-history:"):
            continue
        m = _EP_DAY.match(f.stem)
        if m is None or date.fromisoformat(m.group(1)) < since:
            continue
        try:
            text = Path(f.path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        out.update(_VIDEO_ID.findall(text))
    return out


def _folders(memory_path: Path) -> dict[str, str]:
    """Each episode's save folder, from cached frontmatter."""
    from api.services import bank_index

    return {f.stem: str((f.frontmatter or {}).get("folder") or "") for f in bank_index.files(memory_path, "episodes")
            if (f.frontmatter or {}).get("folder")}


def pick(memory_path: Path, *, today: date, now: datetime) -> list[dict]:
    """This week's few saves to come back to: ``[{id, title, url, day, folder, kind}]``, at most :data:`PICK`."""
    from api.services import reminders, saved_items

    memory_path = Path(memory_path)
    taps = reminders.later_taps(memory_path)
    key = (_week(today), reminders.stamp(memory_path), today.isoformat())
    hit = _CACHE.get(str(memory_path))
    if hit is not None and hit[0] == key:
        return hit[1]
    try:
        rows = saved_items._select(memory_path, saved_items.SavedFilter())["kept"]
    except Exception as exc:  # noqa: BLE001 — the reminders list never fails for the pick
        logger.debug(f"later_pick: saves unreadable ({type(exc).__name__})")
        return []
    since = today - timedelta(days=FRESH_DAYS)
    folders = _folders(memory_path)
    watched: set[str] | None = None
    week = _week(today)
    pool = []
    for row in rows:
        try:
            day = date.fromisoformat(str(row.get("day") or "")[:10])
        except ValueError:
            continue
        if day < since:
            continue
        sid = str(row.get("id") or "")
        tap = taps.get(sid) or {}
        if tap.get("state") in ("done", "dropped"):
            continue
        until = reminders.parse_when(tap.get("until")) if tap.get("state") == "skipped" else None
        if until is not None and until > now:
            continue
        url = str(row.get("_url") or "")
        if (vid := video_id(url)) is not None:
            if watched is None:
                watched = _watched(memory_path, since)
            if vid in watched:
                continue
        folder = folders.get(str(row.get("_episode") or ""), "")
        later = bool(folder and LATER_FOLDER.search(folder))
        order = hashlib.sha1(f"{week}|{sid}".encode()).hexdigest()
        pool.append(((not later, order), {"id": sid, "title": str(row.get("title") or url), "url": url,
                                          "day": day.isoformat(), "folder": folder or None,
                                          "kind": "watch" if video_id(url) else "read"}))
    out = [item for _, item in sorted(pool, key=lambda p: p[0])[:PICK]]
    _CACHE[str(memory_path)] = (key, out)
    return out
