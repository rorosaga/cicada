"""Where a claim's decay watermark lives when a pass moves nothing else on its page (speed + git size, 2026-12-07).

Stage 5.56's decay pass stamps every open claim's ``decayed_through`` with the day it charged through, so each interval
is charged once (G85, ruling 1). On the owner's memory most of those claims already stand at confidence 0: the pass
charges them nothing a person could see, yet moving the date rewrote ~1,700 pages a night (each re-related, ~0.14 s) and
put them all in git. Measured on a copy of the live bank, 7 Dec: of the 3,095 pages the decay batch wrote, 1,710 changed
only watermarks (11,925 claims, all but one at 0).

So a page whose claims change in nothing but ``decayed_through`` is not written, and on a page Stage 5.56 writes for
another claim, a claim whose line would change only its date keeps its line (`claim_pipeline._hold_watermarks`, G171). The dates go to one file at the bank
root, ``_claim_watermarks.json``: for each such claim, the watermark its page holds (``base``) and the one the pass
reached (``through``). It is committed like a page (files are the truth; git holds history), in the decay commit under
``cicada``. A night then changes one line per (base, through) group, not a page per claim.

The rule every reader applies (:func:`apply`, :func:`watermark`): a claim's watermark is ``through`` while its page still
holds ``base``; any other value on the page is the page's own, newer word (a writer that changed the date) and wins.
A writer that rewrites a claim line as read keeps ``base``, so the entry still holds; one that renders the claim with
:func:`apply` applied writes ``through`` onto the page, which retires the entry. Entries are keyed by claim id alone, so a
claim a merge moves to another page keeps its entry. Stage 5.56 rewrites the file after each batch from the pages as
reconciled (:func:`Pending`): a page it wrote holds its own dates, an id no page holds any more is dropped.

Losing the file costs a night's dates, never a claim: the claims fall back to their page's watermarks, which are older,
so the next pass charges from there (its live silence is capped, ruling 1).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable, Iterable

FILENAME = "_claim_watermarks.json"

_Entries = dict[str, tuple[str | None, str]]

#: Parsed file per bank, keyed on its stamp (the discipline of `markdown_parser.load_yaml_file`).
_CACHE: dict[str, tuple[tuple, _Entries]] = {}


def path_for(memory_path: Path | str) -> Path:
    return Path(memory_path) / FILENAME


def _stamp(path: Path) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def load(memory_path: Path | str | None) -> _Entries:
    """``{claim id: (base, through)}``; empty when there is no file or it cannot be read. The caller's own dict."""
    if memory_path is None:
        return {}
    path = path_for(memory_path)
    stamp = _stamp(path)
    if stamp is None:
        return {}
    key = os.path.abspath(path)
    hit = _CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return dict(hit[1])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries: _Entries = {}
    for group in data.get("groups", []) if isinstance(data, dict) else []:
        try:
            base, through, ids = group.get("base"), str(group["through"]), group.get("ids") or []
        except (AttributeError, KeyError, TypeError):
            continue
        for claim_id in ids:
            entries[str(claim_id)] = (None if base is None else str(base), through)
    _CACHE[key] = (stamp, entries)
    return dict(entries)


def _day(value) -> str | None:
    return None if value in (None, "") else str(value)


def watermark(entries: _Entries, claim_id, on_page) -> str | None:
    """A claim's watermark: ``through`` while its page holds ``base``, else the page's own."""
    entry = entries.get(str(claim_id)) if entries else None
    if entry is not None and _day(on_page) == entry[0]:
        return entry[1]
    return on_page


def apply(memory_path: Path | str | None, claims: Iterable, *, entries: _Entries | None = None) -> int:
    """Give each claim its watermark (:func:`watermark`), in place; the count changed."""
    entries = load(memory_path) if entries is None else entries
    if not entries:
        return 0
    changed = 0
    for c in claims:
        now = watermark(entries, c.id, c.decayed_through)
        if now != c.decayed_through:
            c.decayed_through = now
            changed += 1
    return changed


def apply_raw(entries: _Entries, raw: dict) -> None:
    """The same for one fence line's dict (the line-level writers: `age_recompute`, `read_on_time_recompute`)."""
    if entries and isinstance(raw, dict) and raw.get("id") is not None:
        now = watermark(entries, raw["id"], raw.get("decayed_through"))
        if now != raw.get("decayed_through"):
            raw["decayed_through"] = now


class Pending:
    """The file's next contents, built by Stage 5.56's write-back one page at a time."""

    def __init__(self, memory_path: Path | str):
        self.memory_path = Path(memory_path)
        self.before = load(memory_path)
        self.after: _Entries = {}

    def keep(self, claims: list, on_page: Callable[[], list[dict] | None]) -> None:
        """A page left as it was loaded (:func:`apply` applied): the entries that still hold for it stay. ``on_page``
        gives the page's claims as the file holds them (``Claim.to_dict`` rows), read only when an entry names one."""
        held = [c for c in claims if str(c.id) in self.before]
        if not held:
            return
        dates = {str(row.get("id")): _day(row.get("decayed_through")) for row in on_page() or []}
        for c in held:
            key = str(c.id)
            base, through = self.before[key]
            if key in dates and dates[key] == base and _day(c.decayed_through) == through:
                self.after[key] = (base, through)

    def moved(self, claims: Iterable, on_page: dict) -> None:
        """A page not written although its claims' watermarks moved: ``on_page`` is each claim's date as the file holds
        it (by id); an entry for every claim whose date differs from it."""
        for c in claims:
            key = str(c.id)
            if key not in on_page:
                continue
            base, now = _day(on_page[key]), _day(c.decayed_through)
            if now is not None and now != base:
                self.after[key] = (base, now)

    def save(self) -> bool:
        """Write the file if its contents changed (removed when empty). ``True`` when written."""
        if self.after == self.before:
            return False
        path = path_for(self.memory_path)
        if not self.after:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            _CACHE.pop(os.path.abspath(path), None)
            return True
        groups: dict[tuple, list[str]] = {}
        for claim_id, (base, through) in self.after.items():
            groups.setdefault((through, base or ""), []).append(claim_id)
        # One group per (through, base), newest first; ids sorted. A night that moves every date changes the group
        # lines, not the id lines: git stores a few bytes, not a page per claim.
        data = {"about": "Claim decay watermarks newer than their page's (api/services/claim_watermarks.py).",
                "groups": [{"through": through, "base": base or None, "ids": sorted(ids)}
                           for (through, base), ids in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1]),
                                                              reverse=True)]}
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        _CACHE.pop(os.path.abspath(path), None)
        return True
