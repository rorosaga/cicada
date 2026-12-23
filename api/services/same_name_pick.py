"""Pick the page: one question per mention said as a title several pages share (G227, owner 2026-10-29).

Owner ruling: "a mention that could be any of several same-named pages asks one question with one option per
candidate page plus 'none of these'; picking one merges the held mention into that page by id; 'none of these' lets
Sleep make a new page." Then, on #546's review: "none should probably just mean another one, no?" — so the last option
reads "Another one": this mention is its own thing with the same name. Stage 2 keeps the candidates on the question as ``same_title`` (ids, `clarification_manager`);
this module turns them into the question's options **at read** — the labels carry each page's qualifier, which is
derived and would go stale if stored — and turns a picked key back into the inbox's own verbs:

- ``page:<id>`` → ``merge`` into that page (the merge branch of `inbox_service._resolve_clarification`, which already
  folds a held mention — G209 — into the page it is given);
- ``another`` → this held mention is its own thing: kept apart from EVERY candidate on its own pending line
  (`pending_store.mark_apart`, scoped to the mention and its conversations — never a name→page rejection, so a later
  mention of a candidate still joins it), never asked again, and once over the unchanged promotion bar it gets a page
  of its own (a clean title, a distinct id — `entity_resolver._another_id` — and its qualifier tag). The record dies
  with the line when that page is born, and an answer joining the mention to a page clears it for that page, so a
  later merge or split has nothing to lift.

A key for a page that is no longer a candidate (dropped, merged away) is refused, never guessed. Pure apart from the
page lookups it is handed; engine-free.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

#: Bumped into `GET /inbox`'s ETag: same-title questions gained derived ``question``/``options`` (and options their
#: additive ``pageId``/``pageName``/``qualifier``).
SHAPE = "pick-2"
#: The key of "Another one". The PR first served ``none`` ("None of these"); it is still accepted (an agent or a
#: client that read that wording), never served.
ANOTHER_KEY = "another"
ANOTHER_LABEL = "Another one"
#: Over people the same answer is said as a person says it (ruling 83); the key is the same.
ANOTHER_PERSON_LABEL = "Someone else"
ANOTHER_ALIASES = frozenset({ANOTHER_KEY, "none"})
NONE_KEY = ANOTHER_KEY   # the name the resolver and tests used
PAGE_PREFIX = "page:"

Lookup = Callable[[str], "dict | None"]


def applies(fm: dict) -> bool:
    """A duplicate question Stage 2 raised about a name pages share (it carries ``same_title``)."""
    return str((fm or {}).get("kind") or "") == "merge_suggestion" and bool(_stored(fm))


def _stored(fm: dict) -> list[str]:
    raw = (fm or {}).get("same_title")
    return [str(p) for p in raw if isinstance(p, str) and p.strip()] if isinstance(raw, list) else []


def bank_lookup(memory_path) -> Lookup:
    """A page's frontmatter by id from `bank_index` (one cached header read), or None when it is gone."""
    from api.services import bank_index

    def lookup(pid: str) -> dict | None:
        found = bank_index.file(Path(memory_path), "entities", f"{pid}.md")
        return dict(found.frontmatter or {}) if found is not None else None

    return lookup


def candidates(fm: dict, lookup: Lookup) -> list[tuple[str, dict]]:
    """``[(id, frontmatter)]`` — the stored candidates still on disk and not faded (archived, dropped), in the stored order.
    When archived ones are all that is left, the one the question's yes acts on: a page nobody sees is never one of
    several answers."""
    from api.services import which_one

    out: list[tuple[str, dict]] = []
    for pid in dict.fromkeys(_stored(fm)):
        page = lookup(pid)
        if page is not None and str(page.get("status") or "") != "dropped":
            out.append((pid, page))
    live = [(pid, page) for pid, page in out if not which_one.faded(page)]
    if live or not out:
        return live
    hint = str((fm or {}).get("merge_target_hint") or "")
    return [next((row for row in out if row[0] == hint), out[0])]


def offered(fm: dict, lookup: Lookup) -> list[str]:
    """The ids of :func:`candidates`: what every surface that names the pages of a question lists, never the stored list."""
    return [pid for pid, _page in candidates(fm, lookup)]


def _name(fm: dict) -> str:
    return " ".join(str(fm.get("entity_name") or fm.get("entity_mention") or fm.get("entity_id") or "").split())


def options(memory_path, fm: dict, lookup: Lookup | None = None) -> list[dict]:
    """The options a same-title question is served with: one per candidate page — ``{key: "page:<id>", label:
    "<name> (<qualifier>)", page_id, page_name, qualifier}`` — then ``none``. The label carries the qualifier in text
    for every reader without the tag (an agent, an older app); the app draws ``page_name`` with ``qualifier`` as its
    tag. A candidate whose title is its own (the mention's only same-titled page) is qualified by its type word.
    Empty when the item is not one of these or no candidate is left."""
    from api.services import same_name

    if not applies(fm):
        return []
    lookup = lookup or bank_lookup(memory_path)
    pages = candidates(fm, lookup)
    if not pages:
        return []
    from api.services import which_one

    shared = same_name.qualifiers(memory_path) if memory_path is not None else {}
    names = [" ".join(str(page.get("name") or pid).split()) for pid, page in pages]
    distinct = len({same_name.fold(n) for n in names}) == len(names)
    rows = []
    for (pid, page), name in zip(pages, names):
        kind = str(page.get("type") or "").strip().lower()
        # A name two pages share is told apart by its qualifier; names that already differ ("<First> <Surname-a>", "<First>
        # <Surname-b>") are told apart by themselves, and a person by the relation they are to the owner ("Your brother",
        # only when no other candidate is the same relation, `which_one.labels`).
        qualifier = shared.get(pid) or (None if distinct and (len(pages) > 1 or kind == "person")
                                        else same_name.TYPE_WORDS.get(kind)) or None
        rows.append({"id": pid, "name": name, "type": kind, "roles": which_one.roles_of(page), "qualifier": qualifier})
    out = [{"key": f"{PAGE_PREFIX}{row['id']}", "label": label, "page_id": row["id"], "page_name": row["name"],
            "qualifier": row["qualifier"]} for row, label in zip(rows, which_one.labels(rows))]
    people = all(str(page.get("type") or "").strip().lower() == "person" for _pid, page in pages)
    out.append({"key": ANOTHER_KEY, "label": another_label(fm, len(pages), people=people)})
    return out


def another_label(fm: dict, count: int, *, people: bool = False) -> str:
    """"Another one" — this mention is its own thing with the name (the owner's final wording, 2026-10-29); "Someone
    else" when every candidate is a person (ruling 83)."""
    return ANOTHER_PERSON_LABEL if people else ANOTHER_LABEL


def is_another(key: str | None) -> bool:
    return str(key or "").strip() in ANOTHER_ALIASES


def question(fm: dict, count: int, picks: list[dict] | None = None) -> str:
    """The question in words, for a reader with no wording layer: "Were you talking about your brother or <Full Name>?"
    over two or more pages (built from the served ``picks``, `which_one.ask`); over one, "Is this the <name> you already
    have?"."""
    name = _name(fm) or "this"
    if count > 1:
        from api.services import which_one

        return which_one.ask(name, picks or [])
    return f"Is this the {name} you already have?"


def picked(fm: dict, key: str | None, lookup: Lookup) -> tuple[str, str] | None:
    """A served key as the inbox's verb: ``("merge", <id>)``, ``("another", "")``, or None when the key is not one of
    this question's (the caller refuses it). A ``page:`` key must name a candidate still on disk."""
    key = str(key or "").strip()
    if not applies(fm) or not key:
        return None
    if key in ANOTHER_ALIASES:
        return "another", ""
    if key.startswith(PAGE_PREFIX):
        pid = key[len(PAGE_PREFIX):]
        if any(pid == cid for cid, _ in candidates(fm, lookup)):
            return "merge", pid
    return None


def rejected_ids(fm: dict) -> list[str]:
    """Every page "Another one" keeps the mention apart from: all stored candidates (one gone since is harmless)."""
    return list(dict.fromkeys(_stored(fm)))
