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

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from loguru import logger

from api.services import recall_text, reminder_rule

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
        local_now = (now or datetime.now(ZoneInfo(tz))).astimezone(ZoneInfo(tz))
        mark = chat_marks.mark(prompt, chat_marks._salt(create=False))
        filed = Filed(note="", memory_path=bank.path, session=session_id, harness=harness)
        lines = [HEADER]
        for ask in asks:
            due = reminder_rule.resolve(ask.when_phrase, local_now, tz)
            got = store.add(bank.path, what=ask.what, quote=ask.sentence, due=due, tz=tz, made_by=store.CICADA,
                            via="hook", harness=harness, session=session_id, mark=mark, now=local_now)
            if got.get("action") not in ("added", "filled", "unchanged"):
                continue
            item = got["item"]
            filed.paths += got.get("paths") or []
            if item.due is None:
                lines.append(f"- {item.id}: {item.what}. No time said, so nothing will alert: ask them when, then "
                             f"cicada_remind(move=\"{item.id}\", when=...).")
            else:
                lines.append(f"- {item.id}: {item.what}, {store.local_when(item, tz)} ({tz}); Cicada's phone app "
                             f"alerts. Say the time back. If they meant another time, cicada_remind(move=\"{item.id}\", "
                             f"when=...).")
        if len(lines) == 1:
            return None
        filed.note = "\n".join(lines)
        return filed
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the prompt
        logger.warning(f"reminder hook: failed ({type(exc).__name__})")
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
