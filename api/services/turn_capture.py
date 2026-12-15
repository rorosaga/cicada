"""Capture for a harness whose hooks post each turn's text (capture-everywhere).

Claude Code and Codex hand their Stop hook a transcript path, and
``transcript_capture`` re-reads the whole session on every firing. Cursor and
Gemini CLI hand their hooks a ``transcript_path`` too, but neither documents the
file's format, a confined root or the order its final message lands in — and
Cursor's may be null — so nothing proves which bytes are the person's and which
the final reply. Their hooks carry the words themselves, so those are used and
the transcript is never opened:

* **Cursor** — ``beforeSubmitPrompt`` carries ``prompt`` (the person's turn) and
  ``afterAgentResponse`` carries ``text`` (the agent's reply), each with the
  conversation's ``conversation_id`` and the run's ``generation_id``.
* **Gemini CLI** — ``AfterAgent`` carries ``prompt`` and ``prompt_response``
  (one whole exchange) with ``session_id``, and ``stop_hook_active`` when the
  turn is a retry of the same prompt.

The hook (``api/hooks/cursor.py``, ``api/hooks/capture.py --harness
gemini-cli``) posts those strings and nothing else; this module is the only
place they become an episode. The backend never opens a path for them.

The episode is the state. A posted turn is cleaned exactly like a transcript
turn (``transcript_extract.clean_turn``: code fences stripped, secrets scrubbed,
16k a turn, ruling 100), merged into the
turns the session's ONE episode already holds (G104), windowed by the same
session cap (``transcript_extract.window``: the head stays, the tail slides, the
middle is counted and marked), and written by ``transcript_capture.write_session``
— the same body, hash, sidecar and G110 metadata as a Stop-hook episode
(``capture_kind: transcript``). The kept turns' boundaries ride in ``hook_turns``
(offset, speaker, the hook's turn id, its time, the agent's model, a clipped
reply's gap) so the next firing can split the body back into turns exactly; a
body that does not re-render byte for byte from them is never rewritten
(``state_mismatch``).

Idempotent: a re-fired turn with the same id and the same cleaned text changes
nothing (``unchanged``); a later reply for the same Cursor ``generation_id``
replaces the earlier one, so only the run's final reply is kept (the G105 rule,
unverified against an installed Cursor: one ``afterAgentResponse`` per run is
equally fine). No LLM anywhere.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from loguru import logger

from api.services import (
    agent_catalog, continuity_sessions, demo_guard, episode_delete, episode_ids, evidence, markdown_parser, sensitive_flags,
    window_join,
)
from api.services import transcript_capture as tc, private_store
from api.services.transcript_extract import (
    _NOTE_LINE_RE, SESSION_CAP_CHARS, Conversation, Gap, Turn, clean_turn, window,
)

#: Harnesses whose hooks post turns. Each must also be in ``episode_title.PRODUCT``. ``claude-desktop``, ``claude-web``, ``chatgpt`` and ``gemini-web``'s turns are read
#: from the window by the Mac app (ruling 96, ``window_capture``), refused while the person's switch is off.
HARNESSES = ("cursor", "gemini-cli", "claude-desktop", "claude-web", "chatgpt", "gemini-web")
STATE_KEY = "hook_turns"
#: A hook-supplied turn id (Cursor's ``generation_id``): an opaque token, bounded.
_TURN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
SPEAKERS = ("user", "assistant")
#: The most a hook posts for one turn (it trims to this). Far above what the
#: cleaned turn keeps (16k / 2k), so code stripped before the cap still leaves
#: the words; a bound on the request, not a budget.
TEXT_MAX_CHARS = 256 * 1024
#: Ruling 32: a turn relayed by a hookless app's model through the remote connector. The episode records the
#: channel under this key, and declares ``evidence_kind: assistant`` — the person's words reached Cicada through a
#: model that may paraphrase, so they are never counted as the person's own (promotion, ruling-29 settling) until an
#: export of the same conversation upgrades the episode (``episode_staging``).
RELAY_KEY = "relay"
#: The shortest first message an export may be matched on: below this, two conversations could share it.
RELAY_MATCH_MIN = 24


def relay_match_key(text: str | None) -> str | None:
    """What a relayed conversation and its export are matched on: the cleaned first person message, case-folded,
    letters and digits only, its first 400 — a model relaying "verbatim" may still move spaces or punctuation. ``None``
    for a message too short to tell two conversations apart."""
    folded = re.sub(r"[\W_]+", "", (text or "").casefold())[:400]
    if len(folded) < RELAY_MATCH_MIN:
        return None
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()[:16]


@dataclass
class Posted:
    speaker: str
    text: str


def _refuse(harness: str, session_id: str, bank, reason: str, event) -> tc.CaptureResult:
    tc._record(harness, session_id, "refused", None, bank, reason, event=event)
    return tc.CaptureResult("refused", None, 0, 0, {}, reason=reason)


def _int(value) -> int:
    """A stored offset or count: a real non-negative integer, else ``ValueError``
    (a hand-written ``.inf``, a float, a bool or a string never becomes one)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("not an offset")
    return value


def _load(stored) -> tuple[list[Turn], list[str | None], Gap | None, bool] | None:
    """The kept turns, their hook ids and the gap, read back from the episode.
    ``None`` when the episode does not re-render byte for byte from its own
    ``hook_turns`` — hand-edited, hand-poisoned, or written by another writer — so
    a firing never rewrites a body it cannot account for and never answers 500."""
    try:
        return _load_strict(stored)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return None


def _load_strict(stored):
    fm, body = stored.frontmatter, stored.body
    entries = fm.get(STATE_KEY)
    if not isinstance(entries, list) or not entries or not all(isinstance(e, dict) for e in entries):
        return None
    gap = None
    gap_meta = fm.get("capture_gap")
    gap_at = dropped = None
    if gap_meta is not None:
        gap_at = _int(gap_meta["offset"])
        dropped = _int(gap_meta["dropped_turns"])
    offsets = [_int(e["offset"]) for e in entries]
    bounds = sorted(set(offsets + ([gap_at] if gap_at is not None else [])))
    turns: list[Turn] = []
    ids: list[str | None] = []
    for e, at in zip(entries, offsets):
        speaker = e.get("speaker")
        prefix = f"{speaker}: "
        # G255: a window episode may hold a line its app's model relayed (`window_join`), under its own marker.
        if (speaker not in SPEAKERS and not window_join.is_relayed_role(speaker)) or not body.startswith(prefix, at):
            return None
        later = [b for b in bounds if b > at]
        end = later[0] - 1 if later else len(body)
        gap_info = e.get("reply_gap")
        if gap_info is not None:
            # capture_meta reads both keys; a poisoned entry is a mismatch, not a 500.
            gap_info = {"offset": _int(gap_info["offset"]), "omitted_chars": _int(gap_info["omitted_chars"])}
        turn_id = e.get("id")
        if turn_id is not None and not (isinstance(turn_id, str) and _TURN_ID_RE.match(turn_id)):
            return None
        turns.append(Turn(role=speaker, text=body[at + len(prefix):end],
                          ts=e.get("at") if isinstance(e.get("at"), str) else None,
                          model=e.get("model") if isinstance(e.get("model"), str) else None, reply_gap=gap_info))
        ids.append(turn_id)
    if gap_at is not None:
        after = sum(1 for at in offsets if at < gap_at)
        gap = Gap(after=after, dropped=dropped, first_at=gap_meta.get("first_dropped_at"),
                  last_at=gap_meta.get("last_dropped_at"))
    probe = Conversation(harness="", session_id=None, cwd=None, started_at=None, ended_at=None,
                         turns=turns, gap=gap)
    if tc._body(probe) != body:
        return None
    flags = fm.get("capture_flags")
    clipped = bool(flags.get("first_request_clipped")) if isinstance(flags, dict) else False
    return turns, ids, gap, clipped


def _merge(turns: list[Turn], ids: list[str | None], posted: list[Posted], *, turn_id: str | None, retry: bool,
           now: str, model: str | None, counts: dict, host: str | None = None) -> bool:
    """Fold the posted turns into ``turns``/``ids`` in place; True when anything moved.

    Keyed (Cursor): a turn with the same id and speaker is replaced when its
    cleaned text differs, else left alone; a new reply lands right after its own
    prompt (a queued follow-up never splits a prompt from its answer), anything
    else is appended. Unkeyed (Gemini CLI, one whole exchange per firing): the
    same exchange again is a no-op, a retry of the last prompt replaces its
    reply, anything else is appended."""
    def cleaned(p: Posted, first: bool) -> Turn | None:
        turn, c = clean_turn(p.speaker, p.text, first=first, ts=now,
                             model=model if p.speaker == "assistant" else None, host=host)
        counts["scrubbed"] += c["scrubbed"]
        counts["truncated_turns"] += c["truncated_turns"]
        if turn is not None and c["first_request_clipped"]:
            counts["first_request_clipped"] = True
        return turn

    def has_user(seq) -> bool:
        return any(t.role == "user" for t in seq)

    changed = False
    if turn_id is not None:
        for p in posted:
            idx = next((i for i, (t, k) in enumerate(zip(turns, ids)) if k == turn_id and t.role == p.speaker), None)
            first = p.speaker == "user" and not has_user(turns[:idx] if idx is not None else turns)
            turn = cleaned(p, first)
            if turn is None:
                continue
            if idx is not None:
                if turns[idx].text == turn.text:
                    continue
                turns[idx] = turn
            elif p.speaker == "assistant" and (j := next((i for i, (t, k) in enumerate(zip(turns, ids))
                                                          if k == turn_id and t.role == "user"), None)) is not None:
                turns.insert(j + 1, turn)
                ids.insert(j + 1, turn_id)
            else:
                turns.append(turn)
                ids.append(turn_id)
            changed = True
        return changed

    new: list[Turn] = []
    for p in posted:
        turn = cleaned(p, p.speaker == "user" and not has_user(turns) and not has_user(new))
        if turn is not None:
            new.append(turn)
    if not new:
        return False
    tail = turns[-len(new):]
    if len(tail) == len(new) and all(a.role == b.role and a.text == b.text for a, b in zip(tail, new)):
        return False
    user = next((t for t in new if t.role == "user"), None)
    reply = next((t for t in new if t.role == "assistant"), None)
    if retry and user is not None and reply is not None:
        last_user = max((i for i, t in enumerate(turns) if t.role == "user"), default=None)
        if last_user is not None and turns[last_user].text == user.text:
            del turns[last_user + 1:]
            del ids[last_user + 1:]
            turns.append(reply)
            ids.append(None)
            return True
    turns.extend(new)
    ids.extend([None] * len(new))
    return True


def _entries(conv: Conversation, ids: list[str | None]) -> list[dict]:
    out = []
    for at, turn, key in zip(tc._turn_offsets(conv), conv.turns, ids):
        entry: dict = {"offset": at, "speaker": turn.role}
        if key:
            entry["id"] = key
        if turn.ts:
            entry["at"] = turn.ts
        if turn.model:
            entry["model"] = turn.model
        if turn.reply_gap:
            entry["reply_gap"] = dict(turn.reply_gap)
        out.append(entry)
    return out


def _relayed_marker(relay: dict) -> str:
    from api.remote.catalog import APPS

    known = APPS.get(str(relay.get("app") or ""))
    return f"relayed [{known.label if known is not None else 'app'}]"


def _after_import(memory_path: Path, path: Path, stored, posted: list[Posted], relay: dict | None, *,
                  said_at: str | None, key: str = RELAY_KEY) -> tc.CaptureResult:
    """Ruling 58 (owner, 2026-11-04): a chat continued after its one-time import keeps its later turns in the same
    episode (one conversation for every count, G104): the imported part stays the person's own, each later turn is
    marked as relayed, never theirs (`episode_staging.append_relayed`). The handle still finds this episode by its
    session. Idempotent like every turn writer: a reply the episode already holds is not added, and a message that is the
    last person's turn with no new reply is a re-send, even of one the export brought.

    ``key`` ``window`` (ruling 96, ``relay`` None): a window-read chat continued after its import; its later person turns
    are the person's own ``user:``, read verbatim, never marked as relayed."""
    from api.services import episode_staging as staging

    fm, body = stored.frontmatter, stored.body
    episode_id = str(fm.get("id") or path.stem)
    now = said_at or episode_ids.utc_now_iso()
    spans = evidence.turns(body)
    words = [(t, staging._turn_key(body[t.content_start:t.end])) for t in spans if t.marker]
    replies = {w for t, w in words if t.marker in ("assistant", "ai")}
    person = [w for t, w in words if t.role == "user" or t.marker.startswith("relayed")]
    marker, speaker = (_relayed_marker(relay), "relayed") if relay is not None else ("user", "user")
    cleaned = [(p, clean_turn(p.speaker, p.text, first=False, ts=now)[0]) for p in posted]
    # G235: text the person took out stays out, though the app's model still says it, and a re-send still reads as one.
    sensitive_flags.reapply_conversation(SimpleNamespace(turns=[t for _, t in cleaned if t is not None]), fm)
    # Ruling 98 (4): a turn naming something the person deleted is masked before it is stored.
    from api.services import delete_tombstone

    delete_tombstone.mask_turns([t for _, t in cleaned if t is not None], memory_path)
    rows: list[dict] = []
    new_reply = False
    for p, turn in cleaned:
        if turn is None:
            continue
        said = staging._turn_key(turn.text)
        if p.speaker == "assistant":
            if said not in replies:
                new_reply = True
                rows.append({"marker": "assistant", "speaker": "assistant", "text": turn.text, "ts": now})
        elif new_reply or not person or said != person[-1]:
            rows.append({"marker": marker, "speaker": speaker, "text": turn.text, "ts": now})
    if not rows:
        return tc.CaptureResult("unchanged", episode_id, 0, 0, {})
    grown = len(body) - fm[key]["tail_at"] if staging.has_relayed_tail(fm, key) else 0
    if grown + sum(len(r["text"]) for r in rows) > SESSION_CAP_CHARS:
        return tc.CaptureResult("capped", episode_id, 0, 0, {})
    before = tc._bytes_if(memory_path, path)
    staging.append_relayed(path, fm, body, rows, at=now, project=relay.get("project") if relay is not None else None,
                           key=key)
    if before is not None:
        tc.capture_commit.note_written(memory_path, path, before=before)
    logger.info(f"capture: updated {episode_id} after its import with {len(rows)} later turns, re-queued")
    return tc.CaptureResult("updated", episode_id, 0, 0, {})


#: Ruling 57: how recently the app's other door must have written for this to be that door's same conversation.
ELSEWHERE_WINDOW_S = 600


def _elsewhere_in(path: Path, relay: dict, said: set[str], now) -> str | None:
    from datetime import datetime, timezone

    stored = markdown_parser.parse(path)
    fm = stored.frontmatter
    other = fm.get(RELAY_KEY)
    if not isinstance(other, dict) or other.get("app") != relay.get("app") or other.get("channel") == relay.get("channel"):
        return None
    at = datetime.fromisoformat(str(fm.get("last_turn_at")).replace("Z", "+00:00"))
    if abs((now - at.astimezone(timezone.utc)).total_seconds()) > ELSEWHERE_WINDOW_S:
        return None
    state = _load(stored)       # the kept turns, by the episode's own offsets
    if state is None or not any(t.role == "user" and t.text in said for t in state[0]):
        return None
    return str(fm.get("id") or path.stem)


def _kept_elsewhere(episodes_dir: Path, relay: dict, first: str | None, said_at: str) -> str | None:
    """A connector added on claude.ai also shows in the desktop app beside its local connection, and both ask the model
    to relay. The id of the episode the app's other door holds for this conversation, so it stays one episode: one of
    that door's person turns, written in the last minutes, is this message whole (a model calling both, or one that went
    on calling after it was told to stop), measured from when this turn was said, so a turn that waited in an outbox still
    finds its copy. Only the person's whole turn counts: a reply that offers a prompt to paste, or
    a turn that quotes this message inside a longer one, is another conversation. ``None`` for a message too short to tell
    apart (the match key's 24 characters). Runs under the episode lock, so two doors called together cannot both start
    one. Reads other episodes of the day: whatever is wrong with one of them (a hand edit's YAML, a body that is not a
    mapping, a bad stamp) is no reason to lose this turn, so any failure there means that file says nothing."""
    from datetime import datetime, timedelta, timezone

    if relay_match_key(first) is None:
        return None
    # The same words as a later turn would keep them, however the other door held them (16k either way since ruling 100;
    # a turn stored under the old 2k cap, before 2026-12-04, is not matched by a longer message).
    later, _ = clean_turn("user", first, first=False)
    said = {first} | ({later.text} if later is not None else set())
    now = datetime.fromisoformat(said_at.replace("Z", "+00:00")).astimezone(timezone.utc)
    for offset in (0, -1, 1):       # an episode id carries the conversation's local day
        day = (now + timedelta(days=offset)).date().isoformat()
        for path in private_store.paths(episodes_dir, f"ep_{day}*.md"):
            try:
                found = _elsewhere_in(path, relay, said, now)
            except Exception:  # noqa: BLE001 - see the docstring; transcript_capture's own scan does the same
                continue
            if found is not None:
                return found
    return None


def _conversation(harness: str, sid: str, cwd: str | None, kept: list[Turn], ids: list[str | None], gap: Gap | None,
                  counts: dict) -> tuple[Conversation, list[str | None]]:
    """The kept turns, windowed by the session cap, as the conversation ``write_session`` writes, and their ids."""
    key = {id(t): k for t, k in zip(kept, ids)}
    kept, gap = window(kept, gap)
    ids = [key[id(t)] for t in kept]
    stamps = [t.ts for t in kept if t.ts]
    users = sum(1 for t in kept if t.role == "user")
    conv = Conversation(
        harness=harness, session_id=sid, cwd=cwd,
        started_at=stamps[0] if stamps else None, ended_at=stamps[-1] if stamps else None,
        turns=kept, last_seen_at=stamps[-1] if stamps else None, gap=gap,
        summary={
            "kept": {"user": users, "assistant": len(kept) - users},
            "dropped_blocks": {}, "dropped_messages": {},
            "truncated_turns": counts["truncated_turns"], "scrubbed": counts["scrubbed"],
            "session_cap_hit": gap is not None, "refused_turns": gap.dropped if gap else 0,
            "note_like_turns": sum(1 for t in kept if t.role == "user" and _NOTE_LINE_RE.search(t.text)),
            "first_request_clipped": counts["first_request_clipped"],
        },
    )
    return conv, ids


# ── G255: one conversation read from its window and relayed by its app's model is one episode (`window_join`) ────

def _aware(said_at: str | None):
    """When these turns were said, as aware UTC: the writers' own clock, so a match and a stamp never disagree."""
    return window_join._when(said_at or episode_ids.utc_now_iso())


def _person_text(posted: list[Posted]) -> list[str]:
    """The posted person messages as an episode keeps them, so two doors' copies compare like for like."""
    out = []
    for p in posted:
        if p.speaker == "user":
            turn, _ = clean_turn("user", p.text, first=False)
            if turn is not None:
                out.append(turn.text)
    return out


def _window_home(memory_path: Path, episodes_dir: Path, relay: dict, sid: str, stored, posted: list[Posted],
                 said_at: str | None) -> Path | None:
    """The window episode this relayed turn belongs in: the one its folded relay episode points at, else (a relayed
    chat's first turn) the window episode tied to this handle or holding this message."""
    if stored is not None:
        into = window_join.kept_in(stored.frontmatter)
        path = episodes_dir / f"{into}.md" if into else None
        return path if path is not None and path.is_file() else None
    said = _person_text(posted)
    return window_join.window_for_relay(memory_path, relay.get("app"), sid, said[-1] if said else None,
                                        _aware(said_at))


def _tie(path: Path, handle: str) -> None:
    """Record that the relay's ``handle`` is kept in this window episode, so its later turns find it (metadata only)."""
    from api.services import window_capture

    stored = markdown_parser.parse(path)
    record = stored.frontmatter.get(window_capture.KEY)
    if not isinstance(record, dict) or handle in (record.get("relays") or ()):
        return
    fm = dict(stored.frontmatter)
    fm[window_capture.KEY] = {**record, "relays": [*(record.get("relays") or ()), handle]}
    markdown_parser.write(path, fm, stored.body)


def _relay_into_window(memory_path: Path, home: Path, posted: list[Posted], relay: dict, handle: str, *,
                       said_at: str | None, bank: str | None, hook_event, utc_offset_minutes) -> tc.CaptureResult:
    """A relayed turn kept in the window's episode of the same chat: nothing when the window holds it, else the
    person's line under the relayed marker (`window_join.add_relayed`); the handle tied to the episode either way."""
    from api.services import window_capture

    stored = markdown_parser.parse(home)
    fm = stored.frontmatter
    harness, wsid = str(fm.get("harness") or ""), str(fm.get("session_id") or "")
    if episode_delete.is_deleted(fm):
        return tc.CaptureResult("deleted", None, 0, 0, {})
    if window_capture.upgraded(fm):
        result = _after_import(memory_path, home, stored, posted, relay, said_at=said_at, key=window_capture.KEY)
        _tie(home, handle)
        return result
    state = _load(stored)
    if state is None:
        return _refuse(harness, wsid, bank, "state_mismatch", hook_event)
    kept, ids, gap, clipped = state
    now = said_at or episode_ids.utc_now_iso()
    window_join.add_relayed(kept, ids, posted, marker=_relayed_marker(relay), now=now)
    counts = {"scrubbed": 0, "truncated_turns": 0, "first_request_clipped": clipped}
    conv, ids = _conversation(harness, wsid, None, kept, ids, gap, counts)
    record = fm.get(window_capture.KEY) or {}
    extra = {STATE_KEY: _entries(conv, ids),
             **window_capture.episode_extra(str(record.get("app")),
                                            next((t.text for t in conv.turns if t.role == "user"), None),
                                            prior=record, relays=[handle])}
    return tc.write_session(memory_path, harness=harness, session_id=wsid, conv=conv, existing=home, cwd=None,
                            bank=bank, effort=None, bank_paths=None, hook_event=hook_event, registry_workspace=None,
                            extra=extra, stored=stored, utc_offset_minutes=utc_offset_minutes)


def _relay_turns(path: Path) -> tuple[str, dict, list[Turn]] | None:
    """A relay episode to fold: its handle, its relay record and its turns (the person's still under ``user``)."""
    stored = markdown_parser.parse(path)
    state = _load(stored)
    relay = stored.frontmatter.get(RELAY_KEY)
    handle = stored.frontmatter.get("session_id")
    if state is None or not isinstance(relay, dict) or not handle:
        return None
    return str(handle), relay, state[0]


def _fold_relay(memory_path: Path, window_app: str, kept: list[Turn], ids: list[str | None], posted: list[Posted],
                said_at: str | None) -> tuple[str, Path] | None:
    """A relay episode of this chat that nothing has read: its turns the window lacks join the window's, in order.
    ``(handle, its path)``, retired once the window's episode is written; ``None`` when there is none."""
    path = window_join.relay_to_fold(memory_path, window_app, _person_text(posted), _aware(said_at))
    found = _relay_turns(path) if path is not None else None
    if found is None:
        return None
    handle, relay, turns = found
    window_join.fold_turns(kept, ids, turns, marker=_relayed_marker(relay))
    return handle, path


def _window_after_import(memory_path: Path, window_app: str, path: Path, stored, posted: list[Posted],
                         said_at: str | None) -> tc.CaptureResult:
    """A window turn of a chat an export already upgraded (ruling 58's tail). A relay episode of the same chat that
    nothing has read joins the tail first, relayed, less the window's own turn, which follows as the person's."""
    from api.services import window_capture

    rpath = window_join.relay_to_fold(memory_path, window_app, _person_text(posted), _aware(said_at))
    found = _relay_turns(rpath) if rpath is not None else None
    if found is not None:
        handle, relay, turns = found
        own = {window_join.words(t) for t in _person_text(posted)}
        earlier = [Posted(t.role, t.text) for t in turns]
        cut = next((i for i, t in enumerate(earlier) if t.speaker == "user" and window_join.words(t.text) in own),
                   len(earlier))
        if earlier[:cut]:
            _after_import(memory_path, path, stored, earlier[:cut], relay, said_at=said_at, key=window_capture.KEY)
            stored = markdown_parser.parse(path)
    result = _after_import(memory_path, path, stored, posted, None, said_at=said_at, key=window_capture.KEY)
    if found is not None:
        _tie(path, found[0])
        window_join.retire(rpath, str(markdown_parser.parse(path).frontmatter.get("id") or path.stem),
                           at=said_at or episode_ids.utc_now_iso())
    return result


def capture_turns(
    memory_path: Path,
    *,
    harness: str,
    session_id: str,
    turns: list[Posted],
    turn_id: str | None = None,
    retry: bool = False,
    model: str | None = None,
    cwd: str | None = None,
    keep_assistant: bool = True,
    bank: str | None = None,
    bank_paths: tuple | None = None,
    hook_event: str | None = None,
    relay: dict | None = None,
    utc_offset_minutes: int | None = None,
    host: str | None = None,
    device: str | None = None,
    said_at: str | None = None,
    earlier: list[Posted] | None = None,
) -> tc.CaptureResult:
    """Merge the posted turns into the session's one episode and write it.

    ``relay`` (rulings 32, 57) marks turns a hookless app's model relayed: ``{app, connector, channel}``. Any catalog
    harness is then accepted, the episode carries the channel and ``evidence_kind: assistant``, an episode an export
    already upgraded keeps its later turns after the imported part (ruling 58, :func:`_after_import`), and a first turn
    the app's other connection just kept writes nothing (``elsewhere``, :func:`_kept_elsewhere`).
    ``utc_offset_minutes`` (ruling 34): a client's UTC offset, so a new episode's id carries the person's day.
    ``host`` (G228): the app that launched the harness, a label on the episode (``transcript_capture.host_extra``).
    ``earlier``: what a relayed chat said before its first relayed turn (an app's model starts when Cicada first comes
    up); kept only when this call starts the episode, ahead of ``turns``.
    ``said_at`` (rulings 34, 39): when these turns were said, for a turn that waited in an outbox; else now.

    ``status`` is ``transcript_capture``'s vocabulary: ``refused`` (a demo bank,
    a bad harness, session or turn id, or ``state_mismatch``; nothing written),
    ``empty`` (nothing survived cleaning and there is no episode yet),
    ``created``, ``updated`` (re-queued for Sleep), ``unchanged``, ``metadata``."""
    if demo_guard.is_demo(memory_path):
        return _refuse(harness, session_id, bank, "demo_bank", hook_event)
    if harness not in HARNESSES and relay is None:
        return _refuse(harness, session_id, bank, "bad_harness", hook_event)
    from api.services import window_capture

    window_app = window_capture.app_of(harness) if relay is None else None
    # The switch is this Mac's: a turn another computer's app read from its own window is that computer's to allow.
    if window_app is not None and device is None and not window_capture.enabled(window_app):
        return _refuse(harness, session_id, bank, window_capture.REFUSAL, hook_event)
    sid = (session_id or "").strip()
    if not tc._SESSION_ID_RE.match(sid):
        return _refuse(harness, session_id, bank, "bad_session_id", hook_event)
    if turn_id is not None and not _TURN_ID_RE.match(turn_id):
        return _refuse(harness, sid, bank, "bad_turn_id", hook_event)
    posted = [p for p in turns if p.speaker in SPEAKERS and (keep_assistant or p.speaker == "user")]
    use_registry = bank_paths is not None and harness in continuity_sessions.HARNESSES
    registry_workspace = None
    if use_registry:
        row = continuity_sessions.get(memory_path, harness, sid, bank_paths=bank_paths) or {}
        registry_workspace = row.get("workspace_identity") or {}

    episodes_dir = private_store.folder(memory_path)
    with tc._lock, episode_ids.episode_lock(episodes_dir):
        existing = tc._find_session_episode(episodes_dir, harness, sid)
        stored = markdown_parser.parse(existing) if existing is not None else None
        if stored is not None and episode_delete.is_deleted(stored.frontmatter):
            tc._record(harness, sid, "unchanged", None, bank, None, event=hook_event)
            return tc.CaptureResult("deleted", None, 0, 0, {})   # ruling 97: deleted, and later turns stay out
        if relay is not None and window_join.family(relay.get("app")):
            home = _window_home(memory_path, episodes_dir, relay, sid, stored, posted, said_at)
            if home is not None:
                return _relay_into_window(memory_path, home, posted, relay, sid, said_at=said_at, bank=bank,
                                          hook_event=hook_event, utc_offset_minutes=utc_offset_minutes)
        if relay is not None and stored is not None and isinstance(stored.frontmatter.get(RELAY_KEY), dict) \
                and stored.frontmatter[RELAY_KEY].get("upgraded_at"):
            return _after_import(memory_path, existing, stored, posted, relay, said_at=said_at)
        if window_app is not None and stored is not None and window_capture.upgraded(stored.frontmatter):
            return _window_after_import(memory_path, window_app, existing, stored, posted, said_at)
        if stored is not None:
            state = _load(stored)
            if state is None:
                return _refuse(harness, sid, bank, "state_mismatch", hook_event)
            kept, ids, gap, clipped = state
        else:
            kept, ids, gap, clipped = [], [], None, False
            if relay is not None and earlier:
                posted = [p for p in earlier if p.speaker in SPEAKERS and (keep_assistant or p.speaker == "user")] + posted
        counts = {"scrubbed": 0, "truncated_turns": 0, "first_request_clipped": clipped}
        now = said_at or episode_ids.utc_now_iso()
        # G228: T3 Code's envelopes are unwrapped only under its host — the hook's word, else the episode's own.
        strip_host = None if relay is not None else (
            agent_catalog.clean_host(host)
            or agent_catalog.clean_host(stored.frontmatter.get("host") if stored is not None else None))
        folded = None
        if window_app is not None:
            # G255: the window's turn takes the place of its relayed copy, and a relay episode of this chat joins it.
            window_join.adopt(kept, ids, next((p.text for p in posted if p.speaker == "user"), None), turn_id)
        _merge(kept, ids, posted, turn_id=turn_id, retry=retry, now=now, model=model, counts=counts,
               host=strip_host)
        if window_app is not None:
            folded = _fold_relay(memory_path, window_app, kept, ids, posted, said_at)
        if relay is not None and stored is None:
            # This turn's own message, never an earlier one: the other door's copy was written in the last minutes.
            other = _kept_elsewhere(episodes_dir, relay, next((t.text for t in reversed(kept) if t.role == "user"), None),
                                    now)
            if other is not None:
                return tc.CaptureResult("elsewhere", other, 0, 0, {})
        conv, ids = _conversation(harness, sid, cwd, kept, ids, gap, counts)
        kept = conv.turns
        extra: dict = {STATE_KEY: _entries(conv, ids)}
        if relay is not None:
            first = next((t.text for t in kept if t.role == "user"), None)
            # Ruling 45 addendum: the app's word on the project, once said, stays until it says another.
            before = stored.frontmatter.get(RELAY_KEY) if stored is not None else None
            said = relay.get("project") or (before.get("project") if isinstance(before, dict) else None)
            extra = {"evidence_kind": "assistant",
                     RELAY_KEY: {**{k: v for k, v in relay.items() if v is not None and k != "project"},
                                 **({"project": said} if said else {}),
                                 "first": relay_match_key(first)},
                     **extra}
        if relay is None:
            extra.update(tc.host_extra(host) or {})
        if window_app is not None:
            extra.update(window_capture.episode_extra(
                window_app, next((t.text for t in kept if t.role == "user"), None),
                prior=stored.frontmatter.get(window_capture.KEY) if stored is not None else None,
                relays=[folded[0]] if folded is not None else ()))
        result = tc.write_session(memory_path, harness=harness, session_id=sid, conv=conv, existing=existing,
                                  cwd=cwd, bank=bank, effort=None, bank_paths=bank_paths if use_registry else None,
                                  hook_event=hook_event, registry_workspace=registry_workspace,
                                  extra=extra, stored=stored, utc_offset_minutes=utc_offset_minutes)
        if folded is not None and result.episode_id:
            window_join.retire(folded[1], result.episode_id, at=now)
    if relay is None:
        tc.saw_host(host, result, device=device)
    return result
