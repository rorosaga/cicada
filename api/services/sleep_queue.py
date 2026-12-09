"""What waits for Sleep, one row per conversation: the ONE selection behind ``GET /sleep/queue`` (the Mac's Sleep
page) and ``GET /capture/queue`` (a paired phone's read-only view), so the two never disagree about what is waiting.

Frontmatter only (the bank index, never a body). A save in the older pile is counted in ``kept`` and is no row; a
record no model reads is no row; a read one is a row only while the running drain still holds it as filed (ruling 80,
ruling 62)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from api.models.schemas import SleepQueueItem
from api.services import bank_index, episode_copy, episode_revision, episode_waiting, history_index, sleep_drain, sleep_parked
from api.services.sleep_cycle import _episode_sort_key, get_sleep_state, queue_origin
from api.services import sensitive_titles


@dataclass(frozen=True)
class QueueRow:
    """One waiting conversation: the wire row, plus what only the server may read — the device stamp as written (never
    on the wire) and a saved link's address (only ever shown to the device that sent it)."""
    item: SleepQueueItem
    device_id: str | None
    url: str | None
    #: How a waiting row differs from what Sleep knows (`episode_revision.waiting_state`): new, updated or removed.
    change: str | None = None


def active_drain(state, memory_path: Path):
    """The run's state for the active bank. ``_state.drain`` lingers after a run ends, and a bank switch must not show
    one bank's run beside another's paused record."""
    ds = state.drain
    if ds is not None and getattr(ds, "memory_path", None) not in (None, memory_path):
        return None
    return ds


def paused_run(state, memory_path: Path) -> dict | None:
    """The active bank's paused run record, or ``None`` while a run reads (a tail-only run still shows it). The Sleep
    route, the capture status and the sync stream all show the paused card by this one rule."""
    from api.services import sleep_paused

    if state.status == "running" and not getattr(state, "tail_only", False):
        return None
    return sleep_paused.get_paused(memory_path)


def collect(memory_path: Path, *, origin: str | None = None, state: str | None = None) -> tuple[list[QueueRow], int]:
    """Every waiting row in the cycle's chronology, with its place in the running run, and how many older saves wait
    in the pile (``kept``). ``origin`` / ``state`` filter the rows, never the count."""
    ds = active_drain(get_sleep_state(), memory_path)
    parked = sleep_parked.valid(memory_path)
    frozen = set(ds.frozen_ids) if ds is not None else set()
    in_batch = set(ds.live.ids) if ds is not None and not ds.batch_counted else set()
    rows: list[QueueRow] = []
    kept = 0
    own_device = episode_copy.own_device_id()
    legacy = episode_waiting.legacy_reads(memory_path)
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter
        ep_id = str(fm.get("id", f.stem))
        processed = bool(fm.get("processed", False))
        # Ruling 80: a save in the older pile waits its turn, not tonight: no row, and the page's one line counts it ("N
        # saves not read yet"). A save waiting for tonight is a row like any item; a record another service keeps is neither.
        if history_index.save_state(fm) == "pile" and not fm.get("source_deleted_at"):
            kept += 1
            continue
        if not processed and not history_index.waits_for_model(fm):
            continue
        if processed and (ds is None or ep_id not in ds.filed_ids):
            continue
        o = queue_origin(fm)
        st, reason, attempts = "waiting", None, 0
        if ds is not None and (ep_id in frozen or ep_id in ds.filed_ids):
            st, reason, attempts = sleep_drain.episode_state(ds, ep_id)
            if st == "filed" and not processed:
                # 2026-12-02: the run filed it, then the conversation went on (a capture set it back to waiting): it
                # waits again, for its new part. "filed" is only ever a row Sleep has read and nothing came since.
                st = "waiting"
        elif ep_id in parked:
            st, reason, attempts = "parked", parked[ep_id].get("reason"), int(parked[ep_id].get("attempts") or 0)
        if origin and o != origin:
            continue
        if state and st != state:
            continue
        rows.append(QueueRow(
            item=SleepQueueItem(
                id=ep_id, timestamp=str(fm.get("timestamp", "") or ""), origin=o,
                title=(sensitive_titles.title_shown(str(fm["title"]), fm) if fm.get("title") else None), state=st, reason=reason,
                attempts=attempts,
                batch=ds.live.index if (ds is not None and ep_id in in_batch) else None,
                device=episode_copy.wire_device(fm.get("device"), own_device),
                waiting_since=episode_waiting.waiting_since(fm, legacy, full=lambda f=f: bank_index.with_turns(f)),
            ),
            device_id=(str(fm["device"]) if fm.get("device") else None),
            url=(str(fm.get("url") or fm.get("source_url") or "") or None),
            change=episode_revision.waiting_state(fm),
        ))
    rows.sort(key=lambda r: _episode_sort_key({"timestamp": r.item.timestamp, "id": r.item.id}))
    return rows, kept


#: A row's states that are not waiting: the run filed it and nothing came since. A filed row stays a row only so the
#: Mac can show a run's progress; it is never counted as waiting, on the Mac (`SleepRunDetails`) or anywhere else.
DONE_STATES = frozenset({"filed"})


def waiting(rows: list[QueueRow]) -> list[QueueRow]:
    """The rows that are really waiting for Sleep: every row but a filed one (2026-12-02: a finished run's filed rows
    linger with its drain state, and the phone counted them, "59 waiting" beside the Mac's "9 to read")."""
    return [r for r in rows if r.item.state not in DONE_STATES]
