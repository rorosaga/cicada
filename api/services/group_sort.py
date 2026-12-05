"""G260 S7 — Sleep sorts every save into the groups he accepted, and asks at most one question about a new one.

**Nothing is sorted into a group he has not accepted.** The groups are his (``saved_groups``); this module only places
saves in them, through that one writer (:func:`saved_groups.sort_saves`: one ``sort`` action per night, so one
:func:`saved_groups.undo_sort` takes it back), and never moves, renames or deletes what he did: a save he placed, moved
or took out is skipped inside the writer's lock, whatever Sleep decided meanwhile.

**Two votes, one answer.** No picture leaves the Mac except a Look's (the ruling of 2026-12-05).

1. *The local vote* (no model; the engine-independent tail): each group gets a centroid, in the picture space and in the
   words space, from the saves he placed and the saves Sleep placed from words (never from its own local votes, so a
   guess does not teach itself); the vectors are centred on their space's mean. A save is voted in its picture's space
   where the index holds one, else its words'; it goes to the nearest centroid when that is near enough
   (:data:`MIN_COS`) and clearly ahead of the next (:data:`MARGIN`). A caption-less reel is sorted by its picture alone.
2. *The engine vote* (words, the person's own engine, its small model): batches of :data:`BATCH` saves as one compact
   line each (title, site, list, what he said, description) against the group list with its descriptions; per save one
   group, ``other`` (fits none) or ``unsure``. A Look goes with its picture on a contact sheet to an engine that takes
   pictures. A save whose words may be sensitive is never sent (it takes the local vote alone); the engine layer holds
   back what is on record besides (`sensitive_hold`).

**The placement rule.** The engine is sure of a group, or says ``other``: ``sleep`` (a word vote). The engine is unsure
and only the local vote is sure: ``look`` (drawn "sorted by look", lighter, and tried again when the engine is back).
Neither is sure: Other, by ``sleep``. The engine did not run (no engine, a plan limit, a sensitive save): the local vote
alone may place it (``look``); a save neither vote reached waits, unplaced, never guessed into Other.

**Nightly.** Every night the saves with no place yet and the ``look`` ones that never met the engine; when the set of
his groups changed (one made, renamed, merged or deleted) Other is read again too, at most :data:`MAX_BATCHES` batches a
night (the rest next night). A plan limit pauses the engine vote and flushes what is done; the local vote still runs.

**One new-group question, at most.** When Sleep's own Other holds a tenth of his saves or more, or a dense cluster of
the saves that fit no group sits outside every one, Sleep reads that cluster once (words, small model) and may offer a
name: one card, "You keep saving things about <name>…", ``Make it a group`` (the name may be his own) or ``Not now``. A
yes makes the group his and puts those saves in it as ``look`` placements, in one action; a no is remembered (that name
is never offered again) and nothing is asked for :data:`COOLDOWN_DAYS` days. Never while a suggestion or a question waits.

Derived state (when the groups last changed, the waiting question, what was declined, the saves not yet read by the
engine) is not in the bank: ``$CICADA_HOME/group-sorting/<bank>.json``. Copy never names a provider; the log and telemetry
hold counts and enums only. Never raises into the cycle."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
from loguru import logger

from api.services import design_refs, group_suggest, saved_groups

STAGE = "group_sort"
BATCH = 100
MAX_BATCHES = 70
TIMEOUT_S = 180
MIN_SEEDS = 3
MIN_COS = 0.25
MARGIN = 0.05
OTHER_SHARE = 0.10
CLUSTER_MIN = 12
CLUSTER_SHARE = 0.03
COHESION = 0.5
COHESION_LAX = 0.35
COOLDOWN_DAYS = 14
EXAMPLES_N = 30
PENDING, DISMISSED, MADE = "pending", "dismissed", "made"
KIND = "group_question"
PREFIX = "groupq-"


# --------------------------------------------------------------------------- state outside the bank


def _state_path(memory_path) -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / "group-sorting" / f"{Path(memory_path).name}.json"


def load_state(memory_path) -> dict:
    try:
        data = json.loads(_state_path(memory_path).read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(memory_path, state: dict) -> None:
    path = _state_path(memory_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, sort_keys=True), "utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.debug(f"group sort: state not saved ({type(exc).__name__})")


def stamp(memory_path) -> str:
    """For an ETag: moves when the question's state does."""
    try:
        st = _state_path(memory_path).stat()
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return "none"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def groups_sig(memory_path) -> str:
    """One hash of his live groups (id, name, description): it moves when he makes, renames, merges or deletes one."""
    parts = sorted((g.id, g.name, g.description) for g in saved_groups.live_groups(memory_path))
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- what is to be sorted


@dataclass
class Save:
    id: str
    source: str
    line: str = ""
    sensitive: bool = False
    look: design_refs.Reference | None = None


@dataclass
class Report:
    candidates: int = 0
    engine_read: int = 0
    held_back: int = 0
    batches: int = 0
    placed: dict[str, int] = field(default_factory=dict)   # sleep / look / other
    skipped: dict[str, int] = field(default_factory=dict)
    engine: str | None = None
    models: list[str] = field(default_factory=list)
    reason: str | None = None
    question: bool = False

    def count(self, key: str, n: int = 1) -> None:
        self.placed[key] = self.placed.get(key, 0) + n


def candidates(memory_path, kept_ids: list[str], state: dict, sig: str) -> tuple[list[str], list[str]]:
    """``(for the engine, for the local vote)``: the saves with no place yet (not in a group, none he took out), plus the
    ``look`` ones that never met the engine; when his groups changed since the last pass, Sleep's own Other and its
    ``look`` ones too. Never a save he pinned. Newest first is the caller's order."""
    placed = saved_groups.placements(memory_path)
    held = saved_groups.pinned(memory_path)
    changed = state.get("sig") != sig
    unread = set(state.get("unread") or [])
    engine, local = [], []
    for sid in kept_ids:
        if sid in held:
            continue
        st = placed.get(sid)
        if st is None:
            engine.append(sid)
            local.append(sid)
        elif st["by"] == "person":
            continue
        elif st["by"] == "look":
            local.append(sid)
            if changed or sid in unread:
                engine.append(sid)
        elif st["group"] == saved_groups.OTHER and (changed or sid in unread):
            engine.append(sid)
            local.append(sid)
    return engine, local


def _kept(memory_path) -> tuple[list[dict], dict[str, str]]:
    from api.services import saved_items

    sel = saved_items._select(Path(memory_path), saved_items.SavedFilter())
    return list(sel["kept"]), dict(sel["source_of"])


def read_saves(memory_path, ids: list[str], rows_by_id: dict[str, dict], source_of: dict[str, str],
               *, looks: dict[str, design_refs.Reference] | None = None) -> list[Save]:
    """The words of ``ids`` as the engine may read them (scrubbed, one line each); a save whose words may be sensitive
    is marked and its line left empty."""
    from api.services import channel_items

    memory_path = Path(memory_path)
    bank = memory_path.name
    served = {r["id"]: r for r in channel_items.serve_rows(memory_path, [rows_by_id[i] for i in ids if i in rows_by_id])}
    pages = channel_items.media_pages(memory_path)
    by_entity = looks or {}
    out = []
    for sid in ids:
        row = served.get(sid) or rows_by_id.get(sid)
        if row is None:
            continue
        why = row.get("why") if isinstance(row.get("why"), dict) else {}
        words = group_suggest.words_of(row, pages.get(sid) or {}, why)
        raw = " ".join(str(w or "") for w in words)
        sensitive = group_suggest._sensitive(raw)
        out.append(Save(sid, source_of.get(sid) or "", "" if sensitive else group_suggest._one_line(words, bank),
                        sensitive, by_entity.get(sid)))
    return out


# --------------------------------------------------------------------------- the local vote


def _centred(x: np.ndarray, mean: np.ndarray) -> np.ndarray:
    y = x - mean
    return y / np.maximum(np.linalg.norm(y, axis=1, keepdims=True), 1e-12)


def local_vote(memory_path, ids: list[str], *, seeds: dict[str, list[str]], spaces: dict | None = None
               ) -> dict[str, tuple[str, float]]:
    """``{save id: (group id, cosine)}`` for the saves the local vote is sure of. ``seeds`` are the saves each group
    learns from (his own and Sleep's word-voted ones). No model, nothing fetched; a group with fewer than
    :data:`MIN_SEEDS` seeds in a space has no centroid there."""
    from api.services import image_index

    try:
        spaces = spaces if spaces is not None else image_index.save_vectors(memory_path)
    except Exception as exc:  # noqa: BLE001 — no index, no local vote
        logger.debug(f"group sort: no vectors ({type(exc).__name__})")
        return {}
    wanted = set(ids)
    cents: dict[str, tuple[list[str], np.ndarray, dict[str, int], np.ndarray]] = {}
    for key in ("pictures", "words"):
        if key not in spaces:
            continue
        sids, x = spaces[key]
        if len(sids) < MIN_SEEDS + 1:
            continue
        mean = x.mean(axis=0)
        xc = _centred(x, mean)
        pos = {s: i for i, s in enumerate(sids)}
        gids, rows = [], []
        for gid, members in seeds.items():
            take = [pos[m] for m in members if m in pos]
            if len(take) < MIN_SEEDS:
                continue
            c = xc[take].mean(axis=0)
            n = np.linalg.norm(c)
            if n > 1e-9:
                gids.append(gid)
                rows.append(c / n)
        if rows:
            cents[key] = (gids, np.vstack(rows), pos, xc)
    out: dict[str, tuple[str, float]] = {}
    for sid in ids:
        if sid not in wanted:
            continue
        for key in ("pictures", "words"):   # the picture's space where it has one
            got = cents.get(key)
            if got is None or sid not in got[2]:
                continue
            gids, cm, pos, xc = got
            sims = cm @ xc[pos[sid]]
            order = np.argsort(-sims)
            top = float(sims[order[0]])
            second = float(sims[order[1]]) if len(order) > 1 else 0.0
            if top >= MIN_COS and top - second >= MARGIN:
                out[sid] = (gids[int(order[0])], top)
            break
    return out


def seeds_for(memory_path, exclude: set[str] = frozenset()) -> dict[str, list[str]]:
    """Each live group's seeds: the saves he placed and the saves Sleep placed from words (never a ``look`` one)."""
    out: dict[str, list[str]] = {g.id: [] for g in saved_groups.live_groups(memory_path)}
    for sid, st in saved_groups.placements(memory_path).items():
        if st["by"] in ("person", "sleep") and st["group"] in out and sid not in exclude:
            out[st["group"]].append(sid)
    return out


# --------------------------------------------------------------------------- the engine vote

SYSTEM = (
    "You sort the things a person saved (links, posts, videos, repositories, books, pictures) into groups the person "
    "made. Each group has a tag such as G1 and a one-line description. For every numbered save give the tag of the one "
    "group it belongs to, \"other\" when it fits none of the groups, or \"unsure\" when its words do not say. Never "
    "invent a group and never put a save in more than one. Read only the words given; a save is labelled s1, s2, ... "
    "(and L1, L2, ... for a design look, numbered in the contact sheet's cells when pictures come with them).\n"
    "Answer with JSON only: {\"placements\": {\"s1\": \"G2\", \"s2\": \"other\", \"L1\": \"unsure\"}}."
)


def build_messages(batch: list[Save], groups: list[saved_groups.Group], *,
                   sheet: tuple[str, bytes] | None = None, look_labels: dict[str, str] | None = None) -> list[dict]:
    lines = ["Groups:"] + [f"G{i}: {g.name}" + (f": {g.description}" if g.description else "")
                           for i, g in enumerate(groups, 1)] + ["", "Saves:"]
    for n, sv in enumerate(batch, 1):
        label = (look_labels or {}).get(sv.id) or f"s{n}"
        lines.append(f"{label}: {sv.line}")
    text = "\n".join(lines)
    if not sheet:
        return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
    media, data = sheet
    parts = [{"type": "text", "text": "Contact sheet: the looks L1 and on, numbered in each cell's corner."},
             {"type": "image_url", "image_url": {"url": f"data:{media};base64,{base64.b64encode(data).decode('ascii')}"}},
             {"type": "text", "text": text}]
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": parts}]


def parse_votes(raw: Any, batch: list[Save], groups: list[saved_groups.Group],
                look_labels: dict[str, str] | None = None) -> dict[str, str]:
    """``{save id: group id | "other" | "unsure"}`` from an answer; a label or tag it does not know is ``unsure``, a save
    it leaves out is not in the result (the engine did not read it)."""
    votes = raw.get("placements") if isinstance(raw, dict) else None
    if not isinstance(votes, dict):
        return {}
    tags = {f"g{i}": g.id for i, g in enumerate(groups, 1)}
    names = {design_refs.technique_key(g.name): g.id for g in groups}
    labels = {}
    for n, sv in enumerate(batch, 1):
        labels[((look_labels or {}).get(sv.id) or f"s{n}").lower()] = sv.id
    out: dict[str, str] = {}
    for label, value in votes.items():
        sid = labels.get(str(label).strip().lower())
        if sid is None:
            continue
        v = " ".join(str(value or "").split()).lower()
        out[sid] = (tags.get(v) or names.get(design_refs.technique_key(v))
                    or ("other" if v == "other" else "unsure"))
    return out


class _Stop(Exception):
    """The engine paused (a plan limit): what is read stands, the rest waits."""


async def _ask(settings, fn, messages) -> tuple[Any, str | None]:
    from api.services import design_reading, engine_identity, json_parse, web_lookup

    resp = await asyncio.to_thread(fn, messages=messages, timeout=TIMEOUT_S)
    model = web_lookup._model_of(resp)
    try:
        parsed = json_parse.parse_json_object(web_lookup._content(resp))
    except Exception:  # noqa: BLE001 — an answer that is not JSON reads nothing
        return None, model
    plan_ids = await engine_identity.aidentities(settings)
    if plan_ids and engine_identity.leaks(parsed, design_reading._text_of(messages), plan_ids):
        return None, model
    return parsed, model


def _default_llm_fn(resolved):
    from api.services import providers

    return providers.resolve_llm_fn(resolved, stage=STAGE, is_async=False)


# --------------------------------------------------------------------------- the night


def decide(save_id: str, vote: str | None, local: tuple[str, float] | None) -> tuple[str, str] | None:
    """The placement rule: ``(group id, by)`` or None (left unplaced). ``vote`` is the engine's (a group id, ``other``,
    ``unsure``) or None when the engine did not read the save."""
    if vote and vote not in ("unsure",):
        return vote, "sleep"                         # the engine is sure (a group, or none of them)
    if local is not None:
        return local[0], "look"                      # only the local vote is sure
    if vote == "unsure":
        return saved_groups.OTHER, "sleep"           # the engine read it, neither is sure
    return None                                      # nobody read it: it waits


async def run_tail(memory_path: Path, settings, *, user_triggered: bool, no_model: bool = False,
                   llm_fn: Callable[..., Any] | None = None, engine: tuple[Any, str | None, str] | None = None,
                   report: Report | None = None, environ=os.environ) -> Report:
    """Sort tonight's saves. The local vote always runs; the engine vote only with an engine the person's setup allows
    and ``no_model`` false. Never raises."""
    from api.services import demo_guard, design_reading, engine_errors, in_short

    report = report if report is not None else Report()
    memory_path = Path(memory_path)
    if demo_guard.is_demo(memory_path):
        report.reason = "demo"
        return report
    try:
        groups = saved_groups.live_groups(memory_path)
        if not groups:
            report.reason = "no_groups"          # nothing is sorted into a group he has not accepted
            return report
        state = load_state(memory_path)
        sig = groups_sig(memory_path)
        rows, source_of = await asyncio.to_thread(_kept, memory_path)
        rows_by_id = {r["id"]: r for r in rows}
        ids = [r["id"] for r in rows]
        for_engine, for_local = await asyncio.to_thread(candidates, memory_path, ids, state, sig)
        report.candidates = len(set(for_engine) | set(for_local))
        votes: dict[str, str] = {}
        resolved, engine_ok = None, False
        if for_engine and not no_model:
            resolved, label, reason = engine if engine is not None else await in_short.engine_for(
                settings, user_triggered=user_triggered)
            report.engine = label
            if resolved is None:
                report.reason = reason
            else:
                engine_ok = True
                try:
                    await _engine_votes(memory_path, settings, resolved, for_engine, rows_by_id, source_of, groups,
                                        votes, report, llm_fn or _default_llm_fn(resolved),
                                        pictures=design_reading.pictures_allowed(environ)
                                        and design_reading.engine_sees_pictures(resolved))
                except (engine_errors.EngineThrottled, engine_errors.EngineExhausted, engine_errors.EngineOverage):
                    report.reason = "plan_limit"
        elif for_engine:
            report.reason = "no_model"
        unread = {s for s in for_engine if s not in votes}
        # Seeds: his saves and Sleep's word-voted ones, tonight's included.
        placed_now = {s: v for s, v in votes.items() if v not in ("unsure", "other")}
        seeds = await asyncio.to_thread(seeds_for, memory_path)
        for sid, gid in placed_now.items():
            if gid in seeds and sid not in seeds[gid]:
                seeds[gid].append(sid)
        local = await asyncio.to_thread(local_vote, memory_path, sorted(set(for_local)), seeds=seeds)
        rows_out = []
        for sid in sorted(set(for_local) | set(votes)):
            got = decide(sid, votes.get(sid), local.get(sid))
            if got is None:
                continue
            gid, by = got
            rows_out.append({"save": sid, "group": gid, "by": by})
            report.count("other" if gid == saved_groups.OTHER else by)
        if rows_out:
            authors = report.models or [report.engine or "cicada"]
            out = await asyncio.to_thread(saved_groups.sort_saves, memory_path, rows_out, authors=authors,
                                          engine=report.engine)
            report.skipped = out.get("skipped") or {}
        state = load_state(memory_path)
        state["unread"] = sorted(unread)       # the engine has not read these: tried again, whatever the groups did
        state["sig"] = sig
        await asyncio.to_thread(save_state, memory_path, state)
        if engine_ok and report.reason in (None, "more_tomorrow"):
            report.question = await propose(memory_path, settings, user_triggered=user_triggered, report=report,
                                            llm_fn=llm_fn, engine=(resolved, report.engine, "ok"))
    except Exception as exc:  # noqa: BLE001 — never raises into the cycle
        logger.info(f"group sort failed ({type(exc).__name__})")
        report.reason = report.reason or "engine_error"
    return report


async def _engine_votes(memory_path, settings, resolved, ids: list[str], rows_by_id, source_of, groups, votes: dict,
                        report: Report, fn, *, pictures: bool) -> None:
    """Read ``ids`` (newest first as given) in batches of :data:`BATCH`; stops at :data:`MAX_BATCHES` or a plan limit."""
    look_map = ({r.entity: r for r in design_refs.list_refs(memory_path) if r.entity} if pictures else {})
    for start in range(0, len(ids), BATCH):
        if report.batches >= MAX_BATCHES:
            report.reason = "more_tomorrow"
            return
        chunk = ids[start:start + BATCH]
        saves = await asyncio.to_thread(read_saves, memory_path, chunk, rows_by_id, source_of, looks=look_map)
        sendable = [s for s in saves if not s.sensitive]
        report.held_back += len(saves) - len(sendable)
        if not sendable:
            continue
        sheet, labels = None, {}
        if pictures:
            sheet, labels = await asyncio.to_thread(_look_sheet, memory_path, sendable)
        messages = build_messages(sendable, groups, sheet=sheet, look_labels=labels)
        parsed, model = await _ask(settings, fn, messages)
        report.batches += 1
        report.engine_read += len(sendable)
        if model and model not in report.models:
            report.models.append(model)
        votes.update(parse_votes(parsed, sendable, groups, labels))


def _look_sheet(memory_path, batch: list[Save]) -> tuple[tuple[str, bytes] | None, dict[str, str]]:
    """The batch's Looks on one contact sheet (their screenshots, ≤ 1,280 px; the ruling of 2026-12-05), and each look's
    label ``L<cell>``. No sheet when no look has a picture."""
    cells: list[tuple[Save, bytes]] = []
    for sv in batch:
        if sv.look is None or len(cells) >= group_suggest.SHEET_CELLS:
            continue
        try:
            files = design_refs.picture_files(memory_path, sv.look)
            data = files[0][0].read_bytes() if files else None
        except OSError:
            data = None
        if data:
            cells.append((sv, data))
    if not cells:
        return None, {}
    sheet = group_suggest.contact_sheet([d for _, d in cells])
    if not sheet:
        return None, {}
    return sheet, {sv.id: f"L{i}" for i, (sv, _) in enumerate(cells, 1)}


# --------------------------------------------------------------------------- the one new-group question


def pending(memory_path) -> dict | None:
    q = load_state(memory_path).get("question")
    return q if isinstance(q, dict) and q.get("status") == PENDING else None


def is_item_id(item_id: str) -> bool:
    return str(item_id or "").startswith(PREFIX)


def as_inbox_item(memory_path) -> dict | None:
    """The one card while the question waits (``InboxItem`` fields), or None."""
    q = pending(memory_path)
    if q is None:
        return None
    titles = group_suggest._titles(memory_path, set(q.get("examples") or []))
    seen = [f"“{titles[s]}”" for s in q.get("examples") or [] if titles.get(s)][:2]
    name = str(q.get("name") or "")
    body = ("Like " + " and ".join(seen) + ". " if seen else "") + "Nothing moves unless you say yes."
    return {"id": f"{PREFIX}{q['id']}", "kind": KIND, "required_input": "choice", "status": "pending", "priority": 0.8,
            "title": f"A group for {name.lower()}?",
            "body": body,
            "question": f"You keep saving things about {name.lower()}: {int(q.get('count') or 0)} so far, and none of "
                        "your groups fits them. Want a group for them?",
            "options": [{"key": "make", "label": "Make it a group"}, {"key": "dismiss", "label": "Not now"}],
            "created_date": str(q.get("made") or "")[:10], "allow_other": True, "allow_defer": False}


def answer(memory_path, question_id: str, action: str, name: str | None = None) -> dict | None:
    """His answer: ``make`` (his own ``name`` when he typed one) makes the group his and puts the saves Sleep found in it
    (one action, one Undo); ``dismiss`` closes the question and remembers the name. None when it is no longer there.
    Raises :class:`saved_groups.GroupError` (a name that is taken, an ingredient's)."""
    state = load_state(memory_path)
    q = state.get("question")
    if not isinstance(q, dict) or q.get("status") != PENDING or q.get("id") != question_id:
        return None
    if action == "dismiss":
        q["status"] = DISMISSED
        state.setdefault("declined", []).append(design_refs.technique_key(q.get("name") or ""))
        state["asked"] = _now()
        save_state(memory_path, state)
        return {"status": "resolved", "action": "dismiss"}
    chosen = " ".join(str(name or "").split()) or str(q.get("name") or "")
    made = saved_groups.make_from(memory_path, chosen, str(q.get("description") or ""), list(q.get("saves") or []))
    q["status"] = MADE
    state["asked"] = _now()
    state.pop("sig", None)               # his groups changed: the next night reads Other again
    save_state(memory_path, state)
    return {"status": "resolved", "action": "make", **made}


def _cluster(memory_path, other_ids: list[str], total: int, *, lax: bool) -> list[str] | None:
    """The densest cluster among the saves that fit no group, or None: at least :data:`CLUSTER_MIN` (and
    :data:`CLUSTER_SHARE` of all saves), its members near their centre."""
    from api.services import image_index

    spaces = image_index.save_vectors(memory_path)
    best: tuple[float, list[str]] | None = None
    floor = max(CLUSTER_MIN, int(CLUSTER_SHARE * total))
    for key in ("pictures", "words"):
        if key not in spaces:
            continue
        sids, x = spaces[key]
        pos = {s: i for i, s in enumerate(sids)}
        take = [s for s in other_ids if s in pos]
        if len(take) < floor:
            continue
        xc = _centred(x, x.mean(axis=0))
        sub = xc[[pos[s] for s in take]]
        k = max(1, min(12, len(take) // 25))
        seed = int(hashlib.sha256(f"q|{key}|{len(take)}".encode()).hexdigest()[:8], 16)
        labels = group_suggest.kmeans(sub, k, seed=seed)
        for lab in set(int(v) for v in labels):
            idx = [i for i, v in enumerate(labels) if int(v) == lab]
            if len(idx) < floor:
                continue
            c = sub[idx].mean(axis=0)
            c /= max(np.linalg.norm(c), 1e-12)
            sims = sub[idx] @ c
            cohesion = float(sims.mean())
            if cohesion < (COHESION_LAX if lax else COHESION):
                continue
            order = [take[idx[j]] for j in np.argsort(-sims)]
            score = len(idx) * cohesion
            if best is None or score > best[0]:
                best = (score, order)
    return best[1] if best else None


#: Names that say where or how a thing was saved, or nothing at all: never offered as a group.
GENERIC = frozenset({"posts", "socialposts", "saves", "saved", "savedposts", "bookmarks", "links", "videos", "content", "stuff",
                     "misc", "miscellaneous", "various", "random", "interesting", "other", "things", "mixed"})

QUESTION_SYSTEM = (
    "A person saved many things that fit none of their groups ({groups}). Below are some of them. If they clearly share "
    "one topic or kind of thing, give a name for a new group in one to four plain words, in the person's own style, and a "
    "one-line description a sorter could use. Never name a group about people's bodies, appearance, health, sexuality "
    "or ethnicity. The name is about WHAT the things are about, never where they were saved or how (not \"posts\", "
    "\"saves\", \"links\", \"videos\", \"bookmarks\"). If they share nothing, give an empty name.\n"
    "Answer with JSON only: {{\"name\": \"...\", \"description\": \"...\"}}."
)


async def propose(memory_path: Path, settings, *, user_triggered: bool, report: Report,
                  llm_fn: Callable[..., Any] | None = None, engine: tuple[Any, str | None, str] | None = None,
                  now: datetime | None = None) -> bool:
    """Maybe make tonight's one question. Never while one waits, a suggestion waits, or within :data:`COOLDOWN_DAYS` of
    the last answer. Needs the engine to name the group; no engine, no question."""
    from api.services import in_short

    state = load_state(memory_path)
    if pending(memory_path) is not None or group_suggest.pending(memory_path) is not None:
        return False
    now = now or datetime.now(timezone.utc)
    asked = state.get("asked")
    try:
        if asked and now - datetime.fromisoformat(asked) < timedelta(days=COOLDOWN_DAYS):
            return False
    except ValueError:
        pass
    groups = saved_groups.live_groups(memory_path)
    if not groups:
        return False
    rows, source_of = await asyncio.to_thread(_kept, memory_path)
    total = len(rows)
    placed = await asyncio.to_thread(saved_groups.placements, memory_path)
    other = [r["id"] for r in rows if (placed.get(r["id"]) or {}).get("group") == saved_groups.OTHER
             and placed[r["id"]]["by"] != "person"]
    if len(other) < CLUSTER_MIN:
        return False
    lax = len(other) >= OTHER_SHARE * total
    cluster = await asyncio.to_thread(_cluster, memory_path, other, total, lax=lax)
    if not cluster:
        return False
    resolved, label, reason = engine if engine is not None else await in_short.engine_for(
        settings, user_triggered=user_triggered)
    if resolved is None:
        return False
    by_id = {r["id"]: r for r in rows}
    saves = await asyncio.to_thread(read_saves, memory_path, cluster[:EXAMPLES_N], by_id, source_of)
    saves = [s for s in saves if not s.sensitive and s.line]
    if len(saves) < 5:
        return False
    text = "\n".join(f"- {s.line}" for s in saves)
    messages = [{"role": "system", "content": QUESTION_SYSTEM.format(groups="; ".join(g.name for g in groups))},
                {"role": "user", "content": text}]
    fn = llm_fn or _default_llm_fn(resolved)
    parsed, model = await _ask(settings, fn, messages)
    if model and model not in report.models:
        report.models.append(model)
    if not isinstance(parsed, dict):
        return False
    from api.services import episode_scrub

    name = " ".join(str(parsed.get("name") or "").split())
    description = " ".join(str(parsed.get("description") or "").split())
    name, n1 = episode_scrub.scrub(name)
    description, n2 = episode_scrub.scrub(description)
    episode_scrub.record("group_sort", n1 + n2, bank=Path(memory_path).name)
    name = name[:group_suggest.NAME_CHARS].strip(" .,;:-")
    key = design_refs.technique_key(name)
    if (not key or key.replace("-", "").replace(" ", "") in GENERIC or len(name.split()) > group_suggest.NAME_WORDS or group_suggest.barred(name)
            or group_suggest.barred(description) or key in (load_state(memory_path).get("declined") or [])
            or saved_groups.resolve(memory_path, name) is not None):
        return False
    state = load_state(memory_path)
    state["question"] = {"id": f"gq-{secrets.token_hex(4)}", "status": PENDING, "made": _now(), "name": name,
                         "description": description[:group_suggest.DESCRIPTION_CHARS], "saves": cluster,
                         "count": len(cluster), "examples": cluster[:3]}
    await asyncio.to_thread(save_state, memory_path, state)
    report.question = True
    return True
