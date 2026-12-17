"""What a chat's opening turn costs on the server when its lookups arrive together (lookup_speed, 2026-12-11).

    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.perf.remote_burst --bank <dir>/run1 [--runs 5]
        [--models ~/.cicada/models] [--profile] [--replies out.json] [--json out.json]

``remote_turn`` times one call at a time on a memory nothing has moved in. A real opening turn is neither: the app sends
the turn (``cicada_capture_turns`` writes a conversation) and then several recalls and a project call at once. This
drives ``RemoteRuntime.call`` from the connector's own number of worker threads (``api.remote.app.THREADS``) and prints,
per tool:

- ``alone``: one call at a time, nothing written in between;
- ``after_write``: one call at a time, each right after a relayed turn landed;
- ``burst``: a relayed turn, then five recalls, a project call and a question check together.

``--replies`` keeps every reply, so two builds can be compared word for word on two copies of one bank. The bank is
written to: run it on a copy. Nothing leaves the machine (sockets are blocked).
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmarks.scale import isolate

RECALLS = (
    "what did I decide about {p0} and the decay ledger",
    "{p1} evidence vector index",
    "who works on {p2}",
    "plans for {p3} session harness",
    "{p0} {p1} backend frontend render",
)


class Sampler:
    """Where the worker threads are, every few milliseconds: inclusive counts per ``api`` function, by thread name."""

    def __init__(self, every: float = 0.004) -> None:
        self.every, self.on, self.counts, self.leaf, self.total = every, False, collections.Counter(), collections.Counter(), 0
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop:
            time.sleep(self.every)
            if not self.on:
                continue
            names = {t.ident: t.name for t in threading.enumerate()}
            for ident, frame in list(sys._current_frames().items()):   # noqa: SLF001
                if not names.get(ident, "").startswith("call"):
                    continue
                seen, first, f = set(), True, frame
                while f is not None:
                    code = f.f_code
                    where = f"{Path(code.co_filename).stem}.{code.co_name}"
                    if first:
                        self.leaf[f"{where}:{f.f_lineno}"] += 1
                        first = False
                    if "/api/" in code.co_filename and "site-packages" not in code.co_filename:
                        seen.add(where)
                    f = f.f_back
                if "runtime.call" not in seen:
                    continue
                self.total += 1
                self.counts.update(seen)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop = True

    def report(self, n: int = 60) -> dict:
        return {"samples": self.total,
                "inclusive_pct": {k: round(100 * v / max(1, self.total), 1) for k, v in self.counts.most_common(n)},
                "leaf_pct": {k: round(100 * v / max(1, self.total), 1) for k, v in self.leaf.most_common(25)}}


def _summary(values: list[float]) -> dict:
    ordered = sorted(values)
    return {"n": len(ordered), "p50_ms": round(statistics.median(ordered)), "max_ms": round(ordered[-1])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True, type=Path)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--models", type=Path, default=None, help="a folder holding the on-device search model")
    ap.add_argument("--profile", action="store_true", help="sample where each phase's time goes (slows it a little)")
    ap.add_argument("--replies", type=Path, default=None)
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()
    bank = a.bank.resolve()
    isolate.pin_bank(bank)
    os.environ["CICADA_CAPTURE"] = "on"   # the relayed turn is the point; HOME and the bank are both scratch
    if a.models:
        target = isolate.HOME / ".cicada" / "models"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.symlink_to(a.models.expanduser().resolve())
        os.environ["HF_HUB_OFFLINE"] = "1"

    import socket

    def no_network(*args, **kwargs):
        raise RuntimeError("offline probe forbids network access")
    socket.socket.connect = no_network
    socket.create_connection = no_network

    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="WARNING")   # a leg that failed must show: its reply is only shorter
    from api.remote import catalog, runtime as remote_runtime
    from api.remote.app import THREADS
    from api.services import bank_index, gc_tuning, off_loop

    off_loop.share_the_lock()   # as the backend starts (`main.lifespan`)
    gc_tuning.spread_full_collections()

    connector = catalog.Connector(id="probe001", label="probe", app="claude", scopes=frozenset(catalog.SCOPES),
                                  created_at="2026-12-02T00:00:00Z", auth="oauth", last_client="claude-ai")
    rt = remote_runtime.RemoteRuntime(memory_path=lambda: bank, sleep_running=lambda: False,
                                      backend_url="http://127.0.0.1:9", today=lambda: "2026-12-11")
    # The project asked about is the largest one: a person asks about what they work on most.
    projects = [f.stem for f in sorted(bank_index.files(bank, "entities"), key=lambda f: (-f.size, f.stem))
                if f.frontmatter.get("type") == "project" and f.frontmatter.get("status") != "dropped"]
    names = {f"p{i}": projects[i * (len(projects) // 4)] for i in range(4)}
    handle = "rc_probe001_2026-12-11_0000beef"
    recalls = [("cicada_recall", {"conversation": handle, "query": q.format(**names)}) for q in RECALLS]
    project = ("cicada_project", {"conversation": handle, "project": names["p0"]})
    nudges = ("cicada_check_nudges", {"conversation": handle, "mode": "ask", "topic": names["p0"]})
    calls = [project, *recalls, nudges]
    replies: dict[str, list[str]] = collections.defaultdict(list)
    statuses: collections.Counter = collections.Counter()
    turn = 0

    def run(name: str, args: dict, label: str, i: int) -> float:
        t = time.perf_counter()
        text, status = rt.call(connector, name, args)
        took = (time.perf_counter() - t) * 1000
        replies[f"{label}/{i:02d}"].append(str(text))
        statuses[f"{name}:{status}"] += 1
        return took

    def relay(phase: str) -> float:
        nonlocal turn
        turn += 1
        return run("cicada_capture_turns",
                   {"conversation": handle, "message": f"Turn {turn}: how far did {names['p1']} get this week?",
                    "previous_reply": "ok"}, f"{phase}/capture", turn)

    from api.services import search_index

    search_index.ensure_fresh(bank, wait=True)   # a running backend has its word index; a fresh copy must not be timed building it

    out: dict = {"threads": THREADS, "python": sys.version.split()[0]}
    with Sampler() as sampler:
        def phase(label: str, body) -> None:
            sampler.counts.clear(), sampler.leaf.clear()
            sampler.total, sampler.on = 0, a.profile
            times: dict[str, list[float]] = collections.defaultdict(list)
            body(times)
            sampler.on = False
            out[label] = {k: _summary(v) for k, v in times.items()}
            if a.profile:
                out[label]["profile"] = sampler.report()

        def worker(fn):
            """On a named thread, so the sampler sees a lone call as it sees a burst's."""
            with ThreadPoolExecutor(1, thread_name_prefix="call") as pool:
                return pool.submit(fn).result()

        def first(times):
            for i, (name, args) in enumerate(calls):
                times[name].append(worker(lambda: run(name, args, "first", i)))

        def alone(times):
            for _ in range(a.runs):
                for i, (name, args) in enumerate(calls):
                    times[name].append(worker(lambda: run(name, args, "alone", i)))

        def after_write(times):
            for _ in range(a.runs):
                for i, (name, args) in enumerate((project, recalls[0], recalls[1], nudges)):
                    times["cicada_capture_turns"].append(worker(lambda: relay("after_write")))
                    times[name].append(worker(lambda: run(name, args, "after_write", i)))

        def burst(times):
            for _ in range(a.runs):
                times["cicada_capture_turns"].append(worker(lambda: relay("burst")))
                began = time.perf_counter()

                def timed(i, name, args):
                    took = run(name, args, "burst", i)
                    return name, took, (time.perf_counter() - began) * 1000
                with ThreadPoolExecutor(THREADS, thread_name_prefix="call") as pool:
                    for name, took, ended in [f.result() for f in [pool.submit(timed, i, n, g)
                                                                   for i, (n, g) in enumerate(calls)]]:
                        times[name].append(took)
                        times["ended:" + name].append(ended)
                times["whole_burst"].append((time.perf_counter() - began) * 1000)

        for label, body in (("first", first), ("alone", alone), ("after_write", after_write), ("burst", burst)):
            phase(label, body)
    out["statuses"] = dict(statuses)
    print(json.dumps(out, indent=1))
    if a.json:
        a.json.write_text(json.dumps(out, indent=1))
    if a.replies:
        a.replies.write_text(json.dumps(replies, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
