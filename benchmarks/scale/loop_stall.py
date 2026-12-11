"""What else the backend can answer while Sleep runs: one drain on a synthetic bank, on a real uvicorn's own loop, with
the app's polls asked from another process. Per Sleep step it reports the step's wall time, the longest the event loop
went without running a callback, how much CPU the loop's own thread burned (work that should not be there) and the
slowest ``/healthz`` and ``/sleep/status``; and, for every stall, which frames held the interpreter.

    cp -R <dir>/bank <dir>/run1
    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.scale.loop_stall --bank <dir>/run1 [--drain 2] [--json out]

The bank is mutated: run it on a copy. ``--quiet`` leaves the app's polls out (the loop against Sleep alone).
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import gc
import json
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import isolate
from .profile_sleep import owner_extraction

#: What the Mac app asks over and over (the live access log of a Sleep night), each on its own period in seconds.
POLLS = {"/graph": 10, "/contributors": 10, "/inbox": 10, "/origins": 12, "/status": 12, "/sources/overview": 12,
         "/decisions": 15, "/agents/live": 1, "/consumption/summary?range=7d": 3, "/consumption/stats": 3,
         "/consumption/harness": 3, "/consumption/calendar": 3, "/sources/channels": 60, "/sources": 60}

_ASKER = r'''
import http.client, json, sys, threading, time
port, polls = int(sys.argv[1]), json.loads(sys.argv[2])
lock = threading.Lock()
def ask(path, every):
    while True:
        t = time.time()
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
            c.request("GET", path); r = c.getresponse(); r.read(); code = r.status; c.close()
        except Exception as e:
            code = type(e).__name__
        took = time.time() - t
        with lock:
            print(t, path, round(took, 4), code, flush=True)
        time.sleep(max(0.0, every - took))
for path, every in polls.items():
    threading.Thread(target=ask, args=(path, every), daemon=True).start()
threading.Event().wait()
'''

STALL_S = 0.1


def extraction(text: str) -> dict:
    """The probe's grammar with two aliases a thing, as a real reading gives (each is looked up among every page's title
    before Stage 5 writes it), and the second hub of ``owner_shape`` in every conversation, with a fact of its own."""
    out = owner_extraction(text)
    said = [r["evidence_quote"] for r in out["relationships"][:1]]
    if said:
        out["entities"].append({"name": "Hub Project", "type": "project", "aliases": [], "confidence": 0.8,
                                "summary": "Hub Project is discussed in synthetic conversations.",
                                "description": "Hub Project is discussed in synthetic conversations.",
                                "key_facts": [f"Compared with a build where {said[0]}"], "history_entries": [],
                                "tags": ["synthetic"], "decay_class": "active"})
    for entity in out["entities"]:
        if entity["type"] != "person" and entity["name"] != "Hub Project":
            entity["aliases"] = [f"{entity['name']} kit", f"the {entity['name']} build"]
    return out


class Probe:
    def __init__(self) -> None:
        self.beats: list[tuple[float, float, float]] = []   # (when due, how late, the loop thread's CPU since the last)
        self.steps: list[tuple[str, float, float]] = []     # (worker-thread call, start, end)
        self.held: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.busy: collections.Counter = collections.Counter()   # every sample's worker stacks, stalled or not
        self.on_loop: collections.Counter = collections.Counter()   # the loop thread's own, stalled or not
        self.health: collections.Counter = collections.Counter()    # where `/healthz` and `/status` spend theirs
        self.collections: list[tuple[float, float, int]] = []    # (start, seconds, generation) of each slow collection
        self._gc_at = 0.0
        self.loop_ident = 0
        self.last = time.time()
        self.done = threading.Event()

    async def beat(self) -> None:
        self.loop_ident = threading.get_ident()
        cpu = time.thread_time()
        while not self.done.is_set():
            t0 = time.time()
            await asyncio.sleep(0.01)
            now, used = time.time(), time.thread_time()
            self.beats.append((t0, now - t0 - 0.01, used - cpu))
            cpu, self.last = used, now

    def collected(self, phase: str, info: dict) -> None:
        if phase == "start":
            self._gc_at = time.time()
        elif time.time() - self._gc_at > 0.02:
            self.collections.append((self._gc_at, time.time() - self._gc_at, info["generation"]))

    def sample(self) -> None:
        """Every thread's stack, 50 times a second; the ones seen while the loop was late are also kept apart."""
        while not self.done.wait(0.02):
            late = time.time() - self.last >= STALL_S
            for ident, frame in sys._current_frames().items():
                if ident == threading.get_ident():
                    continue
                chain = []
                f = frame
                while f is not None and len(chain) < 40:
                    chain.append(f"{Path(f.f_code.co_filename).stem}.{f.f_code.co_name}:{f.f_lineno}")
                    f = f.f_back
                chain = [c for c in chain if not c.startswith("<frozen")] or chain   # who imports, not the importer
                kind = "loop" if ident == self.loop_ident else "worker"
                if chain[0].startswith(("threading.", "thread.", "selectors.", "queue.", "loop_stall.")):
                    continue
                if late:
                    self.held[kind][" < ".join(chain[:6])] += 1
                if kind == "loop":
                    self.on_loop[" < ".join(chain[:4])] += 1
                at = next((i for i, c in enumerate(chain) if c.startswith("status._health:")), None)
                if at is not None:
                    self.health[" < ".join(chain[max(0, at - 2):at + 1])] += 1
                if kind == "worker":
                    own = [c for c in chain if not c.startswith(("thread.", "threading.", "loop_stall."))]
                    for name in set(c.rsplit(":", 1)[0] for c in own):   # inclusive, by function
                        self.busy[name] += 1


def spy_threads(probe: Probe) -> None:
    real = asyncio.to_thread

    async def to_thread(func, /, *args, **kwargs):
        target = getattr(func, "__wrapped__", func)
        name = f"{getattr(target, '__module__', '?').rsplit('.', 1)[-1]}.{getattr(target, '__qualname__', '?')}"

        def timed(*a, **k):
            began = time.time()
            try:
                return func(*a, **k)
            finally:
                probe.steps.append((name, began, time.time()))
        return await real(timed, *args, **kwargs)
    asyncio.to_thread = to_thread


def step_at(probe: Probe, at: float) -> str:
    """The innermost worker step running at ``at``."""
    over = [s for s in probe.steps if s[1] <= at <= s[2]]
    return min(over, key=lambda s: s[2] - s[1])[0] if over else "(between steps)"


def table(probe: Probe, answers: list[tuple[float, str, float, str]], started: float, ended: float) -> list[dict]:
    """One row per step that ran for 50 ms or more, the rest of the run in ``(between steps)``."""
    spans = sorted((s for s in probe.steps if s[2] - s[1] >= 0.05 and s[1] >= started), key=lambda s: s[1])
    rows: dict[str, dict] = {}

    def row(name: str) -> dict:
        return rows.setdefault(name, {"step": name, "calls": 0, "wall_s": 0.0, "loop_late_max_s": 0.0,
                                      "loop_cpu_s": 0.0, "healthz_max_s": 0.0, "status_max_s": 0.0})

    def during(at: float, until: float) -> str:
        best, most = "(between steps)", 0.0
        for name, a, b in spans:
            share = min(b, until) - max(a, at)
            if share > most:
                best, most = name, share
        return best
    for name, a, b in spans:
        r = row(name)
        r["calls"] += 1
        r["wall_s"] += b - a
    for at, late, cpu in probe.beats:
        if started <= at <= ended:
            if late < 0.02 and cpu < 0.01:
                continue
            r = row(during(at, at + 0.01 + late))
            r["loop_late_max_s"] = max(r["loop_late_max_s"], late)
            r["loop_cpu_s"] += cpu
    for at, path, took, _code in answers:
        if started <= at <= ended and path in ("/healthz", "/sleep/status"):
            r = row(during(at, at + took))
            key = "healthz_max_s" if path == "/healthz" else "status_max_s"
            r[key] = max(r[key], took)
    return [{k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()}
            for r in sorted(rows.values(), key=lambda r: -r["wall_s"])]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True, type=Path)
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--drain", type=int, default=2, help="batches")
    ap.add_argument("--quiet", action="store_true", help="ask /healthz and /sleep/status only")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    bank = a.bank.resolve()
    isolate.pin_bank(bank)

    import uvicorn
    from api import config, main as api_main
    from api.config import Settings
    from api.services import gc_tuning, off_loop, sleep_cycle
    from benchmarks.system import engine as fake_engine
    from benchmarks.system.runtime import Runtime

    fake_engine.extraction = extraction
    settings = Settings(_env_file=None, CICADA_MEMORY_PATH=str(bank), llm_mode="local",
                        litellm_model="deterministic-v1", consolidation_model="deterministic-v1",
                        ollama_model="deterministic-v1", litellm_disambiguation_model="deterministic-v1",
                        embedding_mode="local", embedding_model_local="fake-hash-v1",
                        sleep_max_episodes_per_cycle=a.batch, link_enrich_enabled=False)
    api_main.app.dependency_overrides[config.get_settings] = lambda: settings
    probe = Probe()
    spy_threads(probe)
    gc.callbacks.append(probe.collected)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(api_main.app, lifespan="off", log_level="error"))
    polls = {"/healthz": 0.1, "/sleep/status": 1.0, **({} if a.quiet else POLLS)}
    asker = subprocess.Popen([sys.executable, "-I", "-c", _ASKER, str(port), json.dumps(polls)],
                             stdout=subprocess.PIPE, text=True)
    lines: list[str] = []
    threading.Thread(target=lambda: lines.extend(asker.stdout), daemon=True).start()
    marks = {}

    async def go() -> None:
        # What the lifespan does to the loop and the collector, without its watchers, schedules and ports.
        off_loop.share_the_lock()
        gc_tuning.spread_full_collections()
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        beating = asyncio.create_task(probe.beat())
        threading.Thread(target=probe.sample, daemon=True).start()
        await asyncio.sleep(20)   # the polls' own cold reads, before Sleep
        gc_tuning.freeze_after_start()
        ids = sorted(e["id"] for e in await asyncio.to_thread(sleep_cycle._get_unprocessed_episodes, bank))
        marks["start"] = time.time()
        await sleep_cycle.run(settings, "sleep_loop_stall", user_triggered=True, drain=True,
                              only_ids=ids[:a.drain * a.batch])
        marks["end"] = time.time()
        await asyncio.sleep(1)
        probe.done.set()
        await beating
        server.should_exit = True
        await serving
    with Runtime(datetime.now(timezone.utc), settings, fake_engine.FakeEngine()):
        try:
            asyncio.run(go())
        finally:
            asker.terminate()
    answers = []
    for line in lines:
        at, path, took, code = line.split()
        answers.append((float(at), path, float(took), code))
    inside = [x for x in answers if marks["start"] <= x[0] <= marks["end"]]
    late = sorted(b[1] for b in probe.beats if marks["start"] <= b[0] <= marks["end"])
    slowest = {p: round(max(x[2] for x in inside if x[1] == p), 2) for p in {x[1] for x in inside}}
    out = {"error": sleep_cycle.get_sleep_state().error, "wall_s": round(marks["end"] - marks["start"], 1),
           "loop_late_max_s": round(late[-1], 3), "loop_late_total_s": round(sum(x for x in late if x > 0.02), 2),
           "codes": collections.Counter(x[3] for x in inside), "slowest_s": slowest,
           "steps": table(probe, answers, marks["start"], marks["end"]),
           "collections": [(round(at - marks["start"], 1), round(took, 3), gen, step_at(probe, at))
                           for at, took, gen in probe.collections if marks["start"] <= at <= marks["end"]],
           "stalls": [(round(at - marks["start"], 1), round(late_, 3), step_at(probe, at + late_ / 2))
                      for at, late_, _cpu in probe.beats if late_ > 0.25 and marks["start"] <= at <= marks["end"]],
           "busy_samples": probe.busy.most_common(60),
           "on_loop": probe.on_loop.most_common(60), "health": probe.health.most_common(15),
           "held": {k: v.most_common(15) for k, v in probe.held.items()}}
    text = json.dumps(out, indent=1, default=str)
    if a.json:
        a.json.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
