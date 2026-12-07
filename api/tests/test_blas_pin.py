"""OpenBLAS runs one thread in every Cicada process (`api.pin_blas`, 2026-12-07 hang).

The live backend hung 7.5 h during Sleep: one thread was in a pooled OpenBLAS product (Sleep's k-means), another forked
a subprocess, and OpenBLAS's fork handler and the product waited on each other forever, the forking thread holding the
GIL. With one OpenBLAS thread there is no pool, so there is nothing to wait on."""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import api

ROOT = Path(__file__).resolve().parents[2]


def _run(code: str, *, timeout: float, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("OPENBLAS_NUM_THREADS", api.BLAS_THREADS_ENV)}
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(ROOT), env.get("PYTHONPATH", "")) if p)
    env.update(extra_env or {})
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)], env=env, cwd=ROOT, capture_output=True,
                          text=True, timeout=timeout)


def test_inherited_value_never_wins_and_the_child_can_ask_for_more():
    assert api.blas_threads({}) == "1"
    assert api.blas_threads({"OPENBLAS_NUM_THREADS": "8"}) == "1"
    assert api.blas_threads({api.BLAS_THREADS_ENV: "4"}) == "4"
    for bad in ("0", "-2", "abc", "", "1000"):
        assert api.blas_threads({api.BLAS_THREADS_ENV: bad}) == "1"
    env = {"OPENBLAS_NUM_THREADS": "12"}
    api.pin_blas(env)
    assert env["OPENBLAS_NUM_THREADS"] == "1"


def test_numpy_in_a_cicada_process_has_one_blas_thread():
    pytest.importorskip("threadpoolctl")
    out = _run("""
        import api, numpy, threadpoolctl
        print(sorted({p["num_threads"] for p in threadpoolctl.threadpool_info() if p["internal_api"] == "openblas"}))
    """, timeout=60, extra_env={"OPENBLAS_NUM_THREADS": "8"})
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip() in ("[1]", "[]"), out.stdout


def test_a_product_in_one_thread_and_a_fork_in_another_never_hang():
    """Before the pin this hung 5 of 5 times within 5 s on the owner's Mac (numpy 1.26, OpenBLAS 0.3.23)."""
    out = _run("""
        import api, subprocess, threading, time
        import numpy as np
        mat = np.random.default_rng(0).standard_normal((3000, 384), dtype=np.float32)
        stop = time.time() + 3.0
        counts = [0, 0]
        def products():
            while time.time() < stop:
                for s in range(0, 3000, 256):
                    mat[s:s + 256] @ mat.T
                    counts[0] += 1
        def forks():
            while time.time() < stop:
                subprocess.run(["true"])
                counts[1] += 1
        threads = [threading.Thread(target=products), threading.Thread(target=forks)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        print(counts[0] > 0 and counts[1] > 0)
    """, timeout=90)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip() == "True"


def test_the_embedding_child_keeps_its_own_pool(monkeypatch):
    from api.services import embed_worker

    seen = {}

    class FakePopen:
        def __init__(self, argv, **kw):
            seen.update(kw["env"])
            self.pid = 1

    monkeypatch.setattr(embed_worker.subprocess, "Popen", FakePopen)
    worker = embed_worker._Worker.__new__(embed_worker._Worker)
    worker.model_id, worker.factory = "m", embed_worker.FACTORY
    worker._start()
    assert seen[api.BLAS_THREADS_ENV] == str(embed_worker.THREADS)
    assert seen["OPENBLAS_NUM_THREADS"] == str(embed_worker.THREADS)
