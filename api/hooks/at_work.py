"""A turn still under way, told by a time (ruling 119): the light half of the recall hook.

An agent can work alone for an hour after one prompt. Each round of its tools (Claude Code's ``PostToolBatch``, Codex's
``PostToolUse``) runs the recall command in the background (``"async": true``: the agent never waits for it), and once in
:data:`EVERY_S` per session it tells the backend the session is still at it: the app, the session's id, the event.

This runs very often, so ``recall.py`` asks it first, before its own imports. It reads the first :data:`HEAD_BYTES` of
the harness's input and only what stands before the tools in it: what a tool was given or answered is never read. When
the session's id is not there, it says nothing. Stdlib only, no import of the rest unless something is sent.
"""

from __future__ import annotations

import os
import re
import sys
import time

EVENTS = ("PostToolBatch", "PostToolUse")
HEAD_BYTES = 4096
EVERY_S = 120
_TOOLS = re.compile(rb'"tool_[a-z_]+"\s*:')
_EVENT = re.compile(rb'"hook_event_name"\s*:\s*"([A-Za-z]+)"')
_SESSION = re.compile(rb'"session_id"\s*:\s*"([A-Za-z0-9][A-Za-z0-9._-]{7,127})"')
_SUB_AGENT = re.compile(rb'"agent_id"\s*:\s*"')


def head(fd: int = 0) -> bytes:
    """The first bytes of the input, at most :data:`HEAD_BYTES`; fewer only at its end."""
    out = b""
    while len(out) < HEAD_BYTES:
        chunk = os.read(fd, HEAD_BYTES - len(out))
        if not chunk:
            break
        out += chunk
    return out


def session(first: bytes) -> str | None:
    """``None`` when this input is not a tool's; ``""`` when it is and there is nothing to tell; else the session."""
    tools = _TOOLS.search(first)
    if tools is None:
        return None
    before = first[:tools.start()]
    event = _EVENT.search(before)
    if event is None:
        # Codex writes its fields in another order: the name may follow. It is a tool's event either way.
        return ""
    if event.group(1).decode() not in EVENTS:
        return None
    found = _SESSION.search(before)
    return "" if found is None or _SUB_AGENT.search(before) else found.group(1).decode()


def due(home: str, harness: str, sid: str, now: float | None = None) -> bool:
    """Whether this session has said nothing for :data:`EVERY_S`; marks it said. One empty file per session."""
    now = time.time() if now is None else now
    folder = os.path.join(home, "state", "at-work")
    mark = os.path.join(folder, f"{re.sub(r'[^a-z-]', '', harness)}-{sid}")
    try:
        if 0 <= now - os.stat(mark).st_mtime < EVERY_S:
            return False
    except OSError:
        pass
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if now - os.stat(path).st_mtime > 86400:
                os.unlink(path)
        os.close(os.open(mark, os.O_WRONLY | os.O_CREAT, 0o600))
        os.utime(mark, (now, now))
    except OSError:
        return False   # no place to remember it: silence, never a request per tool
    return True


def harness_of(argv: list[str]) -> str:
    return argv[argv.index("--harness") + 1] if "--harness" in argv[:-1] else "claude-code"


def tell(argv: list[str], environ, sid: str) -> dict | None:
    """The payload to hand to the recall hook's own sender, or None when there is nothing to say now."""
    if not sid or str(environ.get("CICADA_RECALL", "")).strip().lower() == "off":
        return None
    home = environ.get("CICADA_HOME") or os.path.join(os.path.expanduser("~"), ".cicada")
    return {"session_id": sid, "hook_event_name": "AtWork"} if due(home, harness_of(argv), sid) else None


def standard_input() -> bytes:
    """What ``recall.py`` reads when run: a tool's event ends here, or goes on as :func:`tell`'s few words with the rest
    left unread; any other event's input is given back whole."""
    seen = head()
    sid = session(seen)
    if sid is None:
        return seen + sys.stdin.buffer.read()
    payload = tell(sys.argv[1:], os.environ, sid)
    if payload is None:
        sys.exit(0)
    import json

    return json.dumps(payload).encode()
