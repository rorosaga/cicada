"""A page in the memory graph for an installed agent skill (G166, owner 2026-09-30).

The owner: "make sure to have this link to the skill in the memory graph and
label it as a skill accordingly." A skill the person chose in Settings, How your
agent reads (or added with "Add to your graph") becomes a ``type: skill`` page
tagged ``agent-skill`` (``skill_tag``), so it is a node they can open, that
recall can name, and that Stage 2 matches a later mention to (the page ``name`` is
the hyphenated upstream name, so ``fuzz.ratio`` clears its threshold).

**This module is the only writer**, and it runs only on the person's own action
(``routers/agent_methods.py``, ``routers/skills.py``): no Sleep tail step, no seed at bank
creation — a skill page is never written for a tool the person never had. Since the owner's
ruling 114 (2026-12-14: "skills in the cluster page like any other type of entity") ``sync``
writes a page for every skill the person has, installed or archived, when the app opens and
after their Skills actions. A grep-style test keeps the doors to those two routers.

* **Idempotent.** A page that carries the tag is ``exists``: nothing written,
  nothing committed, mtime untouched.
* **Adoption, when it is safe** (a page with the id already exists — Stage 1 often
  files the tool a person talks about as a ``tool`` or ``concept`` page). On the
  person's selection, a ``tool``/``concept``/``skill`` page that is not human-edited
  (``human_edited``, or a hand-added section) and has no ``picture:`` is retyped
  ``skill``, tagged, given the catalog ``sources:`` entry and pinned evergreen, in
  one ``user`` commit whose manifest reads ``updated``, keeping every claim and
  episode. Any other page is ``foreign``: left byte-identical, and the row links to it.
* **Refused, not skipped.** While Sleep is writing (the one shared predicate,
  ``sleep_cycle.is_writing``, asked under the bank's write admission — G183): ``busy``. A demo bank: ``demo``. A skill with no role
  or page name: ``none``. One ``asyncio.Lock`` per process.
* **Frontmatter is static.** Nothing machine-dependent (install state, the person's
  choice) is ever stored — it would be stale by the next click. ``human_edited: true``
  keeps a later Stage-1 mention additive-only (no LLM rewrite of the summary or the
  one Upstream link). ``decay_class: evergreen``: the anti-pollution rail reserves it
  for ingest writers and the user, and this writer runs on the user's action; the page
  describes an artifact the person chose, not a belief that goes stale.
* **No claims.** A claim would decay, could conflict and needs a predicate the
  vocabulary lacks; the page is a labelled pointer.
* **One commit over one path**, ``Cicada-Author: user``, trigger ``user/companion_app``;
  a failed commit is rolled back (tree and index) so nothing is swept into the next
  ``git add -A`` writer's commit under the wrong author.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from loguru import logger

from api.services import (
    decay_policy, demo_guard, entity_body, fact_sources, git_service, markdown_parser, skill_catalog, skill_page_ids,
    write_admission,
)
from api.services.decay_policy import DecayClass
from api.services.id_utils import sanitize_id
from api.services.skill_tag import AGENT_SKILL_TAG, is_agent_skill

__all__ = ["AGENT_SKILL_TAG", "PageResult", "SyncResult", "page_id", "lookup", "ensure", "sync"]

_LOCK = write_admission.TransactionLock()   # taken inside admitted transactions (writer loop)


@dataclass(frozen=True)
class PageResult:
    state: str  # created | adopted | exists | foreign | busy | demo | none
    entity_id: str | None = None


def _entry(skill_id: str, catalog: dict | None) -> dict | None:
    catalog = catalog or skill_catalog.load()
    return next((e for e in catalog["skills"] if e.get("id") == skill_id and e.get("roles")
                 and (e.get("pageName") or e.get("invoke"))), None)


def page_id(entry: dict) -> str:
    return sanitize_id(entry.get("pageName") or entry.get("invoke") or entry["id"])


def _path(memory_path: Path, entity_id: str) -> Path:
    return Path(memory_path) / "entities" / f"{entity_id}.md"


def lookup(memory_path: Path, entry: dict) -> PageResult | None:
    """Read-only: ``exists`` (a tagged page), ``foreign`` (a page with that id that is not
    this writer's), or ``None`` — what ``GET /agent-methods`` reports per skill."""
    entity_id = page_id(entry)
    path = _path(memory_path, entity_id)
    if not path.is_file():
        return None
    try:
        fm = markdown_parser.parse(path).frontmatter or {}
    except Exception:  # noqa: BLE001
        return PageResult("foreign", entity_id)
    return PageResult("exists" if is_agent_skill(fm) else "foreign", entity_id)


_adoptable = skill_page_ids.adoptable


def _frontmatter(entry: dict, name: str, today: str) -> dict:
    return {
        "name": name,
        "type": "skill",
        "status": "active",
        "confidence": 1.0,
        "created": today,
        "last_referenced": today,
        "decayed_through": today,
        **decay_policy.frontmatter_fields(DecayClass.evergreen),
        "source_episodes": [],
        "tags": [AGENT_SKILL_TAG],
        "aliases": [a for a in {name.replace("-", " ")} if a != name],
        "related": [],
        "version": 1,
        "layout_version": 2,
        "human_edited": True,
    }


def _body(entry: dict) -> str:
    summary = (entry.get("pageSummary") or entry.get("summary") or "").strip()
    return entity_body.compose_body_v2(
        summary=summary, key_facts=[], history_entries=[], related=[],
        links=[{"title": "Upstream repository", "url": entry["sourceUrl"]}] if entry.get("sourceUrl") else [],
        open_questions=[])


def _rollback(memory_path: Path, rel: str, path: Path, original: bytes | None) -> None:
    """A failed commit must leave neither an untracked page nor a staged one behind (the picture
    writer's precedent): unstage under the bank's write lock, then restore or remove the file."""
    try:
        git_service.run_git_write_sync(memory_path, "reset", "-q", "--", rel)
    except Exception:  # noqa: BLE001
        pass
    try:
        if original is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(original)
    except OSError:
        pass


async def ensure(memory_path: Path, skill_id: str, *, catalog: dict | None = None,
                 today: date | None = None) -> PageResult:
    """The page for ``skill_id`` in this bank: create it, adopt an agent-made page, or report
    what stands in the way. Never raises for a policy reason; a commit failure is rolled back
    and raised as-is for the router to word."""
    memory_path = Path(memory_path)
    entry = _entry(skill_id, catalog)
    if entry is None:
        return PageResult("none")
    entity_id = page_id(entry)
    if demo_guard.is_demo(memory_path):
        return PageResult("demo", entity_id)
    # The bank's write admission (G183) is held from the "busy" answer through the commit, in the transaction's own
    # task: a Sleep window cannot open between them. Never refused here — "busy" is this writer's own answer.
    return await write_admission.run_admitted(
        memory_path, lambda: _ensure_admitted(memory_path, entry, entity_id, today))


def _stage(memory_path: Path, entry: dict, entity_id: str, day: str) -> tuple[PageResult, str | None, bytes | None]:
    """Write (or adopt into) one skill page, with no commit: ``(result, rel, original)``. ``rel`` is set only when a
    file changed, and ``original`` is what to restore on a failed commit. Call under ``_LOCK`` and the bank's admission."""
    path = _path(memory_path, entity_id)
    existing = path.is_file()
    original = path.read_bytes() if existing else None
    if existing:
        parsed = markdown_parser.parse(path)
        fm = dict(parsed.frontmatter or {})
        if is_agent_skill(fm):
            return PageResult("exists", entity_id), None, None
        if not _adoptable(fm, parsed.body):
            return PageResult("foreign", entity_id), None, None
    if write_admission.holding():
        return PageResult("busy", entity_id), None, None
    rel = f"entities/{entity_id}.md"
    if existing:
        fm["type"] = "skill"
        fm["tags"] = sorted({*(str(t) for t in (fm.get("tags") or [])), AGENT_SKILL_TAG})
        fm["human_edited"] = True
        fm.update(decay_policy.frontmatter_fields(DecayClass.evergreen))
        markdown_parser.write(path, fm, parsed.body)
    else:
        name = str(entry.get("pageName") or entry.get("invoke") or entry["id"])
        markdown_parser.write(path, _frontmatter(entry, name, day), _body(entry))
    if entry.get("sourceUrl"):
        try:
            fact_sources.add_source(memory_path, entity_id, entry["sourceUrl"], kind="url",
                                    added_by="cicada", added_at=day)
        except fact_sources.InvalidSource:
            pass   # a removed key, a full page or a ref the scrub refuses: the page itself still lands
    return PageResult("adopted" if existing else "created", entity_id), rel, original


async def _ensure_admitted(memory_path: Path, entry: dict, entity_id: str, today: date | None) -> PageResult:
    async with _LOCK:
        day = (today or date.today()).isoformat()
        result, rel, original = _stage(memory_path, entry, entity_id, day)
        if rel is None:
            return result
        path = _path(memory_path, entity_id)
        try:
            verb = "updated" if result.state == "adopted" else "created"
            message = git_service.build_commit_message(
                f"Skill page {entity_id} {day}",
                [f"{rel}: {verb} (trigger: user/companion_app)"], authors=["user"])
            await git_service.commit_paths(memory_path, message, [rel])
        except Exception:
            logger.warning("skill page write failed; rolled back")
            _rollback(memory_path, rel, path, original)
            raise
        return result


@dataclass(frozen=True)
class SyncResult:
    """``state`` is ``ok``, ``busy`` (Sleep is writing: ask again later) or ``demo``; the ids are the pages this call
    wrote (``created``, ``adopted``) and the ones a page of another kind stands in the way of (``foreign``)."""
    state: str
    created: tuple[str, ...] = ()
    adopted: tuple[str, ...] = ()
    foreign: tuple[str, ...] = ()


def _missing(memory_path: Path, entries: list[dict]) -> list[dict]:
    """The entries with no page of their own yet, read only (the common answer is none, and then nothing is locked)."""
    out = []
    for entry in entries:
        found = lookup(memory_path, entry)
        if found is None or found.state == "foreign" and _adoptable_on_disk(memory_path, found.entity_id):
            out.append(entry)
    return out


def _adoptable_on_disk(memory_path: Path, entity_id: str | None) -> bool:
    try:
        parsed = markdown_parser.parse(_path(memory_path, str(entity_id)))
    except Exception:  # noqa: BLE001
        return False
    return _adoptable(dict(parsed.frontmatter or {}), parsed.body)


async def sync(memory_path: Path, entries: list[dict], *, today: date | None = None) -> SyncResult:
    """A page for each installed skill in ``entries`` (``id``, ``pageName``, ``summary``, ``sourceUrl``), in one commit.

    Owner 2026-12-14: skills are pages like any other type, so every skill the person has (their own installed set
    and the archived ones) gets its tagged page, written by Cicada's code and never by Sleep. Same rules as ``ensure``:
    a page already there is left alone, an adoptable one is retyped, a foreign one is left byte-identical; Sleep
    writing answers ``busy`` and the caller asks again; a failed commit is rolled back whole."""
    memory_path = Path(memory_path)
    if demo_guard.is_demo(memory_path):
        return SyncResult("demo")
    todo = await asyncio.to_thread(_missing, memory_path, entries)
    if not todo:
        return SyncResult("ok")
    return await write_admission.run_admitted(memory_path, lambda: _sync_admitted(memory_path, todo, today))


async def _sync_admitted(memory_path: Path, entries: list[dict], today: date | None) -> SyncResult:
    async with _LOCK:
        day = (today or date.today()).isoformat()
        staged: list[tuple[str, Path, bytes | None]] = []
        created: list[str] = []
        adopted: list[str] = []
        foreign: list[str] = []
        for entry in entries:
            entity_id = page_id(entry)
            result, rel, original = _stage(memory_path, entry, entity_id, day)
            if result.state == "busy":
                _undo(memory_path, staged)
                return SyncResult("busy")
            if rel is None:
                if result.state == "foreign":
                    foreign.append(entity_id)
                continue
            staged.append((rel, _path(memory_path, entity_id), original))
            (adopted if result.state == "adopted" else created).append(entity_id)
        if not staged:
            return SyncResult("ok", foreign=tuple(foreign))
        try:
            message = git_service.build_commit_message(
                f"Skill pages {day}: {len(staged)}",
                [f"{rel}: {'updated' if original is not None else 'created'} (trigger: user/companion_app)"
                 for rel, _, original in staged], authors=["user"])
            await git_service.commit_paths(memory_path, message, [rel for rel, _, _ in staged])
        except Exception:
            logger.warning("skill pages write failed; rolled back")
            _undo(memory_path, staged)
            raise
        return SyncResult("ok", tuple(created), tuple(adopted), tuple(foreign))


def _undo(memory_path: Path, staged: list[tuple[str, Path, bytes | None]]) -> None:
    for rel, path, original in staged:
        _rollback(memory_path, rel, path, original)
