"""The parts of one conversation are read a few at once (G171, 2026-12-22): the same prompts, the same answers joined in
the conversation's order, and a failure halfway still drops the whole conversation."""
from __future__ import annotations

import asyncio
import json
import random

import pytest

from api.config import Settings
from api.services import agent_engine, engine_errors, entity_extractor, side_by_side, sleep_cycle
from api.tests import drain_harness as h

PARTS = 7


def _body(ep: int) -> str:
    lines = [f"user: in talk {ep} I moved Alpha{ep}x{n} to Beta{ep}x{n} because of reason {n}." for n in range(1400)]
    return "\n".join(lines)[: entity_extractor.CHUNK_SIZE * PARTS - entity_extractor.CHUNK_OVERLAP * PARTS]


def _eps(n: int) -> list[dict]:
    return [{"id": f"ep_2026-09-01_{i:03d}", "content": _body(i), "timestamp": "2026-09-01T10:00:00",
             "origin": "claude-code"} for i in range(n)]


def _answer(chunk: str) -> dict:
    """What a model says of one part, from that part alone: three facts, each with its words."""
    said = [ln for ln in chunk.splitlines() if ln.startswith("user: in talk") and ln.endswith(".")]
    out: dict = {"entities": [], "relationships": [], "values": []}
    for line in (said[0], said[len(said) // 2], said[-1]):
        words = line.split()
        a, b = words[6], words[8]
        out["entities"] += [{"name": a, "type": "concept", "confidence": 0.8, "key_facts": [f"{a} moved to {b}"]},
                            {"name": b, "type": "concept", "confidence": 0.7}]
        out["relationships"].append({"source": a, "target": b, "label": "moved to", "evidence": line})
        out["values"].append({"subject": a, "attribute": "place", "value": b, "evidence": line})
    return out


class Engine:
    """Recorded replies, handed back after the delays it is given; counts what is in flight."""

    def __init__(self, *, seed: int | None = None, fail: dict | None = None):
        self.rng = random.Random(seed) if seed is not None else None
        self.fail = fail or {}
        self.sent: list[tuple] = []
        self.finished: list[tuple] = []
        self.now = self.most = 0

    async def __call__(self, ep_id, chunk, ci, total, settings, **kw):
        self.sent.append((ep_id, ci, chunk, total, json.dumps(kw, sort_keys=True, default=str)))
        self.now += 1
        self.most = max(self.most, self.now)
        try:
            if (ep_id, ci) in self.fail:
                await asyncio.sleep(0)
                raise self.fail[(ep_id, ci)]
            await asyncio.sleep(0.005 + self.rng.random() / 50 if self.rng else 0)
            self.finished.append((ep_id, ci))
            return _answer(chunk)
        finally:
            self.now -= 1


def _read(monkeypatch, engine: Engine, episodes: list[dict], *, together: int, **hooks) -> str:
    monkeypatch.setattr(entity_extractor, "_extract_chunk", engine)
    monkeypatch.setattr(entity_extractor, "PARTS_TOGETHER", together)
    return json.dumps(asyncio.run(entity_extractor.extract(episodes, Settings(), **hooks)), sort_keys=True, default=str)


def test_replies_in_any_order_give_what_one_after_another_gave(monkeypatch):
    before = Engine()
    expected = _read(monkeypatch, before, _eps(2), together=1)
    assert len(json.loads(expected)[0]["relationships"]) >= 3 * PARTS, "the conversation really has that many parts"
    for seed in range(4):
        engine = Engine(seed=seed)
        assert _read(monkeypatch, engine, _eps(2), together=4) == expected
        assert sorted(engine.sent) == sorted(before.sent), "the same prompts, each once"
        assert engine.most == 4
    assert [p for p in engine.finished if p[0] == _eps(1)[0]["id"]] != sorted(
        p for p in engine.finished if p[0] == _eps(1)[0]["id"]), "the replies did arrive out of order"


def test_conversations_still_start_side_by_side_and_parts_only_fill_up_to_four(monkeypatch):
    engine = Engine(seed=1)
    _read(monkeypatch, engine, _eps(6), together=4)
    assert engine.most == 6, "six conversations at once, as before, and no further part beside them"


def _limit():
    return engine_errors.EngineExhausted("the plan's window is spent", resets_at=1790000000)


def test_a_limit_halfway_drops_the_whole_conversation_and_starts_no_further_part(monkeypatch):
    first, second = (e["id"] for e in _eps(2))
    engine = Engine(seed=3, fail={(first, 2): _limit()})
    failed, read = [], []
    out = json.loads(_read(
        monkeypatch, engine, _eps(2), together=4, on_episode_read=lambda ep: read.append(ep["id"]),
        on_episode_failed=lambda ep, exc: failed.append((ep["id"], type(exc).__name__))))
    assert failed == [(first, "EngineExhausted")] and read == [second]
    assert [r["episode_id"] for r in out] == [second], "nothing of the part-read conversation comes back"
    assert engine.now == 0, "no call is left running"
    assert len([s for s in engine.sent if s[0] == first]) < PARTS, "the parts not yet sent are never sent"


@pytest.mark.parametrize("own", [ValueError("not JSON"), engine_errors.EngineTimeout("slow"),
                                 engine_errors.EngineRefused("declined")])
def test_a_limit_beside_another_parts_own_failure_is_the_one_reported(monkeypatch, own):
    ep = _eps(1)[0]["id"]

    async def chunk(ep_id, text, ci, total, settings, **kw):
        await asyncio.sleep(0.01)
        raise own if ci == 0 else _limit()

    monkeypatch.setattr(entity_extractor, "_extract_chunk", chunk)
    failed = []
    asyncio.run(entity_extractor.extract(
        _eps(1), Settings(), on_episode_failed=lambda e, exc: failed.append((e["id"], type(exc).__name__))))
    assert failed == [(ep, "EngineExhausted")], "a limit is never held against the conversation"


def test_the_spending_limit_halfway_puts_the_conversation_back_to_wait(monkeypatch):
    ep = _eps(1)[0]["id"]
    engine = Engine(seed=2, fail={(ep, 1): engine_errors.SpendLimitReached("over"), (ep, 0): ValueError("not JSON")})
    failed, skipped = [], []
    out = _read(monkeypatch, engine, _eps(1), together=4, on_episode_failed=lambda e, exc: failed.append(e["id"]),
                on_episode_skipped=lambda e: skipped.append(e["id"]))
    assert json.loads(out) == [] and failed == [] and skipped == [ep]


def test_a_run_that_meets_the_limit_halfway_keeps_the_conversation_waiting(tmp_path, monkeypatch):
    """The real extraction inside a real drain: the conversation read to its end is filed, the other stays unread with
    no attempt counted against it."""
    real = entity_extractor.extract
    ids = h.episode_ids(2)
    memory = h.seed_bank(tmp_path, ids)
    for i, ep in enumerate(ids):
        path = memory / "episodes" / f"{ep}.md"
        head = path.read_text().split("---\n")
        path.write_text(f"---\n{head[1]}---\n{_body(i)}\n")
    h.git(memory, "add", "-A")
    h.git(memory, "commit", "-q", "-m", "long conversations")
    h.install(monkeypatch)
    monkeypatch.setattr(entity_extractor, "extract", real)
    engine = Engine(seed=5, fail={(ids[1], 3): _limit()})

    async def part(ep_id, chunk, ci, total, settings, **kw):
        try:
            return await engine(ep_id, chunk, ci, total, settings, **kw)
        except engine_errors.EngineExhausted:
            agent_engine.trip_breaker("The plan hit its limit.", resets_at=1790000000)   # as the engine itself does
            raise

    monkeypatch.setattr(entity_extractor, "_extract_chunk", part)
    asyncio.run(sleep_cycle.run(h.settings(memory), "sleep_parts", user_triggered=True, drain=True))
    ds = sleep_cycle._state.drain
    assert h.is_processed(memory, ids[0]) and not h.is_processed(memory, ids[1])
    assert h.waiting(memory) == [ids[1]]
    assert ds.stop is not None and ds.stop.reason == "plan_limit"
    assert not ds.attempts.get(ids[1])


def test_lanes_raise_the_first_failure_in_call_order_and_cancel_cleanly():
    async def go():
        lanes = side_by_side.Lanes(3)

        async def call(i):
            await asyncio.sleep(0.01 * (3 - i))
            raise KeyError(i)

        with pytest.raises(KeyError) as err:
            await lanes.read(call, 3)
        assert err.value.args == (0,) and lanes.busy == 0

        async def forever(_i):
            await asyncio.sleep(60)

        task = asyncio.ensure_future(lanes.read(forever, 5))
        await asyncio.sleep(0.01)
        assert lanes.busy == 3
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert lanes.busy == 0
        assert await lanes.read(forever, 0) == []

    asyncio.run(go())
