"""One conversation read from its window and relayed by its app's model is one episode (G255, ruling 96; rulings 32, 57).

The same chat can reach Cicada by two doors at once: the Mac app reads it from the Claude app's window or from
claude.ai / chatgpt.com in Chrome (``window_capture``, harness ``claude-desktop``, ``claude-web``, ``chatgpt``), and the
app's model relays it through the remote connector or the desktop app's local server (``relay_capture``). The relay is
not withheld while the window is read, because the same connector is the only door for that chat on the phone. The
doors share no conversation id: the window names the conversation it shows, the relay a handle its handshake minted.
They meet only on the person's words.

**The window wins.** Its words are the person's own, read with no model between (``capture: window``); a relay is a
model's copy that may paraphrase (``evidence_kind: assistant``). So once the window has seen a conversation:

* a relayed turn the window already holds writes nothing (the model is told "Captured." and keeps calling, so the
  phone is still heard);
* a relayed turn the window did not see (said on the phone, or relayed a moment before the window read it) is kept in
  the window's episode, the person's line marked ``relayed [App]:`` (never their own words), the reply ``assistant:``;
* a window turn that a relayed line in its episode already holds takes that line's place, verbatim (the race the
  other way round);
* a relay episode started before the window saw the chat, and not yet read by anything, is folded in: its turns the
  window lacks are kept in the window's episode in their order, and the relay episode keeps only who and when and
  points at the window's (``relay.kept_in``, ``processed_by: kept_in_window``), so its words are never read twice. One
  Sleep already read stays as it is (what it taught stands); only its later turns go to the window's episode.

The two are tied once and for all by the relay's handle (``window.relays`` on the window episode, ``relay.kept_in`` on a
folded relay episode). They are found the first time by the person's words: a message long enough to tell two
conversations apart (``turn_capture.relay_match_key``) anywhere in the other episode within two days; a shorter one
only as the other episode's last person turn, written in the last minutes, and only when exactly one episode fits.

An export (ruling 58) then upgrades the window episode as before (``episode_staging.window_for``); a folded relay
episode is never an export's candidate. No model; nothing here logs a word.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services import bank_index, episode_delete, markdown_parser

#: A relaying app -> the window apps (``window_capture.APPS``) whose chats are the same account's chats.
RELAY_WINDOWS = {"claude": ("claude", "claude-web"), "chatgpt": ("chatgpt-web",), "gemini": ("gemini-web",)}
#: Where a folded relay episode points, and what marks it read.
KEPT_IN = "kept_in"
PROCESSED_BY = "kept_in_window"
#: How far apart two doors' copies of a long message may be and still be one conversation.
MATCH_WINDOW = timedelta(days=2)
#: A short message is matched only as the last turn, this recently (ruling 57's window for the other door).
SHORT_WINDOW = timedelta(minutes=10)
#: How far back a relayed copy of a window turn (or the reverse) is looked for: the doors race over a turn or two.
RECENT_TURNS = 6
_RELAYED_ROLE = re.compile(r"^relayed \[[^\]\n]{1,64}\]$")


def is_relayed_role(role: str | None) -> bool:
    return bool(role) and bool(_RELAYED_ROLE.match(str(role)))


def words(text: str | None) -> str:
    """A turn's words however its door rendered them (the export upgrade's own rule, ``episode_staging._turn_key``)."""
    return "".join(c for c in (text or "").casefold() if c.isalnum())[:400]


def family(relay_app: str | None) -> tuple[str, ...]:
    return RELAY_WINDOWS.get(str(relay_app or ""), ())


def relay_app_of(window_app: str | None) -> str | None:
    return next((r for r, apps in RELAY_WINDOWS.items() if window_app in apps), None)


def kept_in(fm: dict | None) -> str | None:
    """The window episode a folded relay episode's words now live in, or ``None``."""
    relay = (fm or {}).get("relay")
    found = relay.get(KEPT_IN) if isinstance(relay, dict) else None
    return str(found) if found else None


def _when(value) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return at.astimezone(timezone.utc) if at.tzinfo else None


def _person_words(body: str) -> list[str]:
    from api.services import evidence

    return [words(body[t.content_start:t.end]) for t in evidence.turns(body)
            if t.marker and (t.role == "user" or str(t.marker).startswith("relayed"))]


def _matches(said: str, held: list[str], last_at, now: datetime) -> bool:
    """``said`` (one person message's words) is one of ``held`` the way this module ties two doors (see the docstring)."""
    from api.services.turn_capture import RELAY_MATCH_MIN

    at = _when(last_at)
    if not said or not held or at is None:
        return False
    if len(said) >= RELAY_MATCH_MIN:
        return abs(now - at) <= MATCH_WINDOW and said in held
    return abs(now - at) <= SHORT_WINDOW and held[-1] == said


def _recent(fm: dict, now: datetime) -> bool:
    """Written within the longest match window: the only episodes worth opening (a header read, no body)."""
    at = _when(fm.get("last_turn_at"))
    return at is not None and abs(now - at) <= MATCH_WINDOW


def _usable(fm: dict) -> bool:
    return not episode_delete.is_deleted(fm) and not fm.get("source_deleted_at")


def window_for_relay(memory_path: Path, relay_app: str | None, handle: str, message: str | None,
                     now: datetime) -> Path | None:
    """The window episode a relayed conversation is: the one already tied to this handle, else the one window episode of
    the same account that holds this message. ``None`` when there is none, or more than one could be it."""
    apps = family(relay_app)
    if not apps:
        return None
    said = words(message)
    tied: list[Path] = []
    found: list[Path] = []
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter or {}
        record = fm.get("window")
        if not isinstance(record, dict) or record.get("app") not in apps or not _usable(fm):
            continue
        if handle in (record.get("relays") or ()):
            tied.append(Path(f.path))
            continue
        if said and _recent(fm, now) and _matches(said, _person_words(markdown_parser.parse(Path(f.path)).body), fm.get("last_turn_at"), now):
            found.append(Path(f.path))
    if tied:
        return tied[0]
    return found[0] if len(found) == 1 else None


def relay_to_fold(memory_path: Path, window_app: str, said_texts: list[str], now: datetime) -> Path | None:
    """The one relay episode of this window's account that holds one of these person messages and that nothing has read
    yet, to be folded into the window's episode; ``None`` when there is none or more than one."""
    from api.services import episode_staging

    relay_app = relay_app_of(window_app)
    said = [w for w in (words(t) for t in said_texts) if w]
    if relay_app is None or not said:
        return None
    found: list[Path] = []
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter or {}
        relay = fm.get("relay")
        if (not isinstance(relay, dict) or relay.get("app") != relay_app or relay.get("upgraded_at")
                or relay.get(KEPT_IN) or not _usable(fm) or fm.get("processed")
                or (fm.get(episode_staging.REVISED_KEY) or {}).get("consolidated_hash") or not _recent(fm, now)):
            continue
        held = _person_words(markdown_parser.parse(Path(f.path)).body)
        if any(_matches(s, held, fm.get("last_turn_at"), now) for s in said):
            found.append(Path(f.path))
    return found[0] if len(found) == 1 else None


def adopt(kept: list, ids: list, user_text: str | None, turn_id: str | None) -> None:
    """The window's turn ``turn_id`` arrives after its relayed copy: the relayed line (and the reply kept after it with
    no id) take the window's turn id and the person's role, so the keyed merge replaces their words with the window's.
    Nothing when the window already holds this turn or no recent relayed line is these words."""
    from dataclasses import replace

    said = words(user_text)
    if turn_id is None or not said or any(k == turn_id for k in ids):
        return
    for i in range(len(kept) - 1, max(-1, len(kept) - 1 - RECENT_TURNS), -1):
        if is_relayed_role(kept[i].role) and words(kept[i].text) == said:
            kept[i] = replace(kept[i], role="user")
            ids[i] = turn_id
            if i + 1 < len(kept) and kept[i + 1].role == "assistant" and ids[i + 1] is None:
                ids[i + 1] = turn_id
            return


def add_relayed(kept: list, ids: list, posted: list, *, marker: str, now: str) -> bool:
    """A relayed turn into the window's episode (not upgraded): a reply or a message one of its recent turns already
    holds is a copy and adds nothing; anything else is appended, the person's line under ``marker``. True when it grew."""
    from dataclasses import replace

    from api.services.transcript_extract import clean_turn

    recent = kept[-RECENT_TURNS:]
    replies = {words(t.text) for t in recent if t.role == "assistant"}
    person = {words(t.text) for t in recent if t.role == "user" or is_relayed_role(t.role)}
    grew = False
    for p in posted:
        turn, _ = clean_turn(p.speaker, p.text, first=False, ts=now)
        if turn is None:
            continue
        said = words(turn.text)
        if p.speaker == "assistant":
            if said in replies:
                continue
            replies.add(said)
        else:
            if said in person:
                continue
            person.add(said)
            turn = replace(turn, role=marker)
        kept.append(turn)
        ids.append(None)
        grew = True
    return grew


def fold_turns(kept: list, ids: list, relayed: list, *, marker: str) -> int:
    """The relay episode's turns (``relayed``, in order) into the window's: a turn the window holds is an anchor, one it
    lacks is kept just after the last anchor, the person's line under ``marker``. Returns how many were added."""
    from dataclasses import replace

    def key(t) -> tuple[str, str]:
        return ("assistant" if t.role == "assistant" else "person", words(t.text))

    at = 0
    added = 0
    for turn in relayed:
        found = next((i for i in range(at, len(kept)) if key(kept[i]) == key(turn)), None)
        if found is not None:
            at = found + 1
            continue
        kept.insert(at, turn if turn.role == "assistant" else replace(turn, role=marker))
        ids.insert(at, None)
        at += 1
        added += 1
    return added


def retire(path: Path, window_id: str, *, at: str) -> None:
    """A folded relay episode is marked, never replaced or deleted: its file, id, body and hash stay as written; its
    record says where its words now live (``relay.kept_in``) and it leaves every queue (``processed_by:
    kept_in_window``), so nothing reads it a second time. Chats, search and the indexes skip it; the person's Delete of
    the window episode takes it too, as unread (``episode_delete``). The caller holds the episode lock."""
    stored = markdown_parser.parse(path)
    fm = dict(stored.frontmatter)
    fm["relay"] = {**(fm.get("relay") or {}), KEPT_IN: window_id, "kept_at": at}
    fm["processed"] = True
    fm["processed_by"] = PROCESSED_BY
    markdown_parser.write(path, fm, stored.body)


def copies_of(memory_path: Path, episode_ids: list[str]) -> list[str]:
    """The relay episodes kept in these window episodes (``relay.kept_in``), not yet deleted."""
    wanted = {str(i) for i in episode_ids}
    return [Path(f.path).stem for f in bank_index.files(memory_path, "episodes")
            if kept_in(f.frontmatter) in wanted and not episode_delete.is_deleted(f.frontmatter)]


def never_read(fm: dict | None) -> bool:
    """A folded relay episode left the queues without being read: for Delete it is unread."""
    return (fm or {}).get("processed_by") == PROCESSED_BY
