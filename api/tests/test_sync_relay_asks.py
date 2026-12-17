"""A read asked over the relay (`sync_relay_link.Link._ask`): the same read asked again waits for the first one's answer,
so a computer that sleeps finds no pile of copies, but a question the other side took and lost (it restarted in place
before it answered, as a new home does in the middle of a move) is sent again in seconds, not after ten minutes."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from api.services import sync_relay_link
from api.services.sync_transport import NO_ANSWER


class _Wire:
    """A link whose sent frames are kept here; ``lose``: how many questions the other side takes and never answers."""

    def __init__(self, monkeypatch, lose: int):
        self.now, self.sent, self.lose = 1_000_000.0, [], lose
        clock = SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now)
        monkeypatch.setattr(sync_relay_link, "time", clock)
        link = self.link = object.__new__(sync_relay_link.Link)
        link.loop, link.connected = asyncio.get_running_loop(), asyncio.Event()
        link.connected.set()
        link._asks, link._waiters, link._awaiting, link._inflight, link._answers = {}, {}, {}, {}, {}
        link._seen, link._arrived, link._pushed, link.state = {"peer": self.now + 1e6}, {}, {}, {}
        link.ep = SimpleNamespace(home="other", me="me", prev_home=None, members={})
        link._send = self._send

    async def _send(self, kind, payload, **_kw):
        body = json.loads(payload)
        self.sent.append(self.now)
        if len(self.sent) > self.lose:
            asyncio.get_running_loop().call_soon(self.link._resolve, body["id"], ("res", {"status": 200, "body": ""}))
        return len(self.sent)

    async def ask(self, path="/sync/peer", wait=0.002):
        """``wait``: hardly any for an answer that never comes; one that does needs more than a step of Windows'
        clock (15.6 ms)."""
        status, headers, _ = await self.link._ask("GET", path, b"", {}, wait, None, "peer")
        return status if status is not None else headers[NO_ANSWER]


def test_a_question_lost_in_a_restart_is_asked_again_in_seconds(monkeypatch):
    async def run():
        wire = _Wire(monkeypatch, lose=1)
        assert await wire.ask() == "timeout"
        wire.now += 5
        assert await wire.ask() == "timeout" and len(wire.sent) == 1        # it may still be on its way
        wire.now += 20
        assert await wire.ask(wait=10) == 200 and len(wire.sent) == 2

    asyncio.run(run())


def test_a_computer_that_sleeps_finds_a_handful_of_copies_not_one_per_poll(monkeypatch):
    async def run():
        wire = _Wire(monkeypatch, lose=10**9)
        for _ in range(720):                # asked every five seconds for an hour
            await wire.ask()
            wire.now += 5
        assert len(wire.sent) <= 12
        gaps = [b - a for a, b in zip(wire.sent, wire.sent[1:])]
        assert gaps == sorted(gaps) and gaps[-1] <= sync_relay_link.SAME_ASK_S + 5

    asyncio.run(run())


def test_a_first_copy_still_on_its_way_is_never_asked_for_twice(monkeypatch):
    async def run():
        wire = _Wire(monkeypatch, lose=10**9)
        for _ in range(9):
            await wire.ask("/sync/pack")
            wire.now += 60
        assert len(wire.sent) == 1

    asyncio.run(run())
