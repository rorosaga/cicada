"""G272 slice d: a "remind me" said where no hook runs is kept the moment it is captured.

Most of the person's asks never pass a prompt hook: they are texted to an assistant over Messages, or typed into an AI
app whose window Cicada reads (ruling 96). Before this the rule (``reminder_rule``) heard only the hooked harnesses, so
those asks reached Cicada as a conversation for Sleep at best and never as a reminder. This module runs the very same
no-model rule over the person's own new lines as they are captured, and files what it finds through ``reminders``.

Two ways in, called by their capture routes once the conversation is staged:

* **A texted assistant** (``from_messages``): only a ticked Messages conversation whose other side is an agent (the
  person's mark or an identified detection, ``agent_detectors``), only the person's own messages (``from_me``). That
  assistant answered them and brings the reminder back itself, so the item is **held by it** (ruling 108 (5)): kept in
  memory, listed, never alerted by the phone, so the person is never nudged twice. A chat with a person is never read
  for reminders: "remind me" to a friend is the friend's to keep.
* **An AI app's window** (``from_window``): only the turns the window reader watched appear (it never sends history),
  only the person's (``user``). Those apps do not bring a reminder back, so Cicada holds it and the phone alerts. The
  app's own agent calling ``cicada_remind`` with the same words fills the same item (``reminders._same_ask``).

Rails kept here: no model (string work and file I/O); the person's own lines only, never an agent's; a line older than
:data:`FRESH` is history, not an ask now, so a first sync's back-read files nothing; each line is filed at most once
(``heard``, a hash of where it was heard and the line's own key, checked across every item, closed ones too); never into
a demo bank (the routes' demo gate, and ``demo_guard`` here); a failure logs its class name, never the words.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from loguru import logger

from api.services import reminder_hook, reminder_rule

#: A line older than this when it is captured is history: a back-read, a re-sync, a phone that was off.
FRESH = timedelta(hours=6)
#: At most this many items from one line, as the hook (``reminder_hook.MAX_ASKS``).
MAX_ASKS = reminder_hook.MAX_ASKS
#: The harness name items heard in Messages carry (the channel; the agent's own name rides as ``client``).
MESSAGES = "messages"


@dataclass(frozen=True)
class Line:
    """One line the person wrote: its own stable key where the source has one, when it was written, its words."""
    key: str
    at: datetime
    text: str


def heard_key(harness: str, place: str, line_key: str, index: int) -> str:
    raw = f"{harness}|{place}|{line_key}|{index}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def file_lines(memory_path, lines: list[Line], *, harness: str, place: str, holder: str, session: str | None,
               client: str | None = None, now: datetime | None = None) -> list[str]:
    """File the asks in ``lines``; the memory-relative paths written, for the caller's commit. Never raises."""
    try:
        from api.services import demo_guard, handshake
        from api.services import reminders as store

        lines = [ln for ln in lines if ln.text and reminder_hook.maybe_ask(ln.text)]
        if not lines:
            return []
        memory_path = Path(memory_path)
        if demo_guard.is_demo(memory_path):
            return []
        at_now = store._now(now)
        tz = handshake.local_timezone() or "UTC"
        zone = ZoneInfo(tz) if tz != "UTC" else timezone.utc
        seen = {r.heard for r in store.list_items(memory_path) if r.heard}
        paths: list[str] = []
        for ln in lines:
            said = ln.at if ln.at.tzinfo else ln.at.replace(tzinfo=timezone.utc)
            if at_now - said > FRESH or said - at_now > timedelta(minutes=10):
                continue
            for i, ask in enumerate(reminder_rule.find(ln.text)[:MAX_ASKS]):
                key = heard_key(harness, place, ln.key, i)
                if key in seen:
                    continue
                what, quote, due, schedule = reminder_hook.plan(ask, said.astimezone(zone), tz)
                got = store.add(memory_path, what=what, quote=quote, due=due, tz=tz, made_by=store.CICADA,
                                via="capture", holder=holder, harness=harness, session=session, client=client,
                                now=at_now, schedule=schedule, heard=key)
                if got.get("action") in ("added", "filled"):
                    paths += got.get("paths") or []
                seen.add(key)
        return list(dict.fromkeys(paths))
    except Exception as exc:  # noqa: BLE001 — capture's answer never depends on this; the class, never the words
        logger.warning(f"reminder_heard: failed ({type(exc).__name__})")
        return []


def from_messages(memory_path, *, conversation: str, actor, messages, now: datetime | None = None) -> list[str]:
    """A ticked Messages conversation with an agent: the person's own new messages, held by that agent."""
    from api.services import agent_detectors

    if getattr(actor, "kind", None) != agent_detectors.AGENT or not getattr(actor, "label", ""):
        return []
    lines = []
    for m in messages:
        if not m.from_me or m.unsent or not m.text:
            continue
        try:
            at = datetime.fromisoformat(str(m.ts).replace("Z", "+00:00"))
        except ValueError:
            continue
        lines.append(Line(key=m.key, at=at, text=m.text))
    return file_lines(memory_path, lines, harness=MESSAGES, place=conversation, holder=actor.label,
                      session=conversation, client=actor.label, now=now)


def from_window(memory_path, *, harness: str, session_id: str, turns, turn_id: str | None = None,
                now: datetime | None = None) -> list[str]:
    """A live turn read from an AI app's window: the person's words, held by Cicada (the phone alerts)."""
    from api.services import reminders as store, window_capture

    if window_capture.app_of(harness) is None:
        return []
    at = store._now(now)
    lines = [Line(key=f"{turn_id or ''}|{store.fold(t.text)}", at=at, text=t.text)
             for t in turns if getattr(t, "speaker", None) == "user" and t.text]
    return file_lines(memory_path, lines, harness=harness, place=session_id, holder=store.CICADA,
                      session=session_id, now=at)


def commit(memory_path, paths: list[str], *, trigger: str, session: str | None) -> None:
    """The reminders writer's own commit, as Cicada (its rule wrote it from the person's words). Never raises."""
    try:
        from api.services import reminders as store

        if paths:
            store.commit(Path(memory_path), list(dict.fromkeys(paths)), action="created", author=store.CICADA,
                         trigger=trigger, session=session)
    except Exception as exc:  # noqa: BLE001 — the file stands (files are the truth); only its commit is missing
        logger.warning(f"reminder_heard: commit skipped ({type(exc).__name__})")
