"""What Sleep read but has not written yet: ``<bank>/pending_facts.jsonl`` (G286).

Sleep reads a conversation once. Stage 5 then writes what it read in several steps, and a step that fails must not take
its facts with it: the conversation is marked read, so nothing would read them again. This file is the promise.

**Written ahead.** One line per batch holds what Stages 1 and 2 worked out, saved BEFORE Stage 5's first write
(:func:`begin`; if even that cannot be saved, the batch stops there with nothing written and its conversations still
waiting). The line goes away only once every step below has landed (:meth:`Batch.close`), so an error, a full disk, a
failed commit or a killed process all leave it behind.

**Paid by the next run**, before it reads anything (:func:`pay`), with no model: the extraction is already paid for, and
a run with no engine or no plan left can still write it. The two small-judge readings of the claim step are therefore not
made for a late batch; as on a night the judge does not answer, a value said in other words stays beside the old one.

**Why not read the conversation again.** Stage 5's page text is already written by then, so a second read would say it
twice, in other words, and pay for it. Replaying the same extraction cannot: claim ids are a hash of what they say, and
a claim already on a page is skipped (``run_claim_pipeline(skip_written=True)``). The one exception is an EDITED
conversation: only its changed lines are read, against the version git holds, so it is never in this file. It stays
unread instead (``sleep_cycle``), and is read again where it changed.

Every step is engine-free and safe to run twice. Not derived: it is text from conversations, tracked in the bank's git
like ``pending_entities.jsonl``, and a deleted conversation leaves it (``episode_forget.facts_text``).
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import episode_ids, markdown_parser, private_store

FILE = "pending_facts.jsonl"
#: The steps a line can owe, in the order Stage 5 runs them.
SKILLS, SPEAKERS, MEDIA, CLAIMS, QUESTIONS, BOOKS = "skills", "speakers", "media", "claims", "questions", "books"
STEPS = (SKILLS, SPEAKERS, MEDIA, CLAIMS, QUESTIONS, BOOKS)
_LOCK = threading.RLock()


def path(memory_path: Path) -> Path:
    return Path(memory_path) / FILE


def load(memory_path: Path) -> list[dict]:
    """Every line, in file order. One that is not a record is left out here and kept in the file (:func:`_save`)."""
    return [r for r in _lines(memory_path) if isinstance(r, dict)]


def _lines(memory_path: Path) -> list:
    try:
        text = path(memory_path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    out: list = []
    for line in text.splitlines():
        if line.strip():
            try:
                record = json.loads(line)
            except ValueError:
                record = None
            out.append(record if isinstance(record, dict) and record.get("id") else line)
    return out


def _plain(value):
    return sorted(value, key=str) if isinstance(value, (set, frozenset)) else str(value)


def _save(memory_path: Path, lines: list) -> None:
    """Replace the file atomically; no line left means no file. A failed write leaves the old file whole."""
    target = path(memory_path)
    if not lines:
        target.unlink(missing_ok=True)
        return
    text = "".join((x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=_plain)) + "\n" for x in lines)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".pending_facts-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _put(memory_path: Path, record: dict) -> None:
    with _LOCK:
        _save(memory_path, [x for x in _lines(memory_path) if isinstance(x, str) or x["id"] != record["id"]] + [record])


def _drop(memory_path: Path, record_id: str) -> None:
    with _LOCK:
        lines = _lines(memory_path)
        kept = [x for x in lines if isinstance(x, str) or x["id"] != record_id]
        if len(kept) != len(lines):
            _save(memory_path, kept)


def _owing(record: dict) -> list[str]:
    """The conversations a line still owes something from."""
    if record.get("steps") == [CLAIMS] and record.get("claim_rows"):
        return [e for e in record["claim_rows"] if e]
    return list(record.get("episodes") or {}) if record.get("steps") else []


def sentence(memory_path: Path) -> str | None:
    """The Sleep page's words for what is owed, or ``None``. A count, never a title."""
    try:
        n = len({ep for r in load(memory_path) for ep in _owing(r)})
    except OSError:
        return None
    if not n:
        return None
    what = "1 conversation" if n == 1 else f"{n} conversations"
    return (f"Some of what Cicada read in {what} could not be written to your pages yet. It is kept, and the next Sleep "
            "writes it first.")


# --------------------------------------------------------------------------- one batch


@dataclass
class Batch:
    """The batch Stage 5 is writing: which steps have not landed, and the line that holds them."""

    memory_path: Path
    settings: object
    record: dict
    failed: set[str] = field(default_factory=set)

    def fail(self, step: str, error: BaseException | str) -> None:
        self.failed.add(step)
        self.record["why"] = error if isinstance(error, str) else type(error).__name__

    def note(self, **values) -> None:
        """Keep something more on the line. Best effort: the line as it was still holds the extraction."""
        self.record.update(values)
        if not self.record["episodes"]:
            return
        try:
            _put(self.memory_path, self.record)
        except Exception as e:  # noqa: BLE001 - the line already on disk stands
            logger.warning(f"Owed facts: the line was not updated: {type(e).__name__}")

    def retry(self) -> None:
        """Run what failed once more, now. What fails again stays on the line for the next run."""
        if not self.failed:
            return
        left = _run(self.memory_path, self.settings, {**self.record, "steps": sorted(self.failed)})
        self.failed = set(left["steps"]) if left else set()
        if left:
            self.note(**left)
            logger.error(f"Sleep could not write everything it read ({', '.join(sorted(self.failed))}: "
                         f"{self.record.get('why')}); kept for the next run")

    def close(self) -> None:
        """Every step landed and the conversations are marked read: nothing is owed."""
        if self.failed:
            return
        try:
            _drop(self.memory_path, self.record["id"])
        except Exception as e:  # noqa: BLE001 - paid again next run, which writes nothing twice
            logger.warning(f"Owed facts: a paid line was not removed: {type(e).__name__}")

    def uncommitted(self) -> None:
        """The commit failed: everything is on disk, and the next run commits it as Sleep's (`pay`)."""
        self.note(uncommitted=True, steps=sorted(self.failed))


def begin(memory_path: Path, settings, batch_id: str, episodes: list[dict], extracted: list[dict], resolved: dict, *,
          revised=(), skills=None, changes=(), trailers: dict | None = None) -> Batch:
    """Save what this batch is about to write. Raises when it cannot be saved: the caller has written nothing yet.

    ``revised``: the edited conversations read now, which this line never holds (module docstring)."""
    read = {str(r.get("episode_id")) for r in extracted if r.get("episode_id")} - {str(i) for i in revised}
    record = {
        "id": batch_id, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "steps": list(STEPS),
        "episodes": {str(e["id"]): e.get("revision") for e in episodes if str(e["id"]) in read},
        "extracted": [r for r in extracted if str(r.get("episode_id") or "") in read],
        "relations": resolved.get("relations") or [], "name_to_id": resolved.get("name_to_id") or {},
        "decided_names": resolved.get("decided_names") or [],
        "skills": {"held": [h.to_dict() for h in getattr(skills, "held", ())],
                   "promoted": list(getattr(skills, "promoted", ()))},
        "touched": [{"id": c.get("id"), "source_episodes": [e for e in (
            *(c.get("source_episodes") or ()), c.get("source_episode")) if e]}
            for c in changes if isinstance(c, dict) and c.get("trigger") != "sleep/decay"],
        "trailers": trailers or {},
    }
    batch = Batch(Path(memory_path), settings, record)
    if record["episodes"]:
        _put(batch.memory_path, record)
    return batch


# --------------------------------------------------------------------------- writing it


def _run(memory_path: Path, settings, record: dict) -> dict | None:
    """Write what ``record`` owes. Returns what is still owed, or ``None``. Never raises."""
    left = dict(record)
    owed: list[str] = []
    for step in STEPS:
        if step not in (record.get("steps") or ()) and not (step == QUESTIONS and left.get("nudges")):
            continue
        try:
            why = _WRITERS[step](memory_path, settings, left)
        except Exception as e:  # noqa: BLE001 - it stays owed, and is said (`sentence`)
            why = type(e).__name__
        if why:
            owed.append(step)
            left["why"] = why
            logger.warning(f"Owed facts: {step} still not written: {why}")
    left["steps"] = owed
    return left if owed else None


def _claims(memory_path: Path, settings, record: dict) -> str | None:
    """The claim step for the whole line, else one conversation at a time, so one that can never be written does not
    keep the others waiting. Returns why something is left; the line keeps which (``claim_rows``)."""
    rows = list(record.get("extracted") or [])
    if record.get("relations"):   # what Stage 2's judge said two names are to each other, as Stage 5.56 hands it over
        rows.append({"episode_id": "", "origin": "sleep", "relationships": record["relations"]})
    if record.get("claim_rows") is not None:
        rows = [r for r in rows if str(r.get("episode_id") or "") in record["claim_rows"]]
    why = _pipeline(memory_path, settings, record, rows)
    if why and len(rows) > 1:
        stuck = {str(r.get("episode_id") or ""): again for r in rows
                 if (again := _pipeline(memory_path, settings, record, [r]))}
        record["claim_rows"] = list(stuck)
        why = next(iter(stuck.values()), None)
    return why


def unwritten(result: dict) -> str | None:
    """Why a claim step that returned still left claims behind (a page or the waiting list it could not write)."""
    if result.get("pages_failed"):
        return "a page could not be written"
    if result.get("hold_failed"):
        return "the waiting names could not be written"
    return None


def _pipeline(memory_path: Path, settings, record: dict, rows: list[dict]) -> str | None:
    from api.services import sleep_cycle
    from api.services.claim_pipeline import run_claim_pipeline

    try:
        result = run_claim_pipeline(
            rows, sleep_cycle._load_existing_entities(memory_path), memory_path, settings, decay=False,
            skip_written=True, name_to_id=_names(memory_path, record), decided_names=record.get("decided_names") or None)
    except Exception as e:  # noqa: BLE001 - the caller tries the conversations one at a time
        return type(e).__name__
    # A value in conflict may live only in its question: written by the step after this one, owed like a claim.
    record["nudges"] = [*(record.get("nudges") or []), *(result.get("nudges") or [])]
    return unwritten(result)


def _names(memory_path: Path, record: dict) -> dict:
    """Stage 2's name map, each page followed to where it went if it was joined into another since."""
    from api.services import page_redirects

    return {name: page_redirects.resolve(memory_path, page) or page
            for name, page in (record.get("name_to_id") or {}).items()}


def _questions(memory_path: Path, _settings, record: dict) -> None:
    from api.services.inbox_generator import write_claim_nudges

    if record.get("nudges"):
        write_claim_nudges(record["nudges"], memory_path)
        record["nudges"] = []


def _skills(memory_path: Path, _settings, record: dict) -> None:
    from api.services import skill_grounding, skill_hold

    plan = skill_grounding.SkillPlan()
    kept = record.get("skills") or {}
    plan.held = [skill_hold.HeldSkill.from_dict(d) for d in kept.get("held") or []]
    plan.promoted = list(kept.get("promoted") or [])
    if plan.held or plan.promoted:
        skill_grounding.settle(memory_path, plan)


def _speakers(memory_path: Path, settings, record: dict) -> None:
    from api.services import meeting_speakers, owner_identity

    meeting_speakers.ask_after_read(memory_path, record.get("extracted") or [],
                                    owner=owner_identity.owner_name(memory_path, settings))


def _media(memory_path: Path, _settings, record: dict) -> None:
    from api.services.media_ingestor import inject_media_edges

    inject_media_edges(memory_path, record.get("touched") or [])


def _books(memory_path: Path, _settings, record: dict) -> None:
    from api.services import book_said

    book_said.settle(memory_path, record.get("extracted") or [], name_to_id=_names(memory_path, record))


#: Each writes its step from the line, or returns / raises why it could not.
_WRITERS = {SKILLS: _skills, SPEAKERS: _speakers, MEDIA: _media, CLAIMS: _claims, QUESTIONS: _questions, BOOKS: _books}


# --------------------------------------------------------------------------- the next run


@dataclass
class Paid:
    """What :func:`pay` did: the lines paid and still owed, and whose work the commit is."""

    paid: int = 0
    owed: int = 0
    sweep: bool = False            # a run that died or could not commit left Stage 5's pages in the tree
    trailers: list[dict] = field(default_factory=list)


def pay(memory_path: Path, settings) -> Paid:
    """Write every line owed, oldest first, at the start of a run that holds the bank. Each on its own: one that still
    cannot be written stays, and holds up no other."""
    out = Paid()
    for record in load(memory_path):
        record = _still_true(memory_path, record)
        unread = [e for e in record["episodes"] if _state(memory_path, record, e) == "waiting"]
        if not record.get("pages") and unread:
            # The run died inside Stage 5's page writes: those conversations are still waiting, and are read again.
            record = without(record, set(unread))
            unread = []
        left = None
        if record["episodes"]:
            left = _run(memory_path, settings, record)
            if unread:
                # Killed between the pages and the mark: this finishes that batch, so nothing is read (or said) twice.
                from api.services import sleep_cycle

                sleep_cycle._mark_episodes_processed([
                    {"id": e, "filepath": private_store.path(memory_path, e), "revision": record["episodes"][e]}
                    for e in unread])
            out.sweep = out.sweep or bool(unread or record.get("uncommitted"))
            out.trailers.append(record.get("trailers") or {})
        try:
            if left:
                out.owed += 1
                _put(memory_path, {**left, "tries": int(record.get("tries") or 0) + 1})
            else:
                out.paid += 1
                _drop(memory_path, record["id"])
        except Exception as e:  # noqa: BLE001 - the line on disk stands, and paying it twice writes nothing twice
            logger.warning(f"Owed facts: the file was not updated: {type(e).__name__}")
    return out


def _state(memory_path: Path, record: dict, episode_id: str) -> str:
    """``read``, ``waiting`` (still the text this line was read from, or never read), or ``gone``."""
    from api.services import episode_revision

    file = private_store.path(memory_path, episode_id)
    if not private_store.exists(file):
        return "gone"
    parsed = markdown_parser.parse(file)
    if parsed.frontmatter.get("processed") or episode_revision.consolidated_hash(parsed.frontmatter):
        return "read"
    if not record.get("pages") or episode_ids.body_revision(parsed.body) == record["episodes"][episode_id]:
        return "waiting"
    return "read"   # it grew since; the pages already hold what this line read


def _still_true(memory_path: Path, record: dict) -> dict:
    """The line without the conversations that have left the memory since."""
    record = {**record, "episodes": dict(record.get("episodes") or {})}
    gone = {e for e in record["episodes"] if _state(memory_path, record, e) == "gone"}
    return without(record, gone) if gone else record


def without(record: dict, gone: set[str]) -> dict:
    """``record`` with nothing of the conversations ``gone`` left in it (`episode_forget` uses it on history too)."""
    def cites(row: dict) -> bool:
        refs = {row.get("source_episode"), *(row.get("source_episodes") or ())}
        refs |= {e.get("episode") for e in row.get("evidence") or () if isinstance(e, dict)}
        return bool(refs & gone)

    out = {**record, "episodes": {e: r for e, r in (record.get("episodes") or {}).items() if e not in gone}}
    out["extracted"] = [r for r in record.get("extracted") or [] if r.get("episode_id") not in gone]
    out["relations"] = [r for r in record.get("relations") or [] if not cites(r)]
    skills = record.get("skills") or {}
    out["skills"] = {**skills, "held": [h for h in skills.get("held") or [] if not cites(h)]}
    out["touched"] = [{**t, "source_episodes": eps} for t in record.get("touched") or []
                      if (eps := [e for e in t.get("source_episodes") or [] if e not in gone])]
    out["nudges"] = [n for n in record.get("nudges") or [] if not any(e in json.dumps(n, default=_plain) for e in gone)]
    if record.get("claim_rows") is not None:
        out["claim_rows"] = [e for e in record["claim_rows"] if e not in gone]
    # The name map is Stage 2's for the whole batch: only the names what is left still says stay.
    said = json.dumps([out["extracted"], out["relations"]], ensure_ascii=False, default=_plain).lower()
    out["name_to_id"] = {k: v for k, v in (record.get("name_to_id") or {}).items() if k.lower() in said}
    out["decided_names"] = [n for n in record.get("decided_names") or [] if str(n).lower() in said]
    return out
