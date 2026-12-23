"""What a Sleep run does once, after its last batch, instead of after every batch (G237, behind ``sleep_finish_once``).

A run reads in batches, and a page the run keeps hearing about used to get its text, and its new facts checked for repeats,
in every batch that touched it. With the switch on, a batch only merges what it read, by code, and marks the page; the
finishing pass (``sleep_cycle._drain``) then does each page once, over everything the run said about it.

**The marks are the queue**, kept on the pages and committed with the batch that made them. A run that is stopped, meets a
limit or dies leaves its pages marked, and the next run's finishing pass takes them. Two marks, because the two are owed
apart (a page's text may wait until someone reads the page, ruling 70; a check for repeats does not):

* ``prose_owed`` (`prose_owed`): the page's text. With the switch on it also holds the day each new line was said, so the
  text is written from all of the run's lines in the order they were said, not from the last few.
* ``repeats_owed``: a short hash of each fact the run added that has not been held against the page's other facts yet.

**In slices** (:class:`Slice`): the pass writes at most :data:`SLICE` pages, commits, and goes on, so a plan limit late in a
long pass loses one slice of calls and never the whole pass. A page is taken once per run even when its call failed.

**Habits and open questions** rest on conversations, not on a page, so what they owe is a list of conversation ids, by batch,
beside the bank (:data:`OWED_FILE`). One commit after the last page slice looks for the run's habits (`run_habits`) and
reads each open question once (`inbox_tend.run_pass`).

Holds hashes, days and ids, never text.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

#: Pages one committed slice of the finishing pass may take.
SLICE = 80
REPEATS_KEY = "repeats_owed"


def on(settings) -> bool:
    return bool(getattr(settings, "sleep_finish_once", False))


@dataclass
class Slice:
    """One committed part of the finishing pass: ``seen`` is the run's (a page is taken once), ``took`` this slice's."""

    seen: set[str] = field(default_factory=set)
    limit: int = SLICE
    took: list[str] = field(default_factory=list)
    #: The pass's last commit: the run's habits and open questions, after every page.
    reads: bool = False
    #: The small stuff assumed (`inbox_tend.policy_pass`), after those words were read, so words come before silence.
    policy: bool = False

    @property
    def full(self) -> bool:
        return len(self.took) >= self.limit

    def take(self, page_id: str) -> bool:
        if page_id in self.seen or self.full:
            return False
        self.seen.add(page_id)
        self.took.append(page_id)
        return True


def due(memory_path, settings) -> bool:
    """Anything an earlier batch or run left for the finishing pass."""
    return reads_waiting(memory_path) or waiting(memory_path, settings)


def reads_waiting(memory_path) -> bool:
    return bool(reads(memory_path, HABITS) or reads(memory_path, QUESTIONS))


def waiting(memory_path, settings) -> bool:
    """A page the finishing pass would take now: one marked, unless only its text is owed and that waits for a read."""
    from api.services import bank_index, lazy_articles, prose_owed

    night, reads = date.today(), None
    marked = [f for f in bank_index.files(memory_path, "entities")
              if repeats(f.frontmatter) or prose_owed.owed(f.frontmatter)]
    if marked and getattr(settings, "page_articles_enabled", False) and getattr(settings, "page_articles_lazy", False):
        reads = lazy_articles.live_reads(memory_path, night)
    return any(repeats(f.frontmatter) or not lazy_articles.waits(f.stem, reads, night) for f in marked)


# --------------------------------------------------------------------------- the conversations two steps still owe a read

HABITS, QUESTIONS = "habits", "questions"
#: Beside the bank, never in it (`sleep_local`): ``{step: [[conversation ids of a batch], …]}``, batches in the order read.
OWED_FILE = "finish_owed.json"


def _owed_path(memory_path):
    from api.services import sleep_local

    return sleep_local.bank_dir(memory_path, create=False) / OWED_FILE


def _read_owed(memory_path) -> dict[str, list[list[str]]]:
    from api.services import sleep_local

    raw = sleep_local.read_json(_owed_path(memory_path))
    raw = raw if isinstance(raw, dict) else {}
    return {step: [[str(i) for i in batch if i] for batch in raw.get(step) or [] if isinstance(batch, list)]
            for step in (HABITS, QUESTIONS)}


def owe_reads(memory_path, ids, steps=(HABITS, QUESTIONS)) -> None:
    """Written before the batch's first page, so a run that dies after it still owes them (`reads` drops what never landed)."""
    from api.services import sleep_local

    ids = [str(i) for i in ids if i]
    if not ids:
        return
    owed = _read_owed(memory_path)
    for step in steps:
        owed[step].append(ids)
    sleep_local.write_json(_owed_path(memory_path), owed)


def reads(memory_path, step: str) -> list[list[str]]:
    """The batches ``step`` still owes, less a conversation Sleep never finished reading (it is read again, and owed again)
    or that is gone from the bank."""
    from api.services import bank_index

    owed = _read_owed(memory_path)[step]
    if not owed:
        return []
    done = {f.stem for f in bank_index.files(memory_path, "episodes") if f.frontmatter.get("processed")}
    return [kept for batch in owed if (kept := [i for i in batch if i in done])]


def reads_paid(memory_path, step: str, *, left=()) -> None:
    """``step`` is done with everything it owed but ``left`` (conversations whose call gave nothing usable)."""
    from api.services import sleep_local

    owed = _read_owed(memory_path)
    owed[step] = [list(left)] if left else []
    if any(owed.values()):
        sleep_local.write_json(_owed_path(memory_path), owed)
    else:
        sleep_local.remove(_owed_path(memory_path))


# --------------------------------------------------------------------------- facts not checked for repeats yet


def repeats(frontmatter: dict | None) -> frozenset[str]:
    raw = (frontmatter or {}).get(REPEATS_KEY)
    return frozenset(str(h) for h in raw if h) if isinstance(raw, list) else frozenset()


def owe_repeats(frontmatter: dict, texts) -> None:
    """Mark ``texts`` (bullets this write added) as not checked yet. Every one: a fact past a cap would never be checked."""
    from api.services.prose_owed import said_hash

    have = (frontmatter or {}).get(REPEATS_KEY)
    rows = dict.fromkeys(str(h) for h in have if h) if isinstance(have, list) else {}
    rows.update(dict.fromkeys(said_hash(t) for t in texts if str(t or "").strip()))
    if rows:
        frontmatter[REPEATS_KEY] = list(rows)


def settle_repeats(frontmatter: dict, left) -> None:
    """Keep only the hashes ``left`` (a call that failed); none left takes the mark off."""
    kept = [h for h in repeats_list(frontmatter) if h in set(left or ())]
    if kept:
        frontmatter[REPEATS_KEY] = kept
    else:
        frontmatter.pop(REPEATS_KEY, None)


def repeats_list(frontmatter: dict | None) -> list[str]:
    raw = (frontmatter or {}).get(REPEATS_KEY)
    return [str(h) for h in raw if h] if isinstance(raw, list) else []


def added(before: str, after: str) -> list[str]:
    """The bullets of one section's ``after`` that ``before`` did not hold."""
    from api.services import entity_body

    had = {entity_body._normalize_fact(line) for line in entity_body._bullet_lines(before or "")}
    return [line for line in entity_body._bullet_lines(after or "") if entity_body._normalize_fact(line) not in had]
