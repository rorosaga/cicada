"""How much each installed skill is actually used (owner 2026-12-01: "sorted somehow by use … no counters").

The one record any agent keeps of it is Claude Code's own: ``~/.claude.json`` holds ``skillUsage`` — per skill name,
how many times it was loaded and when it was last loaded. This module reads that one key and nothing else from the
file (never a transcript, never another key: the file also holds projects and MCP settings, which are not ours), keeps
it in memory keyed by the file's mtime, and returns ``{name: Use}``. No other agent on this Mac keeps such a record, so
a skill only another agent has reads as "no record": the page puts it under *Not used lately*, which for the agents the
person stopped using is the truth.

A plugin's skill is recorded as ``plugin:skill``; it counts for an installed skill of the same name too (Claude Code
loaded the same instructions). Read-only, derived per request, never persisted; the counts are for ordering and are
never shown (the owner: no counters, no badges).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

#: A skill loaded within this many days is in use; anything older (or never loaded) is *Not used lately*.
IN_USE_DAYS = 30
FILE = ".claude.json"
#: Claude Code's config can grow; past this it is not read (the page simply has no usage).
MAX_BYTES = 32 * 1024 * 1024

_cache: dict[str, tuple[float, dict]] = {}


@dataclass(frozen=True)
class Use:
    count: int
    last: datetime | None


def _parse(raw: dict) -> dict[str, Use]:
    usage = raw.get("skillUsage") if isinstance(raw, dict) else None
    out: dict[str, Use] = {}
    if not isinstance(usage, dict):
        return out
    for key, value in usage.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        count = value.get("usageCount")
        stamp = value.get("lastUsedAt")
        last = None
        if isinstance(stamp, (int, float)) and stamp > 0:
            try:
                last = datetime.fromtimestamp(stamp / 1000, tz=timezone.utc)
            except (OverflowError, OSError, ValueError):
                last = None
        out[key] = Use(count if isinstance(count, int) and count > 0 else 0, last)
    return out


def read(base: Path) -> dict[str, Use]:
    """Claude Code's record of skill loads under ``base`` (the agents' home), by the name it recorded."""
    path = base / FILE
    try:
        st = path.stat()
        if st.st_size > MAX_BYTES:
            return {}
        cached = _cache.get(str(path))
        if cached and cached[0] == st.st_mtime:
            return cached[1]
        data = _parse(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    _cache[str(path)] = (st.st_mtime, data)
    return data


def of(name: str, record: dict[str, Use]) -> Use:
    """One installed skill's use: its own name plus every ``plugin:name`` that loaded the same skill."""
    count, last = 0, None
    for key, use in record.items():
        if key == name or key.endswith(":" + name):
            count += use.count
            if use.last and (last is None or use.last > last):
                last = use.last
    return Use(count, last)


def in_use(use: Use, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return use.last is not None and now - use.last <= timedelta(days=IN_USE_DAYS)


def order(rows: list[dict], now: datetime | None = None) -> list[dict]:
    """In use first, the most used on top; then *Not used lately*, the most recently used first, never-used last
    (by name). Reads each row's ``usage`` block (``{lastUsedAt, inUse}``) and its private ``_uses``."""
    def key(row: dict):
        usage = row.get("usage") or {}
        last = usage.get("lastUsedAt") or ""
        if usage.get("inUse"):
            return (0, -int(row.get("_uses") or 0), row["name"])
        return (1, "" if last else "~", _neg(last), row["name"])
    return sorted(rows, key=key)


def _neg(stamp: str) -> str:
    """A descending sort key for an ISO stamp inside an ascending sort (digits inverted)."""
    return "".join(chr(ord("9") - ord(c) + ord("0")) if c.isdigit() else c for c in stamp)
