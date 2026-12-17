"""Chat text read from an AI app's window (ruling 96, G255; widens G221).

The Mac app reads the conversation shown in the Claude app's window, or on claude.ai, chatgpt.com or gemini.google.com
in Chrome's front window (G255, 2026-12-06 and 2026-12-09), by Accessibility and posts each turn to ``/capture/turn``
under the harness of the app the conversation is had in (``claude-desktop``, ``claude-web``, ``chatgpt``,
``gemini-web``). This module is the backend's half: which apps may be
read this way, the person's switch for each, and what a window episode records. The backend never opens an
Accessibility tree or a path; the words arrive as bytes, like a Cursor hook's.

* **Whose words.** The person's bubble is read verbatim from what they typed, with no model in between, so it is their
  own words (heard, not relayed: rulings 32 and 57 cover only the model-relayed path). The episode says how it came:
  ``capture: window``. A reply is the assistant's, as in every harness session (``external:<harness>``).
* **The switch.** One file, ``$CICADA_HOME/chat_window_switch.json``, that every process reads: the backend refuses a
  window turn for an app that is off, and the stdio MCP server does not offer the Claude app the local relay while its
  window is read (``relay_capture.local_relay_allowed``), so one conversation is never kept twice. No file, or a
  damaged one, is off.
* **The export upgrade.** A window episode records ``window: {app, first}``, ``first`` the match key of the first
  person turn it holds (``turn_capture.relay_match_key``). An export conversation of that app holding that turn upgrades
  the episode in place (``episode_staging.window_for``); the window's turns the export lacks stay after it, still the
  person's and the assistant's (ruling 58's tail, without the relayed marker).
* **Heard and relayed (G255).** The same chat relayed by its app's model is kept in the window's episode, never a second
  one (``window_join``); the relay handles tied to it are ``window.relays``.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

#: An app or site whose window may be read (ruling 96) -> the harness its turns are captured under: a site's is the
#: harness its remote connector already stamps, so one app is one name. Measured 2026-12-06: the ChatGPT app's window
#: is not readable. gemini.google.com (2026-12-09) leaves turns off screen out of its page's tree, so the Mac app sends
#: only turns it watched appear there, never a read passed off as the whole chat.
APPS = {"claude": "claude-desktop", "claude-web": "claude-web", "chatgpt-web": "chatgpt", "gemini-web": "gemini-web"}
#: The harness -> its app.
HARNESS_APP = {harness: app for app, harness in APPS.items()}
SWITCH_FILE = "chat_window_switch.json"
#: The episode's record of a window capture.
KEY = "window"
#: How the episode came (``capture: window``), beside the writer's own ``capture_kind``.
CAPTURE = "window"
REFUSAL = "window_off"


def _switch_path() -> Path:
    root = os.environ.get("CICADA_HOME") or str(Path.home() / ".cicada")
    return Path(root).expanduser() / SWITCH_FILE


def _read() -> dict:
    try:
        data = json.loads(_switch_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    apps = data.get("apps") if isinstance(data, dict) else None
    return apps if isinstance(apps, dict) else {}


def enabled(app: str) -> bool:
    """Whether the person turned on reading ``app``'s window. Read from the file each time: the backend, a stdio MCP
    server and the CLI never disagree. Off for an unknown app, a missing file or a damaged one."""
    if app not in APPS:
        return False
    entry = _read().get(app)
    return isinstance(entry, dict) and entry.get("on") is True


def state() -> dict:
    """Every app's switch, for the app's source row: ``{app: {on, at}}``."""
    stored = _read()
    out = {}
    for app in APPS:
        entry = stored.get(app) if isinstance(stored.get(app), dict) else {}
        out[app] = {"on": entry.get("on") is True, "at": entry.get("at")}
    return out


def set_enabled(app: str, on: bool, *, by: str = "api-token") -> dict:
    """The one writer of the switch (``PUT /sources/chat-window``). Records when and by what: the route cannot tell
    the person from anything else holding this Mac's API token, so it records the token, never "person"."""
    if app not in APPS:
        raise ValueError(f"not an app whose window may be read: {app}")
    apps = _read()
    apps[app] = {"on": bool(on), "at": datetime.now(timezone.utc).isoformat(), "by": by}
    path = _switch_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{SWITCH_FILE}.{os.getpid()}")
    tmp.write_text(json.dumps({"apps": apps}), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return {"app": app, **apps[app]}


def app_of(harness: str | None) -> str | None:
    """The app a harness's window is, or ``None`` for a harness that is not read from a window."""
    return HARNESS_APP.get(str(harness or ""))


def episode_extra(app: str, first_person_text: str | None, *, prior: dict | None = None, relays=()) -> dict:
    """What a window episode records beside the turns. ``relays`` (G255, ``window_join``): the relay handles of the same
    chat kept in this episode, added to those ``prior`` (its record as stored) already names."""
    from api.services.turn_capture import relay_match_key

    record: dict = {"app": app}
    key = relay_match_key(first_person_text)
    if key is not None:
        record["first"] = key
    held = list((prior or {}).get("relays") or ()) if isinstance(prior, dict) else []
    held += [h for h in relays if h and h not in held]
    if held:
        record["relays"] = held
    return {"capture": CAPTURE, KEY: record}


def upgraded(fm: dict | None) -> bool:
    """An export already upgraded this window episode in place."""
    record = (fm or {}).get(KEY)
    return isinstance(record, dict) and bool(record.get("upgraded_at"))
