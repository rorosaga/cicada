"""G272: the prompt hook's half of a reminder. The person types "remind me ..." to an agent; the rule files it.

Called by ``POST /capture/hook-context`` (``capture.hook_context_answer``, both the backend's route and the recall
process) after the recall note is built, so the note's own budget is untouched. No model: ``reminder_rule`` finds the
ask and its time in the message the person typed; ``reminders.add`` files it, keyed to this conversation and these
words, so the agent's own ``cicada_remind`` call with the same words fills the same item (one span, one reminder).

Rails kept here:

* **The person's own turn only.** A prompt the harness wrote (``hook_recall.typed``) is skipped, and so is fenced
  code, a quoted line and a tagged paste inside one (``reminder_rule``). A message another session's agent typed
  into this one is filed with its chat mark and held back from every list once that agent's session is captured
  (``reminders.held_back``).
* **Never into a demo bank** (``bank_registry.capture_bank``).
* **The prompt is never logged** (G136 K9): a failure logs its class name alone.
* **The commit runs after the answer**, off the request, so a slow git never costs the hook its budget.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from loguru import logger

from api.services import recall_text, reminder_rule
from api.services import private_store

#: At most this many items from one message.
MAX_ASKS = 2
HEADER = recall_text.INJECTION_PREFIX + " by Cicada's hook, not typed by them): a reminder kept from this message:"


@dataclass
class Filed:
    note: str
    memory_path: Path
    paths: list[str] = field(default_factory=list)
    session: str | None = None
    harness: str = ""


def maybe_ask(prompt: str) -> bool:
    """The cheap test the route runs inline: does this message hold an ask at all?"""
    return bool(prompt) and reminder_rule.has_trigger(prompt)


def file_from_prompt(memory_root, prompt: str, *, harness: str, session_id: str,
                     now: datetime | None = None) -> Filed | None:
    """File each ask in a typed message and return the note line that says it back, or ``None``. Never raises."""
    try:
        from api.services import bank_registry, chat_marks, handshake, hook_recall
        from api.services import reminders as store

        if not prompt or not hook_recall.typed(prompt):
            return None
        asks = reminder_rule.find(hook_recall.prompt_window(prompt))[:MAX_ASKS]
        if not asks:
            return None
        bank = bank_registry.capture_bank(Path(memory_root))
        if bank is None:
            return None
        tz = handshake.local_timezone() or "UTC"
        local_now = store._now(now).astimezone(ZoneInfo(tz))
        mark = chat_marks.mark(prompt, chat_marks._salt(create=False))
        filed = Filed(note="", memory_path=bank.path, session=session_id, harness=harness)
        lines = [HEADER]
        for ask in asks:
            what, quote, due, schedule = plan(ask, local_now, tz)
            got = store.add(bank.path, what=what, quote=quote, due=due, tz=tz, made_by=store.CICADA,
                            via="hook", harness=harness, session=session_id, mark=mark, now=local_now,
                            schedule=schedule)
            if got.get("action") not in ("added", "filled", "unchanged"):
                continue
            item = got["item"]
            filed.paths += got.get("paths") or []
            if item.due is None:
                lines.append(f"- {item.id}: {item.what}. No time said, so nothing will alert: ask them when, then "
                             f"cicada_remind(move=\"{item.id}\", when=...).")
            else:
                lines.append(f"- {item.id}: {item.what}, {store.local_when(item, tz)} ({tz}){schedule_words(item, tz)}; "
                             f"Cicada's phone app alerts. Say the time back. If they meant another time, "
                             f"cicada_remind(move=\"{item.id}\", when=...).")
            if not item.about:
                # The person's "this" is this conversation's, and only the agent in it can say what it is: any language,
                # no word list, and no model of Cicada's.
                lines.append(f"  If those words alone won't say later what it is about (\"this\", \"it\"), name it from "
                             f"this conversation in a few words: cicada_remind(move=\"{item.id}\", about=\"...\"). "
                             "Unsure: ask them, never guess.")
            if store.open_ended(item):
                lines.append(f"  It repeats with no end said: ask them now how long it runs (a course's length, a "
                             f"last day), then cicada_remind(move=\"{item.id}\", until=...).")
        if len(lines) == 1:
            return None
        filed.note = "\n".join(lines)
        return filed
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the prompt
        logger.warning(f"reminder hook: failed ({type(exc).__name__})")
        return None


def plan(ask, local_now: datetime, tz: str):
    """One ask -> ``(what, quote, due, schedule)``, read with no model: the time it names (from ``local_now``, when the
    words were said), and a repeat said in its sentence or the one before. Shared with ``reminder_heard``, so an ask
    heard in a window or a texted chat reads exactly as one typed to a hooked agent."""
    from api.services import reminders as store

    due = reminder_rule.resolve(ask.when_phrase, local_now, tz)
    rep = reminder_rule.repeats(ask.sentence)
    quote, what = ask.sentence, ask.what
    if rep is None and ask.lead_in and (rep := reminder_rule.repeats(ask.lead_in)) is not None:
        quote = ask.lead_in   # "I take it every 8 hours for 7 days. Can you remind me every time?"
    schedule = None
    if rep is not None:
        due = due or reminder_rule.first_due(rep, local_now)
        what = _bare(what) or _bare(ask.lead_in.removesuffix(ask.sentence)) or what
        until = reminder_rule.end_of(rep, due or local_now, local_now, tz)
        schedule = store.Schedule(repeat=rep.repeat, every_minutes=rep.every_minutes, until=until,
                                  ends_on_done=rep.ends_on_done or None)
    lead = reminder_rule.leads(ask.sentence)
    if lead and (rep is None or rep.repeat in store.CALENDAR):
        # Slice e: "a month before my visa expires on 3 March": the time said is the thing's own, the alerts come
        # before it ("before 3 March" is that day here, not the day before).
        phrase = re.sub(r"^\s*(?:before|by)\s+", "", ask.when_phrase or "", flags=re.I)
        event = reminder_rule.resolve(phrase, local_now, tz) if phrase else due
        what = _bare(what) or what
        base = schedule or store.Schedule()
        schedule = store.Schedule(**{**base.__dict__, "on": event, "leads": lead})
        due = event
    return what, quote, due, schedule


def _bare(text: str) -> str:
    """What to bring back without the schedule's words ("take it every 8 hours for 7 days" -> "take it")."""
    words = reminder_rule.SCHEDULE_WORDS.sub(" ", text or "")
    words = reminder_rule.LEAD_WORDS.sub(" ", words)
    words = re.sub(r"\b(?:can|could|would)\s+you\s+remind\s+me\b|\bremind\s+me\b", " ", words, flags=re.I)
    words = re.sub(r"\s+", " ", words).strip(" ,.;:!?")
    return re.sub(r"^(?:to|that|about|of|for)\s+", "", words, flags=re.I)[:200]


def schedule_words(item, tz: str | None) -> str:
    """``, then every 8 h until Tue 15 Dec 21:40`` (empty for a one-time reminder)."""
    from api.services import reminders as store

    lead = lead_words(item, tz)
    if not item.repeat:
        return lead
    how = {"daily": "daily", "weekly": "weekly", "monthly": "monthly", "yearly": "yearly"}.get(item.repeat) or \
        _gap(item.every_minutes or 0)
    end = ""
    if item.ends_on_done:
        end = " until they say it's done"
    elif (until := store.parse_when(item.until)) is not None:
        end = " until " + until.astimezone(store.zone(item.tz or tz)).strftime("%a %d %b %H:%M").replace(" 0", " ")
    elif item.count:
        end = f", {item.count} times"
    return f"{lead}, then {how}{end}"


def lead_words(item, tz: str | None) -> str:
    """`` (a month and a week before Wed 3 Mar 2027)`` for a dated item; empty otherwise."""
    from api.services import reminders as store

    on = store.parse_when(item.on)
    if on is None or not store.dated(item):
        return ""
    day = on.astimezone(store.zone(item.tz or tz)).strftime("%a %d %b %Y, %H:%M").replace(" 0", " ")
    spans = [lead_span(n) for n in item.lead_minutes if n]
    if not spans:
        return f" (on {day})"
    joined = spans[0] if len(spans) == 1 else ", ".join(spans[:-1]) + " and " + spans[-1]
    also = " and on the day" if 0 in item.lead_minutes else ""
    return f" ({joined} before {day}{also})"


def lead_span(minutes: int) -> str:
    """``a month``, ``2 weeks``, ``a day``, ``3 h``, ``30 min``."""
    for unit, size in (("month", 43200), ("week", 10080), ("day", 1440)):
        if minutes >= size and minutes % size == 0:
            n = minutes // size
            return f"a {unit}" if n == 1 else f"{n} {unit}s"
    if minutes % 60 == 0:
        return f"{minutes // 60} h"
    return f"{minutes} min"


def _gap(minutes: int) -> str:
    if minutes % (24 * 60) == 0:
        return f"every {minutes // (24 * 60)} days"
    if minutes % 60 == 0:
        return f"every {minutes // 60} h"
    return f"every {minutes} min"


#: Ruling 108 (3), amended 2026-12-15: where a due line was already said, per reminder and occurrence (outside the bank).
SAID_FILE = "reminder-due-said.json"
SAID_KEEP = 200


_OPEN: dict[str, tuple[str, list]] = {}


def _open_items(path: Path) -> list:
    """The bank's open reminders, parsed again only when an item file changed (a stat walk per prompt, no parse)."""
    from api.services import reminders as store

    stamp = store.stamp(path)
    hit = _OPEN.get(str(path))
    if hit is None or hit[0] != stamp:
        hit = (stamp, [r for r in store.list_items(path) if r.state == "open"])
        _OPEN[str(path)] = hit
    return hit[1]


def due_line(memory_root, prompt: str, *, harness: str, session_id: str, now: datetime | None = None) -> str | None:
    """One line for the reminders made in this harness that are due now or overdue and not marked done: the agent the
    person is talking to can log it ("I took it at 22:25") and say the next time. Once per occurrence; the phone stays
    the only alert, and this never starts a turn of its own. ``None`` when there is nothing to say. Never raises."""
    try:
        from api.services import bank_registry, hook_recall, handshake
        from api.services import reminders as store

        if not harness or not prompt or not hook_recall.typed(prompt):
            return None
        bank = bank_registry.capture_bank(Path(memory_root))
        if bank is None or not (bank.path / store.REMINDERS_DIR).is_dir():
            return None
        at = store._now(now)
        due = []
        for r in _open_items(bank.path):
            when = store.parse_when(r.due)
            if r.state != "open" or when is None or when > at or r.holder != store.CICADA or r.harness != harness:
                continue
            if r.via == "hook" and store.held_back(bank.path, r):
                continue
            due.append(r)
        if not due:
            return None
        said_path = private_store.home(SAID_FILE)
        try:
            said = json.loads(private_store.read_text(said_path)) if private_store.exists(said_path) else {}
        except (OSError, ValueError):
            said = {}
        fresh = [r for r in due if said.get(f"{bank.path.name}/{r.id}") != r.due]
        if not fresh:
            return None
        tz = handshake.local_timezone() or "UTC"
        lines = [recall_text.INJECTION_PREFIX + " by Cicada's hook, not typed by them): a reminder they asked for is "
                 "due and not marked done. Mention it once, briefly, only if it fits; if they say they did it, "
                 "record when:"]
        for r in fresh[:3]:
            course = f" ({p})" if (p := store.progress(r)) else ""
            context = store.context_words(r, None if r.about else store.conversation_title(bank.path, r))
            lines.append(f"- {r.id}: {r.what}{context}, due {store.local_when(r, tz)}{course}. "
                         f"cicada_remind(close=\"{r.id}\", outcome=\"done\", at=<when they did it>)")
            said[f"{bank.path.name}/{r.id}"] = r.due
        said = dict(list(said.items())[-SAID_KEEP:])
        said_path.parent.mkdir(parents=True, exist_ok=True)
        private_store.write_text(said_path, json.dumps(said))
        return "\n".join(lines)
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the prompt
        logger.warning(f"reminder hook: due line failed ({type(exc).__name__})")
        return None


def commit(filed: Filed) -> None:
    """The hook's commit, after the answer went out: Cicada's code wrote it from the person's words."""
    try:
        from api.services import reminders as store

        if filed.paths:
            store.commit(filed.memory_path, list(dict.fromkeys(filed.paths)), action="created", author=store.CICADA,
                         trigger=f"hook/{filed.harness or 'agent'}", session=filed.session)
    except Exception as exc:  # noqa: BLE001 — the file stands (files are the truth); only its commit is missing
        logger.warning(f"reminder hook: commit skipped ({type(exc).__name__})")
