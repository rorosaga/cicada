"""Open decisions: a question an agent puts to the person, waiting on them for a short time (owner 2026-12-01).

The owner's words: a queue of questions "that maybe I can answer with an agent of another provider, for example this
chat you ask me my decision on x thing, with several options or my own insight. I should see that's an open issue, and
when I talk to ChatGPT about cicada, it can see that this is open. This shouldn't be open for life tho."

**One inbox.** A decision is an inbox question of its own kind (``decision``), a file in ``inbox/`` like every other, so
it is answered through the same resolver, by the person's tap in the app or by any connected agent relaying what they
said (``cicada_resolve_inbox``, with their words as a quote). It differs from Sleep's questions in three ways:

* **An agent asked it, on purpose,** about its own work: the question, the options, the one it recommends and why, and
  the conversation it came from (``asked_by``: the harness, the session, the connector's app). Never about a page.
* **It does not last.** It expires (:data:`DEFAULT_HOURS`, an asker may set fewer, at most :data:`MAX_HOURS`). It also
  closes when it is answered anywhere, or when the asker closes it: it went ahead with its recommendation
  (``went_ahead``) or no longer needs it (``withdrawn``). Only the asking conversation closes it (its session, or the
  same ``ref`` through the local API).
* **It sits above the other questions,** in the app and on every agent door: an agent is waiting and it ends.

**What a closed decision leaves.** The file moves to ``inbox/decided/<id>.md`` with its outcome (``answered``,
``expired``, ``went_ahead``, ``withdrawn``), so the asker can read the answer later (`cicada_check_nudges(mode=
"decisions")`, ``GET /decisions``) and the app can list what was decided. An answer is also one small episode for
Sleep: the asker's question as the asker's turn, then the answer — the person's own turn when they gave it in the app,
the relaying agent's turn when an agent carried it (never the person's verbatim words, review B1 of 2026-10-14). So
what the person decided becomes memory, with its provenance. An expiry or a close says nothing the person said: no
episode.

Committed in the bank like every inbox write. Nothing here calls a model.
"""
from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from loguru import logger
from api.services import private_store

KIND = "decision"
#: Three days unless the asker says less (owner: "this shouldn't be open for life").
DEFAULT_HOURS = 72
MAX_HOURS = 14 * 24
MIN_HOURS = 1
MAX_OPTIONS = 6
DECIDED_DIR = "decided"
OUTCOMES = ("answered", "expired", "went_ahead", "withdrawn", "answered_elsewhere")
#: ``answered_elsewhere``: the person's answer reached the asker another way (a coordinator relayed it by hand).
CLOSE_OUTCOMES = ("went_ahead", "withdrawn", "answered_elsewhere")
#: How long an answered decision is shown back to the agent that asked (``mode="decisions"``).
ANSWER_SHOWN_DAYS = 7
TRIGGER_ASK = "decision/ask"
TRIGGER_CLOSE = "decision/close"
TRIGGER_EXPIRE = "cicada/decision-expired"
SHAPE = "decision1"
_KEYS = "abcdef"
_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,79}$")
_LOCK = threading.RLock()


class DecisionError(ValueError):
    """An ask or a close that cannot be done; the message is the sentence to say."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(at: datetime) -> str:
    return at.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_time(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _words(text, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _ref(value) -> str | None:
    text = str(value or "").strip()
    return text if _REF.match(text) else None


def decided_dir(memory_path: Path) -> Path:
    return Path(memory_path) / "inbox" / DECIDED_DIR


def _rel(path: Path, memory_path: Path) -> str:
    return Path(path).relative_to(Path(memory_path)).as_posix()


def is_open(fm: dict, now: datetime | None = None) -> bool:
    """A decision file still waiting: not past its expiry (an expired one reads as closed before the hourly
    :func:`tend` moves it)."""
    end = parse_time(fm.get("expires_at"))
    return end is None or end > (now or _now())


def options_from(raw: list, recommend) -> tuple[list[dict], str | None]:
    """``[{key, label}]`` from the asker's options (strings, or ``{label}``/``{key, label}``), and the recommended key:
    ``recommend`` may be a key, an option's label, or its 1-based number."""
    out: list[dict] = []
    for value in raw or []:
        label = _words(value.get("label") if isinstance(value, dict) else value, 160)
        if label and label.casefold() not in {o["label"].casefold() for o in out}:
            out.append({"key": _KEYS[len(out)], "label": label})
        if len(out) == MAX_OPTIONS:
            break
    pick = str(recommend or "").strip()
    key = None
    if pick:
        for o in out:
            if pick == o["key"] or pick.casefold() == o["label"].casefold():
                key = o["key"]
        if key is None and pick.isdigit() and 1 <= int(pick) <= len(out):
            key = out[int(pick) - 1]["key"]
    return out, key


def _same_question(a: str, b: str) -> bool:
    fold = lambda s: re.sub(r"\W+", " ", s.casefold()).strip()  # noqa: E731
    return fold(a) == fold(b)


def ask(memory_path: Path, *, question: str, options: list | None = None, recommend=None, why: str | None = None,
        expires_in_hours: float | None = None, asked_by: dict | None = None, ref: str | None = None,
        now: datetime | None = None) -> tuple[str, bool]:
    """Write one open decision; ``(inbox path relative to the bank, created)``. The same question still open from the
    same conversation (session or ``ref``) is that one, not a second (``created`` False). Raises :class:`DecisionError`."""
    from api.models.schemas import RequiredInput
    from api.services import inbox_service, markdown_parser

    memory_path = Path(memory_path)
    now = now or _now()
    question = _words(question, 400)
    if len(question) < 8:
        raise DecisionError("Nothing asked: say the question in `question`, as the person will read it.")
    opts, rec = options_from(options or [], recommend)
    if recommend and rec is None and not opts:
        # A recommendation with no list (a coordinator's "DECISION: … | RECOMMEND: …") is the one option offered; the
        # person can always answer in their own words.
        opts, rec = options_from([recommend], recommend)
    if len(opts) == 1 and rec is None:
        raise DecisionError("Nothing asked: give two options or more, or none (the person answers in their words).")
    if recommend and rec is None:
        raise DecisionError("Nothing asked: `recommend` must name one of the options (its words or its number).")
    hours = DEFAULT_HOURS if expires_in_hours in (None, "") else float(expires_in_hours)
    hours = max(MIN_HOURS, min(MAX_HOURS, hours))
    who = {k: _words(v, 120) for k, v in (asked_by or {}).items() if v and k in ("author", "session_id", "harness",
                                                                                  "app", "device", "title")}
    ref = _ref(ref)
    inbox_dir = memory_path / "inbox"
    with _LOCK:
        for path in sorted(inbox_dir.glob("inbox-*.md")):
            try:
                fm = markdown_parser.parse(path, ledger=False).frontmatter
            except Exception:  # noqa: BLE001 — an unreadable file is not this question
                continue
            if fm.get("kind") != KIND or not is_open(fm, now):
                continue
            mine = (ref and fm.get("ref") == ref) or (
                who.get("session_id") and (fm.get("asked_by") or {}).get("session_id") == who["session_id"])
            if mine and _same_question(str(fm.get("question") or ""), question):
                return _rel(path, memory_path), False
        needs = RequiredInput.choice if opts else RequiredInput.freetext
        fm = {"kind": KIND, "required_input": needs.value, "status": "pending", "priority": 1.0,
              "title": question, "question": question, "options": opts, "allow_other": True, "allow_defer": False,
              "created_date": now.date().isoformat(), "asked_at": _iso(now),
              "expires_at": _iso(now + timedelta(hours=hours)), "asked_by": who,
              "trigger": TRIGGER_ASK}
        if rec:
            fm["recommended_key"] = rec
        if why:
            fm["why"] = _words(why, 400)
        if ref:
            fm["ref"] = ref
        if who.get("author"):
            fm["proposed_by"] = who["author"]
        body = question + ("\n\n" + fm["why"] if fm.get("why") else "") + "\n"
        inbox_dir.mkdir(parents=True, exist_ok=True)
        for _ in range(50):
            path = inbox_dir / f"inbox-{inbox_service.next_inbox_num(inbox_dir):03d}.md"
            try:
                markdown_parser.write_new(path, fm, body)
            except FileExistsError:
                continue
            return _rel(path, memory_path), True
    raise DecisionError("The inbox is busy; ask again.")


def _record(memory_path: Path, path: Path, fm: dict, body: str, outcome: str, extra: dict) -> str:
    """Move an open decision to ``inbox/decided/`` with its outcome; the path written, relative to the bank."""
    from api.services import markdown_parser

    out = decided_dir(memory_path) / path.name
    out.parent.mkdir(parents=True, exist_ok=True)
    markdown_parser.write(out, {**fm, "status": "closed", "outcome": outcome, **extra}, body)
    path.unlink(missing_ok=True)
    return _rel(out, memory_path)


def _find_open(memory_path: Path, item_id: str):
    from api.services import markdown_parser

    if not re.fullmatch(r"inbox-\d{1,6}", item_id or ""):
        raise DecisionError("No such decision: the id looks like 'inbox-001'.")
    path = Path(memory_path) / "inbox" / f"{item_id}.md"
    if not path.is_file():
        raise DecisionError(f"No open decision {item_id}.")
    parsed = markdown_parser.parse(path, ledger=False)
    if parsed.frontmatter.get("kind") != KIND:
        raise DecisionError(f"{item_id} is not a decision.")
    return path, dict(parsed.frontmatter), parsed.body


def close(memory_path: Path, item_id: str, outcome: str, *, session_id: str | None = None, ref: str | None = None,
          note: str | None = None, now: datetime | None = None) -> list[str]:
    """The asker closes its own decision: it went ahead (``went_ahead``) or no longer needs it (``withdrawn``). Only the
    conversation that asked (its session, or its ``ref``). The paths written. Raises :class:`DecisionError`."""
    if outcome not in CLOSE_OUTCOMES:
        raise DecisionError(f"Nothing closed: outcome is one of {', '.join(CLOSE_OUTCOMES)}.")
    with _LOCK:
        path, fm, body = _find_open(memory_path, item_id)
        asker = (fm.get("asked_by") or {}).get("session_id")
        mine = (session_id and asker == session_id) or (_ref(ref) and fm.get("ref") == _ref(ref))
        if not mine:
            raise DecisionError(f"Nothing closed: {item_id} was asked by another conversation; only it closes it.")
        extra = {"closed_at": _iso(now or _now())}
        if note:
            extra["close_note"] = _words(note, 300)
        written = _record(memory_path, path, fm, body, outcome, extra)
    return [_rel(path, memory_path), written]


def answer(memory_path: Path, path: Path, fm: dict, body: str, *, option_key: str | None, words: str | None,
           relayed_by: str | None, relay_episode: str | None, session_id: str | None = None,
           now: datetime | None = None) -> tuple[list[str], str | None]:
    """The person's answer (``inbox_service``'s resolver calls this): the record in ``inbox/decided/`` and the answer's
    episode for Sleep. ``relayed_by`` names the agent that carried it (its words are the agent's account, already kept
    as ``relay_episode``); without it the person answered in the app. ``(paths written, episode id)``. Raises
    :class:`DecisionError` for an unknown option or an empty answer."""
    from api.services import episode_ids, episode_staging

    memory_path = Path(memory_path)
    now = now or _now()
    opts = {o.get("key"): o.get("label") for o in fm.get("options") or [] if isinstance(o, dict)}
    key = (option_key or "").strip() or None
    if key is not None and key not in opts:
        raise DecisionError(f"Unknown option '{key}': one of {', '.join(opts) or 'none (answer in words)'}.")
    words = _words(words, 2000) or None
    if key is None and words is None:
        raise DecisionError("Pick an option or answer in words.")
    label = opts.get(key) if key else None
    said = label if not words else (f"{label}. {words}" if label else words)
    asked = fm.get("asked_by") or {}
    by = _ref(relayed_by)
    turns = [
        episode_staging.Turn(text=_question_text(fm), speaker="assistant", ts=str(fm.get("asked_at") or _iso(now))),
        episode_staging.Turn(text=said, speaker="assistant" if by else "user", ts=_iso(now)),
    ]
    extra = {"decision": path.stem, "evidence_kind": "assistant" if by else "user",
             "harness": asked.get("harness") or asked.get("author") or None}
    if asked.get("session_id"):
        extra["session_id"] = asked["session_id"]
    if by:
        extra["relayed_by"] = by
        if relay_episode:
            extra["relay_episode"] = relay_episode
    draft = episode_staging.EpisodeDraft(
        title=f"Decision: {_words(fm.get('question'), 90)}", source_id=f"decision:{path.stem}:{_iso(now)}",
        timestamp=_iso(now), original_date=episode_ids.id_day(now), source="decision", origin="inbox",
        turns=turns, extra={k: v for k, v in extra.items() if v}, queue_for_sleep=True, writer="decision")
    result = episode_staging.stage([draft], private_store.folder(memory_path), bank=memory_path.name)
    episode = result.episode_ids.get(draft.source_id)
    answer_rec = {"option_key": key, "label": label, "words": words, "via": by or "app", "at": _iso(now)}
    if session_id and by:
        answer_rec["session_id"] = session_id
    with _LOCK:
        written = _record(memory_path, path, fm, body, "answered",
                          {"answer": {k: v for k, v in answer_rec.items() if v}, "closed_at": _iso(now),
                           **({"answer_episode": episode} if episode else {})})
    paths = [_rel(path, memory_path), written]
    if episode:
        paths.append(private_store.rel(episode))
    return paths, episode


def _question_text(fm: dict) -> str:
    lines = [str(fm.get("question") or "")]
    rec = fm.get("recommended_key")
    for o in fm.get("options") or []:
        if isinstance(o, dict):
            lines.append(f"- {o.get('label')}" + (" (recommended)" if o.get("key") == rec else ""))
    if fm.get("why"):
        lines.append(f"Why: {fm['why']}")
    return "\n".join(lines)


def expired(memory_path: Path, now: datetime | None = None) -> list[Path]:
    from api.services import markdown_parser

    now = now or _now()
    out = []
    for path in sorted((Path(memory_path) / "inbox").glob("inbox-*.md")):
        try:
            fm = markdown_parser.parse(path, ledger=False).frontmatter
        except Exception:  # noqa: BLE001
            continue
        if fm.get("kind") == KIND and not is_open(fm, now):
            out.append(path)
    return out


def tend(memory_path: Path, now: datetime | None = None) -> dict:
    """Move every decision past its expiry to ``inbox/decided/`` (``expired``) and commit as Cicada. Never raises."""
    from api.services import demo_guard, git_service, markdown_parser, write_admission
    from api.services.chat_follow import commit

    memory_path = Path(memory_path)
    try:
        if demo_guard.is_demo(memory_path):
            return {"expired": 0}
        due = expired(memory_path, now)
        if not due:
            return {"expired": 0}
        with write_admission.admitted(memory_path), _LOCK:
            paths: list[str] = []
            for path in due:
                if not path.is_file():
                    continue
                parsed = markdown_parser.parse(path, ledger=False)
                paths += [_rel(path, memory_path),
                          _record(memory_path, path, dict(parsed.frontmatter), parsed.body, "expired",
                                  {"closed_at": _iso(now or _now())})]
            if paths:
                message = git_service.build_commit_message(
                    f"Decisions expired {(now or _now()).date().isoformat()}",
                    [f"{p}: {'removed' if p.count('/') == 1 else 'created'} (trigger: {TRIGGER_EXPIRE})" for p in paths],
                    authors=["cicada"])
                commit(memory_path, message, paths)
        return {"expired": len(due)}
    except write_admission.SleepHolding:
        return {"expired": 0, "skipped": "sleep is reading"}
    except Exception as exc:  # noqa: BLE001 — a timer never fails the backend
        logger.warning(f"decisions: tend failed ({type(exc).__name__})")
        return {"expired": 0, "failed": type(exc).__name__}


async def scheduled_tend() -> dict:
    """The scheduler's hourly job on the active bank; skipped on a replica or a home that is moving."""
    import asyncio

    from api.config import get_settings
    from api.services import bank_registry, home_move, replica_guard

    bank_registry.unpin()
    if replica_guard.blocks() or home_move.writes_closed():
        return {"skipped": "this computer does not write the memory"}
    return await asyncio.to_thread(tend, get_settings().memory_path)


# --- Reading ---------------------------------------------------------------------------------------------------------


def wire(item_id: str, fm: dict, now: datetime | None = None) -> dict:
    """One decision as the app, the API and the agent doors see it."""
    now = now or _now()
    asked = fm.get("asked_by") or {}
    end = parse_time(fm.get("expires_at"))
    outcome = fm.get("outcome") or ("open" if is_open(fm, now) else "expired")
    out = {"id": item_id, "question": fm.get("question") or "", "why": fm.get("why"),
           "options": [{"key": o.get("key"), "label": o.get("label")} for o in fm.get("options") or []
                       if isinstance(o, dict)],
           "recommended": fm.get("recommended_key"), "askedAt": fm.get("asked_at"), "expiresAt": fm.get("expires_at"),
           "hoursLeft": (max(0, round((end - now).total_seconds() / 3600)) if end and outcome == "open" else None),
           "askedBy": {k: asked.get(k) for k in ("author", "harness", "app", "session_id", "title") if asked.get(k)},
           "ref": fm.get("ref"), "state": outcome, "closedAt": fm.get("closed_at"),
           "answer": fm.get("answer"), "closeNote": fm.get("close_note")}
    return {k: v for k, v in out.items() if v not in (None, "", [], {})} | {"state": outcome}


def _read_dir(folder: Path) -> list[tuple[str, dict]]:
    from api.services import markdown_parser

    out = []
    for path in sorted(folder.glob("inbox-*.md")):
        try:
            fm = markdown_parser.parse(path, ledger=False).frontmatter
        except Exception:  # noqa: BLE001
            continue
        if fm.get("kind") == KIND:
            out.append((path.stem, dict(fm)))
    return out


def _open_files(memory_path: Path) -> list[tuple[str, dict]]:
    """The inbox's decision files through the bank's mtime-gated header cache (`bank_index`): cheap enough for every
    handshake on a 700-question inbox."""
    from api.services import bank_index

    return [(e.stem, dict(e.frontmatter)) for e in bank_index.files(Path(memory_path), "inbox")
            if e.stem.startswith("inbox-") and e.frontmatter.get("kind") == KIND]


def open_decisions(memory_path: Path, now: datetime | None = None) -> list[dict]:
    """The decisions waiting on the person, the soonest to end first."""
    now = now or _now()
    rows = [wire(i, fm, now) for i, fm in _open_files(memory_path) if is_open(fm, now)]
    return sorted(rows, key=lambda r: (r.get("expiresAt") or "9999", r["id"]))


def closed_decisions(memory_path: Path, *, since: datetime | None = None, now: datetime | None = None) -> list[dict]:
    """Closed decisions, newest first; ``since`` keeps those closed at or after it."""
    rows = []
    for i, fm in _read_dir(decided_dir(memory_path)):
        at = parse_time(fm.get("closed_at"))
        if since is not None and (at is None or at < since):
            continue
        rows.append(wire(i, fm, now))
    return sorted(rows, key=lambda r: r.get("closedAt") or "", reverse=True)


def for_asker(memory_path: Path, *, session_id: str | None, ref: str | None = None,
              now: datetime | None = None) -> list[dict]:
    """What a conversation asked and what became of it, the last :data:`ANSWER_SHOWN_DAYS` days."""
    now = now or _now()
    if not session_id and not _ref(ref):
        return []

    def mine(r: dict) -> bool:
        return bool((session_id and r.get("askedBy", {}).get("session_id") == session_id)
                    or (_ref(ref) and r.get("ref") == _ref(ref)))

    since = now - timedelta(days=ANSWER_SHOWN_DAYS)
    return [r for r in closed_decisions(memory_path, since=since, now=now) if mine(r)]
