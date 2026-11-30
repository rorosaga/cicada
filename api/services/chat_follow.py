"""G251: Cicada follows the real chat while a conversation is about one (owner 2026-11-30).

The owner relays a chat to an agent by hand: they paste the messages, or say what they are discussing with someone on
WhatsApp. Cicada already reads the chats the person ticks (G179: WhatsApp, Messages, Telegram). This module turns
noticing into a tick the person agrees to, once per person and source.

**Notice (no model).** After a captured conversation lands, :func:`detect` reads only the person's own turns. A hit is
either a sentence that names a chat source next to exactly one known person page (by its full name, an alias, or a
first name no other page answers to), or a pasted chat export whose other sender is one. A known person page means
not the owner's own page, and not an archived or dropped one. An agent can raise the same request through
``cicada_follow_chat``.

**Request.** One ``chat_follow`` inbox question per (source, page), with no message words in it. Only the person
answers it, in the app: Sleep never settles it, no conversation brings it up, and an agent's relayed answer is
refused. "Not now" may be asked again after :data:`ASK_AGAIN_DAYS`; "Never for <name>" is never asked again. A
person's "allow all" switch for a source (off by default) skips the question. Telegram has no such switch, because
ruling 47a asks the person to confirm per chat that the other person agreed, and its Yes says so.

**Follow.** A Yes leaves the request ``approved``. The app holds the chat list, so the app finds the one chat that
is this person's (the backend never sees the list) and posts it to :func:`follow_chat`. That call ticks the chat with
a ``follow`` record and reads back :data:`READ_BACK_DAYS` days. New messages are read live after that.

**Stop.** :func:`tend` stops a follow after :data:`QUIET_DAYS` days with no new message in the chat and no mention of
the person in a captured conversation. The person's own Stop ends it too, and so does unticking the chat. What was
read stays (owner 2026-11-30: "keep what was read", the unticking rule).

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
#: Owner 2026-11-30: read back two weeks on a Yes, stop after a week of quiet.
READ_BACK_DAYS = 14
QUIET_DAYS = 7
#: A "Not now" (or a Stop by the person) may be asked again on a later conversation after this long.
ASK_AGAIN_DAYS = 7
TRIGGER_RAISE = "capture/chat-follow"
TRIGGER_ANSWER = "inbox/chat_follow"
TRIGGER_FOLLOW = "user/chat-follow"
TRIGGER_QUIET = "cicada/chat-follow-quiet"
ENV = "CICADA_CHAT_FOLLOW"

STATES = ("asked", "approved", "following", "declined", "never", "stopped", "no_chat")
ANSWERS = ("yes", "not_now", "never")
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


def question_words(name: str, source: str) -> tuple[str, str, list[dict]]:
    """``(title, question, options)`` for one request: the person's name and the source, never a message."""
    src = SOURCES[source]
    title = f"Read your {src.label} chat with {name}?"
    question = (f"You're talking about {name} on {src.label}. Let Cicada read that chat while it's relevant? It reads "
                f"the last two weeks, follows new messages, and stops after a week of quiet.")
    yes = "Yes, follow it"
    if src.consent:
        question += f" Telegram's terms ask that {name} agreed to this; Cicada can't check it."
        yes = f"Yes, {name} agreed"
    options = [{"key": "yes", "label": yes}, {"key": "not_now", "label": "Not now"},
               {"key": "never", "label": f"Never for {name}"}]
    return title, question, options


def _write_question(memory_path: Path, hit: Hit, *, episode: str | None, reason: str | None, author: str | None,
                    day: str) -> str:
    from api.services import inbox_service, markdown_parser

    inbox_dir = Path(memory_path) / "inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    title, question, options = question_words(hit.name, hit.source)
    fm = {"kind": KIND, "required_input": "choice", "status": "pending", "priority": 0.6,
          "entity_id": hit.page, "entity_name": hit.name, "title": title, "question": question, "options": options,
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
            markdown_parser.write_new(path, fm, question + "\n")
        except FileExistsError:
            continue
        return _rel(path, memory_path)
    raise RuntimeError("the inbox is busy")


def _may_ask(rec: dict | None, now: datetime) -> bool:
    if rec is None:
        return True
    state = rec.get("state")
    if state == "declined" or (state == "stopped" and rec.get("stopped_why") == "person"):
        at = _parse(rec.get("decided_at") or rec.get("stopped_at"))
        return at is None or now - at >= timedelta(days=ASK_AGAIN_DAYS)
    return state == "stopped"          # stopped for quiet: a new mention is a live topic again


@dataclass
class Raised:
    paths: list[str]
    asked: list[str]           # follow keys a question was written for
    approved: list[str]        # follow keys the person's "allow all" approved without a question
    touched: list[str]         # follow keys whose last mention moved


def raise_requests(memory_path: Path, hits: list[Hit], mentioned: set[str], *, episode: str | None = None,
                   reason: str | None = None, author: str | None = None, now: datetime | None = None) -> Raised:
    """Write what these hits ask for: a question, an approval under "allow all", or a later last mention on a follow
    already running. The caller holds the write admission and commits :attr:`Raised.paths`."""
    now = now or _now()
    out = Raised([], [], [], [])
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
            base = {"source": hit.source, "page": hit.page, "name": hit.name, "raised_at": _iso(now),
                    "why": hit.why, "episode": episode, **({"reason": reason} if reason else {}),
                    **({"by": author} if author else {})}
            if data["allow_all"].get(hit.source):
                follows[key] = {**base, "state": "approved", "decided_at": _iso(now), "decided_by": "allow_all"}
                out.approved.append(key)
            else:
                rel = _write_question(memory_path, hit, episode=episode, reason=reason, author=author,
                                      day=now.date().isoformat())
                follows[key] = {**base, "state": "asked", "item": rel}
                out.paths.append(rel)
                out.asked.append(key)
            changed = True
        if changed:
            _save(memory_path, data)
            out.paths.append(_rel(state_path(memory_path), memory_path))
    return out


def after_capture(memory_path: Path, episode_id: str) -> str:
    """The post-capture job: read the person's turns, raise what they ask for, commit as Cicada. An enum word back."""
    from api.services import demo_guard, git_service, write_admission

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
                lines = [f"{p}: {'created' if p.startswith('inbox/') else 'updated'} (trigger: {TRIGGER_RAISE})"
                         for p in raised.paths]
                message = git_service.build_commit_message(
                    f"Chat follow requests {_now().date().isoformat()}", lines, authors=["cicada"])
                commit(memory_path, message, raised.paths)
    except write_admission.SleepHolding:
        return "admission"
    if raised.asked or raised.approved:
        logger.info(f"chat_follow: {len(raised.asked)} asked, {len(raised.approved)} approved by allow-all")
    return "raised" if raised.asked or raised.approved else ("touched" if raised.touched else "nothing")


# --- The person's answer -----------------------------------------------------------------------------------------------


def answer(memory_path: Path, item_path: Path, fm: dict, label: str, *, now: datetime | None = None) -> list[str]:
    """Record the person's answer on the request and retire the question. Returns the paths to commit."""
    if label not in ANSWERS:
        raise ValueError(f"This takes optionKey {', '.join(ANSWERS)}")
    now = now or _now()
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
        rec["state"] = {"yes": "approved", "not_now": "declined", "never": "never"}[label]
        rec["decided_at"] = _iso(now)
        rec["decided_by"] = "person"
        rec.pop("item", None)
        _save(memory_path, data)
    Path(item_path).unlink(missing_ok=True)
    return [_rel(Path(item_path), memory_path), _rel(state_path(memory_path), memory_path)]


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
                               "ticked_before": was_ticked}
            entry["history"] = (entry.get("history") or [])[-49:] + [{"at": _iso(now), "kind": "ticked",
                                                                      "by": "follow"}]
            write_ticks(ticks)
        rec.update({"state": "following", "conversation": conversation, "since": _iso(now), "reads_from": reads_from,
                    "ticked_before": was_ticked})
        rec.pop("stopped_at", None)
        rec.pop("stopped_why", None)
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
    already read (owner 2026-11-30). ``why``: ``person`` | ``quiet`` | ``unticked``. Returns ``(paths, record)``."""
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


# --- Quiet -----------------------------------------------------------------------------------------------------------


def quiet_keys(memory_path: Path, now: datetime | None = None) -> list[tuple[str, str]]:
    """``[(key, why)]``: the follows to end now. ``quiet``: :data:`QUIET_DAYS` days with no new message and no
    mention. ``unticked``: the person unticked the chat on its Sources page."""
    now = now or _now()
    data = load(memory_path)
    activity = None
    out = []
    for key, rec in data["follows"].items():
        if rec.get("state") != "following" or not rec.get("conversation"):
            continue
        if not _ticked(memory_path, rec["source"], rec["conversation"]):
            out.append((key, "unticked"))
            continue
        if activity is None:
            activity = chat_activity(memory_path)
        seen = (activity.get((_origin(rec["source"]), rec["conversation"])) or {}).get("last")
        marks = [m for m in (_parse(rec.get("since")), _parse(rec.get("last_mentioned")), seen) if m]
        if marks and now - max(marks) >= timedelta(days=QUIET_DAYS):
            out.append((key, "quiet"))
    return out


def tend(memory_path: Path, now: datetime | None = None) -> dict:
    """End the follows gone quiet, or unticked elsewhere, and commit as Cicada. Never raises."""
    from api.services import demo_guard, git_service, write_admission

    memory_path = Path(memory_path)
    try:
        if demo_guard.is_demo(memory_path) or not state_path(memory_path).is_file():
            return {"stopped": 0}
        due = quiet_keys(memory_path, now)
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
                    [f"{p}: updated (trigger: {TRIGGER_QUIET})" for p in paths], authors=["cicada"])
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
