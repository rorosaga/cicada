"""Cicada's backend package.

**litellm's price table is the one it ships with.** `import litellm` builds `litellm.model_cost` — every model's
per-token price and capabilities (`supports_response_schema`) — and, unless told otherwise, builds it by fetching the
newest table from GitHub at import time (5 s timeout), falling back to the copy bundled with the installed version.
That made every price Cicada shows, every list-price estimate and the test that pins the key providers' default models
depend on the network and on whatever upstream had merged that day: an id present one week (an OpenRouter `-latest`
alias) was gone the next, and the fetch was an outbound request no gate covered. `LITELLM_LOCAL_MODEL_COST_MAP=True`
is forced here, before any submodule can import litellm — the backend, the CLI, the MCP server and the test suite all
import this package first — so the table is the installed litellm's own, a version bump is the only thing that
changes it, and a model it does not list is priced unknown (never zero).
"""
from __future__ import annotations

import os
from collections.abc import MutableMapping

#: litellm switches Cicada sets itself; no settings file or inherited value may change them.
LITELLM_PINNED: dict[str, str] = {"LITELLM_LOCAL_MODEL_COST_MAP": "True"}


def pin_litellm(environ: MutableMapping[str, str] | None = None) -> None:
    """Force ``LITELLM_PINNED`` into ``environ`` (the process environment by default). Idempotent."""
    env = os.environ if environ is None else environ
    env.update(LITELLM_PINNED)


pin_litellm()


#: **One OpenBLAS thread in every Cicada process** (2026-12-07: the live backend hung 7.5 h during Sleep). numpy's
#: OpenBLAS starts a pool of worker threads on the first large product, and registers a fork handler that shuts that
#: pool down. When one Python thread is inside a pooled product (Sleep's k-means, `x @ c.T`) while another forks a
#: subprocess (a git commit, the embedding child), the fork handler joins pool threads the product is waiting on and the
#: product waits for them: both spin forever, the forking thread holding the GIL, so the event loop never runs again.
#: Reproduced 5 of 5 within 5 s with one product thread and one `subprocess.run` thread; never with one OpenBLAS
#: thread, where no pool exists. The backend runs products from many threads and forks from many others, so the pool
#: is off for the whole process, set before numpy can load. `CICADA_BLAS_THREADS` is the one way to ask for more: the
#: embedding child (`embed_worker`) sets it, because it is a single-threaded worker that never forks.
BLAS_THREADS_ENV = "CICADA_BLAS_THREADS"


def blas_threads(environ: MutableMapping[str, str] | None = None) -> str:
    """The OpenBLAS thread count this process runs with: ``CICADA_BLAS_THREADS`` when it is a positive number, else 1."""
    env = os.environ if environ is None else environ
    raw = (env.get(BLAS_THREADS_ENV) or "").strip()
    return raw if raw.isdigit() and 0 < int(raw) <= 64 else "1"


def pin_blas(environ: MutableMapping[str, str] | None = None) -> None:
    """Force ``OPENBLAS_NUM_THREADS`` to :func:`blas_threads` in ``environ``; an inherited value never wins. If numpy
    already loaded (something imported it before ``api``), its pool is limited at run time too. Idempotent."""
    env = os.environ if environ is None else environ
    env["OPENBLAS_NUM_THREADS"] = blas_threads(env)
    if environ is None:
        import sys

        if "numpy" in sys.modules:
            try:
                from threadpoolctl import threadpool_limits

                threadpool_limits(int(env["OPENBLAS_NUM_THREADS"]), user_api="blas")
            except Exception:  # noqa: BLE001 - not installed, or no BLAS found: the variable still covers new processes
                pass


pin_blas()


def windows_mode() -> None:
    """On Windows, every file this process writes is UTF-8 with LF line ends, the bytes macOS and Linux write (G187,
    ``services/winmode.py``). Here because the backend, the CLI, the MCP server and the tests import this package
    first: no file is opened before it. Nothing happens on any other system."""
    import sys

    if sys.platform == "win32":
        from api.services import winmode

        winmode.install()


windows_mode()
