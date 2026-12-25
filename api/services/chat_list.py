"""The person's chats, from every provider, in one list (G253, ruling 92, owner 2026-12-01): the Chats page's read model.

The owner's words: "manage proper chats of the day, and see a historical also, provider agnostic all in the same
place [...] keep the ones relevant that are facing the user (in this case me) as easy access and management". Ruling 92
makes the page the second way in: agents raise what waits on him first.

**What a chat is.** A conversation with an AI, one row per conversation whatever its door: a harness session (Claude
Code, Codex, Cursor, Gemini CLI, Antigravity — one episode per session, G104), a turn a hookless app relayed (claude.ai,
ChatGPT, the Claude desktop app; ruling 32), a conversation from a ChatGPT or Claude export. Grouped by the session id,
else the export's conversation id. A note an agent saved inside a session rides with that session; a session made only
of saved notes is no chat. Chats with people (Messages, WhatsApp, Telegram) are not in this list.

**Whose it is.** `chat_marks.role`: an agent's when 30% of its typed turns or more were sent by another captured session,
when half of all its turns are marked as an agent's (`who_typed`), or it has only headless or peer turns; the person's otherwise, and whenever the capture carries no marks. The person's own
mark wins (`chat_shelf`), and so do their pin, rename and archive.

**Where it opens.** `episode_copy.open_target` on the conversation's newest episode: a Claude Code session resumes in a
terminal (`POST /conversations/{id}/resume` checks it), an export opens its page at the provider; anything else opens in
Cicada's own reader.

Engine-free, derived on read, never stored. The preview is the first line of the latest reply.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services import bank_index, chat_marks, chat_shelf, episode_copy, episode_delete, window_join, private_store
from api.services import sensitive_titles, who_typed

EXPORT_SOURCES = {"chatgpt": "chatgpt", "claude": "claude"}
TRANSCRIPT_KINDS = frozenset({"transcript"})
PREVIEW_CHARS = 140
_PREVIEWS: dict[tuple[str, int], str | None] = {}
_PREVIEW_LOCK = threading.Lock()


def _is_chat_episode(fm: dict) -> bool:
    if fm.get("capture_kind") in TRANSCRIPT_KINDS or fm.get("hook_turns") or fm.get("relay"):
        return True
    return str(fm.get("source") or "") in EXPORT_SOURCES and bool(fm.get("source_id"))


def _is_people_episode(fm: dict) -> bool:
    """A sitting of a chat with people the person ticked or follows (Messages, WhatsApp, Telegram; G179, G251)."""
    return bool(fm.get("service")) and bool(fm.get("conversation"))


def _people_title(fm: dict) -> str:
    for holder in ("correspondent", "group"):
        value = fm.get(holder)
        if isinstance(value, dict) and str(value.get("name") or "").strip():
            return str(value["name"]).strip()
    title = sensitive_titles.title_shown(str(fm.get("title") or ""), fm)
    return title.split(" · ")[1] if title.count(" · ") >= 2 else (title or "A chat")


def _provider(fm: dict) -> str:
    relay = fm.get("relay") if isinstance(fm.get("relay"), dict) else {}
    if relay.get("app"):
        return str(relay["app"])
    if fm.get("harness"):
        return str(fm["harness"])
    return EXPORT_SOURCES.get(str(fm.get("source") or ""), str(fm.get("source") or "other"))


def _when(fm: dict) -> str:
    return str(fm.get("last_turn_at") or fm.get("timestamp") or "")


def _build(entries) -> dict:
    """``{"chats": {id: chat}, "sent": {mark: {ids}}}`` over every episode's header."""
    chats: dict[str, dict] = {}
    sent: dict[str, set[str]] = {}
    notes_only: dict[str, list] = {}
    for e in entries:
        fm = e.frontmatter
        if episode_delete.is_deleted(fm):
            continue   # ruling 97: the person deleted it
        if window_join.kept_in(fm):
            continue   # G255: a relayed copy folded into its window episode, which is the one row
        if _is_people_episode(fm):
            # G253 slice 3: a chat with people, one row per conversation (its hash), every sitting under it.
            key = f"{fm.get('source') or 'chat'}:{fm['conversation']}"
            chat = chats.setdefault(key, {"id": key, "kind": "people", "episodes": [], "sources": {}, "marks": []})
            chat["episodes"].append((str(fm.get("timestamp") or ""), e.stem, fm, e.path))
            continue
        key = str(fm.get("session_id") or "").strip() or (
            str(fm.get("source_id") or "").strip() if str(fm.get("source") or "") in EXPORT_SOURCES else "")
        if not key:
            continue
        for m in fm.get("sent_marks") or []:
            if isinstance(m, str):
                sent.setdefault(m, set()).add(key)
        if not _is_chat_episode(fm):
            notes_only.setdefault(key, []).append(e)
            continue
        chat = chats.setdefault(key, {"id": key, "kind": "ai", "episodes": [], "sources": {}, "marks": []})
        chat["episodes"].append((str(fm.get("timestamp") or ""), e.stem, fm, e.path))
        for k, v in (fm.get("prompt_sources") or {}).items() if isinstance(fm.get("prompt_sources"), dict) else ():
            chat["sources"][k] = chat["sources"].get(k, 0) + int(v or 0)
        chat["marks"] += [m for m in fm.get("prompt_marks") or [] if isinstance(m, str)]
        chat["by_record"] = chat.get("by_record", 0) + len(who_typed.stored(fm))
    for key, chat in chats.items():
        chat["episodes"].sort(key=lambda row: (row[0], row[1]))
        for e in notes_only.get(key, ()):
            chat["episodes"].append((str(e.frontmatter.get("timestamp") or ""), e.stem, e.frontmatter, e.path))
        chat["episodes"].sort(key=lambda row: (row[0], row[1]))
        people = chat["kind"] == "people"
        counted = (lambda f: True) if people else _is_chat_episode
        first_fm = next(fm for _t, _s, fm, _p in chat["episodes"] if counted(fm))
        newest = max((row for row in chat["episodes"] if counted(row[2])),
                     key=lambda row: str(row[2].get("sitting_last_at") or "") if people else _when(row[2]))
        if people:
            chat["title"] = _people_title(newest[2])
            chat["provider"] = str(first_fm.get("source") or "messages")
            chat["first_at"] = str(first_fm.get("sitting_first_at") or first_fm.get("timestamp") or "")
            chat["last_at"] = str(newest[2].get("sitting_last_at") or newest[2].get("timestamp") or "")
            chat["newest"] = newest
            continue
        chat["title"] = sensitive_titles.title_shown(str(first_fm.get("title") or ""), first_fm) or "Untitled"
        chat["provider"] = _provider(first_fm)
        chat["first_at"] = str(first_fm.get("timestamp") or "")
        chat["last_at"] = _when(newest[2])
        chat["newest"] = newest
    return {"chats": chats, "sent": sent}


def index(memory_path: Path) -> dict:
    if not private_store.exists(private_store.folder(Path(memory_path))):
        return {"chats": {}, "sent": {}}
    return bank_index.derived(Path(memory_path), "episodes", "chat_list", _build)


def _last_line(text: str) -> str | None:
    """A chat sitting's last message, its words without the speaker's label (`user:`, `speaker:<name>:`, `assistant:`)."""
    for raw in reversed(text.rstrip().split("\n")):
        line = raw.strip()
        if not line or line == "---":
            continue
        for prefix in ("user: ", "assistant: "):
            if line.startswith(prefix):
                return line[len(prefix):].strip()
        if line.startswith("speaker:") and ": " in line[len("speaker:"):]:
            return line[len("speaker:"):].split(": ", 1)[1].strip()
        return None
    return None


def _preview(path: Path, fm: dict) -> str | None:
    """The first line of the latest reply, or a chat with people's last message (cached by file and mtime)."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    key = (str(path), stamp)
    with _PREVIEW_LOCK:
        if key in _PREVIEWS:
            return _PREVIEWS[key]
    line = None
    try:
        text = private_store.read_text(path, errors="replace")
        if _is_people_episode(fm):
            line = _last_line(text)
        else:
            at = text.rfind("\nassistant: ")
            if at >= 0:
                line = text[at + len("\nassistant: "):].split("\n", 1)[0].strip()
        if line:
            line = (line[:PREVIEW_CHARS - 1] + "…") if len(line) > PREVIEW_CHARS else line
    except OSError:
        line = None
    with _PREVIEW_LOCK:
        if len(_PREVIEWS) > 4000:
            _PREVIEWS.clear()
        _PREVIEWS[key] = line or None
    return line or None


def role_by_record(chat: dict, sent: dict) -> str | None:
    """Whose a chat is by its captures alone (`chat_marks.role`), before the person's own mark."""
    others = {m for m in chat["marks"] if sent.get(m, set()) - {chat["id"]}}
    return chat_marks.role(chat["sources"], chat["marks"], others, chat.get("by_record", 0))


def _row(chat: dict, sent: dict, shelf: dict) -> dict:
    by_marks = role_by_record(chat, sent)
    own = shelf.get(chat["id"]) or {}
    people = chat.get("kind") == "people"
    role = "person" if people else (own.get("role") or by_marks or "person")
    _ts, _stem, fm, path = chat["newest"]
    target = episode_copy.open_target(fm)
    return {"id": chat["id"], "kind": chat.get("kind", "ai"), "provider": chat["provider"],
            "title": own.get("title") or chat["title"],
            "firstAt": chat["first_at"], "lastAt": chat["last_at"], "role": role,
            "roleBy": "person" if own.get("role") and not people else ("marks" if by_marks else "default"),
            "pinned": bool(own.get("pinned")), "archived": bool(own.get("archived")),
            "episodes": [stem for _t, stem, _fm, _p in chat["episodes"]][-20:],
            "open": {"kind": target[0], "value": target[1]} if target and not people else None,
            "_path": path, "_fm": fm}


def rows(memory_path: Path, *, days: int | None = None, role: str | None = None, archived: bool = False,
         limit: int = 200, now: datetime | None = None, kind: str | None = None) -> list[dict]:
    """The chats, pinned first then newest first. ``days``: only those active in the last N days. ``role``: ``person``
    or ``agent``. Archived ones only with ``archived``. Each with its preview."""
    memory_path = Path(memory_path)
    built = index(memory_path)
    shelf = chat_shelf.load(memory_path)
    since = (now or datetime.now(timezone.utc)) - timedelta(days=days) if days else None
    out = []
    for chat in built["chats"].values():
        row = _row(chat, built["sent"], shelf)
        if row["archived"] != archived or (role and row["role"] != role) or (kind and row["kind"] != kind):
            continue
        if since and not row["pinned"] and (at := _parse(row["lastAt"])) is not None and at < since:
            continue
        out.append(row)
    out.sort(key=lambda r: _parse(r["lastAt"]) or _EPOCH, reverse=True)
    out.sort(key=lambda r: not r["pinned"])
    out = out[:limit]
    for row in out:
        fm = row.pop("_fm")
        row["preview"] = sensitive_titles.title_shown(_preview(row.pop("_path"), fm), fm)
    return out


def counts(memory_path: Path) -> dict:
    """``{person, agent, people, archived}`` over every chat, for the page's folded lines (``person`` and ``agent`` count
    AI chats; ``people``, chats with people)."""
    built = index(Path(memory_path))
    shelf = chat_shelf.load(Path(memory_path))
    out = {"person": 0, "agent": 0, "people": 0, "archived": 0}
    for chat in built["chats"].values():
        row = _row(chat, built["sent"], shelf)
        out["archived" if row["archived"] else ("people" if row["kind"] == "people" else row["role"])] += 1
    return out


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _parse(stamp: str) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(stamp or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
