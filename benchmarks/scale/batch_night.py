"""How long a Sleep night takes through Message Batches, on a stub (G237, *Half-price Sleep*).

    S=<scratch>; export SCALE_SCRATCH=$S
    api/.venv/bin/python -m benchmarks.scale.sleep_calls build --bank $S/bank
    cp -R $S/bank $S/record && api/.venv/bin/python -m benchmarks.scale.sleep_calls run --bank $S/record \
        --record $S/record.jsonl --live                      # one recording, on the plan (haiku)
    for m in instant live batched; do cp -R $S/bank $S/$m && api/.venv/bin/python -m benchmarks.scale.batch_night \
        --bank $S/$m --replay $S/record.jsonl --mode $m; done

The night is the real pipeline, the real ``anthropic_engine`` and ``anthropic_batch``, on `sleep_calls`' made-up bank.
Only the API is a stand-in (``api/tests/anthropic_stub``): it answers from the recording and takes as long as the real
one did. Nothing leaves this machine and nothing is spent.

The latencies are quantiles of one trial on the person's own key (9 to 10 December 2026, timings only): a batched call
took 111 s at the median, a live one 2.1 s. Time runs ``SCALE`` times faster; the estimate scales the waiting back up
(``estimated_minutes`` is the wall time times ``SCALE``: it counts this machine's own work ``SCALE`` times over, a few
minutes, which matters only for ``live``). ``writing_minutes`` is how long other writers would have been refused. A
batch's latency is drawn once for the whole batch, so the spread between seeds is wide: read several.

Measured 2026-12-22, 8 conversations, 115 calls: live a few minutes; batched 62 batches (35 of one call), 160 to 210
minutes over three seeds, writers refused for about 95% of it. About half the prompts were answered from the closest
recorded one (the recording runs one call at a time).
"""
from __future__ import annotations

from . import isolate  # noqa: E402 — pins the scratch roots before any api import

import argparse  # noqa: E402
import asyncio  # noqa: E402
import collections  # noqa: E402
import difflib  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

from .sleep_calls import CLOCK  # noqa: E402
from .sleep_calls_data import CONVERSATIONS  # noqa: E402

SCALE = 25.0
#: (quantile, seconds) of one call's wall time in the trial.
BATCHED_S = ((0.0, 32), (0.10, 64), (0.25, 79), (0.50, 111), (0.75, 127), (0.90, 325), (0.99, 659), (1.0, 940))
LIVE_S = ((0.0, 0.8), (0.50, 2.1), (0.90, 7.8), (0.99, 13.5), (1.0, 21))


def draw(table, rng: random.Random) -> float:
    u = rng.random()
    for (q0, s0), (q1, s1) in zip(table, table[1:]):
        if u <= q1:
            return s0 + (s1 - s0) * (u - q0) / (q1 - q0)
    return table[-1][1]


def key_of(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def recorded(record: Path) -> list[tuple[str, str, str]]:
    """``(step, body, answer)`` for each recorded call; the step is the head of its system prompt."""
    from api.services import agent_engine

    out = []
    for line in record.read_text().splitlines():
        row = json.loads(line)
        system, body = agent_engine.marshal_prompt(row["prompt"])
        out.append(((system or "")[:60], body or " ", row["content"]))
    return out


def stub_for(mode: str, record: Path, seed: int):
    from api.tests.anthropic_stub import StubAnthropic

    rows = recorded(record)
    answers = {key_of(body): content for _, body, content in rows}
    misses: list[int] = []
    rng, lock = random.Random(seed), threading.Lock()

    def wait(table) -> float:
        with lock:
            return 0.0 if mode == "instant" else draw(table, rng) / SCALE

    def answer(body: dict) -> str:
        content = body["messages"][0]["content"]
        hit = answers.get(key_of(content)) if isinstance(content, str) else None
        if hit is None:
            # Calls made side by side differ a little from the one-at-a-time recording: the closest prompt of the
            # same step answers, so the night goes on as a night does.
            misses.append(1)
            step = body["system"][0]["text"][:60]
            same = [(b, c) for s, b, c in rows if s == step]
            if same:
                hit = max(same, key=lambda r: difflib.SequenceMatcher(None, r[0][:2000], content[:2000]).quick_ratio())[1]
        return "{}" if hit is None else hit

    class Timed(StubAnthropic):
        ready: dict = {}
        live = 0

        def handle(self, request):
            path = request.url.path
            if "/messages/batches" not in path:
                if request.method == "POST":
                    self.live += 1
                    time.sleep(wait(LIVE_S))
                return super().handle(request)
            if request.method == "GET" and not path.endswith("/results"):
                batch_id = path.rsplit("/", 1)[1]
                # The stub ends a batch once its poll count drops under zero: hold it there until it is due.
                self._batch_state[batch_id]["polls"] = 0 if time.monotonic() >= self.ready[batch_id] else 10 ** 9
                return super().handle(request)
            response = super().handle(request)
            if request.method == "POST" and path.endswith("/messages/batches"):
                self.ready[f"msgbatch_stub{len(self.batches)}"] = time.monotonic() + wait(BATCHED_S)
            return response

    return Timed(answer=answer), misses


def run(bank: Path, record: Path, mode: str, seed: int) -> dict:
    isolate.pin_bank(bank)
    import importlib
    import os
    from unittest.mock import patch

    from api.config import Settings
    from api.services import anthropic_batch, anthropic_engine, providers, sleep_cycle
    from benchmarks.system.engine import embed
    from benchmarks.system.runtime import CLOCK_MODULES, Runtime

    os.environ["ANTHROPIC_API_KEY"] = "stub-key-not-real"
    batched = mode != "live"
    # The person's defaults on a key: the product's own concurrency, its models, and the switch under test.
    settings = Settings(_env_file=None, CICADA_MEMORY_PATH=str(bank), llm_mode="byok",
                        litellm_model="anthropic/claude-sonnet-5-5",
                        litellm_disambiguation_model="anthropic/claude-haiku-5-5",
                        sleep_batch_api=batched, page_articles_enabled=True, summary_synthesis_enabled=True,
                        web_check_per_run=0, link_enrich_enabled=False, embedding_mode="local",
                        embedding_model_local="fake-hash-v1", sleep_max_episodes_per_cycle=25)
    stub, misses = stub_for(mode, record, seed)
    held = {"writing": 0.0}
    done = threading.Event()

    def watch() -> None:
        last = time.monotonic()
        while not done.wait(0.02):
            now = time.monotonic()
            if sleep_cycle.is_writing():
                held["writing"] += now - last
            last = now

    rt = Runtime(CLOCK, settings, None)
    for name in CLOCK_MODULES:
        importlib.import_module("api.services." + name)
    with rt.stack:
        anthropic_engine.reset_clients()
        anthropic_engine.reset_prefixes()
        rt.stack.enter_context(patch.object(anthropic_engine, "_build_client", lambda key: stub.client(key)))
        rt.stack.enter_context(patch.object(anthropic_engine, "MAX_RETRIES", 0))
        for name, seconds in (("GATHER_S", anthropic_batch.GATHER_S), ("POLL_S", anthropic_batch.POLL_S),
                              ("WAIT_S", anthropic_batch.WAIT_S), ("SETTLE_S", anthropic_batch.SETTLE_S)):
            rt.stack.enter_context(patch.object(anthropic_batch, name, seconds / SCALE))
        for name in ("resolve_embed_fn", "resolve_embed_fn_for_model"):
            rt.stack.enter_context(patch.object(providers, name, lambda *a, **k: (embed, "fake-hash-v1")))
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        started = time.perf_counter()
        with rt.frozen():
            asyncio.run(sleep_cycle.run(settings, "batch_night", user_triggered=True, drain=True))
        wall = time.perf_counter() - started
        done.set()
        watcher.join()
    state = sleep_cycle.get_sleep_state()
    sizes = collections.Counter(len(b) for b in stub.batches)
    return {"mode": mode, "seed": seed, "error": state.error, "conversations": len(CONVERSATIONS),
            "wall_scaled_s": round(wall, 1), "writing_scaled_s": round(held["writing"], 1),
            "estimated_minutes": round(wall * SCALE / 60), "writing_minutes": round(held["writing"] * SCALE / 60),
            "batches": len(stub.batches), "batched_calls": sum(len(b) for b in stub.batches),
            "live_calls": stub.live, "batch_sizes": dict(sorted(sizes.items())), "closest_answers": len(misses),
            "scale": SCALE}


def main() -> None:
    parser = argparse.ArgumentParser(prog="batch_night")
    parser.add_argument("--bank", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--mode", choices=("instant", "live", "batched"), required=True)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    print(json.dumps(run(args.bank, args.replay, args.mode, args.seed)))


if __name__ == "__main__":
    main()
