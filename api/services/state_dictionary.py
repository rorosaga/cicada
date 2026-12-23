"""``<bank>/_state.md`` — the live state dictionary (G53).

MHS's state-dictionary idea, ported: one small, documented, *live* object a
fresh agent reads at session start. Cicada's version is a **cursor into the
graph** — ids, names, one-liners already on entity pages, counts and enums —
never a copy of it (G53: "not a cache of entity pages"). Everything here is
derived from frontmatter the bank already holds, so regeneration is zero-LLM
and cheap enough to run on every Sleep tail and lazily on every read.

Three rails, each from a review that cost something:

* **Deterministic and debounced (R1).** ``inputs_version`` digests the
  ``sync_service`` components the file is built from; ``refresh`` skips a
  rebuild when nothing changed, and a forced rebuild writes only when the
  rendering differs with ``generated_at`` masked. An idle night therefore
  makes no commit, and two runs on a still bank are byte-identical.
* **No probes of the person's folders.** A project's repo block is the last
  observation the APP made (``repo_observations``: it runs git when a card
  opens and posts the outputs) — never a ``git`` the backend runs in a
  declared path, which under launchd made macOS name "python3.12".
  ``repos_probed_at`` is the OLDEST rendered observation's time and an
  observation past ``repo_observations.STALE_AFTER`` renders ``state:
  stale``; no timestamp sits inside a block, so a newer look at the same
  branch changes nothing that is compared (R1). ``sleep.last_at`` is one
  ``git log`` in the bank with a timeout, ``check=False``, never raising.
* **Never persisted: ``resumable`` (G48) or anything not already on a page.**
  Conversations carry id/harness/title/last_seen/episode_count; the API adds
  ``resumable`` per request. No transcript content, no claim text, no secret
  (engine *model names* and connection *ids* only). One amendment (G141
  §10.3, R-PJB18): a project row's ``now.text`` is one clipped happening
  sentence, and ``verbatim`` marks the person's own words so a remote primer
  can withhold them without ``sources``.

The file is a projection, never a source of truth: a reader that finds it
stale (``generated_at``) must still work, and every field has a live twin
(``/status``, ``/inbox``, ``/conversations/recent``, ``cicada_repo_context``).

This module is the ONLY writer of ``_state.md`` (R1: two schedulers of
regeneration — Sleep's tail and the lazy read path — one writer), and
``refresh_and_commit`` is the ONLY committer: every regeneration that
touched the file lands in its own ``State snapshot`` commit authored
``cicada`` before it returns. Final review (2026-09-03) reproduced why a
write left dirty is not harmless: ``git_service.commit_changes`` is
``git add -A`` and is what an inbox resolution, ``POST /capture/telegram``,
the notes sync, ``PATCH /entities/{id}/repos`` and ``POST /sources/poll-feeds``
all commit through, so a projection dirtied by ``GET /state`` was swept into
the NEXT user write — an ``Inbox resolution`` commit under
``Cicada-Author: user`` carrying 13 lines of ``_state.md`` — far more often
than Sleep's tail ever got to claim it. That is the G85-class smear R2/R3
exist to prevent, on the read path. The MCP server only ever reads the file
(R4), so an agent connecting never dirties the bank with a projection.

``sleep.next_at`` is deliberately NOT in the file: with a schedule enabled it
advances every day, so a forced tail rebuild on an otherwise idle bank would
write and commit a ``State snapshot`` every night — the exact R1 promise
("an idle night makes no commit") broken under the live configuration. It is
added per request by ``GET /state`` (local clock, like ``/status``), the
same way ``resumable`` is (R5).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import subprocess
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

from loguru import logger

from api.services import agent_name, bank_index, episode_scrub, inbox_service, markdown_parser, sensitive_flags, session_stats, sync_service
from api.services.claims import strip_claims_block
from api.services.fresh_flight import FreshFlight
from api.services.hub_builder import _one_line_summary
from api.services.skill_tag import is_agent_skill

STATE_FILENAME = "_state.md"
# 2: G140 Q-R13 — `standing`, `focus` and `owner_one_liner`; `preferences`
# re-ranked by confidence alone. A v1 file still renders (the handshake
# reads every new key with `.get`).
# 3: G141 §10.3 — each project row gains `next` (and `now` once PJ-3 writes
# happenings); both absolute, neither today-dependent.
# 4: G150 — a project row carries backlog_open (items open or doing) when it
# has any; a bank with no backlog renders as v3 did apart from this number.
SCHEMA_VERSION = 5   # 5: ruling 56 — `projects_started`, how many leading project rows the person started
# R10: the handshake primer that embeds this file is budgeted at ~1,800
# tokens; 6 KiB of cursor leaves room for the contract text around it.
MAX_BYTES = 6 * 1024
TITLE_LIMIT = 60
ONE_LINER_LIMIT = 120
GIT_TIMEOUT_S = 2.0
# The sync components the file is a function of. `bank` is included so a
# bank switch can never serve another bank's cursor from a stale digest.
# `git_head` is deliberately NOT: this file's own `State snapshot` commit
# moves HEAD, so a digest over it would invalidate itself every cycle and
# commit forever (R1). `sleep.last_at` only changes with a `Sleep cycle`
# commit, which never lands without an entity/episode/inbox change.
# `backlog` (G150): a new item or a move re-renders a project's count.
INPUT_COMPONENTS = ("entities", "inbox", "episodes", "bank", "backlog")
# G121 in one sentence — the handshake carries this verbatim (single source).
WORLD_FACTS_NOTE = (
    "Personal facts (what the person said, did or decided) are authoritative; "
    "world facts on a page are a dated cache: verify before acting on them."
)
_ARCHIVED = {"archived", "dropped"}
_DEFAULTS = {"state_projects": 7, "state_people": 7, "state_preferences": 5, "state_conversations": 5,
             "state_standing": 5, "state_focus": 5}
# G140 Q-R13 (R3 P5) — the now-view split by the decay classes (G66) every
# page already carries: STANDING is what changes rarely, CURRENT what is in
# motion. Supermemory's static/dynamic profile and its [Summary]/[Recent]
# labels are the same idea; Cicada needs no classifier and no prose.
STANDING_CLASSES = frozenset({"durable", "evergreen"})
CURRENT_CLASSES = frozenset({"active", "volatile"})
FOCUS_WINDOW_DAYS = 14
# Types with a row of their own (projects, people), artifacts (a bookmark is
# evergreen and would flood "standing"), paths and the retired deadline type.
_OWN_ROW_TYPES = frozenset({"project", "person", "media", "directory", "deadline"})
# A tag convention, not a producer: a skill page tagged with one of these is a
# working agreement ("ask before acting", "short replies") and sorts first in
# "How to work with me". Stage 4 writes `tags: []` today, so the row never
# depends on it (Instinct's "autonomy calibration", R3 P5).
WORKING_TAGS = frozenset({"autonomy", "communication-style", "working-style"})
# W6 (review of #459): a stale skill leaves "How to work with me", but the row never
# drops below this many — the least stale stay, marked, so the row cannot empty.
PREFERENCE_FLOOR = 3
STALE_MARK = "(may be out of date)"

RepoResolver = Callable[..., dict]


def state_path(memory_path: Path) -> Path:
    return Path(memory_path) / STATE_FILENAME


def inputs_version(memory_path: Path) -> str:
    comps = sync_service.components(Path(memory_path))
    parts = {k: comps.get(k, "") for k in INPUT_COMPONENTS}
    # G140: the schema is an input — an upgraded backend rebuilds a v1 file
    # once instead of serving it until something else changes.
    parts["schema"] = SCHEMA_VERSION
    return hashlib.sha1(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


def read_state(memory_path: Path) -> dict | None:
    """Parsed frontmatter plus ``body``; ``None`` when absent or unparseable."""
    path = state_path(memory_path)
    if not path.exists():
        return None
    try:
        parsed = markdown_parser.parse(path)
    except Exception as exc:
        logger.warning(f"_state.md unreadable: {type(exc).__name__}: {exc}")
        return None
    if parsed.frontmatter.get("type") != "state":
        return None
    out = dict(parsed.frontmatter)
    out["body"] = parsed.body
    return out


# --- ranking ----------------------------------------------------------------


def _days_since(value: Any, today: date) -> float:
    try:
        d = date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return 365.0
    return max(0.0, float((today - d).days))


def _score(fm: dict, today: date) -> float:
    """R6: ``confidence × 1/(1 + days_since_last_referenced/30)`` — a stale
    high-confidence page ranks below a fresh middling one; ties break on id
    in ``_ranked`` so two runs on a still bank order identically."""
    try:
        confidence = float(fm.get("confidence", 0.5) or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0
    return confidence / (1.0 + _days_since(fm.get("last_referenced"), today) / 30.0)


def _ranked(memory_path: Path, etype: str, today: date, n: int) -> list[bank_index.IndexedFile]:
    """Top-``n`` live pages of one type from the frontmatter cache — bodies
    are parsed only for the rows that survive (never the whole bank)."""
    rows = []
    for f in bank_index.files(memory_path, "entities"):
        fm = f.frontmatter
        if str(fm.get("type", "") or "") != etype:
            continue
        if str(fm.get("status", "active") or "active").lower() in _ARCHIVED:
            continue
        rows.append((-_score(fm, today), f.stem, f))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [r[2] for r in rows[: max(0, n)]]


def _name(f: bank_index.IndexedFile) -> str:
    return str(f.frontmatter.get("name") or f.stem.replace("-", " ").title())


def _one_liner(f: bank_index.IndexedFile) -> str:
    """First sentence of ``## Summary`` with the claims fence stripped FIRST
    (``claims.strip_claims_block``): ``parse_sections`` runs a section to EOF,
    so on a page whose fence follows the summary the fence sits inside it —
    the "never claim text" rail must not rest on a first-sentence split."""
    try:
        return _one_line_summary(strip_claims_block(f.body()), limit=ONE_LINER_LIMIT)
    except Exception:
        return ""


def _class_of(fm: dict) -> str:
    from api.services import decay_policy

    cls, _ = decay_policy.resolve(fm)
    return str(getattr(cls, "value", cls))


def _confidence(fm: dict) -> float:
    try:
        return float(fm.get("confidence", 0.5) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _live(fm: dict) -> bool:
    return str(fm.get("status", "active") or "active").lower() not in _ARCHIVED


def _row(f: bank_index.IndexedFile) -> dict:
    return {"id": f.stem, "name": _name(f), "one_liner": _one_liner(f)}


def _preferences(memory_path: Path, n: int) -> list[dict]:
    """How to work with me (Q-R13): `skill` pages whose class is standing,
    ranked by confidence ALONE — the old `/(1 + days/30)` term let a standing
    preference fall out after a quiet month (R3 P5). Working-agreement tags
    sort first; ties break on id so two runs agree (R1).

    W6 (2026-10-23): a skill whose summary rests on a belief that has since
    closed is left out (``skill_staleness``) — the next one takes its place —
    but never below ``PREFERENCE_FLOOR`` rows: the least stale (fewest closed
    beliefs) fill up to it, each marked so an agent reads it with care."""
    from api.services import skill_staleness

    files = {f.stem: f for f in bank_index.files(memory_path, "entities")}
    pages: dict[str, tuple[list[str], str] | None] = {}
    parsed: dict = {}
    ends = skill_staleness.endable(memory_path)

    def page(page_id: str) -> tuple[list[str], str] | None:
        if page_id not in pages:
            f = files.get(page_id)
            if f is None:
                pages[page_id] = None
            else:
                aliases = f.frontmatter.get("aliases")
                spellings = [_name(f), *(aliases if isinstance(aliases, list) else [])]
                try:
                    pages[page_id] = ([str(x) for x in spellings if x], f.body())
                except Exception:  # noqa: BLE001 - an unreadable page cites nothing
                    pages[page_id] = None
        return pages[page_id]

    rows = []
    for f in files.values():
        fm = f.frontmatter
        if str(fm.get("type") or "") != "skill" or not _live(fm) or _class_of(fm) not in STANDING_CLASSES:
            continue
        if is_agent_skill(fm):
            continue  # an installed tool the person chose, not a working agreement (skill_tag)
        raw_tags = fm.get("tags")
        tags = {str(t).strip().lower() for t in raw_tags} if isinstance(raw_tags, list) else set()
        rows.append((0 if tags & WORKING_TAGS else 1, -_confidence(fm), f.stem, f))
    rows.sort(key=lambda r: r[:3])
    # Ruling 43 (2026-10-29), G274 (2026-12-11): what agents noted about working with the person, after the skills tagged
    # as working agreements: a note Sleep has not read yet that belongs to no project. The rules it has read are not in
    # this file: the primer reads them from their own store (``handshake.with_rules``), since this one is committed and a
    # rule of several notes would outlive the deletion of one. An untagged Stage-4 skill says what the person does, not how to work with them, so it only fills
    # a row when there are none of these.
    from api.services import working_rules

    notes = _agent_note_rows(memory_path, min(AGENT_NOTE_PREFERENCES, max(0, n)))
    if notes or working_rules.rules(memory_path):
        rows = [r for r in rows if r[0] == 0]
    budget = max(0, n) - len(notes)
    kept, stale = [], []
    for r in rows:
        if len(kept) >= budget:
            break
        body = page(r[2])
        closed = (
            skill_staleness.closed_since(r[3].frontmatter_with_provenance(), body[1], page, ends, parsed)
            if body else []
        )
        if closed:
            stale.append((len(closed), len(stale), r[3]))
            continue
        kept.append((r[0], _row(r[3])))
    floor = min(budget, PREFERENCE_FLOOR)
    for _count, _order, f in sorted(stale, key=lambda s: s[:2])[: max(0, floor - len(kept))]:
        row = _row(f)
        row["one_liner"] = f"{row['one_liner']} {STALE_MARK}"
        kept.append((1, row))
    # `_fit` trims this list from its end under the file's byte cap, so the order is also what survives.
    return [row for tag, row in kept if tag == 0] + notes + [row for tag, row in kept if tag != 0]


#: The most rows of "How to work with me" notes Sleep has not read may take.
AGENT_NOTE_PREFERENCES = 2
#: How an agent note's row is marked wherever it is shown: the agent's words, never the person's, and by name (ruling
#: 106): "Claude Code's note", "an unknown agent's note" when the episode names no harness.
def agent_note_mark(row: dict) -> str:
    from api.services import agent_name

    return f"{agent_name.possessive(row.get('agent') or agent_name.UNKNOWN)} note"


def _agent_note_rows(memory_path: Path, n: int) -> list[dict]:
    """At most ``n`` of an agent's own memory notes (``agent_memory_notes``; ruling 43) that may hold a rule and that
    Sleep has not read yet, newest first, as "How to work with me" rows marked :func:`agent_note_mark` — an agent's
    summary, still its words (``evidence_kind: assistant``), never the person's. Only one written in the person's home
    folder: a note of a project is never shown to another's session on a guess (G274). Once Sleep has read it, it is in
    the rules or in no row (``working_rules``). A deleted note (tombstoned) never rides. The row is a cursor: the note's
    episode id and its own one-line description, never its body."""
    from api.services import working_rules

    if n <= 0:
        return []
    rows, read = [], None
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter or {}
        if not working_rules._is_note(fm) or not working_rules.everywhere_folder(fm["agent_memory"].get("project")):
            continue
        read = working_rules.read_ids(memory_path) if read is None else read
        if str(fm.get("id") or f.stem) in read:
            continue
        memo = fm["agent_memory"]
        # Scrubbed at read too (review of #560): a bank written before the stager scrubbed extras holds them raw, and
        # this row reaches every primer and `_state.md`.
        title = episode_scrub.scrub(str(fm.get("title") or "").removeprefix("Agent memory: ").strip())[0]
        line = " ".join(episode_scrub.scrub(str(memo.get("description") or "") or title)[0].split())
        if not line:
            continue
        if len(line) > ONE_LINER_LIMIT:
            line = line[: ONE_LINER_LIMIT - 1].rsplit(" ", 1)[0] + "…"
        rows.append((str(fm.get("timestamp") or ""), f.stem,
                     {"id": str(fm.get("id") or f.stem), "name": title or f.stem, "one_liner": line,
                      "agent_note": True, "agent": agent_name.name(fm.get("harness"))}))
    rows.sort(key=lambda r: r[:2], reverse=True)
    return [r[2] for r in rows[:n]]


def _standing(memory_path: Path, n: int) -> list[dict]:
    """What lasts (Q-R13): non-skill pages outside the own-row types whose
    class is durable or evergreen, by confidence."""
    rows = []
    for f in bank_index.files(memory_path, "entities"):
        fm = f.frontmatter
        etype = str(fm.get("type") or "")
        if etype in _OWN_ROW_TYPES or etype == "skill" or not _live(fm):
            continue
        if _class_of(fm) in STANDING_CLASSES:
            rows.append((-_confidence(fm), f.stem, f))
    rows.sort(key=lambda r: r[:2])
    return [_row(r[2]) for r in rows[: max(0, n)]]


def _focus(memory_path: Path, today: date, n: int) -> list[dict]:
    """What is in motion (Q-R13): pages outside the own-row types whose class
    is active or volatile and that were referenced in the last
    ``FOCUS_WINDOW_DAYS``; most recent first, volatile before active.

    The window is a date, disclosed rather than hidden: the night a page
    leaves it, Sleep's forced rebuild writes one ``State snapshot`` — a real
    change to the cursor, like the recency ranking's. Nothing here writes a
    clock into the file, so an idle night still commits nothing (R1)."""
    rows = []
    for f in bank_index.files(memory_path, "entities"):
        fm = f.frontmatter
        if str(fm.get("type") or "") in _OWN_ROW_TYPES or not _live(fm):
            continue
        cls = _class_of(fm)
        days = _days_since(fm.get("last_referenced"), today)
        if cls in CURRENT_CLASSES and days <= FOCUS_WINDOW_DAYS:
            rows.append((days, 0 if cls == "volatile" else 1, -_confidence(fm), f.stem, f))
    rows.sort(key=lambda r: r[:4])
    return [{**_row(r[4]), "last_referenced": str(r[4].frontmatter.get("last_referenced") or "")[:10] or None}
            for r in rows[: max(0, n)]]


def _owner(memory_path: Path, settings) -> tuple[str | None, str]:
    """The person's own page and its one-liner (Q-R13) — through
    ``owner_identity.resolve_observer``, the one resolver every writer has
    used since G117. The builder used to read only the env override, so a
    bank onboarded in the app never showed its owner here. Only a page that
    exists; never a name in code (the portability rail)."""
    from api.services import owner_identity

    try:
        owner = str(owner_identity.resolve_observer(memory_path, settings) or "").strip()
    except Exception:  # noqa: BLE001 — a cursor row is never worth a failed build
        return None, ""
    for f in bank_index.files(memory_path, "entities") if owner else []:
        if f.stem == owner:
            return owner, _one_liner(f)
    return None, ""


# --- blocks -----------------------------------------------------------------


def _unavailable(path: str, state: str = "unavailable") -> dict:
    return {"path": path, "branch": None, "dirty": None, "ahead_behind": None, "state": state}


def _repo_blocks(declared: list, *, resolver: RepoResolver, now: datetime) -> tuple[list[dict], list[datetime]]:
    """One block per declared repo from the resolver (the app's last
    observation by default), plus each rendered observation's time.

    An ``ok`` observation older than ``repo_observations.STALE_AFTER`` keeps
    its branch but reads ``state: stale``. The times travel beside the blocks,
    never inside them: ``repos_probed_at`` is masked when ``refresh`` compares
    content, a block is not (R1).
    """
    from api.services.repo_observations import STALE_AFTER

    out: list[dict] = []
    seen: list[datetime] = []
    for decl in declared or []:
        if not isinstance(decl, dict) or not decl.get("path"):
            continue
        path = str(decl["path"])
        try:
            ctx = resolver(decl)
        except Exception as exc:  # a lookup must degrade one block, never the file
            logger.warning(f"repo lookup failed for a declared repo: {type(exc).__name__}")
            ctx = {"path": path, "status": "unavailable"}
        status = str(ctx.get("status") or "unavailable")
        observed_at = ctx.get("observed_at")
        if isinstance(observed_at, datetime):
            seen.append(observed_at)
        if status == "ok":
            ahead, behind = ctx.get("ahead"), ctx.get("behind")
            try:
                stale = isinstance(observed_at, datetime) and now - observed_at > STALE_AFTER
            except TypeError:  # a naive clock against an aware observation: say nothing rather than guess
                stale = False
            out.append({
                "path": path,
                "branch": ctx.get("current_branch"),
                "dirty": ctx.get("dirty_files"),
                "ahead_behind": None if ahead is None and behind is None else f"{ahead or 0}/{behind or 0}",
                "state": "stale" if stale else "ok",
            })
        else:
            out.append(_unavailable(path, status))
    return out, seen


def _engine_block(settings, connected_ids: list[str] | None) -> dict:
    """Configuration, never a probe (R7) — the registry's cached ids are the
    only 'live' part, and they are cache-only. Every read is ``getattr`` with
    a default so the hermetic ``SimpleNamespace`` settings the Sleep tests
    pass keep working."""
    from api.services import engine_select

    # The engine a Sleep you start would actually run (engine_select.expected_settings): the Settings picker's choice
    # and its model, Auto read against the cached connected set — never a leftover API model on an unresolved Auto.
    chosen, settings = engine_select.expected_settings(settings, _registry_for(settings), connected_ids)
    mode = str(getattr(settings, "llm_mode", None) or "byok").strip().lower()
    engine = engine_select.engine_label(settings) if settings is not None else "litellm"
    if engine in (engine_select.AUTO_LABEL, engine_select.NO_ENGINE_LABEL):
        model = None
    elif mode == "agent":
        model = getattr(settings, "agent_model", None)
    elif mode == "codex":
        # R-E17: "" = the plan's current default, which only a cycle's
        # pre-flight resolves — the cursor says so rather than guessing.
        model = getattr(settings, "codex_model", None) or None
    elif mode == "local":
        model = f"ollama/{getattr(settings, 'ollama_model', 'llama3.1')}"
    else:
        model = getattr(settings, "effective_consolidation_model", None) or getattr(settings, "litellm_model", None)
    return {"mode": chosen, "engine": engine, "model": model or None, "connected": list(connected_ids or [])}


def _registry_for(settings):
    """The connections registry for a real ``Settings`` (prefs are a file read, statuses a cache), ``None`` for a
    hermetic stand-in or when it cannot be built — the engine block then reads configuration alone."""
    if settings is None or not hasattr(settings, "model_fields_set"):
        return None
    try:
        from api.services.connections.registry import get_registry

        return get_registry(settings)
    except Exception:  # noqa: BLE001 — naming the engine never fails a projection
        return None


def engine_phrase(eng: dict | None) -> str:
    """The engine as the Now line and ``_state.md``'s body name it: the engine id a Sleep commit's ``Cicada-Engine``
    trailer carries and its model — or, for an Auto no cache has resolved, that a run decides it."""
    eng = eng or {}
    if eng.get("engine") == "auto":
        return "engine auto (decided when Sleep starts)"
    return f"engine {eng.get('engine')} ({eng.get('model') or 'unset'})"


def with_live_engine(state: dict | None, settings=None) -> dict | None:
    """``state`` with its engine read NOW: ``_state.md`` is rewritten only when the bank changes, so a choice made in
    Settings since would otherwise be named stale on every primer. Uses the connected set the file recorded (the
    writer's cache) — a read path never probes. ``None`` stays ``None``."""
    if state is None:
        return None
    try:
        if settings is None:
            from api.config import get_settings

            settings = get_settings()
        recorded = (state.get("engine") or {}).get("connected") or []
        return {**state, "engine": _engine_block(settings, list(recorded))}
    except Exception:  # noqa: BLE001 — the recorded engine is the fallback, never a failed primer
        return state


def _default_git_runner(memory_path: Path, args: list[str]) -> str | None:
    """One bounded, sync ``git`` call (R8): ``check=False``, a timeout, and
    ``None`` for every failure — a bank without git still gets a file."""
    try:
        proc = subprocess.run(["git", *args], cwd=str(memory_path), capture_output=True, text=True, encoding="utf-8",
                              timeout=GIT_TIMEOUT_S, check=False)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _sleep_block(memory_path: Path, git_runner) -> dict:
    """``last_at`` + ``queue_depth`` only. ``next_at`` is a clock, not a
    belief: it moves every day on a bank with a schedule, which would make
    an idle night's forced rebuild differ under ``_masked`` and commit (R1,
    final review). ``GET /state`` adds it per request from
    ``sleep_scheduler.next_run_at`` — on the LOCAL clock the schedule's
    hours are expressed in, where the old in-file value fed a UTC wall time
    and could name a time already past."""
    out = git_runner(memory_path, ["log", "-1", "--grep=^Sleep cycle", "--format=%aI"])
    last_at = (out or "").strip() or None
    from api.services import history_index

    queue = sum(1 for f in bank_index.files(memory_path, "episodes") if history_index.waits_for_model(f.frontmatter))
    return {"last_at": last_at, "queue_depth": queue}


def _inbox_block(memory_path: Path) -> dict:
    """Exactly what ``GET /inbox`` would show. ``inbox_service.load_inbox``
    hides deferred items AND (G98) items whose subject is archived/dropped/
    gone, so the cursor never advertises a question the app would not.
    ``load_inbox`` reads the wall clock for deferral; the ``inbox`` sync
    component folds today's date in whenever a deferral is pending
    (sync_service.py:145), so the digest and this count move together."""
    by_kind: Counter = Counter()
    for item in inbox_service.load_inbox(memory_path):
        if item.status != "pending":
            continue
        by_kind[str(getattr(item.kind, "value", item.kind) or "decay")] += 1
    return {"pending": sum(by_kind.values()), "by_kind": dict(sorted(by_kind.items()))}


def cached_connected_ids(settings) -> list[str]:
    """Connection ids from the registry's status cache — cache-only, never a
    vendor-CLI shell-out (R7). ``[]`` when the cache is cold or when
    ``settings`` is a hermetic stand-in the registry cannot take. Shared by
    Sleep's tail and ``GET /state`` so the two writers agree on content."""
    try:
        from api.services.connections.registry import get_registry

        return sorted(c.id for c in get_registry(settings).cached_statuses() if c.connected)
    except Exception:
        return []


def _conversations(memory_path: Path, n: int) -> list[dict]:
    """R5: ``resumable`` is computed per request by the API and never lands
    here — the injected ``transcript_exists`` is a constant so the aggregator
    never even stats a transcript path on the builder's behalf."""
    from api.services import inbox_tend

    # A calendar entry or a saved item is source-keyed like an import, but it is a record, not a conversation an agent
    # can pick up (benchmarks/newuser, 2026-10-22): read past them, newest first, up to `n`.
    rows = session_stats.aggregate_conversations(memory_path, limit=max(1, n) + RECORD_HEADROOM,
                                                 transcript_exists=lambda *_: False)
    rows = [r for r in rows if not inbox_tend.record_origin(r.get("origin"))][:max(1, n)]
    # G235: a capture's title is its first line, which may be the very line; this list rides every agent's primer.
    return [{"id": r["conversation_id"], "harness": r["harness"],
             "title": sensitive_flags.title_for_others(r["title"])[:TITLE_LIMIT],
             "last_seen": r["last_seen"], "episode_count": r["episode_count"]} for r in rows]


#: How many records (calendar entries, saved items) `_conversations` reads past to find `n` conversations.
RECORD_HEADROOM = 200


# --- build / render -----------------------------------------------------------


def _now() -> datetime:
    """The one clock ``build`` defaults to (aware UTC). A seam, so a test can
    run "the next night" against a still bank and assert nothing is written —
    the idle-night rail (R1) is only real if it holds across a date change."""
    return datetime.now(timezone.utc)


def _ranked_projects(memory_path: Path, today: date, n: int) -> list[tuple[bank_index.IndexedFile, bool]]:
    """``(page, started)``: the person's own projects first (ruling 45's list, the same rule), then recent project pages
    they never started, up to ``n`` together. Ruling 56 keeps those in the note on purpose: a bank whose person has
    started none (the owner's, 2026-11-04: 0 of 711) would otherwise tell every arriving agent nothing about what they
    work on. Each row says which it is, so the note never calls a page the person's project when it is not."""
    from api.services import project_ownership

    ranked = _ranked(memory_path, "project", today, 1 << 30)
    own = [f for f in ranked if project_ownership.listed(f.frontmatter, f.path)]
    mine = {f.stem for f in own}
    rest = [f for f in ranked if f.stem not in mine and not project_ownership.dismissed(f.frontmatter)]
    top = [f for f in own if project_ownership.finished_on(f.frontmatter) is None][:max(0, n)]   # ruling 119: theirs, not current
    return [(f, True) for f in top] + [(f, False) for f in rest[:max(0, n - len(top))]]


def _limit(settings, key: str) -> int:
    try:
        return int(getattr(settings, key, _DEFAULTS[key]) or _DEFAULTS[key])
    except (TypeError, ValueError):
        return _DEFAULTS[key]


def build(
    memory_path: Path,
    settings=None,
    *,
    today: date | None = None,
    now: datetime | None = None,
    repo_resolver: RepoResolver | None = None,
    git_runner=None,
    connected_ids: list[str] | None = None,
) -> tuple[dict, str]:
    """Render the state dictionary. Pure given its seams; never calls an LLM."""
    memory_path = Path(memory_path)
    now = now or _now()
    # The local calendar date of `now` — `date.today()` in production, and
    # the injected clock's date under test, so the two never disagree.
    today = today or now.astimezone().date()
    git_runner = git_runner or _default_git_runner
    if repo_resolver is None:
        # The app's last look, never git in a declared path (see the module docstring).
        from api.services import repo_observations

        repo_resolver = repo_observations.resolver(memory_path)
    observed: list[datetime] = []

    # Imported here, not at module load: the handshake imports this module on
    # every connect, and must never pull the project read model in with it.
    from api.services import project_timeline

    # G150 (R-B16): one frontmatter pass over `backlog/` (bank_index's cache),
    # never a body.
    from api.services import backlog as backlog_store

    try:
        open_backlog = backlog_store.open_counts(memory_path)
    except Exception as exc:  # noqa: BLE001 — a count is never worth a failed state file
        logger.warning(f"_state.md backlog counts skipped: {type(exc).__name__}")
        open_backlog = {}

    projects = []
    ranked_projects = _ranked_projects(memory_path, today, _limit(settings, "state_projects"))
    for f, _started in ranked_projects:
        row = {
            "id": f.stem, "name": _name(f), "one_liner": _one_liner(f),
            "confidence": round(float(f.frontmatter.get("confidence", 0.5) or 0.0), 2),
            "last_referenced": str(f.frontmatter.get("last_referenced") or "")[:10] or None,
        }
        row["repos"], seen = _repo_blocks(f.frontmatter.get("repos") or [], resolver=repo_resolver, now=now)
        observed.extend(seen)
        # G141 §10.3: the cursor's two project fields, absolute and read
        # without today, so an idle night still renders byte-identically (R1).
        try:
            now_row, next_row = project_timeline.now_next(memory_path, f.stem)
        except Exception as exc:  # noqa: BLE001 — a cursor field is never worth a failed state file
            logger.warning(f"_state.md project cursor skipped: {type(exc).__name__}")
            now_row = next_row = None
        if now_row:
            row["now"] = now_row
        if next_row:
            row["next"] = next_row
        if open_backlog.get(f.stem):
            row["backlog_open"] = open_backlog[f.stem]
        projects.append(row)
    people = [{"id": f.stem, "name": _name(f), "one_liner": _one_liner(f),
               "last_referenced": str(f.frontmatter.get("last_referenced") or "")[:10] or None}
              for f in _ranked(memory_path, "person", today, _limit(settings, "state_people"))]
    preferences = _preferences(memory_path, _limit(settings, "state_preferences"))

    fm: dict = {
        "type": "state",
        "schema_version": SCHEMA_VERSION,
        "generated_at": now.isoformat(),
        "inputs_version": inputs_version(memory_path),
        "bank": memory_path.name,
    }
    # Portability rail: the owner is an entity id from the one resolver (G117),
    # never a name in code, and only when that page exists in this bank.
    owner_id, owner_line = _owner(memory_path, settings)
    if owner_id:
        fm["owner_id"] = owner_id
        if owner_line:
            fm["owner_one_liner"] = owner_line
    fm.update({
        "engine": _engine_block(settings, connected_ids),
        "sleep": _sleep_block(memory_path, git_runner),
        "inbox": _inbox_block(memory_path),
        "projects": projects,
        "projects_started": sum(1 for _f, started in ranked_projects if started),
        "people": people,
        "conversations": _conversations(memory_path, _limit(settings, "state_conversations")),
        "preferences": preferences,
        "standing": _standing(memory_path, _limit(settings, "state_standing")),
        "focus": _focus(memory_path, today, _limit(settings, "state_focus")),
        "repos_probed_at": min(observed).isoformat() if observed else None,
        "world_facts_note": WORLD_FACTS_NOTE,
    })
    _fit(fm)
    return fm, render_body(fm)


def render_body(fm: dict) -> str:
    """The human-readable half: a cursor (wikilinks + ids), never entity
    bodies. G140 Q-R13: the person, then what is in motion, then what lasts."""
    def row(p: dict) -> str:
        return f"- [[{p['name']}]] (`{p['id']}`)" + (f": {p['one_liner']}" if p.get("one_liner") else "")

    lines = ["# Cicada: now", "",
             f"Bank `{fm['bank']}` · {engine_phrase(fm['engine'])} · "
             f"inbox {fm['inbox']['pending']} pending · queue {fm['sleep']['queue_depth']} · "
             f"last Sleep {fm['sleep']['last_at'] or 'never'} · as of {fm['generated_at']}"]
    if fm.get("owner_id"):
        lines += ["", "## The person",
                  f"- `{fm['owner_id']}`" + (f": {fm['owner_one_liner']}" if fm.get("owner_one_liner") else "")]
    lines += ["", "## Projects"]

    def project_line(p: dict) -> str:
        repo_bits = ", ".join(
            f"{r['path']}@{r['branch']}" + (f" (dirty {r['dirty']})" if r.get("dirty") else "")
            if r.get("state") == "ok"
            else f"{r['path']}@{r['branch']} (stale)" if r.get("state") == "stale" and r.get("branch")
            else f"{r['path']} ({r.get('state')})" for r in p.get("repos", [])
        )
        tail = f": {p['one_liner']}" if p.get("one_liner") else ""
        return f"- [[{p['name']}]] (`{p['id']}`){tail}{_cursor(p)}" + (f" (repo: {repo_bits})" if repo_bits else "")

    started = fm.get("projects_started", len(fm["projects"]))
    lines += [project_line(p) for p in fm["projects"][:started]]
    if fm["projects"][started:]:
        lines += ["", "## Recent pages, not started"]
        lines += [project_line(p) for p in fm["projects"][started:]]
    if not fm["projects"]:
        lines.append("- (no active projects yet)")
    lines += ["", f"## In focus (last {FOCUS_WINDOW_DAYS} days)"]
    lines += [row(p) for p in fm.get("focus") or []] or ["- (nothing recent)"]
    lines += ["", "## People"]
    lines += [row(p) for p in fm["people"]] or ["- (none yet)"]
    lines += ["", "## Recent conversations"]
    lines += [f"- `{c['id']}` · {agent_name.name(c['harness'])} · {c['title']} · {c['last_seen'][:10]}"
              for c in fm["conversations"]] or ["- (none recorded)"]
    lines += ["", "## How to work with me"]
    lines += [f"- {p['one_liner'] or p['name']}: {agent_note_mark(p)} (`{p['id']}`)" if p.get("agent_note") else row(p)
              for p in fm["preferences"]] or ["- (none extracted yet)"]
    lines += ["", "## Standing"]
    lines += [row(p) for p in fm.get("standing") or []] or ["- (none yet)"]
    lines += ["", "## Rules for agents",
              f"- {fm['world_facts_note']}",
              "- This file is a cursor: open `entities/<id>.md` (or `cicada_recall_detail`) for the page; `_index.md` is the map.",
              "- Never edit entity files directly: write through `cicada_write_claim` / `cicada_save_episode`."]
    return "\n".join(lines)


def _cursor(p: dict) -> str:
    """` · now: … (since D) · next: N, D` — absolute only (G141 §10.3): a
    relative word here would be wrong by the next morning, and the file only
    rebuilds when its inputs change."""
    bits = []
    if p.get("now"):
        bits.append(f"now: {p['now']['text']} (since {p['now']['since']})")
    if p.get("next"):
        bits.append(f"next: {p['next']['name']}, {p['next'].get('target') or 'no date'}")
    if p.get("backlog_open"):
        bits.append(f"backlog: {p['backlog_open']} open")
    return "".join(f" · {b}" for b in bits)


def render(fm: dict, body: str) -> str:
    import yaml

    fm_str = yaml.dump(fm, default_flow_style=False, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{fm_str}\n---\n\n{body}\n"


def _fit(fm: dict) -> None:
    """Trim until the rendering fits MAX_BYTES, in a fixed order (R10)."""
    def size() -> int:
        return len(render(fm, render_body(fm)).encode("utf-8"))

    for c in fm["conversations"]:
        c["title"] = c["title"][:TITLE_LIMIT]
    if size() <= MAX_BYTES:
        return
    # G140 Q-R13: current rows go before standing ones, the working agreements
    # late, and projects last (R10's reason stands: the projects list is what
    # a cursor exists for).
    for key in ("people", "focus", "standing", "conversations", "preferences", "projects"):
        if key == "projects" and size() > MAX_BYTES:
            # G141 §10.3: every project's `now` (its one claim sentence) goes
            # first, so a project is never dropped while a `now` survives.
            for p in fm.get("projects") or []:
                p.pop("now", None)
        while fm.get(key) and size() > MAX_BYTES:
            fm[key].pop()


_VOLATILE_KEYS = ("generated_at:", "repos_probed_at:", "inputs_version:")


def _masked(text: str) -> str:
    """The document with its clock and digest lines removed — what "content
    unchanged" means (R1). The body's `as of` line is the same clock."""
    return "\n".join(
        l for l in text.splitlines()
        if not l.startswith(_VOLATILE_KEYS) and " · as of " not in l
    )


def refresh(
    memory_path: Path,
    settings=None,
    *,
    force: bool = False,
    today: date | None = None,
    now: datetime | None = None,
    repo_resolver: RepoResolver | None = None,
    connected_ids: list[str] | None = None,
) -> dict:
    """Regenerate ``_state.md`` when its inputs changed (or ``force``).

    Repo blocks come from ``repo_observations`` on every rebuild — a file
    read, never git. ``connected_ids``
    defaults to the registry's cache (``cached_connected_ids``). Returns
    ``{"written", "reason", "path"}``; never raises on a normal bank.

    Speed 2026-12-04: callers that arrive together share one refresh (`fresh_flight`): one that started after a caller
    arrived answers it, so every caller still gets a refresh that saw what was written before it asked, and only the
    caller that ran it is told it ``written`` (so only that one commits).
    """
    if today is not None or now is not None or repo_resolver is not None or connected_ids is not None:
        return _refresh(memory_path, settings, force=force, today=today, now=now, repo_resolver=repo_resolver,
                        connected_ids=connected_ids)
    result, shared = _REFRESHES.run((str(Path(memory_path)), force),
                                    lambda: _refresh(memory_path, settings, force=force))
    if shared:
        return {"written": False, "reason": "shared", "path": result.get("path")}
    return result


#: One `_state.md` refresh per (bank, force) at a time (`refresh`).
_REFRESHES: FreshFlight = FreshFlight()


def _refresh(
    memory_path: Path,
    settings=None,
    *,
    force: bool = False,
    today: date | None = None,
    now: datetime | None = None,
    repo_resolver: RepoResolver | None = None,
    connected_ids: list[str] | None = None,
) -> dict:
    memory_path = Path(memory_path)
    path = state_path(memory_path)
    from api.services import replica_guard

    if replica_guard.blocks():
        # G132 phase 1 (51e2): a replica never refreshes the cursor; the home does, commits it alone, and the copy
        # follows — so the primer read here is the home's, never an older one written locally.
        return {"written": False, "reason": "replica", "path": str(path)}
    # One listing of each folder for the whole read (2026-11-09: a rebuild listed `entities/` ~70 times, ~1.8 s of 3.4 s
    # on a 9,000-page bank); nothing in this block writes a page.
    with bank_index.shared_scans():
        previous = read_state(memory_path)
        if not force and previous is not None and previous.get("inputs_version") == inputs_version(memory_path):
            return {"written": False, "reason": "inputs unchanged", "path": str(path)}
        if connected_ids is None:
            connected_ids = cached_connected_ids(settings)
        fm, body = build(memory_path, settings, today=today, now=now,
                         repo_resolver=repo_resolver, connected_ids=connected_ids)
    text = render(fm, body)
    if path.exists() and _masked(path.read_text(encoding="utf-8")) == _masked(text):
        if force and (previous or {}).get("inputs_version") != fm["inputs_version"]:
            # Same content, newer inputs: re-stamp the digest so the read
            # path's debounce is cheap again. Sleep commits the one-line diff.
            path.write_text(text, encoding="utf-8")
            return {"written": True, "reason": "version stamped", "path": str(path)}
        return {"written": False, "reason": "content unchanged", "path": str(path)}
    path.write_text(text, encoding="utf-8")
    return {"written": True, "reason": "rebuilt", "path": str(path)}


def commit_message(today: date | None = None) -> str:
    """The one ``State snapshot`` commit message, shared by every committer
    (the tail, the read path, ``_finalize``'s R3 split) so `git log` shows one
    shape: subject ``State snapshot <date>``, one manifest line under the
    ``sleep/state`` trigger (``_infer_trigger_for_path`` names the projection,
    not who asked for it), ``Cicada-Author: cicada`` — system maintenance
    with no model and no user in the loop — and no engine trailer, because no
    LLM ran (the same contract as the G85 decay commit)."""
    from api.services import git_service

    return git_service.build_commit_message(
        f"State snapshot {(today or date.today()).isoformat()}",
        [f"{STATE_FILENAME}: updated (trigger: sleep/state)"],
        authors=["cicada"],
    )


async def refresh_and_commit(
    memory_path: Path, settings=None, *, lock: asyncio.Lock | None = None, **refresh_kw,
) -> dict:
    """``refresh`` in a thread, then — only when it wrote — commit ``_state.md``
    ALONE as ``cicada``. The single entry point for every regeneration that
    can land on disk: Sleep's tail, ``GET /state``, an inbox resolution.

    Why the read path commits too (final review, 2026-09-03): leaving the
    file dirty "until Sleep's tail commits it" was reproduced to be wrong in
    practice — the next ``git add -A`` writer (an inbox resolution, a
    Telegram capture, a feed poll) swept it into ITS commit under the wrong
    author and trigger. ``commit_paths``, never ``git add -A``, so a dirty
    entity page beside it is never touched. Best-effort throughout: a commit
    failure logs and returns ``committed: False`` with the file written —
    ``_finalize``'s R3 split picks it up next cycle. A bank without git
    (R8: a plain folder still gets a file) is written and never committed.
    ``lock`` is the caller's asyncio lock when it serialises git itself
    (Sleep's ``_lock``); the other callers share git's own index lock.
    """
    memory_path = Path(memory_path)
    result = await asyncio.to_thread(refresh, memory_path, settings, **refresh_kw)
    result["committed"] = False
    if not result.get("written"):
        return result
    if not (memory_path / ".git").exists():
        result["reason"] = f"{result.get('reason', 'written')} (no git; not committed)"
        return result
    from api.services import git_service

    try:
        async with (lock if lock is not None else contextlib.nullcontext()):
            await git_service.commit_paths(memory_path, commit_message(), [STATE_FILENAME])
        result["committed"] = True
    except Exception as exc:
        logger.warning(
            f"State snapshot commit failed (file written, will be split out next cycle): "
            f"{type(exc).__name__}: {exc}"
        )
    return result


async def refresh_held(memory_path: Path, settings=None, **refresh_kw) -> dict | None:
    """``refresh_and_commit`` for a route already inside its admitted transaction, after its own commit: ``_state.md``
    commits alone, and it is skipped — ``None`` — while Sleep holds the pages. Best-effort: a failure logs and returns
    ``None``, never failing the write that came before it. For a write an arriving agent must see at once (ruling 56:
    starting or removing a project moves it in the primer)."""
    from api.services import write_admission

    try:
        if write_admission.holding():
            return None
        return await refresh_and_commit(memory_path, settings, **refresh_kw)
    except Exception as exc:  # noqa: BLE001 — the projection never fails the person's write
        logger.info(f"state refresh skipped: {type(exc).__name__}")
        return None


async def refresh_admitted(memory_path: Path, settings=None, **refresh_kw) -> dict | None:
    """``refresh_and_commit`` for a writer OUTSIDE Sleep, after its own transaction: one admitted transaction
    (G183), skipped — ``None`` — while Sleep holds the pages, since the run's tail refreshes it and a write here could
    ride the batch commit under Sleep's author. ``GET /state``'s pattern, for the undo routes, the inbox tidy and the
    web sweep. Best-effort: a failure logs and returns ``None``, never failing the write that came before it."""
    from api.services import write_admission

    async def body() -> dict | None:
        if write_admission.holding():
            return None
        return await refresh_and_commit(memory_path, settings, **refresh_kw)

    try:
        return await write_admission.run_admitted(memory_path, body)
    except Exception as exc:  # noqa: BLE001 — the projection never fails the person's write
        logger.info(f"state refresh skipped: {type(exc).__name__}")
        return None

