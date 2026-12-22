"""G251: Cicada follows the real chat while a conversation is about one (owner 2026-11-30).

The owner relays a chat to an agent by hand: they paste the messages, or say what they are discussing with someone on
WhatsApp. Cicada already reads the chats the person ticks (G179: WhatsApp, Messages, Telegram). This module turns
noticing into a tick the person agrees to, once per person and source.

**Notice (no model).** After a captured conversation lands, :func:`detect` reads only the person's own turns. A hit is
either a sentence that names a chat source next to exactly one known person page (by its full name, an alias, or a
first name no other page answers to), or a pasted chat export whose other sender is one. A known person page means
not the owner's own page, and not an archived or dropped one. An agent can raise the same request through
``cicada_follow_chat``.

**Offer only a live chat (owner 2026-12-21).** A sentence about the past reads like one about now, so a hit is only
``noticed``: nothing is asked yet. The app, which holds the chat list, says whether that person's chat had a message in
the last :data:`READ_BACK_DAYS` days (:func:`settle_notice`, a yes or no; no date, name or list leaves it). Live: the
question is written (or "allow all" approves). Quiet, or no such chat: dropped without asking, and a question still
waiting whose chat went quiet goes too. A later mention looks again.

**Request.** One ``chat_follow`` inbox question per (source, page), with no message words in it. Only the person
answers it, in the app: Sleep never settles it, no conversation brings it up, and an agent's relayed answer is
refused. "Not now" may be asked again after :data:`ASK_AGAIN_DAYS`; "Never for <name>" is never asked again. A
person's "allow all" switch for a source (off by default) skips the question. Telegram has no such switch, because
ruling 47a asks the person to confirm per chat that the other person agreed, and its Yes says so.

**Follow.** A Yes (a length, below) leaves the request ``approved``. The app holds the chat list, so the app finds the one chat that
is this person's (the backend never sees the list) and posts it to :func:`follow_chat`. That call ticks the chat with
a ``follow`` record and reads back :data:`READ_BACK_DAYS` days. New messages are read live after that.

**For how long.** The person grants a follow for a time they choose, like live-location sharing (owner 2026-11-30):
``today``, ``week`` (7 days), ``month`` (30 days), ``until`` a date they pick, or ``always`` (no end). The request keeps
``duration`` and ``until`` (an ISO time, null for always); the tick's ``follow`` record carries both; the Followed list
can extend it (:func:`extend`). The legacy answer ``yes`` (questions already in a bank) counts as ``week``. The 14-day
read-back is about the past and stays; the duration is about the future.

**Stop.** :func:`tend` ends a follow once its ``until`` has passed (``stopped_why: "ended"``): the time promised is
the time kept, never earlier (the old stop after a quiet week is gone). The person's own Stop ends it too, and so does
unticking the chat. What was read stays (owner 2026-11-30: "keep what was read", the unticking rule).

The state lives in the bank, ``sources/chat-follow.json``: page ids, source keys, chat ids (hashes), times and enum
words. Names come from the pages, never from a chat.
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from loguru import logger

KIND = "chat_follow"
STATE_FILENAME = "chat-follow.json"
#: Owner 2026-11-30: read back two weeks on a Yes (the past); how long it then follows is the person's choice.
READ_BACK_DAYS = 14
#: The lengths a follow is granted for, in order. ``until`` takes the person's own end; ``always`` has none.
DURATIONS = ("today", "week", "month", "until", "always")
DURATION_DAYS = {"week": 7, "month": 30}
#: What a question or an extension without an end time falls back to for ``today``, and what a bank's older answer is.
TODAY_FALLBACK = timedelta(hours=24)
LEGACY_DURATION = "week"
#: A "Not now" (or a Stop by the person) may be asked again on a later conversation after this long.
ASK_AGAIN_DAYS = 7
TRIGGER_RAISE = "capture/chat-follow"
TRIGGER_ANSWER = "inbox/chat_follow"
TRIGGER_FOLLOW = "user/chat-follow"
TRIGGER_ENDED = "cicada/chat-follow-ended"
ENV = "CICADA_CHAT_FOLLOW"

STATES = ("noticed", "quiet", "asked", "approved", "following", "declined", "never", "stopped", "no_chat")
ANSWERS = (*DURATIONS, "yes", "not_now", "never")
_LOCK = threading.RLock()


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    words: re.Pattern
    #: Ruling 47a: the person confirms, per chat, that the other person agreed. No "allow all" switch then.
    consent: bool = False


SOURCES: dict[str, Source] = {
    "whatsapp": Source("whatsapp", "WhatsApp", re.compile(r"\bwhats\s?app\b|\bwhatsap\b", re.IGNORECASE)),
    "imessage": Source("imessage", "Messages", re.compile(r"\bi\s?messages?\b", re.IGNORECASE)),
    "telegram": Source("telegram", "Telegram", re.compile(r"\btelegram\b", re.IGNORECASE), consent=True),
}

#: One line of a pasted WhatsApp export: iOS ``[30/11/2026, 4:17:23 PM] Name: …`` or Android
#: ``30/11/2026, 16:17 - Name: …``. The name is group 1.
EXPORT_LINE = re.compile(
    r"^\s*\[?\d{1,2}[/.]\d{1,2}[/.]\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp]\.?\s?[Mm]\.?)?\]?\s*(?:-\s*)?"
    r"([^:\n\[\]]{1,60}?):\s", re.MULTILINE)
_SENTENCE = re.compile(r"[^.!?\n]+")


def enabled(environ=None) -> bool:
    import os

    return (environ if environ is not None else os.environ).get(ENV, "").strip().lower() not in ("off", "0", "false")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(at: datetime) -> str:
    return at.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(value) -> datetime | None:
    if not value:
        return None
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def follow_key(source: str, page: str) -> str:
    return f"{source}:{page}"


# --- State -----------------------------------------------------------------------------------------------------------


def state_path(memory_path: Path) -> Path:
    return Path(memory_path) / "sources" / STATE_FILENAME


def load(memory_path: Path) -> dict:
    """``{allow_all: {source: bool}, follows: {key: record}}``. Never raises."""
    try:
        data = json.loads(state_path(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    allow = data.get("allow_all") if isinstance(data.get("allow_all"), dict) else {}
    follows = {}
    for key, rec in (data.get("follows") or {}).items() if isinstance(data.get("follows"), dict) else ():
        if not isinstance(rec, dict) or rec.get("source") not in SOURCES or rec.get("state") not in STATES:
            continue
        follows[str(key)] = rec
    return {"allow_all": {s: bool(allow.get(s)) for s, src in SOURCES.items() if not src.consent},
            "follows": follows}


def _save(memory_path: Path, data: dict) -> None:
    path = state_path(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def _rel(path: Path, memory_path: Path) -> str:
    return Path(path).relative_to(Path(memory_path)).as_posix()


def commit(memory_path: Path, message: str, paths: list[str], *, before=None) -> None:
    """Exactly ``paths`` in one commit; nothing in a bank with no git of its own (``folder_source``'s rule)."""
    from api.services import bank_registry, git_service

    if paths and bank_registry.git_dir(Path(memory_path)) is not None:
        git_service.commit_touched_sync(memory_path, message, paths, before=before)


# --- Notice ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    page: str
    name: str
    source: str
    why: str          # "said" | "pasted" | "agent"


@dataclass
class People:
    """The person pages a name can mean: casefolded name → page ids, and each page's title."""
    by_name: dict[str, set[str]]
    titles: dict[str, str]

    def one(self, name: str) -> str | None:
        ids = self.by_name.get(" ".join(name.split()).casefold())
        return next(iter(ids)) if ids and len(ids) == 1 else None


def people(memory_path: Path) -> People:
    """Every live person page but the owner's, by its full name, its aliases and a first name only it has."""
    from api.services import bank_index, everyday_names

    owner = everyday_names.owner_id(memory_path)
    by_name: dict[str, set[str]] = {}
    firsts: dict[str, set[str]] = {}
    titles: dict[str, str] = {}
    for f in bank_index.files(Path(memory_path), "entities"):
        fm = f.frontmatter or {}
        if fm.get("type") != "person" or str(fm.get("status") or "active") in ("archived", "dropped"):
            continue
        pid = str(fm.get("id") or f.stem)
        if pid == owner:
            continue
        name = " ".join(str(fm.get("name") or "").split())
        if not name:
            continue
        titles[pid] = name
        aliases = [a for a in fm.get("aliases") or [] if isinstance(a, str)]
        for n in (name, *aliases):
            n = " ".join(n.split())
            if len(n) >= 3:
                by_name.setdefault(n.casefold(), set()).add(pid)
        first = name.split()[0]
        if len(first) >= 3 and len(name.split()) > 1:
            firsts.setdefault(first.casefold(), set()).add(pid)
    for first, ids in firsts.items():
        if len(ids) == 1 and first not in by_name:
            by_name[first] = set(ids)
    return People(by_name=by_name, titles=titles)


def _named(text: str, table: People) -> set[str]:
    """The pages a stretch of text names, each name a whole word; a name two pages answer to names neither."""
    folded = text.casefold()
    out: set[str] = set()
    for name, ids in table.by_name.items():
        if len(ids) != 1 or name not in folded:
            continue
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", folded):
            out |= ids
    return out


def detect_text(turns: list[str], table: People) -> tuple[list[Hit], set[str]]:
    """``(hits, mentioned)``: the follow requests the person's own turns raise, and every page they name at all."""
    hits: dict[tuple[str, str], Hit] = {}
    mentioned: set[str] = set()
    for turn in turns:
        mentioned |= _named(turn, table)
        senders = {m.group(1).strip() for m in EXPORT_LINE.finditer(turn)}
        for sender in senders:
            pid = table.one(sender)
            if pid:
                hits.setdefault(("whatsapp", pid), Hit(pid, table.titles[pid], "whatsapp", "pasted"))
        for sentence in _SENTENCE.findall(EXPORT_LINE.sub(" ", turn) if senders else turn):
            sources = [s for s in SOURCES.values() if s.words.search(sentence)]
            if len(sources) != 1:
                continue
            named = _named(sentence, table)
            if len(named) == 1:
                pid = next(iter(named))
                hits.setdefault((sources[0].key, pid), Hit(pid, table.titles[pid], sources[0].key, "said"))
    return list(hits.values()), mentioned


def person_turns(memory_path: Path, episode_id: str) -> list[str]:
    from api.services import evidence, inbox_tend, markdown_parser

    path = evidence.source_path(Path(memory_path), episode_id)
    if path is None or not Path(path).is_file():
        return []
    parsed = markdown_parser.parse(path)
    return inbox_tend.person_turns({**(parsed.frontmatter or {}), "content": parsed.body or ""})


# --- Request ---------------------------------------------------------------------------------------------------------


# The words are short on purpose (owner 2026-11-30): the question and one line, the details behind a "?". The service is
# the logo's to say, so no service word in the title. Served at read as well as stored, so a question raised before this
# wording is shown the same way; no message word is ever in any of it.
SHAPE = "cf3"
QUESTION_LINE = "Last 2 weeks, then live"
DETAILS = "Cicada reads the last two weeks and new messages, for as long as you choose."
DURATION_LABELS = {"today": "Today", "week": "1 week", "month": "1 month", "always": "Always", "until": "Until a date"}


def question_words(name: str, source: str) -> tuple[str, str, str, list[dict]]:
    """``(title, question, details, options)`` for one request: the person's name and the source, never a message.
    The options are the lengths a Yes may be granted for, then Not now and Never; the Yes button's own title is
    :func:`yes_label`."""
    src = SOURCES[source]
    title = f"Follow your chat with {name}?"
    details = DETAILS
    if src.consent:
        details += f" Telegram's terms ask that {name} agreed to this; Cicada can't check it."
    options = [{"key": k, "label": DURATION_LABELS[k]} for k in ("today", "week", "month", "always", "until")]
    options += [{"key": "not_now", "label": "Not now"}, {"key": "never", "label": "Never"}]
    return title, QUESTION_LINE, details, options


def yes_label(source: str) -> str:
    """The Yes button's title. Telegram's carries the consent explicitly (ruling 47a)."""
    return "Follow, they agreed" if SOURCES[source].consent else "Follow"


def served_words(fm: dict) -> tuple[str, str, str, list[dict]] | None:
    """The words a stored ``chat_follow`` question is served with (its name and source, nothing else), or None when the
    file does not say which chat it is about."""
    source = str(fm.get("source") or "")
    name = str(fm.get("entity_name") or "").strip()
    if source not in SOURCES or not name:
        return None
    return question_words(name, source)


def _write_question(memory_path: Path, hit: Hit, *, episode: str | None, reason: str | None, author: str | None,
                    day: str) -> str:
    from api.services import inbox_service, markdown_parser

    inbox_dir = Path(memory_path) / "inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    title, question, details, options = question_words(hit.name, hit.source)
    fm = {"kind": KIND, "required_input": "choice", "status": "pending", "priority": 0.6,
          "entity_id": hit.page, "entity_name": hit.name, "title": title, "question": question, "details": details,
          "yes_label": yes_label(hit.source), "options": options,
          "allow_other": False, "allow_defer": True, "created_date": day, "source": hit.source,
          "follow_key": follow_key(hit.source, hit.page), "noticed": hit.why,
          "trigger": f"mcp/{author}" if author else TRIGGER_RAISE}
    if episode:
        fm["source_episode"] = episode
    if reason:
        fm["reason"] = " ".join(reason.split())[:300]
    if author:
        fm["proposed_by"] = author
    for _ in range(50):
        path = inbox_dir / f"inbox-{inbox_service.next_inbox_num(inbox_dir):03d}.md"
        try:
            markdown_parser.write_new(path, fm, f"{question}\n\n{details}\n")
        except FileExistsError:
            continue
        return _rel(path, memory_path)
    raise RuntimeError("the inbox is busy")


def _may_ask(rec: dict | None, now: datetime) -> bool:
    if rec is None:
        return True
    state = rec.get("state")
    if state == "noticed":             # still waiting for the app's look; one nobody looked at is noticed afresh
        return not notice_waits(rec, now)
    if state == "quiet":               # the chat had nothing recent then; it may now
        return True
    if state == "declined" or (state == "stopped" and rec.get("stopped_why") == "person"):
        at = _parse(rec.get("decided_at") or rec.get("stopped_at"))
        return at is None or now - at >= timedelta(days=ASK_AGAIN_DAYS)
    return state == "stopped"          # its time ran out (or the chat was unticked): a new mention is a live topic again


def notice_waits(rec: dict, now: datetime | None = None) -> bool:
    """A notice still worth the app's look: one from a conversation over a week old is no longer about now."""
    at = _parse(rec.get("raised_at"))
    return rec.get("state") == "noticed" and at is not None and (now or _now()) - at < timedelta(days=ASK_AGAIN_DAYS)


@dataclass
class Raised:
    paths: list[str]
    noticed: list[str]         # follow keys the app is to look at before anything is asked
    touched: list[str]         # follow keys whose last mention moved


def raise_requests(memory_path: Path, hits: list[Hit], mentioned: set[str], *, episode: str | None = None,
                   reason: str | None = None, author: str | None = None, now: datetime | None = None) -> Raised:
    """Keep what these hits ask for: a notice for the app to look at (:func:`settle_notice`), or a later last mention on
    a follow already running. The caller holds the write admission and commits :attr:`Raised.paths`."""
    now = now or _now()
    out = Raised([], [], [])
    with _LOCK:
        data = load(memory_path)
        follows = data["follows"]
        changed = False
        for rec in follows.values():
            if rec.get("state") == "following" and rec.get("page") in mentioned:
                rec["last_mentioned"] = _iso(now)
                out.touched.append(follow_key(rec["source"], rec["page"]))
                changed = True
        for hit in hits:
            key = follow_key(hit.source, hit.page)
            rec = follows.get(key)
            if not _may_ask(rec, now):
                continue
            follows[key] = {"source": hit.source, "page": hit.page, "name": hit.name, "raised_at": _iso(now),
                            "why": hit.why, "episode": episode, **({"reason": reason} if reason else {}),
                            **({"by": author} if author else {}), "state": "noticed"}
            out.noticed.append(key)
            changed = True
        if changed:
            _save(memory_path, data)
            out.paths.append(_rel(state_path(memory_path), memory_path))
    return out


def settle_notice(memory_path: Path, key: str, live: bool, *, now: datetime | None = None) -> list[str]:
    """The app looked: ``live`` when that person's chat had a message in the last :data:`READ_BACK_DAYS` days. A live
    notice becomes the question (or an approval under "allow all"); a quiet one is dropped without asking, and so is a
    question the person has not answered whose chat went quiet. Returns the paths to commit."""
    now = now or _now()
    with _LOCK:
        data = load(memory_path)
        rec = data["follows"].get(key)
        if rec is None or rec.get("state") not in ("noticed", "asked"):
            raise FollowError("This chat isn't waiting to be offered.")
        paths = [_rel(state_path(memory_path), memory_path)]
        if not live:
            item = rec.pop("item", None)
            if item and (Path(memory_path) / str(item)).is_file():
                (Path(memory_path) / str(item)).unlink()
                paths.insert(0, str(item))
            rec.update({"state": "quiet", "quiet_at": _iso(now)})
        elif rec["state"] == "asked":
            return []
        elif data["allow_all"].get(rec["source"]):
            # "Allow all" grants the default length, a week, and says so on the request.
            duration, until = end_for(LEGACY_DURATION, now=now)
            rec.update({"state": "approved", "decided_at": _iso(now), "decided_by": "allow_all", "duration": duration,
                        "until": until})
        else:
            hit = Hit(rec["page"], str(rec.get("name") or rec["page"]), rec["source"], str(rec.get("why") or "said"))
            rec["item"] = _write_question(memory_path, hit, episode=rec.get("episode"), reason=rec.get("reason"),
                                          author=rec.get("by"), day=now.date().isoformat())
            rec["state"] = "asked"
            paths.insert(0, rec["item"])
        _save(memory_path, data)
    return paths


def commit_notice(memory_path: Path, paths: list[str]) -> None:
    """The look's result, committed as Cicada's: the person has not answered anything yet."""
    from api.services import git_service

    if paths:
        lines = [f"{p}: {'updated' if not p.startswith('inbox/') else 'created' if (Path(memory_path) / p).is_file() else 'removed'}"
                 f" (trigger: {TRIGGER_RAISE})" for p in paths]
        commit(memory_path, git_service.build_commit_message(
            f"Chat follow requests {_now().date().isoformat()}", lines, authors=["cicada"]), paths)


def after_capture(memory_path: Path, episode_id: str) -> str:
    """The post-capture job: read the person's turns, raise what they ask for, commit as Cicada. An enum word back."""
    from api.services import demo_guard, write_admission

    if not enabled():
        return "off"
    if demo_guard.is_demo(memory_path):
        return "demo"
    turns = person_turns(memory_path, episode_id)
    if not turns:
        return "nothing"
    hits, mentioned = detect_text(turns, people(memory_path))
    if not hits and not mentioned:
        return "nothing"
    try:
        with write_admission.admitted(memory_path):
            raised = raise_requests(memory_path, hits, mentioned, episode=episode_id)
            if raised.paths:
                commit_notice(memory_path, raised.paths)
    except write_admission.SleepHolding:
        return "admission"
    if raised.noticed:
        logger.info(f"chat_follow: {len(raised.noticed)} noticed")
    return "raised" if raised.noticed else ("touched" if raised.touched else "nothing")


# --- The person's answer -----------------------------------------------------------------------------------------------


def end_for(duration: str, until: str | None = None, *, now: datetime | None = None) -> tuple[str, str | None]:
    """``(duration, until ISO or None)`` for a granted length. ``week`` and ``month`` are counted from now; ``always``
    has no end; ``until`` needs the person's own future end (an ISO-8601 time with an offset) or it is refused;
    ``today`` takes the app's end of the local day, else a day from now. The legacy ``yes`` is ``week``."""
    now = now or _now()
    key = LEGACY_DURATION if duration == "yes" else duration
    if key not in DURATIONS:
        raise ValueError(f"This takes a length: {', '.join(DURATIONS)}.")
    if key == "always":
        return key, None
    if key in DURATION_DAYS:
        return key, _iso(now + timedelta(days=DURATION_DAYS[key]))
    end = _parse(until)
    if end is not None and re.search(r"(?:Z|[+-]\d{2}:?\d{2})\s*$", str(until or "").strip()) is None:
        end = None                      # no offset: the end of whose day? never guessed
    if end is not None and end <= now:
        end = None
    if key == "today":
        return key, _iso(end or now + TODAY_FALLBACK)
    if end is None:
        raise ValueError("Until a date takes an end time in the future, with its offset (ISO 8601).")
    return key, _iso(end)


def end_of(rec: dict) -> datetime | None:
    """When a request's follow ends, or None for ``always``. A request from before the person chose a length counts as
    ``week`` from when it was allowed."""
    if "duration" in rec:
        return _parse(rec.get("until"))
    start = _parse(rec.get("since") or rec.get("decided_at"))
    return start + timedelta(days=DURATION_DAYS[LEGACY_DURATION]) if start else None


def answer(memory_path: Path, item_path: Path, fm: dict, label: str, until: str | None = None, *,
           now: datetime | None = None) -> list[str]:
    """Record the person's answer on the request and retire the question. A length (``today`` … ``always``, or the
    legacy ``yes``) lets Cicada follow for that long; ``until`` is the end the app sends for ``today`` and ``until``.
    Returns the paths to commit."""
    if label not in ANSWERS:
        raise ValueError(f"This takes optionKey {', '.join(ANSWERS)}")
    now = now or _now()
    granted = end_for(label, until, now=now) if label not in ("not_now", "never") else None
    key = str(fm.get("follow_key") or "")
    with _LOCK:
        data = load(memory_path)
        rec = data["follows"].get(key)
        if rec is None:
            source, _, page = key.partition(":")
            if source not in SOURCES or not page:
                raise ValueError("This question names no chat to follow.")
            rec = {"source": source, "page": page, "name": str(fm.get("entity_name") or page)}
            data["follows"][key] = rec
        rec["state"] = "approved" if granted else {"not_now": "declined", "never": "never"}[label]
        if granted:
            rec["duration"], rec["until"] = granted
        rec["decided_at"] = _iso(now)
        rec["decided_by"] = "person"
        rec.pop("item", None)
        _save(memory_path, data)
    Path(item_path).unlink(missing_ok=True)
    return [_rel(Path(item_path), memory_path), _rel(state_path(memory_path), memory_path)]


def extend(memory_path: Path, key: str, duration: str, until: str | None = None, *,
           now: datetime | None = None) -> list[str]:
    """Give a follow a new end (the Followed list's Extend): the same lengths and rules as the question. For one that is
    following, approved or waiting for its chat. Returns the paths to commit."""
    now = now or _now()
    granted = end_for(duration, until, now=now)
    with _LOCK:
        data = load(memory_path)
        rec = data["follows"].get(key)
        if rec is None or rec.get("state") not in ("following", "approved", "no_chat"):
            raise FollowError("Cicada isn't following this chat.")
        rec["duration"], rec["until"] = granted
        paths = [_rel(state_path(memory_path), memory_path)]
        if rec.get("state") == "following" and rec.get("conversation"):
            load_ticks, write_ticks, lock, filename = _chat_settings(memory_path, rec["source"])
            with lock:
                ticks = load_ticks()
                follow = (ticks["conversations"].get(str(rec["conversation"])) or {}).get("follow")
                if isinstance(follow, dict):
                    follow["duration"], follow["until"] = granted
                    write_ticks(ticks)
                    paths.insert(0, f"sources/{filename}")
        _save(memory_path, data)
    return paths


# --- Follow and stop -------------------------------------------------------------------------------------------------


class FollowError(ValueError):
    """A follow call that does not fit the request's state, in a sentence. Nothing changed."""


def _chat_settings(memory_path: Path, source: str):
    """``(load, write, lock, settings filename)`` for one source's ticks."""
    from api.services import chat_live, messages_source, telegram_source, whatsapp_source

    if source == "imessage":
        return (lambda: messages_source.load_settings(memory_path),
                lambda data: messages_source._write_settings(memory_path, data),
                messages_source._LOCK, messages_source.SETTINGS_FILENAME)
    spec = whatsapp_source.SPEC if source == "whatsapp" else telegram_source.SPEC
    return (lambda: chat_live.load_settings(memory_path, spec),
            lambda data: chat_live._write_settings(memory_path, spec, data),
            chat_live._LOCK, spec.settings_filename)


def follow_chat(memory_path: Path, key: str, conversation: str, name: str = "", *,
                now: datetime | None = None) -> list[str]:
    """The app found the person's chat for an approved request: tick it with a ``follow`` record that reads back
    :data:`READ_BACK_DAYS` days. A chat the person had ticked already keeps its own start and stays ticked after the
    follow ends. Returns the paths to commit."""
    from api.services import chat_live, messages_source

    now = now or _now()
    with _LOCK:
        data = load(memory_path)
        rec = data["follows"].get(key)
        if rec is None or rec.get("state") not in ("approved", "no_chat", "following"):
            raise FollowError("This chat hasn't been allowed. Answer its question in the inbox first.")
        source = rec["source"]
        id_re = messages_source.CONVERSATION_ID_RE if source == "imessage" else chat_live.ID_RE
        if not id_re.match(str(conversation)):
            raise FollowError("A conversation id is the reader's hash of the chat, 16–64 hex characters.")
        load_ticks, write_ticks, lock, filename = _chat_settings(memory_path, source)
        reads_from = _iso(now - timedelta(days=READ_BACK_DAYS))
        with lock:
            ticks = load_ticks()
            if rec.get("state") == "following" and rec.get("conversation") and rec["conversation"] != conversation:
                _untick(ticks, rec, now, by="follow-moved")
            entry = ticks["conversations"].get(conversation)
            was_ticked = bool(entry and entry.get("ticked"))
            if entry is None:
                entry = {"name": "", "ticked": False, "actor": None, "history": [], "pinned": False}
                if source == "imessage":
                    entry["service"] = "iMessage"
                else:
                    entry.update({"group": False, "reads_from": None})
                ticks["conversations"][conversation] = entry
            if name and not entry.get("name"):
                entry["name"] = messages_source._clean_name(name)
            entry["ticked"] = True
            if source != "imessage":
                current = entry.get("reads_from")
                if not current or (current != chat_live.EPOCH and _parse(current) and _parse(current) > _parse(reads_from)):
                    entry["reads_from"] = reads_from
            entry["follow"] = {"key": key, "page": rec["page"], "since": _iso(now), "reads_from": reads_from,
                               "ticked_before": was_ticked, "duration": rec.get("duration", LEGACY_DURATION),
                               "until": _iso(end_of(rec)) if end_of(rec) else None}
            entry["history"] = (entry.get("history") or [])[-49:] + [{"at": _iso(now), "kind": "ticked",
                                                                      "by": "follow"}]
            write_ticks(ticks)
        rec.update({"state": "following", "conversation": conversation, "since": _iso(now), "reads_from": reads_from,
                    "ticked_before": was_ticked})
        rec.pop("stopped_at", None)
        rec.pop("stopped_why", None)
        _save(memory_path, data)
    return [f"sources/{filename}", _rel(state_path(memory_path), memory_path)]


def read_earlier(memory_path: Path, key: str) -> list[str]:
    """The person's ask on a followed chat with nothing in its window: open it back to its first message, as "Read
    history" does on a ticked chat. The app then reads from the start. Returns the paths to commit."""
    from api.services import chat_live

    with _LOCK:
        data = load(memory_path)
        rec = data["follows"].get(key)
        if rec is None or rec.get("state") != "following" or not rec.get("conversation"):
            raise FollowError("Cicada isn't following this chat.")
        if rec["source"] == "telegram":
            raise FollowError("Read a Telegram chat's history from Telegram's own chat list.")
        load_ticks, write_ticks, lock, filename = _chat_settings(memory_path, rec["source"])
        with lock:
            ticks = load_ticks()
            entry = ticks["conversations"].get(str(rec["conversation"]))
            if not entry or not entry.get("ticked"):
                raise FollowError("This chat isn't ticked any more.")
            if rec["source"] != "imessage":
                entry["reads_from"] = chat_live.EPOCH
            if isinstance(entry.get("follow"), dict):
                entry["follow"]["reads_from"] = chat_live.EPOCH
            write_ticks(ticks)
        rec["reads_from"] = chat_live.EPOCH
        _save(memory_path, data)
    return [f"sources/{filename}", _rel(state_path(memory_path), memory_path)]


def _untick(ticks: dict, rec: dict, now: datetime, *, by: str) -> None:
    entry = ticks["conversations"].get(str(rec.get("conversation") or ""))
    if entry is None:
        return
    follow = entry.pop("follow", None) or {}
    if not follow.get("ticked_before") and entry.get("ticked"):
        entry["ticked"] = False
        entry["history"] = (entry.get("history") or [])[-49:] + [{"at": _iso(now), "kind": "unticked", "by": by}]


def mark_unmatched(memory_path: Path, key: str, *, now: datetime | None = None) -> list[str]:
    """The app found no single chat for an approved request: the person picks one on the Followed list."""
    now = now or _now()
    with _LOCK:
        data = load(memory_path)
        rec = data["follows"].get(key)
        if rec is None or rec.get("state") not in ("approved", "no_chat"):
            raise FollowError("This chat isn't waiting to be found.")
        rec["state"] = "no_chat"
        rec["unmatched_at"] = _iso(now)
        _save(memory_path, data)
    return [_rel(state_path(memory_path), memory_path)]


def stop(memory_path: Path, key: str, *, why: str = "person", now: datetime | None = None) -> tuple[list[str], dict]:
    """End one follow: untick the chat it ticked (one the person had ticked before stays ticked) and keep everything
    already read (owner 2026-11-30). ``why``: ``person`` | ``ended`` | ``unticked``. Returns ``(paths, record)``."""
    now = now or _now()
    with _LOCK:
        data = load(memory_path)
        rec = data["follows"].get(key)
        if rec is None or rec.get("state") not in ("following", "approved", "no_chat", "asked"):
            raise FollowError("Cicada isn't following this chat.")
        paths = [_rel(state_path(memory_path), memory_path)]
        if rec.get("state") == "following":
            load_ticks, write_ticks, lock, filename = _chat_settings(memory_path, rec["source"])
            with lock:
                ticks = load_ticks()
                _untick(ticks, rec, now, by="person" if why == "person" else f"follow-{why}")
                write_ticks(ticks)
            paths.insert(0, f"sources/{filename}")
        elif rec.get("item"):
            item = Path(memory_path) / str(rec.pop("item"))
            if item.is_file():
                item.unlink()
                paths.insert(0, _rel(item, memory_path))
        rec.update({"state": "stopped", "stopped_at": _iso(now), "stopped_why": why})
        _save(memory_path, data)
    return paths, rec


def set_allow_all(memory_path: Path, source: str, on: bool) -> list[str]:
    src = SOURCES.get(source)
    if src is None:
        raise FollowError(f"source is one of {', '.join(SOURCES)}")
    if src.consent:
        raise FollowError("Telegram asks for each chat: its terms need the other person's agreement, chat by chat.")
    with _LOCK:
        data = load(memory_path)
        data["allow_all"][source] = bool(on)
        _save(memory_path, data)
    return [_rel(state_path(memory_path), memory_path)]


# --- Reading the state back ------------------------------------------------------------------------------------------


def _ticked(memory_path: Path, source: str, conversation: str) -> bool:
    load_ticks, _write, _lock, _f = _chat_settings(memory_path, source)
    entry = load_ticks()["conversations"].get(conversation)
    return bool(entry and entry.get("ticked"))


def _origin(source: str) -> str:
    from api.services import messages_source, telegram_source, whatsapp_source

    return {"imessage": messages_source.ORIGIN, "whatsapp": whatsapp_source.SPEC.origin,
            "telegram": telegram_source.SPEC.origin}[source]


def chat_activity(memory_path: Path) -> dict[tuple[str, str], dict]:
    """``(origin, conversation) → {messages, last}`` over the stored sittings, frontmatter only."""
    from api.services import bank_index

    origins = {_origin(s) for s in SOURCES}
    out: dict[tuple[str, str], dict] = {}
    for f in bank_index.files(Path(memory_path), "episodes"):
        fm = f.frontmatter or {}
        if fm.get("origin") not in origins or fm.get("source_deleted_at"):
            continue
        row = out.setdefault((str(fm["origin"]), str(fm.get("conversation") or "")), {"messages": 0, "last": None})
        row["messages"] += int(fm.get("message_count") or 0)
        last = _parse(fm.get("sitting_last_at"))
        if last and (row["last"] is None or last > row["last"]):
            row["last"] = last
    return out


def rows(memory_path: Path) -> list[dict]:
    """Every request, newest first, for the app's Followed list: why, since when, what was read. A follow whose chat
    the person unticked elsewhere reads as stopped (``unticked``)."""
    data = load(memory_path)
    activity = chat_activity(memory_path)
    out = []
    for key, rec in data["follows"].items():
        row = {"key": key, **{k: rec.get(k) for k in ("source", "page", "name", "state", "why", "reason", "episode",
                                                      "raised_at", "decided_at", "decided_by", "conversation",
                                                      "since", "reads_from", "last_mentioned", "stopped_at",
                                                      "stopped_why", "item", "by")}}
        if rec.get("state") in ("following", "approved", "no_chat"):
            end = end_of(rec)
            row["duration"] = rec.get("duration", LEGACY_DURATION)
            row["until"] = _iso(end) if end else None
        row["label"] = SOURCES[rec["source"]].label
        if rec.get("state") == "following" and rec.get("conversation"):
            if not _ticked(memory_path, rec["source"], rec["conversation"]):
                row["state"], row["stopped_why"] = "stopped", "unticked"
            seen = activity.get((_origin(rec["source"]), rec["conversation"])) or {}
            row["messages"] = seen.get("messages", 0)
            row["last_message_at"] = _iso(seen["last"]) if seen.get("last") else None
        out.append(row)
    out.sort(key=lambda r: str(r.get("since") or r.get("raised_at") or ""), reverse=True)
    return out


def names_for(memory_path: Path, page: str) -> list[str]:
    """The page's title and aliases, for the app's own match against its chat list."""
    from api.services import markdown_parser
    from api.services.id_utils import resolve_entity_file

    path = resolve_entity_file(Path(memory_path), page)
    if path is None:
        return []
    fm = markdown_parser.parse(path).frontmatter or {}
    names = [str(fm.get("name") or "")] + [a for a in fm.get("aliases") or [] if isinstance(a, str)]
    return [n for n in dict.fromkeys(" ".join(n.split()) for n in names) if n]


# --- Ending ----------------------------------------------------------------------------------------------------------


def due_keys(memory_path: Path, now: datetime | None = None) -> list[tuple[str, str]]:
    """``[(key, why)]``: the follows to end now. ``ended``: the time the person granted has passed (a follow, or a
    request still waiting for its chat). ``unticked``: the person unticked the chat on its Sources page."""
    now = now or _now()
    data = load(memory_path)
    out = []
    for key, rec in data["follows"].items():
        state = rec.get("state")
        if state == "following" and rec.get("conversation") and not _ticked(memory_path, rec["source"],
                                                                          rec["conversation"]):
            out.append((key, "unticked"))
            continue
        if state in ("following", "approved", "no_chat"):
            end = end_of(rec)
            if end is not None and end <= now:
                out.append((key, "ended"))
    return out


def tend(memory_path: Path, now: datetime | None = None) -> dict:
    """End the follows whose time has passed, or unticked elsewhere, and commit as Cicada. Never raises."""
    from api.services import demo_guard, git_service, write_admission

    memory_path = Path(memory_path)
    try:
        if demo_guard.is_demo(memory_path) or not state_path(memory_path).is_file():
            return {"stopped": 0}
        due = due_keys(memory_path, now)
        if not due:
            return {"stopped": 0}
        with write_admission.admitted(memory_path):
            paths: list[str] = []
            for key, why in due:
                try:
                    done, _rec = stop(memory_path, key, why=why, now=now)
                except FollowError:
                    continue
                paths.extend(p for p in done if p not in paths)
            if paths:
                message = git_service.build_commit_message(
                    f"Chat follows ended {(now or _now()).date().isoformat()}",
                    [f"{p}: updated (trigger: {TRIGGER_ENDED})" for p in paths], authors=["cicada"])
                commit(memory_path, message, paths)
        logger.info(f"chat_follow: {len(due)} follow(s) ended")
        return {"stopped": len(due)}
    except write_admission.SleepHolding:
        return {"stopped": 0, "skipped": "sleep is reading"}
    except Exception as exc:  # noqa: BLE001 — a timer never fails the backend
        logger.warning(f"chat_follow: tend failed ({type(exc).__name__})")
        return {"stopped": 0, "failed": type(exc).__name__}


async def scheduled_tend() -> dict:
    """The scheduler's hourly job on the active bank; skipped on a replica or a home that is moving."""
    import asyncio

    from api.config import get_settings
    from api.services import bank_registry, home_move, replica_guard

    bank_registry.unpin()
    if replica_guard.blocks() or home_move.writes_closed():
        return {"skipped": "this computer does not write the memory"}
    return await asyncio.to_thread(tend, get_settings().memory_path)
