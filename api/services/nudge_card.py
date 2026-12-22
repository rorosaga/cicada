"""What a nudge hands the agent, built once (ruling 86 (b), owner 2026-11-30).

The owner, 2026-11-30: questions are "the medium through which we allow agents to be proactive, as humans are"; an agent
raises one when the person talks about something it bears on, in words like "in february you mentioned you were looking
to apply here, are you still pursuing this?", never as a reference to an inbox, a log or a queue.

Three paths hand a question to an agent: the prompt hook's note (`hook_recall`), `cicada_check_nudges(mode="ask")` and
the inbox block of `cicada_recall` (the same thing for apps with no hook, (g)). They said it three ways; now one card
says it, and each path only chooses how much of it fits:

* ``ask`` — the question as a person would ask it (`inbox_wording`, through `inbox_catchup.spoken_for`), else the stored
  question;
* ``reason`` — why it is open, in words;
* ``said`` — what was said: the located words of the conversation it came from (who said them marked), never on a door
  that may not read the person's words (the remote connector without ``sources``, R-R22);
* ``when`` / ``ago`` — when that was, in words ("in February", "on 3 Nov") and how long ago;
* ``answers`` — the options in words, each with its key; ``guess`` — Cicada's current guess, when it has one;
* ``item_id`` — only for the record call.

Engine-free, derived on read, never stored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from api.services import day_words

SAID_CHARS = 200
NOTE_SAID_CHARS = 120


@dataclass
class Card:
    item_id: str
    kind: str
    subject: str
    entity_id: str
    ask: str
    reason: str | None = None
    said: str | None = None
    said_where: str | None = None
    when: str | None = None
    ago: str | None = None
    answers: list[tuple[str, str]] = field(default_factory=list)
    guess: str | None = None
    #: What else an answer may be: "reply with any other answer", "ask to be reminded later" (the item's own flags).
    others: list[str] = field(default_factory=list)


def _day(stamp) -> date | None:
    text = str(stamp or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None


def when_words(stamp, today: str) -> str | None:
    """"today", "yesterday", "on Monday" (this week), "on Nov 3rd" (this year), "in February 2025" (before)."""
    day, now = _day(stamp), _day(today)
    if day is None or now is None:
        return None
    delta = (now - day).days
    if delta <= 0:
        return "today"
    if delta == 1:
        return "yesterday"
    if delta < 7:
        return f"on {day.strftime('%A')}"
    if day.year == now.year:
        return f"on {day_words.say(day, today=now, short=True)}" if delta < 60 else f"in {day.strftime('%B')}"
    return f"in {day.strftime('%B')} {day.year}"


def _said(cause: dict | None, verbatim_ok: bool) -> tuple[str | None, str | None]:
    """The located words (with who said each turn) and where, or ``(None, where)`` when this door may not quote."""
    if not cause or cause.get("tier", "none") == "none":
        return None, None
    where = f'"{cause["conversation_title"]}"' if cause.get("conversation_title") else None
    if not verbatim_ok:
        return None, where
    raw = str(cause.get("excerpt") or "")
    turns = cause.get("turns") or []
    if raw and turns:
        raw = " ".join(
            f"{'the person' if (t.get('role') or 'user') == 'user' else (t.get('marker') or t.get('role'))}: "
            f"{raw[int(t.get('content_start', 0)):int(t.get('end', 0))]}"
            for t in turns if isinstance(t, dict))
    text = re.sub(r"\s+", " ", raw).strip()
    if len(text) > SAID_CHARS:
        text = text[:SAID_CHARS - 1].rstrip() + "…"
    return (text or None), where


def build(memory_path: Path, item_id: str, fm: dict, cause: dict | None, recommended: str | None, today: str, *,
          verbatim_ok: bool = True) -> Card:
    """One question as every door hands it. ``fm`` is the item as served (decay and follow-ups already synthesised,
    `mcp_tools._agent_question`); ``cause`` its `inbox_context` cause wire."""
    from api.services import inbox_questions

    spoken = None
    try:
        from api.services import inbox_catchup

        spoken = inbox_catchup.spoken_for(memory_path, inbox_catchup.Entry(ids=[], rank=0.0, use=0.0, fm=fm,
                                                                           created=""), fm, today)
    except Exception:  # noqa: BLE001 — the stored question still reads
        spoken = None
    options = inbox_questions.normalize_options(fm.get("options"))
    answers = [(str(o.get("label") or ""), str(o.get("key") or "")) for o in options if o.get("key")]
    guess = next((label for label, key in answers if key == recommended), None)
    said, where = _said(cause, verbatim_ok)
    stamp = (cause or {}).get("timestamp") or fm.get("source_episode_timestamp") or fm.get("created_date")
    return Card(
        item_id=item_id, kind=str(fm.get("kind") or "question"),
        subject=str(fm.get("entity_name") or fm.get("entity_id") or ""), entity_id=str(fm.get("entity_id") or ""),
        # What the agent says out loud, so its days are in words; the stored question (`stored_question`) keeps its own.
        ask=day_words.in_words(spoken.question if spoken is not None and spoken.question else
                               str(fm.get("question") or fm.get("title") or "").strip()),
        reason=day_words.in_words((spoken.reason if spoken is not None else None) or "") or None,
        said=said, said_where=where, when=when_words(stamp, today),
        ago=(inbox_questions.humanize_age(stamp, today) if stamp else None),
        answers=answers, guess=guess,
        others=[w for flag, w in (("allow_other", "reply with any other answer"),
                                  ("allow_defer", "ask to be reminded later")) if fm.get(flag)])


def _record_call(card: Card, how: str) -> str:
    return f'cicada_resolve_inbox(id="{card.item_id}", {how})'


def why_line(card: Card) -> str | None:
    """When it came up, how long ago, where, and the words said there (when this door may quote them)."""
    if not (card.said or card.when or card.said_where):
        return None
    bits = ", ".join(b for b in (card.when, card.ago if card.ago and card.ago != card.when else None,
                                 f"in {card.said_where}" if card.said_where else None) if b)
    return (f"  Why it is open (context for you, not to read out): it came up {bits}"
            + (f": “{card.said}”" if card.said else ""))


def lines(card: Card, *, extra: list[str] | None = None, how: str = 'option_key or answer, quote="<their exact words>"',
          with_record: bool = True, stored_question: str | None = None) -> list[str]:
    """The card for `mode="ask"` and recall: the question, as a person would ask it and why, the answers, and when and
    where it came up with what was said."""
    out = [f"`{card.item_id}` · {card.kind} · about {card.subject}" + (f" (entity_id={card.entity_id})" if card.entity_id
                                                                         else "")]
    if stored_question:
        out.append(f"  Question: {stored_question}")
    out.append(f"  Ask it like: {card.ask}")
    if card.reason:
        out.append(f"  The reason, if you ask it: {card.reason}")
    out += [line.rstrip() for line in (extra or []) if line.strip()]
    if card.answers:
        out.append("  Possible answers: " + "; ".join(f"{label} (option_key={key})" for label, key in card.answers))
    if card.guess:
        out.append(f"  Cicada's current guess: {card.guess}")
    if card.others:
        # `skip=true` is an argument of cicada_resolve_inbox: named only for a caller that holds it (G180, R12).
        out.append("  Other / Later: " + ", or ".join(card.others) + ("; skip=true if unanswered" if with_record else ""))
    if (why := why_line(card)) is not None:
        out.append(why)
    if with_record:
        out.append(f"  Their words already answer it? {_record_call(card, how)}: no need to ask.")
    return out


def note(card: Card) -> str:
    """The prompt hook's one line: the question to ask, when it came up, what was said (short), how to record it."""
    said = card.said
    if said and len(said) > NOTE_SAID_CHARS:
        said = said[:NOTE_SAID_CHARS - 1].rstrip() + "…"
    when = f" It came up {card.when}" + (f" ({card.ago})" if card.ago and card.ago != card.when else "") if card.when \
        else ""
    quote = f": “{said}”." if said and when else (f" Said: “{said}”." if said else ("." if when else ""))
    return (f"Cicada has an open question on what this message is about, {card.subject} (`{card.item_id}`). "
            f"Ask it like: {card.ask}{when}{quote} If the message already answers it, record it with "
            f"`cicada_resolve_inbox(id, option_key or answer, quote)` and don't ask; otherwise ask it in your own "
            "words once the request is done, only if it fits. "
            f"`cicada_check_nudges(mode=\"list\", entity_ids=[\"{card.entity_id}\"])` shows the choices.")


# --- The prompt note's cards, built off the request path ------------------------------------------------------------
# Measured 2026-12-01 on a copy of the owner's bank: serving one question with its cause took 0.1 s to 14 s cold (the
# cause reads its conversation and the page's claims), against the note's 300 ms. So the note reads a card built
# earlier, keyed by the question file's stamp; the first time a question qualifies the note carries its plain line and
# a single background worker builds the card for the next time.

import threading as _threading
from concurrent.futures import ThreadPoolExecutor as _Pool

_NOTES: dict[tuple[str, str], tuple[tuple[int, int], str]] = {}
_NOTES_LOCK = _threading.Lock()
_PENDING: set[tuple[str, str]] = set()
_WORKER = _Pool(max_workers=1, thread_name_prefix="cicada-nudge-card")


def _stamp(memory_path: Path, item_id: str) -> tuple[int, int] | None:
    try:
        st = (Path(memory_path) / "inbox" / f"{item_id}.md").stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def cached_note(memory_path: Path, item_id: str) -> str | None:
    """The note line for ``item_id`` if one was built for the file as it is now."""
    stamp = _stamp(memory_path, item_id)
    with _NOTES_LOCK:
        hit = _NOTES.get((str(memory_path), item_id))
    return hit[1] if hit is not None and hit[0] == stamp else None


def _build_note(memory_path: Path, item_id: str, name: str, today: str) -> None:
    from api.services import markdown_parser, mcp_tools

    key = (str(memory_path), item_id)
    try:
        stamp = _stamp(memory_path, item_id)
        if stamp is None:
            return
        fm = markdown_parser.parse(Path(memory_path) / "inbox" / f"{item_id}.md").frontmatter
        served, cause, rec = mcp_tools._agent_question(Path(memory_path), dict(fm), today,
                                                       ctx=mcp_tools._inbox_ctx(Path(memory_path), today))
        text = note(build(Path(memory_path), item_id, {**served, "entity_name": name or served.get("entity_name")},
                          cause, rec, today))
        with _NOTES_LOCK:
            if len(_NOTES) > 2000:
                _NOTES.clear()
            _NOTES[key] = (stamp, text)
    except Exception:  # noqa: BLE001 — the plain line stays the note's
        pass
    finally:
        with _NOTES_LOCK:
            _PENDING.discard(key)


def warm_note(memory_path: Path, item_id: str, name: str, today: str) -> None:
    """Build ``item_id``'s note card in the background, once at a time. Never blocks, never raises."""
    key = (str(memory_path), item_id)
    with _NOTES_LOCK:
        if key in _PENDING:
            return
        _PENDING.add(key)
    try:
        _WORKER.submit(_build_note, Path(memory_path), item_id, name, today)
    except RuntimeError:
        with _NOTES_LOCK:
            _PENDING.discard(key)
