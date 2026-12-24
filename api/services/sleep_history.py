"""Pure helpers for the Sleep page's consolidation history (G125 R4/R5)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from api.services import bank_index, when


def commit_matches(commit_hash: str, ref: str) -> bool:
    """A full-hash prefix match either way, ≥ 7 chars — the one rule every
    ledger-to-commit join uses."""
    return len(ref) >= 7 and bool(commit_hash) and (commit_hash.startswith(ref) or ref.startswith(commit_hash))


#: How far a run's ledger row and its commit may lie apart: the row is written right after the commit (0 to 10 s measured).
REJOIN_S = 60


def rejoin(events, commits, bank: str) -> list:
    """``events`` with every ``sleep_run`` row of ``bank`` naming a commit that exists. A hard delete rewrites the history
    and every commit id with it, so an older row names a commit that is gone, and its run fell apart into one card per save
    with no cost (measured 2026-12-22: 368 of 748 rows). Such a row is found again by what the rewrite keeps: which save
    of the run it was, and the instant. ``commits``: ``sleep_days.sleep_commits``' rows. A row with no match is left."""
    known = {c for c, _, _ in commits}
    places: dict[int | None, list] = {}
    for commit, at, batch in commits:
        places.setdefault(batch, []).append((at, commit))
    out = []
    for e in events:
        refs = e.refs if isinstance(getattr(e, "refs", None), dict) else {}
        ref = str(refs.get("commit") or "")
        if e.kind == "sleep_run" and ref and e.bank == bank and ref not in known \
                and not (len(ref) < 40 and any(commit_matches(c, ref) for c in known)) and (at := when.parse_instant(e.ts)):
            near = min(((abs((at - t).total_seconds()), c) for t, c in places.get(refs.get("batch"), [])), default=None)
            if near and near[0] <= REJOIN_S:
                e = replace(e, refs={**refs, "commit": near[1]})
        out.append(e)
    return out


def attach_durations(entries, events) -> None:
    """Join `sleep_run` ledger rows onto history entries by `refs.commit` —
    a full-hash prefix match either way, ≥ 7 chars. No match → ``None`` (R5)."""
    runs = [(str(e.refs.get("commit") or ""), e.duration_ms) for e in events
            if getattr(e, "kind", "") == "sleep_run" and e.duration_ms is not None and e.refs.get("commit")]
    for entry in entries:
        h = entry.commit_hash
        for ref, ms in runs:
            if commit_matches(h, ref):
                entry.duration_ms = int(ms)
                break


def episodes_by_origin(memory_path: Path, ep_ids: list[str]) -> dict[str, int]:
    """Resolve `source: ep_…` refs to their `origin` through the bank index
    (engine-free; a missing page counts as `unknown`)."""
    from api.services.sleep_cycle import queue_origin

    wanted = set(ep_ids)
    by_id: dict[str, str] = {}
    for f in bank_index.files(Path(memory_path), "episodes"):
        fm = f.frontmatter or {}
        eid = str(fm.get("id") or f.path.stem)
        if eid in wanted:
            by_id[eid] = queue_origin(fm)
    out: dict[str, int] = {}
    for eid in ep_ids:
        origin = by_id.get(eid, "unknown")
        out[origin] = out.get(origin, 0) + 1
    return out
