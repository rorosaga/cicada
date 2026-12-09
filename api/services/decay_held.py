"""A page's exact decay state, held off the page while what it shows has not moved (G171, 2026-12-08).

Sleep's decay pass lowers each quiet page's ``confidence`` a little every night and moves its ``decayed_through``. On
the owner's bank about 46% of a decay night's page writes moved the confidence by less than the percent anyone is
shown (measured on the 5 Dec night: 761 of 1,680 pages changed nothing else). Each such write cost a re-relate, a
re-embed and a git blob for a number nobody reads differently.

So the pass does not write a page whose only change is a confidence that still shows the same percent (:func:`same_shown`)
and its watermark. The exact values go to one committed file at the bank root, ``_decay_held.json``: for each such
page, what the page holds (``base``) and what the pass reached (``now``). It is the decay commit's, under ``cicada``.
One writer: ``conflict_resolver.apply_changes``, for the changes a decay pass emits.

The rule every reader gets (:func:`fold`): while a page still holds ``base`` (its confidence and its watermark, both),
it reads as ``now``. ``markdown_parser.parse`` applies it to every entity page it returns, so every reader that parses
a page (the decay pass itself, a revival, a merge, the person's "keep", the page served to the app) sees exactly what
the old code would have written to the page. Any other value on the page is the page's own, newer word and wins: a
writer that writes the page writes the folded values, which retires the entry. ``parse(..., held=False)`` is the page
as the file holds it, for the one writer.

Losing the file costs a little decay, never a page: the pages fall back to their own values, which are higher and
older, so the next pass charges again from there (its live silence is capped, ruling 1).
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

FILENAME = "_decay_held.json"

#: ``{page id: (base confidence, base watermark, confidence, watermark)}``
_Entries = dict[str, tuple[float, str | None, float, str | None]]

#: Parsed file per bank, keyed on its stamp (the discipline of `markdown_parser.load_yaml_file`).
_CACHE: dict[str, tuple[tuple, _Entries]] = {}


def path_for(memory_path: Path | str) -> Path:
    return Path(memory_path) / FILENAME


def _stamp(path: str) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _day(value) -> str | None:
    return None if value in (None, "") else str(value)[:10]


def number(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load(memory_path: Path | str | None) -> _Entries:
    """The entries; empty when there is no file or it cannot be read. Shared: callers never mutate it."""
    if memory_path is None:
        return {}
    key = os.path.abspath(path_for(memory_path))
    stamp = _stamp(key)
    if stamp is None:
        return {}
    hit = _CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        data = json.loads(Path(key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries: _Entries = {}
    pages = data.get("pages") if isinstance(data, dict) else None
    for page_id, row in (pages.items() if isinstance(pages, dict) else ()):
        try:
            base_conf, base_day, conf, day = row
            entries[str(page_id)] = (float(base_conf), _day(base_day), float(conf), _day(day))
        except (TypeError, ValueError):
            continue
    _CACHE[key] = (stamp, entries)
    return entries


def holds(entry, frontmatter: dict) -> bool:
    """Does the page (as the file holds it) still hold the entry's ``base``?"""
    return (number(frontmatter.get("confidence")) == entry[0]
            and _day(frontmatter.get("decayed_through")) == entry[1])


def fold(filepath, frontmatter) -> None:
    """Give an entity page's parsed frontmatter its held decay state, in place (:func:`holds`, then ``now``)."""
    if not isinstance(frontmatter, dict):
        return
    page = Path(filepath)
    if page.parent.name != "entities" or page.suffix != ".md":
        return
    entries = load(page.parent.parent)
    if not entries:
        return
    entry = entries.get(page.stem)
    if entry is None or not holds(entry, frontmatter):
        return
    frontmatter["confidence"] = entry[2]
    if entry[3] is None:
        frontmatter.pop("decayed_through", None)
    else:
        frontmatter["decayed_through"] = entry[3]


def shown(value) -> tuple[int, int]:
    """The percent a confidence shows, as both roundings the app uses give it (half up, and half to even)."""
    x = 100.0 * float(value or 0.0)
    return math.floor(x + 0.5), round(x)


#: The lines a reader compares a confidence with (``x < line``): the archive line and a fact's "older" fold (0.2), the
#: repeat floor (0.39), the question line (0.4), a revival's and a keep's floor (0.6). A held value never crosses one,
#: so a reader that sees the file's value instead of the exact one answers the same. The bank's own thresholds are added
#: by a caller that has its settings (:func:`lines`).
LINES = (0.2, 0.39, 0.4, 0.6)


def lines(settings=None) -> tuple[float, ...]:
    """:data:`LINES` and ``settings``' archive and question lines (and the repeat floor under the latter)."""
    extra = []
    for name in ("archive_threshold", "decay_nudge_threshold"):
        value = number(getattr(settings, name, None)) if settings is not None else None
        if value is not None:
            extra.append(value)
            if name == "decay_nudge_threshold":
                extra.append(value - 0.01)
    return tuple(sorted({*LINES, *extra}))


def holdable(on_file, now, lines_: tuple[float, ...] = LINES) -> bool:
    """May the file keep ``on_file`` while the value is ``now``: both show the same percent and no line lies between
    them (``min < line <= max``)."""
    a, b = number(on_file), number(now)
    if a is None or b is None:
        return False
    if a == b:
        return True
    low, high = min(a, b), max(a, b)
    return shown(a) == shown(b) and not any(low < line <= high for line in lines_)


class Pending:
    """The file's next contents, built by one ``apply_changes`` from the decay changes it holds or writes."""

    def __init__(self, memory_path: Path | str):
        self.memory_path = Path(memory_path)
        self.before = dict(load(memory_path))
        self.after: _Entries = dict(self.before)
        self.touched = False

    def held(self, page_id: str, on_page: dict, frontmatter: dict) -> None:
        """``page_id`` was not written: the file holds ``on_page``, the pass reached ``frontmatter``."""
        self.touched = True
        entry = (float(on_page.get("confidence") or 0.0), _day(on_page.get("decayed_through")),
                 float(frontmatter.get("confidence") or 0.0), _day(frontmatter.get("decayed_through")))
        if entry[:2] == entry[2:]:
            self.after.pop(page_id, None)   # nothing moved: the page holds it all
        else:
            self.after[page_id] = entry

    def written(self, page_id: str) -> None:
        """``page_id`` was written with its folded values: its entry no longer holds."""
        if page_id in self.after:
            self.touched = True
            del self.after[page_id]

    def save(self) -> bool:
        """Write the file if its contents changed (removed when empty). An entry whose page no longer holds its base
        (another writer wrote the folded values since) is dropped here. ``True`` when written."""
        if not self.touched:
            return False
        from api.services import markdown_parser

        entities = self.memory_path / "entities"
        for page_id in [p for p in self.after if p in self.before and self.after[p] == self.before[p]]:
            page = entities / f"{page_id}.md"
            try:
                fm = markdown_parser.parse(page, ledger=False, held=False).frontmatter if page.is_file() else None
            except Exception:  # noqa: BLE001 - an unreadable page keeps no held state
                fm = None
            if not isinstance(fm, dict) or not holds(self.after[page_id], fm):
                del self.after[page_id]
        if self.after == self.before:
            return False
        path = path_for(self.memory_path)
        key = os.path.abspath(path)
        if not self.after:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            _CACHE.pop(key, None)
            return True
        # One line per page, sorted: a night changes the lines of the pages it moved.
        lines = [f" {json.dumps(page_id, ensure_ascii=True)}: {json.dumps(list(self.after[page_id]))}"
                 for page_id in sorted(self.after)]
        about = json.dumps("A page's decay state newer than the page's own (api/services/decay_held.py).")
        text = "{\n \"about\": " + about + ",\n \"pages\": {\n" + ",\n".join(lines) + "\n }\n}\n"
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
        _CACHE.pop(key, None)
        return True
