"""The recall process (G149, ruling 86 (a)): ``POST /capture/hook-context`` served from an interpreter of its own, on a
unix socket only the person can open. Started, restarted and stopped by the backend (``hook_worker``, which says why).

The answer is the backend route's own body (``capture.hook_context_answer``), so both doors give the same note; the
differences are where it runs and two things it does not do beside the answer: it starts no bank walk until the answer
is built (``search_index.deferring_catch_up``), and it loads no search model (its vectors come from the backend,
:func:`install_backend_embedder`).

Run as ``python -m api.hook_server --uds <socket> --parent <backend pid>``; it exits when that backend is gone.
"""


import argparse
import asyncio
import contextlib
import contextvars
import hmac
import json
import os
import sys
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from loguru import logger

#: When the answer being built must be out (a ``time.monotonic()`` value); a vector asked of the backend waits only
#: for what is left of it.
ANSWER_BY: contextvars.ContextVar[float | None] = contextvars.ContextVar("hook_server_answer_by", default=None)
#: Kept back from what is left for the rest of the note once the vector is in.
EMBED_MARGIN_S = 0.03
#: A vector asked outside an answer (the open questions' own, in the background).
BACKGROUND_EMBED_S = 30.0
PARENT_CHECK_S = 2.0


def _backend_embedder(model: str):
    """An embed function that asks the backend for vectors from the model it already holds (``/capture/hook-embed``).
    Raises when the backend has none loaded, refuses, or does not answer in time: every caller then keeps its word
    order (they all catch)."""
    import urllib.request

    import numpy as np

    from api.services import auth, runtime_layout

    def embed(texts, *, is_query: bool = False):
        by = ANSWER_BY.get()
        timeout = BACKGROUND_EMBED_S if by is None else by - time.monotonic() - EMBED_MARGIN_S
        if timeout <= 0.005:
            raise TimeoutError("no time left for a vector")
        vectors = []
        items = [str(t) for t in texts]
        for start in range(0, len(items), 64):
            body = json.dumps({"model": model, "texts": items[start:start + 64], "is_query": bool(is_query)})
            req = urllib.request.Request(
                f"{runtime_layout.local_backend_url()}/capture/hook-embed", data=body.encode("utf-8"), method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {auth.get_token()}"})
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=timeout) as resp:  # noqa: S310 — this machine's own backend, loopback
                got = json.loads(resp.read().decode("utf-8")).get("vectors")
            if not got:
                raise RuntimeError("the backend holds no search model")
            vectors.extend(got)
        return np.asarray(vectors, dtype=np.float32)

    return embed


def install_backend_embedder() -> None:
    """In this process only: the hook's embedder is the backend's model, asked over loopback (never loaded here, never
    a hosted API — the same refusals as ``providers.warm_local_embed_fn``)."""
    from api.services import providers

    made: dict[str, object] = {}

    def warm(model_id):
        mid = (model_id or "").strip()
        if not mid or mid == "unknown" or providers._model_is_openai(mid) or providers._model_is_openrouter(mid):
            return None
        return made.setdefault(mid, _backend_embedder(mid))

    def cached(model_id, settings=None):
        fn = warm(model_id)
        if fn is None:
            raise RuntimeError("no search model on this Mac for the recall process")
        return fn, (model_id or "").strip()

    providers.warm_local_embed_fn = warm
    providers.cached_embed_fn_for_model = cached


def warm_up(memory_root: Path) -> None:
    """Fill what the first note would otherwise pay for: the index's stamps and counts, the page names, the questions'
    vectors. Read-only; never raises."""
    try:
        from api.services import bank_registry, hook_recall, question_meaning, search_index

        target = bank_registry.capture_bank(Path(memory_root))
        if target is None:
            return
        search_index.ensure_fresh(target.path, wait=True)
        search_index.warm_reads(target.path)
        with search_index.serving_as_is():
            hook_recall.prompt_context(target.path, "warm up the recall process", deadline=None)
        question_meaning.warm(target.path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"hook server: warm-up skipped ({type(exc).__name__})")


async def _watch_parent(parent: int) -> None:
    """Exit once the backend that started this process is gone: it no longer runs, or (when it is this process's own
    parent, as when the backend starts it) this process was handed to another parent."""
    adopted = os.getppid() == parent
    while True:
        await asyncio.sleep(PARENT_CHECK_S)
        try:
            os.kill(parent, 0)
            gone = adopted and os.getppid() != parent
        except ProcessLookupError:
            gone = True
        except PermissionError:
            gone = False
        if gone:
            logger.warning("hook server: the backend that started it is gone; exiting")
            os._exit(0)


def create_app(parent: int | None = None) -> FastAPI:
    from api.config import get_settings
    from api.routers import capture
    from api.services import auth, hook_recall

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        install_backend_embedder()
        loop = asyncio.get_running_loop()
        watcher = loop.create_task(_watch_parent(parent)) if parent else None
        loop.create_task(asyncio.to_thread(warm_up, get_settings().memory_root))
        try:
            yield
        finally:
            if watcher is not None:
                watcher.cancel()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/capture/hook-context")
    async def hook_context(req: capture.HookContextRequest, authorization: str | None = Header(None)):
        if auth.auth_enabled() and not hmac.compare_digest(auth.credential(authorization), auth.get_token()):
            raise HTTPException(status_code=401, detail="The backend's own token only.")
        budget = hook_recall.PRIMER_BUDGET_S if req.event == "session_start" else hook_recall.PROMPT_BUDGET_S
        token = ANSWER_BY.set(time.monotonic() + budget)
        try:
            return await capture.hook_context_answer(req, get_settings().memory_root, defer_catch_up=True)
        finally:
            ANSWER_BY.reset(token)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok", "pid": os.getpid()}

    return app


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="api.hook_server")
    parser.add_argument("--uds", required=True)
    parser.add_argument("--parent", type=int, default=None)
    args = parser.parse_args(argv)
    import uvicorn

    logger.remove()
    logger.add(sys.stderr, level="WARNING")
    path = Path(args.uds)
    path.unlink(missing_ok=True)
    try:
        uvicorn.run(create_app(args.parent), uds=str(path), log_level="warning", access_log=False, lifespan="on")
    finally:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
