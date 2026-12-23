"""A page's facts ledger — where a very long page's older facts live, beside the page (G290, 2026-12-22).

Key Facts only ever grew: the owner-sized pages held over ten thousand lines, 3 MB that every reader and writer moved
and nobody could read. ``claims_ledger`` had done this for claims; this does it for facts. The page keeps what matters
now, the rest is in ``entities/<id>.facts.jsonl``: one fact per line, in the page's own order, tracked by git with it.

    {"fact": "<the bullet's text, exactly>", "next": "<hash of the page's fact it stood before>",
     "guard": "<its section_provenance guard>", "from": ["<conversation> <hash> <start>:<end>:<kind>", …]}

The split is invisible above ``markdown_parser``, as the claims ledger's is:

* **Read** (:func:`fold`): ``markdown_parser.parse`` puts every ledger fact back where it stood (``next``) and its source
  rows back in ``section_provenance``, so search, Ask, recall, a merge and the article writer see one list. A read that
  wants the page alone passes ``ledger=False``; one that edits prose but not claims, ``ledger=False, facts=True``.
* **Write** (:func:`split`): a ledger fact the body carries back stays in the ledger. One it does not carry leaves the
  ledger only when the writer hands back the mark :func:`fold` left (:data:`READ`) for the ledger as it still is: it read
  the whole list and changed or removed that fact. Any other body leaves every ledger fact as it is; a fact that body
  holds too is the page's again, once.
* **What stays** (`facts_rank`): a page past :data:`FACTS_MAX` facts keeps :data:`SPILL_TO`, by how lasting each fact is
  and the last day it was said; near-copies, bare questions and introductions of the owner go first. Confidence is never
  read. **A ledger fact a new conversation says again comes back to the page.**
* **Every memory waits for a go** (:func:`held`): with no facts ledger in it, a memory moves nothing by itself, whatever is
  written and however long a page grows, until ``api.scripts.move_older_facts --apply`` is run on it.

The page's stamp ``facts_ledger: {facts: N, hash: <12 hex>}`` moves with every ledger write, so every cache keyed on the
page sees it. Crash order (:func:`write_plan`): what the ledger gains is written before the page, what it loses after, so
a crash leaves a fact in both files (read once), never in neither.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

SUFFIX = ".facts.jsonl"
STAMP = "facts_ledger"
#: The in-memory mark :func:`fold` leaves on the frontmatter it folded for: the hash of the ledger it read.
READ = "read"
#: Past this many facts a write moves the ones that matter least now into the ledger...
FACTS_MAX = 500
#: ...until the page holds this many, so the next move is many writes away.
SPILL_TO = 300

SECTION = "Key Facts"
_PROVENANCE = "section_provenance"
_HEAD = re.compile(r"^## Key Facts[ \t]*\r?$", re.M)
#: Where the section ends: the next heading, or any code fence (the claims fence, or one that makes the list unreadable).
_END = re.compile(r"^(?:## .*|[ ]{0,3}(?:```|~~~).*)$", re.M)
#: The sections a page's facts come before (`entity_body.CANONICAL_SECTIONS`), for a page that lost its heading.
_AFTER = re.compile(r"^(?:## (?:History|Related|Links|Looks|Open Questions)[ \t]*|```claims[ \t]*)$", re.M)

class Unreadable(ValueError):
    """The page's Key Facts are not one plain list: nothing of it is moved."""


@dataclass
class Fact:
    """One top-level bullet: its text exactly (continuation and blank lines included, less the last newline)."""

    text: str
    guard: str | None = None
    sources: tuple[str, ...] = ()
    next: str | None = None
    in_ledger: bool = False


def is_page(path) -> bool:
    from api.services import claims_ledger

    return claims_ledger.is_page(path)


def path_for(page) -> Path:
    page = Path(page)
    return page.with_name(page.stem + SUFFIX)


# --------------------------------------------------------------------------- the two files


@lru_cache(maxsize=65536)
def _anchor(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:12]


@lru_cache(maxsize=65536)
def _keys(text: str) -> tuple[str, str]:
    """``section_provenance``'s own (item key, text guard) of a fact."""
    from api.services import entity_body, evidence

    clean = text.rstrip()
    return evidence.body_hash(entity_body._normalize_fact(clean)), evidence.body_hash(clean)


#: Per-process memo of each ledger's lines and facts, keyed on the file's (inode, mtime, size). Disposable.
_MEMO: dict[str, tuple[tuple, list[str], tuple[Fact, ...]]] = {}
_MEMO_MAX = 32


def _read(ledger: Path) -> tuple[list[str], tuple[Fact, ...]]:
    try:
        st = os.stat(ledger)
    except FileNotFoundError:
        return [], ()
    key, stamp = os.fspath(ledger), (st.st_ino, st.st_mtime_ns, st.st_size)
    hit = _MEMO.get(key)
    if hit is None or hit[0] != stamp:
        lines = lines_of(Path(ledger).read_text(encoding="utf-8"))
        hit = (stamp, lines, tuple(facts_of(lines)))
        while len(_MEMO) >= _MEMO_MAX:
            _MEMO.pop(next(iter(_MEMO)), None)
        _MEMO[key] = hit
    return hit[1], hit[2]


def lines_of(text: str | None) -> list[str]:
    return [line for line in (text or "").split("\n") if line.strip()]


def facts_of(lines: list[str]) -> list[Fact]:
    """The facts of a ledger's lines, in order. A damaged line holds no fact and is never dropped (:func:`split`)."""
    out = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("fact"), str) and row["fact"].strip():
            sources = row.get("from")
            out.append(Fact(row["fact"], str(row["guard"]) if row.get("guard") else None,
                            tuple(str(s) for s in sources) if isinstance(sources, list) else (),
                            str(row["next"]) if row.get("next") else None, True))
    return out


def read_lines(ledger: Path) -> list[str]:
    return list(_read(ledger)[0])


def read_facts(page) -> list[Fact]:
    """The facts the page's ledger holds, in the page's order (``[]`` without one)."""
    return list(_read(path_for(page))[1])


def _line(fact: Fact) -> str:
    row: dict = {"fact": fact.text}
    if fact.next:
        row["next"] = fact.next
    if fact.guard and fact.sources:
        row["guard"], row["from"] = fact.guard, list(fact.sources)
    return json.dumps(row, ensure_ascii=False)


def stamp_of(lines: list[str]) -> tuple[dict, bytes]:
    data = ("\n".join(lines) + "\n").encode("utf-8")
    return {"facts": len(lines), "hash": hashlib.sha256(data).hexdigest()[:12]}, data


# --------------------------------------------------------------------------- the page's list


def _span(body: str) -> tuple[int, int] | None:
    """``(start, end)`` of the Key Facts section's content; ``None`` without one."""
    head = _HEAD.search(body)
    if head is None:
        return None
    start = min(head.end() + 1, len(body))
    end = _END.search(body, start)
    return start, (end.start() if end else len(body))


def _pieces(content: str) -> list[tuple[bool, str]]:
    """The section's content cut into ``(is a movable bullet, exact text)``: a ``- `` line at the margin with the indented
    and blank lines under it is one; anything else (a sentence, another marker) is kept as it is."""
    out: list[list] = []
    for raw in content.splitlines(keepends=True):
        if raw.startswith("- ") and raw[2:].strip():
            out.append([True, raw])
        elif out and (not raw.strip() or raw[0] in " \t"):
            out[-1][1] += raw
        else:
            out.append([False, raw])
    return [(movable, text) for movable, text in out]


def _readable(body: str) -> bool:
    """One Key Facts heading and no code fence inside its list: what may be split."""
    heads = _HEAD.findall(body)
    if len(heads) != 1:
        return False
    span = _span(body)
    rest = body[span[1]:]
    return not rest.lstrip(" ").startswith(("```", "~~~")) or rest.startswith("```claims")


def _list(body: str) -> tuple[int, int, list]:
    """``(start, end, entries)``: each entry a :class:`Fact` or the text of a line that is no movable fact."""
    span = _span(body)
    if span is None:
        return -1, -1, []
    start, end = span
    content = body[start:end]
    # The blank lines before the next heading belong to the layout, not to the last fact.
    trimmed = content.rstrip()
    if trimmed:
        end = start + len(trimmed) + (1 if content[len(trimmed):].startswith("\n") else 0)
    entries = []
    for movable, text in _pieces(body[start:end]):
        entries.append(Fact(text[2:-1] if text.endswith("\n") else text[2:]) if movable else text)
    return start, end, entries


def _render(entries: list) -> str:
    out = []
    for entry in entries:
        text = f"- {entry.text}" if isinstance(entry, Fact) else entry
        out.append(text if text.endswith("\n") and not isinstance(entry, Fact) else text + "\n")
    return "".join(out)


def _put(body: str, start: int, end: int, entries: list) -> str:
    """``body`` with its Key Facts content replaced, every other byte kept."""
    text = _render(entries)
    if start < 0:   # the page lost its section: it goes back where a page has it
        if not text:
            return body
        block = f"## {SECTION}\n{text}"
        at = _AFTER.search(body)
        if at is None:
            return f"{body.rstrip()}\n\n{block}" if body.strip() else block
        return f"{body[:at.start()]}{block}\n{body[at.start():]}"
    if not body[start:end].endswith("\n") and text.endswith("\n"):
        text = text[:-1]
    if start and body[start - 1] != "\n" and text:
        text = "\n" + text
    return body[:start] + text + body[end:]


def count(body: str) -> int:
    """How many facts a body's list holds."""
    return sum(isinstance(e, Fact) for e in _list(body or "")[2])


# --------------------------------------------------------------------------- source rows


def _table(frontmatter: dict):
    """``(raw record, its key_facts rows)`` when the page's provenance is the one form this module moves, else ``None``: an
    unknown form stays whole on the page."""
    raw = frontmatter.get(_PROVENANCE)
    if raw is None:
        return {"v": 1, "sources": {}, "sections": {}}, {}
    if not isinstance(raw, dict) or raw.get("v") != 1 or not isinstance(raw.get("sources"), dict) \
            or not isinstance(raw.get("sections"), dict):
        return None
    rows = raw["sections"].get("key_facts")
    return (raw, rows or {}) if rows is None or isinstance(rows, dict) else None


def _out_of(raw: dict, stored) -> tuple[str, tuple[str, ...]] | None:
    """A stored row ``"guard s0:1:2:u …"`` as ``(guard, sources with their conversation spelled out)``."""
    if not isinstance(stored, str):
        return None
    guard, *tokens = stored.split()
    out = []
    for token in tokens:
        key, _, rest = token.partition(":")
        source = raw["sources"].get(key)
        if not isinstance(source, str) or not rest:
            return None
        out.append(f"{source} {rest}")
    return (guard, tuple(out)) if out else None


def rows_of(frontmatter: dict) -> dict:
    """The page's source rows with each conversation spelled out: how the record numbers them is not what it says."""
    raw = frontmatter.get(_PROVENANCE)
    if not isinstance(raw, dict) or not isinstance(raw.get("sections"), dict) or not isinstance(raw.get("sources"), dict):
        return {"": repr(raw)} if raw else {}
    return {(name, key): _out_of(raw, row) or repr(row)
            for name, rows in raw["sections"].items() if isinstance(rows, dict) for key, row in rows.items()}


def _with_rows(frontmatter: dict, facts: list[Fact], drop: list[str]) -> None:
    """``frontmatter`` with ``facts``' rows on its record and the rows under ``drop`` gone; sources nothing cites any more
    leave the table, and one still cited keeps its key."""
    table = _table(frontmatter)
    if table is None or not (drop or any(f.sources for f in facts)):
        return
    raw, rows = table
    rows = dict(rows)
    for key in drop:
        rows.pop(key, None)
    sources = dict(raw["sources"])
    by_pair = {value: key for key, value in sources.items()}
    n = max((int(k[1:]) for k in sources if k[1:].isdigit()), default=-1) + 1
    for fact in facts:
        key = _keys(fact.text)[0]
        if not fact.sources or not fact.guard or key in rows:
            continue
        tokens = []
        for source in fact.sources:
            pair, _, rest = source.rpartition(" ")
            at = by_pair.get(pair)
            if at is None:
                at = by_pair[pair] = f"s{n}"
                sources[at] = pair
                n += 1
            tokens.append(f"{at}:{rest}")
        rows[key] = " ".join([fact.guard, *tokens])
    sections = {**raw["sections"], "key_facts": rows}
    if not rows:
        sections.pop("key_facts")
    cited = {token.partition(":")[0] for items in sections.values() if isinstance(items, dict)
             for row in items.values() if isinstance(row, str) for token in row.split()[1:]}
    kept = {k: v for k, v in sources.items() if k in cited}
    if sections:
        frontmatter[_PROVENANCE] = {**raw, "sources": kept, "sections": sections}
    else:
        frontmatter.pop(_PROVENANCE, None)


# --------------------------------------------------------------------------- read


def _placed(entries: list, ledger: list[Fact]) -> list:
    """``entries`` with each ledger fact before the page fact it stood before. One whose neighbour is gone stands with the
    ledger fact after it, then with the one before it, else first."""
    where: dict[str, int] = {}
    for i, entry in enumerate(entries):
        if isinstance(entry, Fact):
            where.setdefault(_anchor(entry.text), i)
    at: list[int | None] = [where.get(f.next) if f.next else None for f in ledger]
    for i in range(len(at) - 2, -1, -1):
        if at[i] is None:
            at[i] = at[i + 1]
    for i in range(1, len(at)):
        if at[i] is None:
            at[i] = at[i - 1]
    slots: dict[int, list[Fact]] = {}
    for fact, i in zip(ledger, at):
        slots.setdefault(i or 0, []).append(fact)
    out: list = []
    for i, entry in enumerate(entries):
        out += slots.pop(i, ())
        out.append(entry)
    for rest in slots.values():
        out += rest
    return out


def _once(entries: list, ledger: list[Fact]) -> list[Fact]:
    """The ledger facts the page does not hold itself: the same text in both (a crash between the two writes, or a fact
    written on the page again) is one fact, the page's."""
    on_page = Counter(e.text for e in entries if isinstance(e, Fact))
    out = []
    for fact in ledger:
        if on_page[fact.text] > 0:
            on_page[fact.text] -= 1
        else:
            out.append(fact)
    return out


def merged(body: str, ledger: list[Fact]) -> str:
    """``body`` with ``ledger``'s facts back where they stood: for a reader of a page and its ledger from git."""
    start, end, entries = _list(body or "")
    missing = _once(entries, ledger)
    return _put(body, start, end, _placed(entries, missing)) if missing else body


def fold(page, frontmatter: dict, body: str) -> str:
    """The body with the page's ledger facts back in its list, and their source rows back on ``frontmatter``, which is
    marked with the ledger's hash (:data:`READ`): a writer handing it back is writing the page's whole list."""
    if not isinstance(frontmatter, dict) or STAMP not in frontmatter:
        return body
    lines, ledger = _read(path_for(page))
    if not lines:
        return body
    start, end, entries = _list(body)
    missing = _once(entries, list(ledger))
    if missing:
        body = _put(body, start, end, _placed(entries, missing))
        _with_rows(frontmatter, missing, [])
    stamp = frontmatter.get(STAMP)
    frontmatter[STAMP] = {**(stamp if isinstance(stamp, dict) else {}), READ: stamp_of(lines)[0]["hash"]}
    return body


def at_revision(frontmatter: dict, body: str, text: str | None) -> str:
    """:func:`fold` for a page read from git: ``text`` is its ledger at the same revision; no mark is left."""
    ledger = facts_of(lines_of(text))
    if not ledger:
        return body
    _with_rows(frontmatter, _once(_list(body)[2], ledger), [])
    return merged(body, ledger).strip()


def with_sources(frontmatter: dict, facts: list[Fact]) -> None:
    """Give each fact the source rows its page records for it."""
    table = _table(frontmatter)
    for fact in facts if table is not None else ():
        raw, rows = table
        key, guard = _keys(fact.text)
        stored = _out_of(raw, rows.get(key)) if key in rows else None
        if stored is not None and stored[0] == guard:
            fact.guard, fact.sources = stored


# --------------------------------------------------------------------------- the go

#: ``True`` while the person's own run moves facts (`facts_move`), ``False`` while it undoes one; else the memory decides.
_GO: contextvars.ContextVar[bool | None] = contextvars.ContextVar("facts_ledger_go", default=None)


@contextlib.contextmanager
def go(on: bool):
    token = _GO.set(on)
    try:
        yield
    finally:
        _GO.reset(token)


def held(entities: Path) -> bool:
    """This memory waits for a go: no page has a facts ledger yet. Asked only when a write would move something."""
    try:
        with os.scandir(entities) as it:
            return not any(entry.name.endswith(SUFFIX) for entry in it)
    except FileNotFoundError:
        return True


def _may_move(page) -> bool:
    said = _GO.get()
    return said if said is not None else not held(Path(page).parent)


# --------------------------------------------------------------------------- write


def split(page, frontmatter: dict, body: str, *, today: date | None = None) -> tuple[dict, str, bytes | None]:
    """What a write of ``(frontmatter, body)`` puts on the page and in its ledger: ``(frontmatter, body, ledger bytes)``,
    the last ``None`` when the ledger needs no write and ``b""`` when it goes. No fact is ever dropped: see the module."""
    frontmatter = dict(frontmatter or {})
    body = body or ""
    ledger_path = path_for(page)
    lines, old = _read(ledger_path) if ledger_path.exists() else ([], ())
    if not lines and body.count("\n- ") <= FACTS_MAX:
        frontmatter.pop(STAMP, None)
        return frontmatter, body, None
    span = _span(body)
    if span is not None and not _readable(body):   # not one plain list: written as given, the ledger as it is
        if lines:
            frontmatter[STAMP] = stamp_of(lines)[0]
        else:
            frontmatter.pop(STAMP, None)
        return frontmatter, body, None
    mark = frontmatter.get(STAMP)
    whole = bool(lines) and isinstance(mark, dict) and mark.get(READ) == stamp_of(lines)[0]["hash"]
    start, end, entries = _list(body)
    if whole:
        in_ledger = Counter(f.text for f in old)
        before = {f.text: f for f in old}
        for entry in entries:
            if isinstance(entry, Fact) and in_ledger[entry.text] > 0:
                in_ledger[entry.text] -= 1
                entry.in_ledger = True
    else:
        missing = _once(entries, list(old))
        ledger_rows = {f.text: f for f in old if f.sources}
        _with_rows(frontmatter, [ledger_rows[e.text] for e in entries
                                 if isinstance(e, Fact) and e.text in ledger_rows], [])
        entries = _placed(entries, [Fact(f.text, f.guard, f.sources, f.next, True) for f in missing])

    facts = [e for e in entries if isinstance(e, Fact)]
    table = _table(frontmatter)
    if table is not None:
        raw, rows = table
        for fact in facts:
            key, guard = _keys(fact.text)
            stored = _out_of(raw, rows.get(key)) if key in rows else None
            if stored is not None and stored[0] == guard:
                said_before = {s.split(" ", 1)[0] for f in ([before.get(fact.text)] if whole else []) if f
                               for s in f.sources}
                fact.guard, fact.sources = stored
                if fact.in_ledger and whole and {s.split(" ", 1)[0] for s in fact.sources} - said_before:
                    fact.in_ledger = False   # said again in a new conversation: it matters now
            elif whole and fact.in_ledger:
                fact.guard, fact.sources = None, ()   # its rows were taken away: they go
    staying = [f for f in facts if not f.in_ledger]
    if len(staying) > FACTS_MAX and _may_move(page):
        twice = {k for k, n in Counter(_keys(f.text)[0] for f in facts).items() if n > 1}
        # The page's last fact stays, so every moved one has a neighbour; so does a fact said twice (its rows are nobody's).
        from api.services import facts_rank

        order = facts_rank.stays_first(staying, **facts_rank.weigh(page, frontmatter, body, staying), today=today)
        movable = [i for i in reversed(order)
                   if i != len(staying) - 1 and _keys(staying[i].text)[0] not in twice]
        for i in movable[:len(staying) - SPILL_TO]:
            staying[i].in_ledger = True
    if _GO.get() is False:
        for fact in facts:
            fact.in_ledger = False
    _with_rows(frontmatter, [f for f in facts if not f.in_ledger], [])   # a fact that came back brings its rows
    table = _table(frontmatter)
    ledger = [f for f in facts if f.in_ledger]
    damaged = [line for line in lines if not facts_of([line])]
    if not ledger and not damaged:
        frontmatter.pop(STAMP, None)
        if not lines:
            return frontmatter, body, None
        return frontmatter, _put(body, start, end, entries), b""

    ahead = None
    for entry in reversed(entries):   # each ledger fact remembers the page fact it stands before
        if isinstance(entry, Fact):
            if entry.in_ledger:
                entry.next = ahead
            else:
                ahead = _anchor(entry.text)
    new_lines = [*damaged, *(_line(f) for f in ledger)]
    if table is not None:
        rows = table[1]
        _with_rows(frontmatter, [], [k for f in ledger if (k := _keys(f.text)[0]) in rows
                                     and str(rows[k]).split(" ", 1)[0] == _keys(f.text)[1]])
    frontmatter[STAMP], data = stamp_of(new_lines)
    new_body = _put(body, start, end, [e for e in entries if not (isinstance(e, Fact) and e.in_ledger)])
    return frontmatter, new_body, (None if new_lines == lines else data)


def write_plan(page, data: bytes) -> tuple[bytes | None, bytes | None]:
    """``(before the page, after the page)``, so a crash never loses a fact: the ledger first holds every fact it had and
    every one it gains, and what it loses leaves once the page is written. ``b""`` after: the ledger goes."""
    old, _facts = _read(path_for(page))
    new = lines_of(data.decode("utf-8"))
    held_now = {f.text for f in facts_of(new)}
    lost = [line for line in old if (f := facts_of([line])) and f[0].text not in held_now]
    if not lost:
        return data, None
    if not {f.text for f in facts_of(new)} - {f.text for f in facts_of(old)}:
        return None, data
    return stamp_of([*lost, *new])[1], data
