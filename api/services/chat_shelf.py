"""The person's own marks on their chats (G253): pinned, archived, a title of their own, and whose chat it is. One
writer, one bank file (``_chats.yaml``), committed as the person's. A mark here wins over everything derived
(`chat_list`): the person decides which chats face them. Ids and short words only: a title is the person's own."""
from __future__ import annotations

import threading
from pathlib import Path

import yaml

FILE = "_chats.yaml"
ROLES = ("person", "agent")
TITLE_CHARS = 120
_LOCK = threading.RLock()


def path_of(memory_path: Path) -> Path:
    return Path(memory_path) / FILE


def load(memory_path: Path) -> dict[str, dict]:
    """``{chat id: {pinned?, archived?, title?, role?}}``. Never raises."""
    try:
        data = yaml.safe_load(path_of(memory_path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    chats = data.get("chats") if isinstance(data, dict) else None
    return {str(k): v for k, v in (chats or {}).items() if isinstance(v, dict)}


def set_marks(memory_path: Path, chat_id: str, *, pinned: bool | None = None, archived: bool | None = None,
              title: str | None = None, role: str | None = None) -> bool:
    """Change one chat's marks; ``title=""`` / ``role=""`` clears that mark. True when the file changed. Raises
    ``ValueError`` for an unknown role or an empty id."""
    chat_id = str(chat_id or "").strip()
    if not chat_id or len(chat_id) > 200:
        raise ValueError("no such chat")
    if role not in (None, "", *ROLES):
        raise ValueError(f"role is one of {', '.join(ROLES)}")
    with _LOCK:
        chats = load(memory_path)
        before = dict(chats.get(chat_id) or {})
        entry = dict(before)
        for key, value in (("pinned", pinned), ("archived", archived)):
            if value is not None:
                if value:
                    entry[key] = True
                else:
                    entry.pop(key, None)
        if title is not None:
            title = " ".join(title.split())[:TITLE_CHARS]
            if title:
                entry["title"] = title
            else:
                entry.pop("title", None)
        if role is not None:
            if role:
                entry["role"] = role
            else:
                entry.pop("role", None)
        if entry == before:
            return False
        if entry:
            chats[chat_id] = entry
        else:
            chats.pop(chat_id, None)
        path = path_of(memory_path)
        tmp = path.with_suffix(".yaml.tmp")
        tmp.write_text(yaml.safe_dump({"chats": dict(sorted(chats.items()))}, sort_keys=True, allow_unicode=True),
                       encoding="utf-8")
        tmp.replace(path)
        return True
