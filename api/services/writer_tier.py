"""The Writer's two tiers, chosen per page by code, and the one night they are measured before anything is on (ruling 85).

Rewriting pages is the largest part of a Sleep's bill (53% of a week's key spend, audit of 2026-11-30), and most of the
pages a night of saves touches are pages nobody talked about. The owner's ruling: the person's model writes the owner's
page, people, projects, any page a conversation touched in the run and any page holding words the person wrote or
pinned; the engine's light model may write a page only saves touched. **Which, is decided by code and never by a model**
(:func:`tier`), and when in doubt it is the person's model.

A light rewrite is checked by code against the page before it (:func:`check`): every link, address and listed line the
page held is still there, and the page was not cut below a set share of its length. One that fails is to be redone on
the person's model.

**On since ruling 85a (owner 2026-12-01, after the night of 2026-11-30 measured it):** :class:`Live` writes a page the
rule makes light on the light model, checks it, and has the main model write it again when the check fails; the run's
detail counts both (``sleep_runs.note_writer``). ``Settings.sleep_writer_light_tier`` is an operator's off switch.

**The shadow** measured it first, for the nights the person armed (:func:`arm`; never while the tier is on): every page is
still written by the person's model exactly as before, and for a page the rule would hand to the light model the same
write is also made on the light model, composed the way Stage 5 composes it, checked, and thrown away. What is kept is
one row per page **outside the bank** (``$CICADA_HOME/sleep/<bank>/writer-shadow.jsonl``): page ids, counts and enums,
never a word of a page or of either model's answer. ``api/scripts/writer_shadow.py`` arms a night and prints the rows.
A shadow call that fails or times out is a row saying so; it never stops or changes the run's own write.

**Kept apart from the run (review of 2026-11-30).** The light call runs in a workload scope of its own
(``SCOPE_PREFIX``), not the run's: a throttle it meets trips no breaker the run's own calls read, its plan-usage signals
reach no guard of the run, and its cost reaches no run's spending line (a light model with no known price would
otherwise stop the run). It is bounded instead: at most ``MAX_CALLS`` light calls a night, each waited on for
``CALL_TIMEOUT_S`` at most, and none on a key whose light model has no known price or bills another key than the main
model (``light_model`` says ``None``). What it cost is in the ledger under its own stage. It adds time to a run that
measures: one light call per save-only page, after that page's own write.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

MAIN, LIGHT = "main", "light"
#: The light rewrite's own label in the ledger: the Writer's work (``engine_roles``), and not a stage the Writer's own
#: chosen model routes, so the light tier stays light whatever the person chose for the Writer.
STAGE = "merge_light"
#: A rewrite that leaves the page under this share of its length lost something (pages under ``MIN_SHARE_FROM`` are too
#: short for a share to mean anything).
MIN_SHARE = 0.6
MIN_SHARE_FROM = 400
#: Types the person's model always writes.
MAIN_TYPES = frozenset({"person", "project"})
#: An episode that is a save, by its own shape (``history_index.shape``), read by a model or not.
SAVE_SHAPES = frozenset({"saved", "list"})
ARM_FILE = "writer-shadow.json"
LOG_FILE = "writer-shadow.jsonl"
MAX_NIGHTS = 7
#: The light calls one measured night makes at most (about 0.17 USD on a Claude key's light model at the measured
#: rewrite size), and how long each is waited on.
MAX_CALLS = 100
CALL_TIMEOUT_S = 240.0
#: The light call's own workload scope: never ``sleep:``, so nothing of the run's own reads it.
SCOPE_PREFIX = "writer-shadow:"
#: Runs whose touched pages are remembered at once (several banks, a click beside a schedule); the oldest goes first.
MAX_RUNS_REMEMBERED = 8

_LINK = re.compile(r"\[\[([^\]|]+)")
_URL = re.compile(r"https?://[^\s)>\]\"']+")
_LOCK = threading.Lock()
#: Pages a conversation touched in the run in progress, by run id: a later batch of saves does not make such a page light.
_TOUCHED: dict[str, set[str]] = {}


# ------------------------------------------------------------------------------------------------------------ the rule

def tier(*, entity_id: str, entity_type: str, frontmatter: dict | None, body: str, sources, memory_path,
         owner_id: str | None = None, touched=()) -> tuple[str, str]:
    """``(tier, reason)`` for one page's write. ``light`` only when every conversation the new material came from is a
    save and nothing about the page calls for the person's model; every doubt (no source named, a source that cannot be
    read) is ``main``. Frontmatter only, through the cached scan; no model, no write."""
    from api.services import entity_body, page_edits
    from api.services.claims import strip_claims_block

    fm = frontmatter or {}
    if (owner_id and entity_id == owner_id) or fm.get("owner") is True:
        return MAIN, "owner_page"
    kind = str(fm.get("type") or entity_type or "")
    if kind in MAIN_TYPES:
        return MAIN, kind
    try:
        written = (entity_body.has_human_prose(fm, entity_body.parse_sections(strip_claims_block(body or "")))
                   or bool(page_edits.corrections(fm)))
    except Exception:  # noqa: BLE001 - a page that cannot be read is the person's model's
        return MAIN, "unreadable_page"
    if written:
        return MAIN, "person_words"
    found = sources_are_saves(sources, memory_path)
    if found != "saves_only":
        return MAIN, found
    if entity_id in touched:
        return MAIN, "conversation_earlier"
    return LIGHT, "saves_only"


def sources_are_saves(sources, memory_path) -> str:
    """``saves_only`` when every conversation named is a save by its own shape (a save holding the person's own note or
    reason is not: those are their words); else why not: ``no_sources``, ``unknown_source`` or ``conversation``."""
    from api.services import bank_index, history_index

    ids = [str(s) for s in (sources or []) if s]
    if not ids or memory_path is None:
        return "no_sources"
    for ep_id in ids:
        entry = bank_index.file(Path(memory_path), "episodes", f"{ep_id}.md")
        if entry is None:
            return "unknown_source"
        if history_index.shape(entry.frontmatter) not in SAVE_SHAPES:
            return "conversation"
    return "saves_only"


def light_settings(settings):
    """The same engine on its light model for the Writer's light tier: the main fields carry the engine's small model
    (``in_short.small_tier``). On a key, an environment pin for the consolidation stages is dropped only when the small
    tier set a light model of its own, so the write never falls to the person's default model instead; whether that model
    may be used at all is :func:`light_model`'s answer. Never another engine or sign-in."""
    from api.services import in_short

    small = in_short.small_tier(settings)
    judge = str(getattr(settings, "litellm_disambiguation_model", "") or "").strip()
    if hasattr(small, "model_copy") and judge and str(getattr(small, "consolidation_model", "") or "").strip():
        small = small.model_copy(update={"consolidation_model": ""})
    return small


def light_model(settings, light) -> tuple[str | None, str]:
    """``(model, "")`` the light write may go out on, or ``(None, why)``: ``no_lighter_model`` (the light tier is the
    main model), ``light_other_key`` (on a key, a light model billed to another key than the main model's) or
    ``light_unpriced`` (on a key, a light model with no known price: what it spends could not be told)."""
    from api.services import engine_roles, engine_select, sleep_spend, telemetry

    main, model = model_of(settings, "merge"), model_of(light, STAGE)
    if not model or model == main:
        return None, "no_lighter_model"
    if engine_select.engine_label(settings) == "litellm":
        if not engine_roles.same_source(main, model):
            return None, "light_other_key"
        if telemetry.connection_for_model(model)[1] == "usage":
            try:
                priced = sleep_spend._cost(model, 1, 1) is not None
            except Exception:  # noqa: BLE001 - a table that cannot be read is no price
                priced = False
            if not priced:
                return None, "light_unpriced"
    return model, ""


def model_of(settings, stage: str) -> str:
    """The model a write under ``stage`` goes out on, as the provider door picks it (a role's own model first)."""
    from api.services import agent_engine, cli_engines, codex_engine, engine_roles
    from api.services.engine_select import CLI_MODES

    chosen = engine_roles.model_for(settings, stage)
    if chosen:
        return chosen
    mode = str(getattr(settings, "llm_mode", "byok") or "byok").strip().lower()
    if mode == "agent":
        return agent_engine.model_for_stage(settings, stage)
    if mode == "codex":
        return codex_engine.model_for_stage(settings, stage)
    if mode in CLI_MODES:
        return cli_engines.model_for_stage(settings, stage)
    return str(getattr(settings, "effective_consolidation_model", "") or "").strip()


# ----------------------------------------------------------------------------------------------------------- the check

def _lines(text: str) -> set[str]:
    from api.services import entity_body

    out = set()
    for title, content in entity_body.parse_sections(text or "").items():
        if title in ("Summary", "Article", ""):
            continue   # prose, rewritten freely: its links and length are checked, not its sentences
        out.update(entity_body._normalize_fact(line) for line in entity_body._bullet_lines(content))
    return out - {""}


def check(before: str, after: str | None) -> dict:
    """A rewrite against the page before it, as counts: ``links_lost`` (``[[page]]`` links), ``urls_lost`` (addresses),
    ``lines_lost`` (listed lines of the record: facts, dated lines, links, questions), ``share`` (its length over the
    page's) and ``ok``, with ``why`` naming each thing that failed. ``after`` None is a write that gave no usable page."""
    if not after:
        return {"ok": False, "why": ["invalid"]}
    before = before or ""
    links_lost = len({m.lower() for m in _LINK.findall(before)} - {m.lower() for m in _LINK.findall(after)})
    urls_lost = len(set(_URL.findall(before)) - set(_URL.findall(after)))
    lines_lost = len(_lines(before) - _lines(after))
    share = round(len(after) / len(before), 2) if before else None
    why = [name for name, n in (("links_lost", links_lost), ("urls_lost", urls_lost), ("lines_lost", lines_lost)) if n]
    if share is not None and len(before) >= MIN_SHARE_FROM and share < MIN_SHARE:
        why.append("cut_short")
    return {"ok": not why, "why": why, "links_lost": links_lost, "urls_lost": urls_lost, "lines_lost": lines_lost,
            "share": share, "chars": len(after)}


def agreement(main: str | None, light: str | None) -> float | None:
    """How much of what the person's model wrote the light one also says, as the share of its content words: a number
    to read the rows by, never a verdict. ``None`` when either wrote nothing."""
    from api.services import fact_policy

    if not main or not light:
        return None
    a, b = fact_policy._profile(main)[0], fact_policy._profile(light)[0]
    return round(len(a & b) / len(a), 2) if a else None


# ------------------------------------------------------------------------------------------------------ arming a night

def _dir(memory_path, *, create: bool) -> Path:
    from api.services import sleep_local

    return sleep_local.bank_dir(Path(memory_path), create=create)


def arm(memory_path, nights: int = 1) -> dict:
    """Arm the shadow for the next ``nights`` runs of this bank (1 to ``MAX_NIGHTS``). Each run that writes a page takes
    one; when none is left the shadow is off again by itself."""
    from api.services import sleep_local

    nights = max(1, min(MAX_NIGHTS, int(nights)))
    state = {"nights": nights, "runs": [], "armed_at": datetime.now(timezone.utc).isoformat()}
    sleep_local.write_json(_dir(memory_path, create=True) / ARM_FILE, state)
    return state


def disarm(memory_path) -> bool:
    try:
        (_dir(memory_path, create=False) / ARM_FILE).unlink()
        return True
    except OSError:
        return False


def armed(memory_path) -> dict | None:
    from api.services import sleep_local

    state = sleep_local.read_json(_dir(memory_path, create=False) / ARM_FILE)
    return state if isinstance(state, dict) and isinstance(state.get("runs"), list) else None


def _takes(memory_path, run_id: str) -> bool:
    """Does the run ``run_id`` shadow? Yes when it already took a night, or one is left (it takes it)."""
    from api.services import sleep_local

    with _LOCK:
        state = armed(memory_path)
        if state is None:
            return False
        runs = [str(r) for r in state["runs"]]
        if run_id in runs:
            return True
        try:
            left = int(state.get("nights") or 0) - len(runs)
        except (TypeError, ValueError):
            return False
        if left <= 0:
            return False
        state["runs"] = [*runs, run_id]
        sleep_local.write_json(_dir(memory_path, create=True) / ARM_FILE, state)
        return True


def rows(memory_path) -> list[dict]:
    """Every row recorded for this bank, oldest first; a line that cannot be read is left out."""
    out = []
    try:
        text = (_dir(memory_path, create=False) / LOG_FILE).read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def _append(memory_path, row: dict) -> None:
    path = _dir(memory_path, create=True) / LOG_FILE
    with _LOCK:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")


# ---------------------------------------------------------------------------------------------------------- the shadow

def memory_path_key(memory_path) -> str:
    from api.services import sleep_local

    return sleep_local.bank_key(Path(memory_path)) if memory_path is not None else ""


def _calls_made(memory_path, run_id: str) -> int:
    """The light calls this run already made, from its own rows: every earlier batch appended its rows before this one
    started, and a restart mid-run (a Continue) keeps the count."""
    return sum(1 for row in rows(memory_path) if row.get("run") == run_id and "light" in row)


def _run_id() -> str | None:
    from api.services import agent_engine, sleep_drain

    cycle_id = agent_engine.cycle_id_from_scope(agent_engine.current_scope())
    return sleep_drain.drain_id_for(cycle_id) or cycle_id or None


class _RunPages:
    """What one Stage 3 batch knows to tier its pages: the light engine copy and its model, the owner's page and the
    pages a conversation reached in the run so far (shared by the run's batches, ``_TOUCHED``)."""

    def __init__(self, settings, existing_by_id: dict, *, run_id: str, owner_id: str | None):
        self.settings = settings
        self.light = light_settings(settings)
        self.existing = existing_by_id
        self.run_id = run_id
        self.owner_id = owner_id
        self.memory_path = getattr(settings, "memory_path", None)
        self.main_model = model_of(settings, "merge")
        self.light_model, self.why_not = light_model(settings, self.light)
        key = f"{memory_path_key(self.memory_path)}|{run_id}"
        with _LOCK:
            if key not in _TOUCHED:
                while len(_TOUCHED) >= MAX_RUNS_REMEMBERED:
                    del _TOUCHED[next(iter(_TOUCHED))]
                _TOUCHED[key] = set()
            self.touched = _TOUCHED[key]
        self.later: set[str] = set()

    def _page(self, job: dict) -> tuple[dict, dict, str]:
        change = job["change"]
        page = self.existing.get(change["id"]) or {}
        return change, page.get("frontmatter") or {}, page.get("body") or job.get("existing_body") or ""

    def note(self, changes, sources_of) -> None:
        """Before the batch's pages are written: every page a change of this batch reaches from anything but a save is
        the person's model's for the rest of the run, whether or not this batch rewrites it."""
        try:
            for change in changes:
                if sources_are_saves(sources_of(change), self.memory_path) != "saves_only":
                    with _LOCK:
                        self.later.add(change["id"])
        except Exception as exc:  # noqa: BLE001
            logger.info(f"Writer tier: the batch's pages were not noted ({type(exc).__name__})")

    def tier_of(self, job: dict, sources: list[str]) -> tuple[str, str]:
        change, fm, body = self._page(job)
        with _LOCK:
            touched = self.touched | self.later   # this batch's own conversations count too
        return tier(entity_id=change["id"], entity_type=str(job.get("entity_type") or ""), frontmatter=fm, body=body,
                    sources=sources, memory_path=self.memory_path, owner_id=self.owner_id, touched=touched)

    def close(self) -> None:
        """After the batch's pages: what this batch's conversations touched counts from the next batch on."""
        with _LOCK:
            self.touched.update(self.later)


class Live(_RunPages):
    """The Writer's light tier, on (ruling 85a, owner 2026-12-01): a page :func:`tier` makes light is written on the
    engine's light model, in the run's own scope and spending line, composed as Stage 5 would and checked
    (:func:`check`); an answer that is not a page, fails the check or meets an error is written again on the main model,
    and that write is the page's. Every other page is the main model's, as before. What a batch did is counted onto
    its run's record (``sleep_runs.note_writer``): ids nowhere, counts only."""

    def __init__(self, settings, existing_by_id: dict, *, run_id: str, owner_id: str | None):
        super().__init__(settings, existing_by_id, run_id=run_id, owner_id=owner_id)
        self.counts = {"light": 0, "main": 0, "redone": 0, "redone_why": {}}

    @classmethod
    def start(cls, settings, existing_by_id: dict, existing: list | None = None) -> "Live | None":
        """The batch's light tier, or ``None`` (every page the main model's): switched off, or no lighter model the
        engine may use (:func:`light_model`). Anything that cannot be read is ``None`` too: the main model is the safe
        side."""
        try:
            if not bool(getattr(settings, "sleep_writer_light_tier", True)):
                return None
            from api.services import owner_identity

            memory_path = getattr(settings, "memory_path", None)
            if memory_path is None:
                return None
            run_id = _run_id() or f"cycle-{os.getpid()}-{id(existing_by_id)}"
            owner_id = owner_identity.owner_page_id(existing or list(existing_by_id.values()), Path(memory_path), settings)
            live = cls(settings, existing_by_id, run_id=run_id, owner_id=owner_id)
            if live.light_model is None:
                logger.info(f"Writer tier: every page on the main model ({live.why_not})")
                return None
            return live
        except Exception as exc:  # noqa: BLE001
            logger.info(f"Writer tier: not started ({type(exc).__name__}); every page on the main model")
            return None

    def _count(self, key: str, why: str | None = None) -> None:
        with _LOCK:
            self.counts[key] += 1
            if why:
                self.counts["redone_why"][why] = self.counts["redone_why"].get(why, 0) + 1

    async def write(self, job: dict, *, sources: list[str], write_main, write_light, compose):
        """One page's write: ``write_main()`` and ``write_light(light_settings)`` make the call, ``compose(result)`` is
        the body Stage 5 would write from a result. A page with no rewrite is left to ``write_main`` uncounted."""
        if job.get("no_rewrite"):
            return await write_main()
        try:
            which, _reason = self.tier_of(job, sources)
        except Exception:  # noqa: BLE001 - a page that cannot be tiered is the main model's
            which = MAIN
        if which != LIGHT:
            self._count("main")
            return await write_main()
        from api.services.claims import strip_claims_block

        _change, _fm, body = self._page(job)
        why = None
        try:
            light = await write_light(self.light)
            if light is None:
                why = "invalid"
            elif not check(strip_claims_block(body or ""), compose(light))["ok"]:
                why = "check"
        except Exception as exc:  # noqa: BLE001 - the main model writes the page; a real limit stops it there too
            logger.info(f"Writer tier: the light write failed ({type(exc).__name__}); the main model writes it")
            why = "error"
        if why:
            self._count("redone", why)
            return await write_main()
        self._count("light")
        return light

    def close(self) -> None:
        super().close()
        with _LOCK:
            counts = {**self.counts, "redone_why": dict(self.counts["redone_why"])}
        if not (counts["light"] or counts["main"] or counts["redone"]):
            return
        try:
            from api.services import sleep_runs

            sleep_runs.note_writer(Path(self.memory_path), self.run_id, counts)
        except Exception as exc:  # noqa: BLE001 - the record never fails a run
            logger.info(f"Writer tier: the run's counts were not recorded ({type(exc).__name__})")


class Shadow(_RunPages):
    """One Stage 3's shadow: built before the pages are written, asked once per page after its real write."""

    def __init__(self, settings, existing_by_id: dict, *, run_id: str, owner_id: str | None):
        super().__init__(settings, existing_by_id, run_id=run_id, owner_id=owner_id)
        self.calls = _calls_made(self.memory_path, run_id)   # a night's cap spans its batches (each a Shadow)

    @classmethod
    def start(cls, settings, existing_by_id: dict, existing: list | None = None) -> "Shadow | None":
        """The run's shadow, or ``None``: not armed, no run to count a night against, or anything that cannot be read
        (the shadow never costs the run its write)."""
        try:
            memory_path = getattr(settings, "memory_path", None)
            if memory_path is None or armed(memory_path) is None:
                return None
            run_id = _run_id()
            if not run_id or not _takes(memory_path, run_id):
                return None
            from api.services import owner_identity

            owner_id = owner_identity.owner_page_id(existing or list(existing_by_id.values()), Path(memory_path), settings)
            return cls(settings, existing_by_id, run_id=run_id, owner_id=owner_id)
        except Exception as exc:  # noqa: BLE001
            logger.info(f"Writer shadow: not started ({type(exc).__name__})")
            return None

    async def compare(self, job: dict, written, *, sources: list[str], write_light, compose) -> None:
        """Record one page. ``written`` is the run's own result (already decided, untouched here); ``write_light`` makes
        the same write on the light engine copy; ``compose(result)`` is the page body Stage 5 would write from a result."""
        try:
            change, _fm, body = self._page(job)
            which, reason = self.tier_of(job, sources)
            kind = "article" if job.get("article") else "synthesis"
            row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "run": self.run_id,
                   "page": change["id"], "type": str(job.get("entity_type") or ""),
                   "action": str(change.get("action") or ""), "kind": kind, "tier": which, "reason": reason,
                   "sources": len(sources), "main_model": self.main_model}
            if which == LIGHT and self.light_model is None:
                row["light_skipped"] = self.why_not
                which = "skip"
            elif which == LIGHT:
                with _LOCK:
                    over = self.calls >= MAX_CALLS
                    self.calls += 0 if over else 1
                if over:
                    row["light_skipped"] = "max_calls"
                    which = "skip"
            if which == LIGHT and written is not None:
                from api.services.claims import strip_claims_block

                before = strip_claims_block(body or "")
                main_body = compose(written)
                row["main"] = {**check(before, main_body), **_article_counts(written)}
                row["light_model"] = self.light_model
                from api.services import agent_engine

                try:
                    # Its own scope: a throttle here trips nothing the run reads, its cost reaches no run's line.
                    with agent_engine.use_scope(f"{SCOPE_PREFIX}{self.run_id}"):
                        light = await asyncio.wait_for(write_light(self.light), CALL_TIMEOUT_S)
                except Exception as exc:  # noqa: BLE001 - the name of what stopped it, never its message
                    row["light"] = {"ok": False, "why": ["error"], "error": type(exc).__name__}
                else:
                    light_body = compose(light) if light is not None else None
                    row["light"] = {**check(before, light_body), **_article_counts(light)}
                    row["agree"] = agreement(_prose(main_body), _prose(light_body))
            elif which == LIGHT:
                row["main"] = {"ok": False, "why": ["invalid"]}   # the run's own write gave nothing: nothing to compare
            _append(self.memory_path, row)
        except Exception as exc:  # noqa: BLE001 - a shadow never costs the run anything
            logger.info(f"Writer shadow: a page was not recorded ({type(exc).__name__})")


def _article_counts(result) -> dict:
    """What the article writer's own rails did to an answer, as counts (``entity_article.payload``); nothing for a
    synthesis, which answers with a body."""
    if not isinstance(result, dict):
        return {}
    dropped = result.get("dropped") if isinstance(result.get("dropped"), dict) else {}
    return {"paragraphs": len(result.get("records") or []), "kept_as_facts": len(result.get("retain") or []),
            "dropped": {str(k): int(v) for k, v in dropped.items() if isinstance(v, int)}}


def _prose(body: str | None) -> str | None:
    from api.services import entity_body

    if not body:
        return None
    sections = entity_body.parse_sections(body)
    return "\n\n".join(p for p in (sections.get(""), sections.get("Summary"), sections.get("Article")) if p) or None
