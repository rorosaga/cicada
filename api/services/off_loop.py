"""Keep the event loop free of CPU work that is not its own (loop_rest, 2026-12-07; G238).

#1235 moved every blocking read off the loop. Two kinds of stall were left, measured on a scratch backend over a copy
of the owner's bank and home:

1. **A big response's encode.** FastAPI validates and encodes an ``async def`` route's return value on the loop's own
   thread: 67 ms for the 17 MB ``/graph``, 13 ms for the 5.8 MB ``/sources``, 9 ms for the 3.3 MB ``/inbox``; every
   other request (the hook, MCP over HTTP, the phone, ``/healthz``) waited behind it. pydantic-core encodes without the
   interpreter lock, so the same call in a thread leaves the loop free (a 56 ms encode in a thread: the loop never
   more than 0.5 ms late). :func:`install` makes FastAPI's ``serialize_response`` run in :data:`POOL` when the value is
   big (:func:`is_big`). It is FastAPI's own function, called with the same arguments, so a response's bytes,
   headers, status and ETag are exactly what they were; a small value is encoded where it always was, since a hop to
   a thread costs more than its encode. The remote gzip (``response_compression``) compresses a big body there too:
   zlib also works without the lock.
2. **Many threads parsing at once after a restart.** The cold reads already run in worker threads, but a thread holds
   the interpreter lock until it is asked to let go, every 5 ms by default, and with several threads parsing the loop
   is often not the one that gets it next: with eight such threads the loop waited 271 ms at most, and the restart's
   first calls stalled it 150 to 350 ms at a time. :func:`share_the_lock` asks every 1 ms instead (64 ms at most with
   eight threads); the threads' own work is the same work, handed over more often.
"""
from __future__ import annotations

import asyncio
import contextvars
import functools
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from loguru import logger
from pydantic import BaseModel

#: A value with more than this many containers' items (lists, dicts, models' fields), counted without encoding it,
#: is encoded in :data:`POOL`. Below it an encode takes well under a millisecond on the loop.
BIG_NODES = 500
#: A body at least this long is gzipped in :data:`POOL` (level 1: about 2 ms a megabyte on the loop otherwise).
BIG_BODY_BYTES = 256 * 1024
#: The interpreter's switch interval (seconds): how long a thread may hold the lock while another waits for it.
SWITCH_INTERVAL_S = 0.001

#: Two threads of its own, so an encode never waits behind the worker threads that read the bank (anyio's and the
#: loop's default executor), and two big encodes at once still leave a core to the rest.
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cicada-off-loop")

_installed = False


def is_big(value: Any, limit: int = BIG_NODES) -> bool:
    """Whether ``value`` holds more than ``limit`` items, counted down its lists, tuples, sets, dicts and pydantic
    models; stops counting at ``limit``, so a big value costs at most ``limit`` steps to recognise."""
    stack = [value]
    seen = 0
    while stack:
        item = stack.pop()
        if isinstance(item, BaseModel):
            children = item.__dict__.values()
        elif isinstance(item, dict):
            children = item.values()
        elif isinstance(item, (list, tuple, set, frozenset)):
            children = item
        else:
            continue
        seen += len(children)
        if seen > limit:
            return True
        stack.extend(children)
    return False


async def run(fn, *args, **kwargs):
    """``fn(*args, **kwargs)`` in :data:`POOL`, with the caller's context."""
    ctx = contextvars.copy_context()
    return await asyncio.get_running_loop().run_in_executor(POOL, functools.partial(ctx.run, fn, *args, **kwargs))


class _Suspended(Exception):
    """The wrapped coroutine wanted to await: it cannot be finished in a thread."""


def _finish(coro):
    """Run a coroutine that never awaits to its end, here; :class:`_Suspended` if it does await."""
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    coro.close()
    raise _Suspended


def install() -> None:
    """Route FastAPI's response encoding through :func:`serialize_off_loop`; once per process."""
    global _installed
    if _installed:
        return
    import fastapi.routing

    original = fastapi.routing.serialize_response

    async def serialize_off_loop(**kwargs):
        if not is_big(kwargs.get("response_content")):
            return await original(**kwargs)
        # `is_coroutine=True` makes FastAPI validate inline instead of awaiting a thread of its own: this IS the
        # thread. The value and the arguments are otherwise FastAPI's, so the bytes are.
        try:
            return await run(lambda: _finish(original(**{**kwargs, "is_coroutine": True})))
        except _Suspended:
            # A FastAPI whose encoding awaits something: encode as it ships, on the loop, and say so once.
            if not getattr(serialize_off_loop, "warned", False):
                serialize_off_loop.warned = True
                logger.warning("off_loop: FastAPI's serialize_response awaits; big responses encode on the loop")
            return await original(**kwargs)

    serialize_off_loop.original = original
    fastapi.routing.serialize_response = serialize_off_loop
    _installed = True


def share_the_lock() -> None:
    """Ask a thread holding the interpreter lock to hand it over every :data:`SWITCH_INTERVAL_S` (see 2. above)."""
    if sys.getswitchinterval() > SWITCH_INTERVAL_S:
        sys.setswitchinterval(SWITCH_INTERVAL_S)
