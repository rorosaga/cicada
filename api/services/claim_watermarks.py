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

**Confidence too (2026-12-08).** A decay pass also lowers a fading claim's confidence a little each night, often by less
than the percent the person is shown. A claim whose line would change only its date and such a confidence keeps its
line too, and the entry carries both confidences: ``(base, through, base confidence, confidence)``. It holds only while
the page holds both the base date and the base confidence (:func:`held`). A claim is held only while its confidence
shows the same percent and crosses no line a reader compares with (:func:`holdable`: 0.2, 0.39, 0.4, 0.6 and the bank's
own thresholds), because this file is read only by the readers that do decay arithmetic (the reconciler on every door,
the line-level recompute writers): every other reader of the line sees a value that shows the same percent and sits on
the same side of every line as the exact one.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable, Iterable

FILENAME = "_claim_watermarks.json"

#: ``{claim id: (base, through)}``, or ``(base, through, base confidence, confidence)`` when the confidence is held too.
_Entries = dict[str, tuple]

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
        base = None if base is None else str(base)
        for item in ids:
            if isinstance(item, list):
                try:
                    claim_id, base_conf, conf = item
                    entries[str(claim_id)] = (base, through, float(base_conf), float(conf))
                except (TypeError, ValueError):
                    continue
            else:
                entries[str(item)] = (base, through)
    _CACHE[key] = (stamp, entries)
    return dict(entries)


def _day(value) -> str | None:
    return None if value in (None, "") else str(value)


def holdable(on_page, now, lines: tuple[float, ...] | None = None) -> bool:
    """May a claim's line keep ``on_page`` while its confidence is ``now`` (``decay_held.holdable``: the same percent
    shown, no line between them)."""
    from api.services import decay_held

    return decay_held.holdable(on_page, now, decay_held.LINES if lines is None else lines)


def held(entries: _Entries, claim_id, on_page, confidence=None) -> tuple:
    """``(watermark, confidence)`` for a claim whose line holds ``on_page`` and ``confidence``: the entry's while the line
    holds its base (the date, and the confidence when the entry holds one), else the line's own."""
    entry = entries.get(str(claim_id)) if entries else None
    if entry is None or _day(on_page) != entry[0]:
        return on_page, confidence
    if len(entry) == 2:
        return entry[1], confidence
    if not isinstance(confidence, bool) and isinstance(confidence, (int, float)) and float(confidence) == entry[2]:
        return entry[1], entry[3]
    return on_page, confidence


def watermark(entries: _Entries, claim_id, on_page, confidence=None) -> str | None:
    """A claim's watermark (:func:`held`)."""
    return held(entries, claim_id, on_page, confidence)[0]


def apply(memory_path: Path | str | None, claims: Iterable, *, entries: _Entries | None = None) -> int:
    """Give each claim its held watermark and confidence (:func:`held`), in place; the count changed."""
    entries = load(memory_path) if entries is None else entries
    if not entries:
        return 0
    changed = 0
    for c in claims:
        day, conf = held(entries, c.id, c.decayed_through, c.confidence)
        if day != c.decayed_through or conf != c.confidence:
            c.decayed_through = day
            c.confidence = conf
            changed += 1
    return changed


def apply_raw(entries: _Entries, raw: dict) -> None:
    """The same for one fence line's dict (the line-level writers: `age_recompute`, `read_on_time_recompute`)."""
    if entries and isinstance(raw, dict) and raw.get("id") is not None:
        day, conf = held(entries, raw["id"], raw.get("decayed_through"), raw.get("confidence"))
        if day != raw.get("decayed_through"):
            raw["decayed_through"] = day
        if conf != raw.get("confidence"):
            raw["confidence"] = conf


class Pending:
    """The file's next contents, built by Stage 5.56's write-back one page at a time."""

    def __init__(self, memory_path: Path | str):
        self.memory_path = Path(memory_path)
        self.before = load(memory_path)
        self.after: _Entries = {}

    def keep(self, claims: list, on_page: Callable[[], list[dict] | None]) -> None:
        """A page left as it was loaded (:func:`apply` applied): the entries that still hold for it stay. ``on_page``
        gives the page's claims as the file holds them (``Claim.to_dict`` rows), read only when an entry names one."""
        kept = [c for c in claims if str(c.id) in self.before]
        if not kept:
            return
        rows = {str(row.get("id")): row for row in on_page() or []}
        for c in kept:
            key = str(c.id)
            entry = self.before[key]
            row = rows.get(key)
            if row is None or held(self.before, key, _day(row.get("decayed_through")), row.get("confidence")) == (
                    _day(row.get("decayed_through")), row.get("confidence")):
                continue   # the line no longer holds the entry's base
            if _day(c.decayed_through) == entry[1] and (len(entry) == 2 or c.confidence == entry[3]):
                self.after[key] = entry

    def moved(self, claims: Iterable, on_page: dict) -> None:
        """A page not written although its claims' watermarks (and confidences, :func:`holdable`) moved: ``on_page`` is
        each claim's line as the file holds it (by id: a ``Claim.to_dict`` row, or just its date); an entry for every
        claim whose date or confidence differs from it."""
        for c in claims:
            key = str(c.id)
            if key not in on_page:
                continue
            row = on_page[key]
            row = row if isinstance(row, dict) else {"decayed_through": row, "confidence": c.confidence}
            base, now = _day(row.get("decayed_through")), _day(c.decayed_through)
            base_conf = row.get("confidence")
            if now is None:
                continue
            if base_conf != c.confidence and isinstance(base_conf, (int, float)) and not isinstance(base_conf, bool):
                self.after[key] = (base, now, float(base_conf), float(c.confidence))
            elif now != base:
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
        groups: dict[tuple, list] = {}
        for claim_id, entry in self.after.items():
            base, through = entry[0], entry[1]
            item = claim_id if len(entry) == 2 else [claim_id, entry[2], entry[3]]
            groups.setdefault((through, base or ""), []).append(item)
        # One group per (through, base), newest first; ids sorted, one to a line. A night that moves every date
        # changes the group lines, not the id lines (a held confidence is on its id's line): git stores a few bytes,
        # not a page per claim.
        about = "Claim decay watermarks newer than their page's (api/services/claim_watermarks.py)."
        rendered = []
        for (through, base), items in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1]), reverse=True):
            items = sorted(items, key=lambda i: i if isinstance(i, str) else i[0])
            ids = ",\n".join("   " + json.dumps(i, ensure_ascii=True) for i in items)
            rendered.append("  {\n   \"through\": " + json.dumps(through) + ",\n   \"base\": " + json.dumps(base or None)
                            + ",\n   \"ids\": [\n" + ids + "\n   ]\n  }")
        text = "{\n \"about\": " + json.dumps(about) + ",\n \"groups\": [\n" + ",\n".join(rendered) + "\n ]\n}\n"
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
        _CACHE.pop(os.path.abspath(path), None)
        return True
