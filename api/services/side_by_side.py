"""Model calls that don't depend on each other, a few at once (2026-12-22: 97 minutes of one day's Sleep were such calls
in single file). The caller's prompts and answers are the ones it had; only the waiting changes, so the answers come back
in the order they were asked, whatever order they arrive in."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class Lanes:
    """Several jobs, each a list of calls, sharing one count of calls in flight.

    A job's first lane never waits, so nothing is slower than one call after another. Its further lanes open only while
    fewer than ``limit`` calls are in flight over all jobs. One event loop, one instance per run."""

    def __init__(self, limit: int) -> None:
        self.limit = max(1, limit)
        self.busy = 0
        self._changed = asyncio.Condition()

    async def _done(self) -> None:
        self.busy -= 1
        async with self._changed:
            self._changed.notify_all()

    async def read(self, call: Callable[[int], Awaitable[T]], count: int, *,
                   worst: Callable[[list[BaseException]], BaseException] | None = None) -> list[T]:
        """``[await call(0), …, await call(count - 1)]``. After a failure no further call starts; those in flight finish
        (each is already paid for, and recorded), then ``worst`` picks which failure is raised, given them in call
        order (the default is the first)."""
        answers: list = [None] * count
        failures: dict[int, BaseException] = {}
        left = iter(range(count))
        started = 0

        def over() -> bool:
            return bool(failures) or started >= count

        async def one() -> None:
            nonlocal started
            index = next(left)
            started += 1
            try:
                answers[index] = await call(index)
            except Exception as exc:  # noqa: BLE001 - raised below, once the calls in flight are done
                failures[index] = exc

        async def first() -> None:
            self.busy += 1
            try:
                while not over():
                    await one()
            finally:
                await self._done()

        async def further() -> None:
            while True:
                async with self._changed:
                    await self._changed.wait_for(lambda: over() or self.busy < self.limit)
                    if over():
                        return
                    self.busy += 1
                try:
                    await one()
                finally:
                    await self._done()

        more = [asyncio.ensure_future(further()) for _ in range(min(count, self.limit) - 1)]
        try:
            await first()
            await asyncio.gather(*more)
        finally:
            for task in more:
                task.cancel()
            await asyncio.gather(*more, return_exceptions=True)
        if failures:
            in_order = [failures[i] for i in sorted(failures)]
            raise worst(in_order) if worst is not None else in_order[0]
        return answers
