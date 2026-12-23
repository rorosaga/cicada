"""Delete, and forget what only this conversation taught (ruling 98, owner 2026-12-04; amends ruling 97).

Ruling 97's Delete takes a conversation's words out of the bank and keeps what Sleep taught from it. The second
choice in Delete's confirm also forgets what nothing else supports: it REMOVES (never archives) every page, fact,
line, held name, edge, hub entry and question whose only source was the deleted conversation. What another
conversation, the person or an agent also supports stays, and only loses this conversation's citation.

Two halves, so the hard delete (Recently Deleted's emptying) can apply the very same change to every older version
of a file in the bank's history:

* :func:`plan` reads the bank and decides, with no engine and no write: which pages go (a page is removed only when
  ``revision_cascade.support_of`` finds no support once this conversation is set aside — never the owner's page, a
  project, a ``media`` page, a pinned or hand-edited page, one a person or agent committed to — and no other page
  still names it in a line this forget keeps), which claims go, and the days the conversation was on. A
  :class:`Plan` holds ids, names and days only; it is what Recently Deleted keeps to undo and to purge.
* :func:`transform` is pure: one bank file's text in, its text with the plan applied out (``None``: the file goes).
  :func:`apply` runs it over the working tree. A file the plan does not touch comes back byte for byte.

What a kept page loses (:func:`page_text`): this conversation in ``source_episodes``; a ``related`` entry naming a
removed page; a claim whose every citation is a forgotten conversation, or that points at a removed page; this
conversation's citations on every other claim and in ``section_provenance``; a prose item (a bullet, an article
paragraph) every source row of which was a forgotten conversation; a History line dated on a forgotten conversation's
day that names a removed page; a Links or Related line that names one; a link to check it by that only a forgotten
conversation gave. Names are matched whole-word, case-insensitive, never fuzzy.

**Every file of a bank has a rule or a reason** (``forget_reach.BANK``): :data:`RULES` is the one list of rules, and a
file no table knows still loses the records naming a removed id (``forget_reach.ids_text``).

Counts only in every report: never a name, a title or a claim's words (the repo is public; the bank is not).
"""
from __future__ import annotations

import dataclasses
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from loguru import logger

from api.services import private_store
from api.services import markdown_parser

TRIGGER = "chats/forgotten"
#: The plan's shape version, stored with a Recently Deleted entry.
VERSION = 1
#: Sections whose lines are drawn from the graph: a line naming a removed page goes whatever its source.
_DERIVED_SECTIONS = ("links", "related")
_BULLET = re.compile(r"^\s*[-*+]\s+")
_DATED = re.compile(r"^\s*[-*+]\s+(?:\*\*)?(\d{4}-\d{2}-\d{2})")
_WIKILINK = re.compile(r"\[\[([^\[\]\n|#]+)(?:[#|][^\[\]\n]*)?\]\]")
_HEADING = re.compile(r"^##\s+(.+?)\s*$")
#: Inbox fields that tie a question to a page or a conversation.
_INBOX_PAGE_KEYS = ("entity_id", "entity_ids", "page", "pages", "candidates")
_INBOX_EPISODE_KEYS = ("source_episode", "episode", "episodes", "source_episodes")
#: A page's frontmatter :func:`page_text` has a rule for; any other list or map only loses the records citing it.
_PAGE_RULED = ("source_episodes", "related", "section_provenance")
#: Keys of a page's own record that hold the words of the conversation it names.
_SAID = ("episode", "quote", "why", "words", "text", "hash", "start", "end")


@dataclass
class Plan:
    """What one forget removes, by id. ``pages``: removed page id -> its names (title, aliases); ``claims``: ids of
    every claim removed outright (on removed and kept pages); ``triples``: ``(subject, predicate, object)`` of those
    claims, for an edge row written before edges carried a claim id; ``kept``: page id -> why it stays."""
    episodes: tuple[str, ...]
    days: tuple[str, ...] = ()
    pages: dict[str, tuple[str, ...]] = field(default_factory=dict)
    claims: tuple[str, ...] = ()
    triples: tuple[tuple[str, str, str], ...] = ()
    kept: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"v": VERSION, "episodes": list(self.episodes), "days": list(self.days),
                "pages": {k: list(v) for k, v in self.pages.items()}, "claims": list(self.claims),
                "triples": [list(t) for t in self.triples], "kept": dict(self.kept), "counts": dict(self.counts)}

    @classmethod
    def from_dict(cls, data: dict) -> "Plan":
        return cls(episodes=tuple(data.get("episodes") or ()), days=tuple(data.get("days") or ()),
                   pages={k: tuple(v) for k, v in (data.get("pages") or {}).items()},
                   claims=tuple(data.get("claims") or ()),
                   triples=tuple(tuple(t) for t in data.get("triples") or ()),  # type: ignore[misc]
                   kept=dict(data.get("kept") or {}), counts=dict(data.get("counts") or {}))

    # ------------------------------------------------------------------ derived lookups (cached per plan)
    def _cache(self) -> dict:
        cache = self.__dict__.get("_c")
        if cache is None:
            names = {n for page, ns in self.pages.items() for n in (page, *ns) if n and len(n.strip()) >= 3}
            pattern = (re.compile(r"(?<![\w])(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
                                  + r")(?![\w])", re.IGNORECASE) if names else None)
            folded = {_fold(n) for page, ns in self.pages.items() for n in (page, *ns) if n}
            cache = {"eps": frozenset(self.episodes), "days": frozenset(self.days), "pattern": pattern,
                     "folded": folded, "claims": frozenset(self.claims),
                     "triples": frozenset((s, _fold(p), o) for s, p, o in self.triples)}
            self.__dict__["_c"] = cache
        return cache

    def names_removed(self, text: str) -> bool:
        """Does ``text`` name a removed page (a wikilink or the name itself, whole-word, case-insensitive)?"""
        c = self._cache()
        if not text:
            return False
        if any(_fold(m.group(1)) in c["folded"] for m in _WIKILINK.finditer(text)):
            return True
        return bool(c["pattern"] and c["pattern"].search(text))

    def is_removed_page(self, value) -> bool:
        return isinstance(value, str) and (value in self.pages or _fold(value) in self._cache()["folded"])


def _fold(text) -> str:
    return " ".join(str(text or "").casefold().replace("-", " ").replace("_", " ").split())


def _episode_of(value) -> str:
    return str(value or "").split("#", 1)[0]


def _cited(entry: dict) -> set[str]:
    out = {_episode_of(e) for e in entry.get("source_episodes") or [] if e}
    for ev in entry.get("evidence") or []:
        if isinstance(ev, dict) and ev.get("episode"):
            out.add(_episode_of(ev["episode"]))
    return {e for e in out if e}


def _cites_only(plan: Plan):
    """``forget_reach.scrub``'s test for a file that cites conversations: does this value name a forgotten one?"""
    eps = plan._cache()["eps"]

    def names_it(value: str) -> bool:
        ref = _episode_of(value)
        return ref in eps or (ref.endswith(".md") and private_store.is_rel(ref) and Path(ref).stem in eps)

    return names_it


def _names_id(plan: Plan):
    """The same test for a file of ids: a forgotten conversation, a removed page (by id or name) or a removed claim."""
    cites, claims = _cites_only(plan), plan._cache()["claims"]
    return lambda value: value in claims or plan.is_removed_page(value) or cites(value)


def _claim_fate(entry: dict, plan: Plan) -> str:
    """``drop`` | ``trim`` | ``keep`` for one claim entry (a decoded JSON line)."""
    c = plan._cache()
    if entry.get("id") in c["claims"]:
        return "drop"
    if plan.is_removed_page(entry.get("subject")) or (
            str(entry.get("object_kind") or "node") == "node" and plan.is_removed_page(entry.get("object"))):
        return "drop"
    cited = _cited(entry)
    if cited and cited <= c["eps"]:
        return "drop"
    return "trim" if (cited | _closed_by(entry)) & c["eps"] else "keep"


def _trimmed(entry: dict, plan: Plan) -> dict:
    eps = plan._cache()["eps"]
    out = dict(entry)
    if isinstance(out.get("source_episodes"), list):
        out["source_episodes"] = [e for e in out["source_episodes"] if _episode_of(e) not in eps]
    if isinstance(out.get("evidence"), list):
        out["evidence"] = [ev for ev in out["evidence"]
                           if not (isinstance(ev, dict) and _episode_of(ev.get("episode")) in eps)]
    if _episode_of(out.get("closed_by_revision")) in eps:
        out.pop("closed_by_revision")
    why = out.get("closed_why")
    if isinstance(why, dict) and _episode_of(why.get("ref")) in eps:
        out.pop("closed_why")
    return out


def _closed_by(entry: dict) -> set[str]:
    """The conversations a close names: the edit that withdrew it, and what the model's reason rests on."""
    why = entry.get("closed_why")
    return {_episode_of(entry.get("closed_by_revision")), _episode_of(why.get("ref")) if isinstance(why, dict) else ""}


def _claim_lines(lines: list[str], plan: Plan) -> tuple[list[str], int, int]:
    """``(lines, dropped, trimmed)`` for a fence's or a ledger's JSON lines; an unreadable line is kept as it is."""
    from api.services.claims import _jsonl_line  # noqa: PLC2701 - the one claims encoder

    out, dropped, trimmed = [], 0, 0
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            out.append(line)
            continue
        if not isinstance(entry, dict):
            out.append(line)
            continue
        fate = _claim_fate(entry, plan)
        if fate == "drop":
            dropped += 1
        elif fate == "trim":
            trimmed += 1
            out.append(_jsonl_line(_trimmed(entry, plan)))
        else:
            out.append(line)
    return out, dropped, trimmed


# --------------------------------------------------------------------------- the pure per-file transforms


def _render(fm: dict, body: str) -> str:
    return markdown_parser._render(fm, body).decode("utf-8")  # noqa: SLF001 - the one page encoder


def _split(text: str) -> tuple[dict, str] | None:
    split = markdown_parser.split_frontmatter(text)
    if split is None:
        return None
    try:
        fm = markdown_parser.load_yaml(split[0].strip()) or {}
    except Exception:  # noqa: BLE001 - an unreadable header: the file is left as it is
        return None
    if not isinstance(fm, dict):
        return None
    return fm, split[1].strip()


def _section_spans(body: str) -> list[tuple[str, int, int]]:
    """``(section key, start, end)`` of each ``## `` section in the body (fences are not headings)."""
    from api.services import section_provenance

    keys = {v.casefold(): k for k, v in section_provenance.TITLES.items()}
    out, title, start, pos, fence = [], None, 0, 0, False
    for line in body.splitlines(keepends=True):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else _HEADING.match(line.rstrip("\n"))
        if m:
            if title is not None:
                out.append((title, start, pos))
            title, start = keys.get(m.group(1).strip().casefold(), m.group(1).strip().casefold()), pos
        pos += len(line)
    if title is not None:
        out.append((title, start, pos))
    return out


def _line_bounds(body: str, start: int, end: int) -> tuple[int, int]:
    """Widen ``[start, end)`` to whole lines, the trailing newline included."""
    s = body.rfind("\n", 0, start) + 1
    e = body.find("\n", end)
    return s, (len(body) if e == -1 else e + 1)


def page_text(text: str, plan: Plan, page_id: str) -> tuple[str | None, dict]:
    """An entity page with the plan applied: ``(None, counts)`` for a removed page, the text unchanged when nothing
    applies. Counts: ``claims_dropped``, ``claims_trimmed``, ``lines_removed``."""
    from api.services import claims_ledger, entity_article, section_provenance

    counts = {"claims_dropped": 0, "claims_trimmed": 0, "lines_removed": 0}
    if page_id in plan.pages:
        return None, counts
    split = _split(text)
    if split is None:
        return text, counts
    fm, body = split
    eps = plan._cache()["eps"]
    days = plan._cache()["days"]
    changed = False

    # Frontmatter: the conversation leaves the page's sources; a removed page leaves its related list.
    raw_eps = fm.get("source_episodes")
    if isinstance(raw_eps, list) and any(_episode_of(e) in eps for e in raw_eps):
        fm["source_episodes"] = [e for e in raw_eps if _episode_of(e) not in eps]
        changed = True
    related = fm.get("related")
    if isinstance(related, list) and any(plan.is_removed_page(r) for r in related):
        fm["related"] = [r for r in related if not plan.is_removed_page(r)]
        changed = True

    # Every other list or map: a record only a forgotten conversation gave goes. A link the person added stays, and so
    # does a record that says what the page is (how a project was born): they lose the citation and its words.
    for key, value in list(fm.items()):
        if key in _PAGE_RULED or not isinstance(value, (list, dict)):
            continue
        new, n = _record_field(key, value, plan)
        if n:
            changed = True
            if new:
                fm[key] = new
            else:
                fm.pop(key)

    # Prose: which items go — by provenance first (rows all forgotten), then by name in dated or derived lines.
    cuts: list[tuple[int, int]] = []
    records = section_provenance.decode(fm.get(section_provenance.FIELD))
    if records is not None:
        matched = section_provenance.matched(fm, body)
        for section, items in section_provenance.scan(body).items():
            for item in items:
                rec = matched.get(section, {}).get(item.key)
                if rec and rec[1] and all(_episode_of(ev.episode) in eps for ev in rec[1]):
                    for start, end in item.ranges:
                        cuts.append(_line_bounds(body, start, end) if section != "summary" else (start, end))
    for section, s_start, s_end in _section_spans(body):
        derived = section in _DERIVED_SECTIONS
        if not (derived or section == "history"):
            continue
        pos = s_start
        for line in body[s_start:s_end].splitlines(keepends=True):
            if _BULLET.match(line) and plan.names_removed(line):
                dated = _DATED.match(line)
                if derived or (dated and dated.group(1) in days):
                    cuts.append((pos, pos + len(line)))
            pos += len(line)
    if cuts:
        merged: list[tuple[int, int]] = []
        for s, e in sorted(set(cuts)):
            if merged and s < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
            else:
                merged.append((s, e))
        new_body, last = [], 0
        for s, e in merged:
            new_body.append(body[last:s])
            last = e
        new_body.append(body[last:])
        cut_body = "".join(new_body)
        cut_body = re.sub(r"\n{3,}", "\n\n", cut_body)
        counts["lines_removed"] = len(merged)
        entity_article.carry_stamp(fm, body, cut_body)
        body = cut_body
        changed = True

    # Provenance: this conversation's rows go; an item left with none goes from the record.
    if records is not None:
        new_records, touched = {}, False
        for section, items in records.items():
            kept = {}
            for key, (guard, rows) in items.items():
                left = [ev for ev in rows if _episode_of(ev.episode) not in eps]
                if len(left) != len(rows):
                    touched = True
                if left:
                    kept[key] = (guard, left)
            new_records[section] = kept
        if touched:
            fm[section_provenance.FIELD] = section_provenance.encode(new_records, fm.get(section_provenance.FIELD))
            changed = True

    # Claims in the fence.
    match, lines = claims_ledger._fence(body)  # noqa: SLF001 - the one fence reader
    if match is not None and lines:
        out, dropped, trimmed = _claim_lines(lines, plan)
        if dropped or trimmed:
            body = claims_ledger._with_fence(body, match, out)  # noqa: SLF001
            counts["claims_dropped"] += dropped
            counts["claims_trimmed"] += trimmed
            changed = True
    if not changed:
        return text, counts
    return _render(fm, body), counts


def _record_field(key: str, value, plan: Plan):
    from api.services import fact_sources, forget_reach

    names_it = _cites_only(plan)

    def bare(record: dict) -> tuple[dict, int]:
        if not any(isinstance(v, str) and names_it(v) for v in record.values()):
            new, n = forget_reach.scrub(record, names_it)
            return (record, 0) if new is forget_reach.GONE else (new, n)
        return {k: v for k, v in record.items() if k not in _SAID and not (isinstance(v, str) and names_it(v))}, 1

    if isinstance(value, dict):
        return bare(value)
    out, total = [], 0
    for item in value:
        ev = item.get("evidence") if key == "sources" and isinstance(item, dict) else None
        if isinstance(ev, dict) and names_it(str(ev.get("episode") or "")):
            total += 1
            if str(item.get("added_by") or fact_sources.USER) == fact_sources.USER:
                out.append({k: v for k, v in item.items() if k != "evidence"})
            continue
        new, n = forget_reach.scrub(item, names_it)
        total += n
        if new is not forget_reach.GONE:
            out.append(new)
    return out, total


def ledger_text(text: str, plan: Plan) -> tuple[str | None, dict]:
    """A page's claims ledger with the plan applied; ``None`` when no line is left."""
    lines = [line for line in text.split("\n") if line.strip()]
    out, dropped, trimmed = _claim_lines(lines, plan)
    counts = {"claims_dropped": dropped, "claims_trimmed": trimmed, "lines_removed": 0}
    if not (dropped or trimmed):
        return text, counts
    return ("\n".join(out) + "\n") if out else None, counts


def older_facts_text(text: str, plan: Plan) -> tuple[str | None, dict]:
    """A page's facts ledger with the plan applied, by the rule its page's own facts have (:func:`page_text`): a fact goes
    when every conversation it rests on is forgotten; one that others say too loses only the forgotten one's row.
    ``None`` when no fact is left. A line nothing touches keeps its bytes."""
    from api.services import facts_ledger

    eps = plan._cache()["eps"]
    out, removed, changed = [], 0, False
    for line in facts_ledger.lines_of(text):
        found = facts_ledger.facts_of([line])
        sources = found[0].sources if found else ()
        left = tuple(s for s in sources if _episode_of(s.split(" ", 1)[0]) not in eps)
        if len(left) == len(sources):
            out.append(line)
            continue
        changed = True
        if left:
            out.append(facts_ledger._line(dataclasses.replace(found[0], sources=left)))  # noqa: SLF001
        else:
            removed += 1
    counts = {"claims_dropped": 0, "claims_trimmed": 0, "lines_removed": removed}
    return (text if not changed else "\n".join(out) + "\n" if out else None), counts


def edges_text(text: str, plan: Plan) -> tuple[str, int]:
    """``graph_edges.yaml`` without the edges this plan removes: one touching a removed page, one carrying a removed
    claim's id, and a claim-less row that is exactly a removed claim's triple.

    Row by row, never a whole parse and dump: tens of thousands of rows on a real bank, and every row this plan does
    not remove keeps its bytes (a re-dump would rewrite the file, and every older version of it in a hard delete).
    Only a row that holds one of the plan's ids or objects is parsed, on its own."""
    c = plan._cache()
    needles = tuple(dict.fromkeys((*plan.pages, *plan.claims, *(t[2] for t in plan.triples if t[2]))))
    if not needles or "\nedges:" not in "\n" + text[:200]:
        return text, 0
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    block: list[str] = []
    removed = 0

    def goes(edge) -> bool:
        if not isinstance(edge, dict):
            return False
        if plan.is_removed_page(edge.get("source")) or plan.is_removed_page(edge.get("target")):
            return True
        if edge.get("claim_id") and edge["claim_id"] in c["claims"]:
            return True
        return (not edge.get("claim_id")
                and (edge.get("source"), _fold(edge.get("label")), edge.get("target")) in c["triples"])

    def flush() -> None:
        nonlocal removed
        if not block:
            return
        raw = "".join(block)
        if any(n in raw for n in needles):
            try:
                loaded = markdown_parser.load_yaml(raw)
            except Exception:  # noqa: BLE001 - a row that does not parse is kept as it is
                loaded = None
            edge = loaded[0] if isinstance(loaded, list) and loaded else None
            if goes(edge):
                removed += 1
                block.clear()
                return
        out.append(raw)
        block.clear()

    for line in lines:
        if line.startswith("- "):
            flush()
            block.append(line)
        elif block and (line.startswith((" ", "\t")) or not line.strip()):
            block.append(line)
        else:
            flush()
            out.append(line)
    flush()
    if not removed:
        return text, 0
    result = "".join(out)
    if result.rstrip().endswith("edges:"):
        result = result.rstrip() + " []\n"
    return result, removed


def _walk_drop(value, plan: Plan) -> tuple[object, int]:
    """A hub's frontmatter without the list items that are a removed page (``{id: <removed>}`` or the bare id)."""
    if isinstance(value, list):
        out, n = [], 0
        for item in value:
            if (isinstance(item, dict) and plan.is_removed_page(item.get("id"))) or (
                    isinstance(item, str) and item in plan.pages):
                n += 1
                continue
            new, k = _walk_drop(item, plan)
            n += k
            out.append(new)
        return out, n
    if isinstance(value, dict):
        out, n = {}, 0
        for key, item in value.items():
            new, k = _walk_drop(item, plan)
            n += k
            out[key] = new
        return out, n
    return value, 0


def hub_text(text: str, plan: Plan) -> tuple[str, int]:
    """A hub or ``_index.md`` without its entries for removed pages: frontmatter members and body lines naming one."""
    split = _split(text)
    if split is None:
        return text, 0
    fm, body = split
    fm2, n = _walk_drop(fm, plan)
    lines = body.split("\n")
    kept = [line for line in lines if not (_BULLET.match(line) and plan.names_removed(line))]
    n += len(lines) - len(kept)
    if not n:
        return text, 0
    return _render(fm2, "\n".join(kept)), n


def pending_text(text: str, plan: Plan) -> tuple[str, int]:
    """``pending_entities.jsonl``: a held name only these conversations heard goes whole; one heard elsewhere too
    leaves them (``pending_store.withdraw_episode``'s rule, for every line at once)."""
    eps = plan._cache()["eps"]
    out, n = [], 0
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            out.append(line)
            continue
        if not isinstance(entry, dict):
            out.append(line)
            continue
        heard = [_episode_of(entry.get("source_episode"))] + [
            _episode_of(r.get("episode")) for r in entry.get("heard_in") or [] if isinstance(r, dict)]
        heard = [e for e in dict.fromkeys(heard) if e]
        if not (set(heard) & eps):
            out.append(line)
            continue
        n += 1
        others = [e for e in heard if e not in eps]
        if not others:
            continue
        entry["heard_in"] = [r for r in entry.get("heard_in") or []
                             if not (isinstance(r, dict) and _episode_of(r.get("episode")) in eps)]
        if _episode_of(entry.get("source_episode")) in eps:
            entry["source_episode"] = others[0]
        entry["held_claims"] = [d for d in entry.get("held_claims") or []
                                if not (isinstance(d, dict) and _cited(d) and _cited(d) <= eps)]
        if not entry["held_claims"]:
            entry.pop("held_claims")
        _drop_heard_items(entry, eps)
        out.append(json.dumps(entry, ensure_ascii=False))
    if not n:
        return text, 0
    return ("\n".join(out) + "\n") if out else "", n


def _drop_heard_items(entry: dict, eps: frozenset[str]) -> None:
    """The held name's own prose (``item_inputs`` says which conversation each item came from): an item every row of which
    is forgotten goes with its rows. One with no row is attributable to none, and stays (``pending_store.drop_prose``)."""
    if not isinstance(entry.get("item_inputs"), list):
        return
    gone: set[tuple[str, str]] = set()
    held: set[tuple[str, str]] = set()
    kept = []
    for record in entry["item_inputs"]:
        rows = [r for r in record.get("evidence") or [] if isinstance(r, dict)] if isinstance(record, dict) else []
        left = [r for r in rows if _episode_of(r.get("episode")) not in eps]
        item = (str(record.get("field") or ""), str(record.get("text") or "").strip()) if isinstance(record, dict) else ("", "")
        if rows and not left:
            gone.add(item)
            continue
        held.add(item)
        kept.append({**record, "evidence": left} if len(left) != len(rows) else record)
    entry["item_inputs"] = kept
    for name, text in gone - held:
        value = entry.get(name)
        if isinstance(value, str) and value.strip() == text:
            entry[name] = ""
        elif isinstance(value, list):
            entry[name] = [v for v in value if not (isinstance(v, str) and v.strip() == text)]


def skills_text(text: str, plan: Plan) -> tuple[str, int]:
    """``pending_skills.jsonl`` (`skill_hold`): a skill waits there on ONE conversation, so a forgotten one takes the line
    with it. A line another conversation holds only loses the removed pages among its evidence."""
    eps = plan._cache()["eps"]
    out, n = [], 0
    for line in text.splitlines(keepends=True):
        try:
            held = json.loads(line) if line.strip() else None
        except ValueError:
            held = None
        if not isinstance(held, dict):
            out.append(line)
            continue
        if _episode_of(held.get("source_episode")) in eps:
            n += 1
            continue
        ids = held.get("evidence_ids")
        left = [i for i in ids if not plan.is_removed_page(i)] if isinstance(ids, list) else ids
        if left != ids:
            n += 1
            line = json.dumps({**held, "evidence_ids": left}, ensure_ascii=False) + "\n"
        out.append(line)
    return ("".join(out), n) if n else (text, 0)


def follows_text(text: str, plan: Plan) -> tuple[str, int]:
    """``sources/chat-follow.json`` (`chat_follow`): an ask a forgotten conversation raised goes, as its question does. A
    follow the person said yes to stays (:func:`plan` keeps its page), without the words that asked for it."""
    from api.services import forget_reach

    try:
        data = json.loads(text)
        follows = data["follows"]
        rows = dict(follows.items())
    except (ValueError, KeyError, TypeError, AttributeError):
        return text, 0
    cites, n, kept = _cites_only(plan), 0, {}
    for key, rec in rows.items():
        mine = isinstance(rec, dict) and cites(str(rec.get("episode") or ""))
        if isinstance(rec, dict) and (mine or plan.is_removed_page(rec.get("page"))):
            n += 1
            if rec.get("state") not in FOLLOWED:
                continue
            rec = {k: v for k, v in rec.items() if k not in ("episode", "why", "reason")}
        kept[key] = rec
    if not n:
        return text, 0
    data["follows"] = kept
    return forget_reach._json_like(text, data, lambda _v: False), n  # noqa: SLF001 - the one JSON layout


#: States of a chat the person said yes to following (``chat_follow``).
FOLLOWED = ("approved", "following")


def facts_text(text: str, plan: Plan) -> tuple[str, int]:
    """``pending_facts.jsonl`` (`facts_owed`): what a batch read and still owes, without these conversations; a line left
    with none goes whole."""
    from api.services import facts_owed

    eps = set(plan._cache()["eps"])
    out, n = [], 0
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            record = None
        if not isinstance(record, dict) or not (eps & set(record.get("episodes") or {})):
            out.append(line)
            continue
        n += 1
        record = facts_owed.without(record, eps)
        if record["episodes"]:
            out.append(json.dumps(record, ensure_ascii=False))
    if not n:
        return text, 0
    return ("\n".join(out) + "\n") if out else "", n


def redirects_text(text: str, plan: Plan) -> tuple[str, int]:
    try:
        data = markdown_parser.load_yaml(text) or {}
    except Exception:  # noqa: BLE001
        return text, 0
    table = data.get("redirects") if isinstance(data, dict) else None
    if not isinstance(table, dict):
        return text, 0
    kept = {k: v for k, v in table.items() if not (plan.is_removed_page(k) or plan.is_removed_page(v))}
    if len(kept) == len(table):
        return text, 0
    data["redirects"] = kept
    import yaml

    return yaml.dump(data, Dumper=markdown_parser._SAFE_DUMPER, default_flow_style=False,  # noqa: SLF001
                     sort_keys=False, allow_unicode=True), len(table) - len(kept)


def inbox_goes(text: str, plan: Plan) -> bool:
    """Is this inbox item (open, settled or decided) about a removed page, or raised only from these conversations?"""
    split = _split(text)
    if split is None:
        return False
    fm, _body = split
    nested = [fm, *(v for v in fm.values() if isinstance(v, dict))]
    eps = plan._cache()["eps"]
    for d in nested:
        for key in _INBOX_PAGE_KEYS:
            value = d.get(key)
            values = value if isinstance(value, list) else [value]
            if any(plan.is_removed_page(v if not isinstance(v, dict) else v.get("id")) for v in values):
                return True
    cited: set[str] = set()
    for d in nested:
        for key in _INBOX_EPISODE_KEYS:
            value = d.get(key)
            values = value if isinstance(value, list) else [value]
            cited |= {_episode_of(v) for v in values if isinstance(v, str) and v.startswith("ep_")}
    return bool(cited) and cited <= eps


def inbox_text(text: str, plan: Plan) -> str | None:
    """An inbox item, open, settled or decided, with the plan applied: ``None`` when it goes (:func:`inbox_goes`, or one of
    its answers, or the answer it was given, came only from a forgotten conversation: with that side gone it asks
    nothing). Otherwise the rows citing one leave it."""
    from api.services import forget_reach

    if inbox_goes(text, plan):
        return None
    split = _split(text)
    if split is None:
        return text
    fm, body = split
    cites = _cites_only(plan)
    first = fm.get("source_episode")
    if isinstance(first, str) and cites(first):       # another conversation raised it too: that one stands
        others = [e for e in fm.get("source_episodes") or [] if isinstance(e, str) and not cites(e)]
        if not others:
            return None
        fm["source_episode"] = others[0]
    new, n = forget_reach.scrub(fm, cites)
    if new is forget_reach.GONE:
        return None
    for key in ("options", "settled", "decided"):
        if key in fm and (key not in new or (key == "options" and len(new[key] or []) != len(fm[key] or []))):
            return None
    lines = body.split("\n")
    kept = [line for line in lines if not any(e in line for e in plan.episodes)]
    if not n and len(kept) == len(lines) and first == fm.get("source_episode"):
        return text
    return _render(new, "\n".join(kept))


def transform(rel: str, text: str, plan: Plan) -> tuple[str | None, dict]:
    """The one dispatcher: ``(new text or None to remove, counts)`` for any bank-relative path. A path no rule names
    comes back unchanged. Used by :func:`apply` on the working tree and by the hard delete on every older version."""
    if rel not in _ALWAYS and not may_touch(text, plan):
        return text, {}
    rule = rule_for(rel)
    return rule(rel, text, plan) if rule is not None else (text, {})


def _entity_rule(rel: str, text: str, plan: Plan) -> tuple[str | None, dict]:
    from api.services import claims_ledger, facts_ledger

    name = rel.split("/", 1)[1]
    if name.endswith(facts_ledger.SUFFIX):
        return (None, {}) if name[: -len(facts_ledger.SUFFIX)] in plan.pages else older_facts_text(text, plan)
    if name.endswith(claims_ledger.SUFFIX):
        if name[: -len(claims_ledger.SUFFIX)] in plan.pages:
            return None, {"claims_dropped": 0}
        return ledger_text(text, plan)
    return page_text(text, plan, name[:-3]) if name.endswith(".md") and "/" not in name else (text, {})


def _inbox_rule(rel: str, text: str, plan: Plan) -> tuple[str | None, dict]:
    if not rel.endswith(".md"):
        return text, {}
    new = inbox_text(text, plan)
    return new, {"questions_removed": 1} if new is None else {}


def _ids_rule(rel: str, text: str, plan: Plan) -> tuple[str | None, dict]:
    from api.services import forget_reach

    new, n = forget_reach.ids_text(rel, text, _names_id(plan))
    return new, {"bookkeeping_removed": n}


def _counted(fn, key: str):
    def rule(_rel: str, text: str, plan: Plan) -> tuple[str | None, dict]:
        new, n = fn(text, plan)
        return new, {key: n}

    return rule


#: The rule for every file ``forget_reach.BANK`` marks :data:`forget_reach.FORGET`, by its row there (a folder's rule
#: covers the files in it). The working tree and every older version go through the same one.
RULES = {
    "entities": _entity_rule,
    "hubs": _counted(hub_text, "hub_entries_removed"),
    "_index.md": _counted(hub_text, "hub_entries_removed"),
    "graph_edges.yaml": _counted(edges_text, "edges_removed"),
    "inbox": _inbox_rule,
    "clarifications": _inbox_rule,
    "nudges": _inbox_rule,
    "pending_entities.jsonl": _counted(pending_text, "held_names_changed"),
    "pending_facts.jsonl": _counted(facts_text, "owed_batches_changed"),
    "pending_skills.jsonl": _counted(skills_text, "held_skills_changed"),
    "_redirects.yaml": _counted(redirects_text, "redirects_removed"),
    "sources/chat-follow.json": _counted(follows_text, "follows_changed"),
    "_merge_rejected.yaml": _ids_rule,
    "_same_name_doubts.yaml": _ids_rule,
    "_claim_watermarks.json": _ids_rule,
    "_decay_held.json": _ids_rule,
    "_still_answered.yaml": _ids_rule,
    "_contacts_rejected.yaml": _ids_rule,
    "project_groupings.yaml": _ids_rule,
}


def rule_for(rel: str):
    """The rule for a bank-relative path: its own, :func:`_ids_rule` for a file no table knows, None for one that stays or
    that another part of the delete takes (``forget_reach.BANK``)."""
    from api.services import forget_reach

    if any(part.startswith(".") for part in rel.split("/")):
        return None
    if forget_reach.bank_rule(rel) is None:
        return _ids_rule
    parts = rel.split("/")
    return RULES.get(parts[0]) or RULES.get("/".join(parts[:2]))


#: Files read whole whatever they say (an edge row names a claim by its triple alone).
_ALWAYS = ("graph_edges.yaml",)


def may_touch(text: str, plan: Plan) -> bool:
    """A cheap first look, before any YAML is parsed: does ``text`` hold a forgotten conversation's id, a removed
    page's id or name, or a removed claim's id? A file that holds none comes back unchanged from every rule."""
    c = plan._cache()
    needles = c.get("needles")
    if needles is None:
        needles = c["needles"] = tuple(n for n in (*plan.episodes, *plan.pages, *plan.claims) if n)
    return any(n in text for n in needles) or plan.names_removed(text)


def candidate_paths(memory_path: Path, plan: Plan) -> list[str]:
    """The bank-relative files :func:`transform` may change, in a stable order."""
    memory_path = Path(memory_path)
    out: list[str] = []
    for top in sorted(p.name for p in memory_path.iterdir()):
        base = memory_path / top
        if base.is_symlink() or top == private_store.folder(memory_path).name:
            continue
        found = [base] if base.is_file() else base.rglob("*") if not top.startswith(".") else ()
        out += sorted(rel for rel in (p.relative_to(memory_path).as_posix() for p in found if p.suffix in _TEXT)
                      if rule_for(rel) is not None and (memory_path / rel).is_file())
    return out


#: Files a rule can read.
_TEXT = (".md", ".jsonl", ".json", ".yaml", ".yml")


# --------------------------------------------------------------------------- the plan (read-only)


def _days(memory_path: Path, episodes: list[str]) -> list[str]:
    out: set[str] = set()
    for eid in episodes:
        m = re.match(r"ep_(\d{4}-\d{2}-\d{2})_", eid)
        if m:
            out.add(m.group(1))
        path = private_store.path(memory_path, eid)
        if private_store.exists(path):
            ts = str(markdown_parser.header(path)[0].get("timestamp") or "")
            if re.match(r"\d{4}-\d{2}-\d{2}", ts):
                out.add(ts[:10])
    return sorted(out)


def plan(memory_path: Path, episode_ids: list[str]) -> Plan:
    """Decide what forgetting these conversations removes. Reads only."""
    from api.services import bank_index, quiet_pages, revision_cascade
    from api.services.claims import parse_claims

    memory_path = Path(memory_path)
    eps = [e for e in dict.fromkeys(str(x) for x in episode_ids) if private_store.exists(private_store.path(memory_path, e))]
    result = Plan(episodes=tuple(eps), days=tuple(_days(memory_path, eps)))
    if not eps:
        return result
    epset = set(eps)
    entries = bank_index.files(memory_path, "entities")
    listed = revision_cascade._project_listed(memory_path)  # noqa: SLF001 - the one project table
    lookup = quiet_pages.episode_lookup(memory_path)

    def kind_of(e):   # a forgotten conversation is no import that could keep its own page
        return None if e in epset else lookup(e)

    candidates: dict[str, tuple[dict, str, list]] = {}
    for entry in entries:
        fm = entry.frontmatter or {}
        if not epset & {_episode_of(e) for e in fm.get("source_episodes") or []}:
            continue
        body = entry.body()
        try:
            page_claims = parse_claims(body)
        except Exception:  # noqa: BLE001 - an unreadable fence keeps its page
            result.kept[entry.stem] = "unreadable"
            continue
        candidates[entry.stem] = (dict(fm), body, page_claims)

    from api.services import chat_follow

    followed = {rec.get("page") for rec in chat_follow.load(memory_path)["follows"].values()
                if isinstance(rec, dict) and rec.get("state") in FOLLOWED}
    removed: dict[str, tuple[str, ...]] = {}
    for page_id, (fm, body, page_claims) in sorted(candidates.items()):
        surviving = [c for c in page_claims
                     if not ({_episode_of(e) for e in c.source_episodes or []}
                             | {_episode_of(ev.episode) for ev in c.evidence or []}) <= epset]
        try:
            why = revision_cascade.support_of(memory_path, page_id, fm, body, surviving, epset, listed=listed,
                                              kind_of=kind_of)
        except Exception as exc:  # noqa: BLE001 - when in doubt, the page stays
            logger.info(f"forget: support unreadable ({type(exc).__name__})")
            why = "unreadable"
        if not why and page_id in followed:
            why = "followed_chat"      # the person said yes to following this page's chat
        if why:
            result.kept[page_id] = why
        else:
            removed[page_id] = tuple(revision_cascade._names_of(fm))  # noqa: SLF001

    # A page another page still names in a line this forget keeps is still talked about: it stays.
    if removed:
        trial = Plan(episodes=result.episodes, days=result.days, pages=dict(removed))
        for entry in entries:
            if entry.stem in removed:
                continue
            text = (memory_path / "entities" / f"{entry.stem}.md").read_text(encoding="utf-8")
            if not trial.names_removed(text):
                continue
            after, _ = page_text(text, trial, entry.stem)
            split = _split(after or "")
            prose = (split[1] if split else after or "")
            from api.services.claims import strip_claims_block

            prose = strip_claims_block(prose)
            for page_id, names in list(removed.items()):
                one = Plan(episodes=result.episodes, days=result.days, pages={page_id: names})
                if one.names_removed(prose):
                    removed.pop(page_id)
                    result.kept[page_id] = "named_elsewhere"
            if not removed:
                break
    result.pages = removed

    # Claims removed outright: every claim of a removed page, and every claim elsewhere this plan drops.
    ids: list[str] = []
    triples: list[tuple[str, str, str]] = []
    probe = Plan(episodes=result.episodes, days=result.days, pages=dict(removed))
    for entry in entries:
        page_id = entry.stem
        fm = entry.frontmatter or {}
        cites = epset & {_episode_of(e) for e in fm.get("source_episodes") or []}
        if page_id not in removed and not cites and not probe.names_removed(entry.body()):
            continue
        try:
            page_claims = parse_claims(entry.body())
        except Exception:  # noqa: BLE001
            continue
        for c in page_claims:
            data = {"id": c.id, "subject": c.subject or page_id, "object": c.object, "object_kind": c.object_kind,
                    "source_episodes": list(c.source_episodes or []),
                    "evidence": [{"episode": ev.episode} for ev in c.evidence or []]}
            if page_id in removed or _claim_fate(data, probe) == "drop":
                ids.append(c.id)
                triples.append((c.subject or page_id, c.predicate or "", c.object or ""))
    result.claims = tuple(dict.fromkeys(i for i in ids if i))
    result.triples = tuple(dict.fromkeys(triples))
    return result


def preview(memory_path: Path, p: Plan) -> dict:
    """What :func:`apply` would do, counts only (the dry run behind Delete's second choice)."""
    totals = _totals()
    for rel in candidate_paths(memory_path, p):
        path = Path(memory_path) / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new, counts = transform(rel, text, p)
        _add(totals, rel, text, new, counts)
    return totals


def _totals() -> dict:
    return {"pages_removed": 0, "pages_kept": 0, "claims_removed": 0, "claims_trimmed": 0, "lines_removed": 0,
            "edges_removed": 0, "hub_entries_removed": 0, "held_names_changed": 0, "questions_removed": 0,
            "held_skills_changed": 0, "files_changed": 0}


def _add(totals: dict, rel: str, text: str, new: str | None, counts: dict) -> None:
    if new == text:
        return
    totals["files_changed"] += 1
    if new is None and rel.startswith("entities/") and rel.endswith(".md"):
        totals["pages_removed"] += 1
    totals["claims_removed"] += counts.get("claims_dropped", 0)
    totals["claims_trimmed"] += counts.get("claims_trimmed", 0)
    for key in ("lines_removed", "edges_removed", "hub_entries_removed", "held_names_changed", "questions_removed",
                "held_skills_changed"):
        totals[key] += counts.get(key, 0)


def summary(memory_path: Path, p: Plan) -> dict:
    out = preview(memory_path, p)
    out["pages_kept"] = len(p.kept)
    out["kept_because"] = sorted(set(p.kept.values()))
    # The removed pages' own claims are counted with the page, never as facts removed elsewhere.
    return out


# --------------------------------------------------------------------------- the write


def apply(memory_path: Path, p: Plan, *, before=None) -> dict:
    """Apply ``p`` to the working tree as one commit authored by the person. The caller holds write admission.
    The touched files are committed as they are first (``sensitive_flags.keep_older``), so git keeps the older version
    until Recently Deleted empties. Returns the totals and ``paths``."""
    from api.services import (bank_index, claims_ledger, facts_ledger, git_service, page_ledgers, page_lock, search_index,
                              sensitive_flags, settle_guard)

    memory_path = Path(memory_path)
    totals = _totals()
    changes: dict[str, str | None] = {}
    with page_lock.page_lock(memory_path):
        for rel in candidate_paths(memory_path, p):
            path = memory_path / rel
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            new, counts = transform(rel, text, p)
            if new != text:
                changes[rel] = new
                _add(totals, rel, text, new, counts)
        if not changes:
            return {**totals, "paths": [], "committed": True}
        rels = sorted(changes)
        try:
            sensitive_flags.keep_older(memory_path, [r for r in rels if (memory_path / r).exists()])
        except sensitive_flags.RemovalRefused as exc:
            from api.services import episode_delete

            raise episode_delete.DeleteRefused(str(exc)) from exc
        for rel, new in changes.items():
            path = memory_path / rel
            settle_guard.writing(path)
            if new is None:
                path.unlink(missing_ok=True)
            else:
                markdown_parser.write_document(path, new)
            settle_guard.wrote(path, None)
        # A kept page whose ledger changed carries the ledger's new stamp; one whose ledger emptied carries none.
        for rel in list(rels):
            page_of = page_ledgers.page_of(rel)
            if page_of is None:
                continue
            ledger = facts_ledger if rel.endswith(facts_ledger.SUFFIX) else claims_ledger
            page = memory_path / page_of
            if not page.is_file():
                continue
            parsed = _split(page.read_text(encoding="utf-8"))
            if parsed is None:
                continue
            fm, body = parsed
            lines = ledger.read_lines(ledger.path_for(page)) if (memory_path / rel).exists() else []
            if lines:
                fm[ledger.STAMP] = ledger.stamp_of(lines)[0]
            else:
                fm.pop(ledger.STAMP, None)
            markdown_parser.write_document(page, _render(fm, body))
            page_rel = page.relative_to(memory_path).as_posix()
            if page_rel not in rels:
                rels.append(page_rel)
        markdown_parser.invalidate_pages(memory_path)
        bank_index.invalidate(memory_path)
        message = git_service.build_commit_message(
            f"Forgotten by the person {date.today().isoformat()}",
            [f"{rel}: {'removed' if changes.get(rel, '') is None else 'updated'} (trigger: {TRIGGER})"
             for rel in sorted(rels)], authors=["user"])
        committed = True
        try:
            git_service.commit_touched_sync(memory_path, message, sorted(rels), before=before,
                                            kept_subject=f"Uncommitted edit kept apart {date.today().isoformat()}",
                                            kept_trigger="chats/kept-apart")
        except Exception as exc:  # noqa: BLE001 - never restore: that would bring back what was forgotten
            committed = False
            logger.warning(f"A forget was left uncommitted: {type(exc).__name__}")
    names = tuple(n for ns in p.pages.values() for n in ns if len(n.strip()) >= 3) + tuple(p.pages)
    try:
        search_index.rebuild_fresh(memory_path)
    except Exception as exc:  # noqa: BLE001 - derived, disposable
        logger.warning(f"Search index rebuild after a forget failed: {type(exc).__name__}")
    try:
        from api.services import vector_index

        vector_index.forget_passages(memory_path, names, tuple(p.episodes))
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Vector index clean-up after a forget failed: {type(exc).__name__}")
    return {**totals, "pages_kept": len(p.kept), "paths": sorted(rels), "committed": committed}
