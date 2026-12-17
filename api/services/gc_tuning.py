"""The backend's start-up heap, frozen out of the cyclic collector once (speed 2026-10-29, owner's call on #530).

A full (generation-2) collection walks every live object. After start-up most of them are the app itself — modules,
routes, pydantic schemas, ~190k objects that live as long as the process — and one such pass landing in a request
cost it ~85 ms (measured in the bench tier, #530). ``gc.freeze()`` moves everything alive at that moment to a
permanent generation the collector never walks again; everything made later is collected exactly as before.

**Bounded memory.** It runs once per process, after a full collection, so nothing that was already garbage is kept,
and nothing created after it is ever frozen: a frozen object is never collected, so freezing again later (after the
caches fill) would pin every cache entry replaced afterwards. A start-up object freed later by its reference count is
still freed; only one kept alive solely by a cycle stays — start-up has almost none, and they are counted here.
``CICADA_GC_FREEZE=off`` leaves the collector as Python ships it (the test suite sets it).

**Full collections are rare (loop_rest, 2026-12-07).** After a restart the caches fill with a few million objects that
all live, and Python ran a full collection each time the long-lived objects grew by a quarter and ten younger
collections had passed: 31 in the first minute and a half on a copy of the owner's bank and home, each 50 to 180 ms
with the interpreter lock held, so whatever thread ran it stalled the event loop that long, and every one found nothing
to free. ``spread_full_collections`` lets a hundred times as many younger collections pass first (Python's third
threshold, 10 → :data:`FULL_AFTER`): one full collection in that window, the stalls over 50 ms after a restart 22 → 4,
and none over 100 ms under the app's polling. The young generations are collected exactly as before, so a cycle that
dies young is freed as soon; one that survives into the old generation waits longer for a full pass.
"""
from __future__ import annotations

import gc
import os
import threading

from loguru import logger

#: Younger (generation-1) collections between two full ones; Python ships 10.
FULL_AFTER = 1000

_DONE = False
_LOCK = threading.Lock()


def enabled() -> bool:
    return os.environ.get("CICADA_GC_FREEZE", "on").strip().lower() not in ("off", "0", "false", "no")


def freeze_after_start() -> int:
    """Collect, then freeze what is alive; once per process. Returns how many objects were frozen (0 when off or
    already done)."""
    global _DONE
    if not enabled():
        return 0
    with _LOCK:
        if _DONE:
            return 0
        _DONE = True
        gc.collect()
        gc.freeze()
        frozen = gc.get_freeze_count()
    logger.info(f"gc: {frozen:,} start-up objects frozen out of the collector")
    return frozen


def spread_full_collections() -> None:
    """Raise the full collection's threshold to :data:`FULL_AFTER`, keeping the young ones' (unless off, as above)."""
    if not enabled():
        return
    young, middle, _old = gc.get_threshold()
    gc.set_threshold(young, middle, FULL_AFTER)
