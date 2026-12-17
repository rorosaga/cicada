"""One line per Sleep run — what Past nights groups its batches by (Sleep page v5).

A run is many batches: each commits and writes its own ``sleep_run`` ledger row, and a
paused run has batches on both sides of the pause. The ledger has no run-level facts
(how long it read, how long it was paused, how many conversations could not be read,
how many questions it raised), and ``GET /sleep/history`` returns one page of commits
that a long run alone can fill. So each leg of a run leaves a summary here, machine-local
in ``$CICADA_HOME/sleep/<bank>/runs.json`` (ids, counts and enums — never a title or a
line of text; the newest ``CAP`` runs), and the history entries and ``GET
/sleep/runs/{id}`` read it. A bank handed to someone else carries none of it.

Telemetry may be off: this file is not the ledger, so the grouping and the run's own
numbers survive; only the cost and per-call figures need the ledger.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from api.services import sleep_local

FILE = "runs.json"
CAP = 100


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else datetime.now().timestamp(),
                                  tz=timezone.utc).isoformat(timespec="seconds")


def _path(memory_path: Path, *, create: bool = False) -> Path:
    return sleep_local.bank_dir(memory_path, create=create) / FILE


def load(memory_path: Path) -> dict:
    data = sleep_local.read_json(_path(memory_path))
    if not isinstance(data, dict):
        return {"runs": {}, "order": []}
    runs = data.get("runs") if isinstance(data.get("runs"), dict) else {}
    order = [i for i in (data.get("order") or []) if i in runs]
    return {"runs": runs, "order": order}


def get(memory_path: Path, run_id: str) -> dict | None:
    return load(memory_path)["runs"].get(run_id)


def all_runs(memory_path: Path) -> dict[str, dict]:
    return load(memory_path)["runs"]


def _save(memory_path: Path, data: dict) -> None:
    order = data["order"][-CAP:]
    data = {"runs": {i: data["runs"][i] for i in order}, "order": order}
    sleep_local.write_json(_path(memory_path, create=True), data)


def record_leg(memory_path: Path, ds, *, state: str, stop=None, reason: str | None = None,
               questions_leg: int | None = None) -> dict:
    """Fold a run's current leg into its summary. ``state``: ``running`` (a leg began),
    ``paused``, ``finished`` or ``failed``. Never raises past the caller's guard."""
    data = load(memory_path)
    prev = data["runs"].get(ds.drain_id) or {}
    now = _iso()
    pauses = [dict(p) for p in prev.get("pauses") or []]
    if state == "running" and pauses and pauses[-1].get("to") is None:
        pauses[-1]["to"] = now                      # Continue closes the open pause
    if state == "paused":
        pauses.append({"from": now, "to": None, "reason": reason or "engine",
                       "resets_at": getattr(stop, "resets_at", None)})
    questions = (int(prev.get("questions_raised") or 0) + int(questions_leg)) if questions_leg is not None \
        else prev.get("questions_raised")
    owner = ds.owner_beliefs if ds.owner_beliefs else prev.get("owner")
    sensitive = {**(prev.get("sensitive") if isinstance(prev.get("sensitive"), dict) else {}),
                 **(getattr(ds, "sensitive", None) or {})}
    replaced = sorted({*(prev.get("replaced_ids") or []), *(getattr(ds, "replaced_ids", None) or ())})
    # G104 slice 3 (T4): a leg's Corrections add to the earlier legs' (a Continue is a fresh state), once: the base is
    # what the run held when this leg began, so the several records one leg writes never count it twice.
    from api.services import corrections_record

    base = prev.get("corrections") if state == "running" else prev.get("corrections_base")
    corrections = corrections_record.merge(base, getattr(ds, "corrections", None))
    # G243: how long the machine slept while this run read (a stalled night explains itself), summed over its legs,
    # and what Caffeinate's hold did. `slept_base` is what earlier legs slept, fixed when a leg begins.
    slept_base = int(prev.get("slept_ms") or 0) if state == "running" else int(prev.get("slept_base") or 0)
    slept_ms, awake = slept_base, prev.get("awake")
    try:
        from api.services import keep_awake, machine_state

        slept_ms += int(machine_state.slept_s(getattr(ds, "leg_mark", None)) * 1000)
        note = keep_awake.run_note(prev.get("started_at") or now)
        if note:
            awake = {**(awake if isinstance(awake, dict) else {}), **{k: v for k, v in note.items() if v is not None}}
            awake["held"] = bool(note["held"] or (prev.get("awake") or {}).get("held"))
    except Exception:  # noqa: BLE001 - the record never fails a run
        pass
    summary = {
        "id": ds.drain_id,
        "started_by": ds.started_by,
        "started_at": prev.get("started_at") or now,
        "finished_at": now if state in ("finished", "failed") else None,
        "state": state,
        "frozen": ds.frozen,
        "filed": ds.filed,
        "parked": len(ds.parked),
        "skipped": ds.skipped,
        "committed_batches": ds.committed_batches,
        "batches": max(ds.batches, ds.committed_batches),
        "calls": ds.calls,
        "read_ms": ds.elapsed_ms(),
        "paused_ms": ds.paused_ms,
        "pauses": pauses,
        "questions_raised": questions,
        "owner": owner,
        "first_run": bool(ds.first_run),
        # The scheduled time a catch-up run stood in for (aware ISO); a Continue's new leg keeps the first leg's.
        "catch_up_for": getattr(ds, "catch_up_for", None) or prev.get("catch_up_for"),
        "sensitive": sensitive,
        "slept_ms": slept_ms,
        "slept_base": slept_base,
        **({"awake": awake} if awake else {}),
        "replaced_ids": replaced,
        "corrections": corrections,
        "corrections_base": base,
        # 2026-11-27 (`sleep_spend.QUESTIONS_SHARE`): reading stopped at its line to leave the question steps room, and what
        # they used in the tail, in counts (`note_question_steps`). Absent on a run that never did.
        **({"questions_room": True} if getattr(ds, "questions_run", False) or prev.get("questions_room") else {}),
        **({"question_steps": prev["question_steps"]} if isinstance(prev.get("question_steps"), dict) else {}),
        # Ruling 85a: how the run's pages were written, light or main (`note_writer`). Absent before any page was.
        **({"writer": prev["writer"]} if isinstance(prev.get("writer"), dict) else {}),
    }
    data["runs"][ds.drain_id] = summary
    if ds.drain_id in data["order"]:
        data["order"].remove(ds.drain_id)
    data["order"].append(ds.drain_id)
    _save(memory_path, data)
    return summary


def note_question_steps(memory_path: Path, run_id: str, *, calls: int, settled: int) -> None:
    """What the tail's question steps used after reading stopped to leave them room: counts, summed over a run's legs.
    Never raises past the caller's guard."""
    data = load(memory_path)
    run = data["runs"].get(run_id)
    if not run:
        return
    prev = run.get("question_steps") if isinstance(run.get("question_steps"), dict) else {}
    run["question_steps"] = {"calls": int(prev.get("calls") or 0) + int(calls),
                             "settled": int(prev.get("settled") or 0) + int(settled)}
    _save(memory_path, data)


def note_writer(memory_path: Path, run_id: str, counts: dict) -> None:
    """Ruling 85a (`writer_tier.Live`): one batch's pages by how they were written, summed over the run's batches and
    legs: ``light`` kept from the light model, ``main`` written by the main model from the start, ``redone`` tried on
    the light model and written again by the main one, with ``redone_why`` (``invalid``, ``check``, ``error``) counted.
    Never raises past the caller's guard."""
    data = load(memory_path)
    run = data["runs"].get(run_id)
    if not run:
        return
    prev = run.get("writer") if isinstance(run.get("writer"), dict) else {}
    why = dict(prev.get("redone_why") or {})
    for k, v in (counts.get("redone_why") or {}).items():
        why[str(k)] = int(why.get(str(k)) or 0) + int(v)
    run["writer"] = {**{k: int(prev.get(k) or 0) + int(counts.get(k) or 0) for k in ("light", "main", "redone")},
                     "redone_why": why}
    _save(memory_path, data)


def close_open_pause(memory_path: Path, run_id: str) -> None:
    """Ending a paused run without continuing it: the pause has no end but the person's."""
    data = load(memory_path)
    run = data["runs"].get(run_id)
    if not run:
        return
    pauses = run.get("pauses") or []
    if pauses and pauses[-1].get("to") is None:
        pauses[-1]["to"] = _iso()
    run["state"] = "ended"
    run["finished_at"] = run.get("finished_at") or _iso()
    _save(memory_path, data)


#: The counts a run's sidecar carries after every batch (``sleep_paused.build``) -> the summary's own names.
_SIDECAR_COUNTS = (("filed", "filed"), ("calls", "calls"), ("committed_batches", "committed_batches"),
                   ("skipped", "skipped"), ("elapsed_ms", "read_ms"))


def mark_restart_pause(memory_path: Path, run_id: str, *, paused_at_ts: float | None = None,
                       record: dict | None = None) -> None:
    """A run that was reading when its process went away (``sleep_paused.recover_after_restart``):
    its summary becomes a paused run with one open ``restart`` pause from the moment it was
    recovered — the same moment Continue measures ``paused_ms`` from — so the run's detail never
    shows 'running' for a run nothing is reading, or a pause time with no pause.

    ``record`` is the run's sidecar. The summary is written when a leg begins and when it ends; a process that goes away
    in between leaves the leg-start counts (a first leg: all zero) while the sidecar, written after every batch, holds
    what was filed. Its counts are taken where they are higher, so a run that filed six batches and was then restarted
    never reads as "0 filed" in Past sleeps (found 2026-11-30: two such runs)."""
    data = load(memory_path)
    run = data["runs"].get(run_id)
    if not run:
        return
    pauses = [dict(p) for p in run.get("pauses") or []]
    if not (pauses and pauses[-1].get("to") is None):
        pauses.append({"from": _iso(paused_at_ts), "to": None, "reason": "restart", "resets_at": None})
    run["pauses"] = pauses
    run["state"] = "paused"
    if isinstance(record, dict) and record.get("run_id") == run_id:
        for theirs, ours in _SIDECAR_COUNTS:
            try:
                run[ours] = max(int(run.get(ours) or 0), int(record.get(theirs) or 0))
            except (TypeError, ValueError):
                continue
        run["batches"] = max(int(run.get("batches") or 0), int(run.get("committed_batches") or 0))
        owner = record.get("owner_beliefs")
        if isinstance(owner, dict) and owner:
            run["owner"] = owner
    _save(memory_path, data)


def sensitive_block(summary: dict) -> dict | None:
    """G235: how many conversations this run read holding something likely sensitive, and of what kinds. ``None`` when
    there were none, so a run with nothing to say says nothing."""
    from api.services.sensitive_text import KINDS

    seen = summary.get("sensitive") if isinstance(summary.get("sensitive"), dict) else {}
    if not seen:
        return None
    held = {k for kinds in seen.values() for k in kinds or []}
    return {"conversations": len(seen), "kinds": [k for k in KINDS if k in held]}


def to_run_ref(summary: dict) -> dict:
    """The small ``run`` block a history entry carries."""
    return {
        "id": summary.get("id"), "batches": int(summary.get("committed_batches") or 0),
        "filed": int(summary.get("filed") or 0), "parked": int(summary.get("parked") or 0),
        "started_at": summary.get("started_at"), "finished_at": summary.get("finished_at"),
        "state": summary.get("state"), "frozen": int(summary.get("frozen") or 0),
        "started_by": summary.get("started_by", "user"),
        "pauses": len(summary.get("pauses") or []),
        "read_ms": int(summary.get("read_ms") or 0), "paused_ms": int(summary.get("paused_ms") or 0),
        "catch_up_for": summary.get("catch_up_for"),
        "sensitive": sensitive_block(summary),
        "slept_ms": int(summary.get("slept_ms") or 0),
        "awake": summary.get("awake") if isinstance(summary.get("awake"), dict) else None,
    }
