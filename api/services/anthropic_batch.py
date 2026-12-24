"""Sleep's calls on a Claude key through the Message Batches API, at half the price (G237; the token run's lever 2).

Off by default. Turning it on is the person's choice (Settings → Sleep → Labs, or an operator's
``CICADA_SLEEP_BATCH_API``): a batch answers in minutes, not
seconds, so a night that read in ten minutes may take hours. Only Sleep's calls on a key go (``providers`` decides:
a ``sleep:<id>`` scope and a direct engine); Ask, link backfills and anything a person waits on stay live.

How: a call waits ``GATHER_S`` in one queue with the calls made beside it; the queue goes as one batch; one thread polls
it every ``POLL_S`` until it ends and hands each caller its own answer, the same ``Message`` the live stream assembles,
so every check after it (stop reason, refusal, an empty answer) is unchanged. A call the batch did not answer (errored,
expired, canceled, a batch that could not be sent, or one still open after ``WAIT_S``, which is then canceled) gets
``None`` and goes live once: a night never stops on the batch, that call only costs the live price. Logs carry counts
and ids, never a prompt or an answer.
"""
from __future__ import annotations

import itertools
import threading
import time
from typing import Any

from loguru import logger

#: How long a call waits for the calls made beside it before its batch goes.
GATHER_S = 2.0
#: How often an open batch is asked whether it has ended (a poll is free).
POLL_S = 15.0
#: A batch still open after this is canceled; what it had not answered goes live.
WAIT_S = 3600.0
#: After a cancel, how long the batch has to settle so what it did answer (and was charged for) is still used.
SETTLE_S = 600.0
#: A batch's price against the live call's (every token, cache reads and writes included).
PRICE_SHARE = 0.5

_ids = itertools.count(1)


class _Call:
    __slots__ = ("custom_id", "params", "done", "message")

    def __init__(self, params: dict):
        self.custom_id = f"c{next(_ids)}"
        self.params = params
        self.done = threading.Event()
        self.message: Any = None


class _Queue:
    """Calls waiting to go, one list per credential (a changed key never rides another key's batch)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._waiting: dict[tuple, list[_Call]] = {}

    def send(self, client, params: dict) -> Any:
        call = _Call(params)
        group = (getattr(client, "api_key", None),)   # the sign-in has none: one group
        with self._lock:
            calls = self._waiting.setdefault(group, [])
            calls.append(call)
            first = len(calls) == 1
        if first:
            threading.Thread(target=self._gather, args=(client, group), name="sleep-batch", daemon=True).start()
        call.done.wait(GATHER_S + WAIT_S + SETTLE_S + 4 * POLL_S)
        return call.message

    def _gather(self, client, group: tuple) -> None:
        time.sleep(GATHER_S)
        with self._lock:
            calls = self._waiting.pop(group, [])
        try:
            if calls:
                _run(client, calls)
        except Exception as exc:  # noqa: BLE001 — whatever went wrong, every caller goes live
            logger.warning(f"Sleep batch: stopped ({type(exc).__name__}); its calls go live")
        finally:
            for call in calls:
                call.done.set()


def _run(client, calls: list[_Call]) -> None:
    batches = client.messages.batches
    try:
        batch = batches.create(requests=[{"custom_id": c.custom_id, "params": c.params} for c in calls])
    except Exception as exc:  # noqa: BLE001 — not sent: its calls go live, where an error is said in words
        logger.warning(f"Sleep batch: could not be sent ({type(exc).__name__}); {len(calls)} call(s) go live")
        return
    deadline = time.monotonic() + WAIT_S
    canceled = False
    while batch.processing_status != "ended":
        if time.monotonic() >= deadline:
            if canceled:
                logger.warning(f"Sleep batch {batch.id}: still open after its cancel; {len(calls)} call(s) go live")
                return
            try:
                batches.cancel(batch.id)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"Sleep batch {batch.id}: cancel failed ({type(exc).__name__})")
            canceled, deadline = True, time.monotonic() + SETTLE_S
        time.sleep(POLL_S)
        try:
            batch = batches.retrieve(batch.id)
        except Exception:  # noqa: BLE001 — a failed poll is asked again at the next tick
            continue
    by_id = {c.custom_id: c for c in calls}
    answered = 0
    for row in batches.results(batch.id):
        call = by_id.get(row.custom_id)
        if call is not None and row.result.type == "succeeded":
            call.message = row.result.message
            answered += 1
    if answered < len(calls):
        logger.warning(f"Sleep batch {batch.id}: {answered}/{len(calls)} answered; the rest go live")


_QUEUE = _Queue()


def send(client, params: dict) -> Any:
    """One call's request through a batch. Returns the answer's ``Message``, or ``None``: the caller then goes live."""
    return _QUEUE.send(client, params)
