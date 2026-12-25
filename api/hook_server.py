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
import threading
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from loguru import logger

from api.services import osproc

#: When the answer being built must be out (a ``time.monotonic()`` value). Inside an answer no vector is asked anew: only
#: the one fetched at its start (:func:`prefetch`) is waited for, and only while the rest of the note still fits.
ANSWER_BY: contextvars.ContextVar[float | None] = contextvars.ContextVar("hook_server_answer_by", default=None)
#: The prompt's vectors asked of the backend when the answer started: ``{"texts": [...], "future": Future}``.
_PREFETCH: contextvars.ContextVar[dict | None] = contextvars.ContextVar("hook_server_prefetch", default=None)
#: What the rest of the note needs once its vector is in (the KNN, the page notes): a vector later than the budget less
#: this is not waited for. Measured live 2026-12-06: a wait down to a 30 ms margin, while the backend was at 80% CPU,
#: timed out nearly every note.
EMBED_RESERVE_S = 0.12
#: A vector asked outside an answer (the open questions' own, in the background).
BACKGROUND_EMBED_S = 30.0
PARENT_CHECK_S = 2.0
#: How long a busy thread keeps the interpreter once another asks for it (Python's own default is 5 ms). A note gives it
#: up around every database call, dozens of times, and beside one busy thread waited the 5 ms each time.
SWITCH_S = 0.0005
#: The machine pages an idle process out (the owner's swap was 13.9 of 14.3 GB): the first note after a pause then
#: paid ~350 MB of page-ins and timed out. A light note every this many seconds keeps what a note reads resident.
KEEP_WARM_S = 20.0
#: A stale index is caught up once no answer is being built and none was for this long. Groups of agents are written to
#: at once (4 to 10 sessions within a second, 40 of the 60 notes lost on 2026-12-24), and the catch-up the first answer
#: started then ran beside the rest of the group.
QUIET_S = 0.5
#: Messages that never pause still get a current index: a catch-up waits no longer than this.
CATCH_UP_WITHIN_S = 10.0


def _post_embed(model: str, texts: list[str], is_query: bool, timeout: float) -> list | None:
    import urllib.request

    from api.services import auth, runtime_layout

    vectors: list = []
    for start in range(0, len(texts), 64):
        body = json.dumps({"model": model, "texts": texts[start:start + 64], "is_query": bool(is_query)})
        req = urllib.request.Request(
            f"{runtime_layout.local_backend_url()}/capture/hook-embed", data=body.encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {auth.get_token()}"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:  # noqa: S310 — this machine's own backend, loopback
            got = json.loads(resp.read().decode("utf-8")).get("vectors")
        if not got:
            return None
        vectors.extend(got)
    return vectors


def prompt_texts(prompt: str) -> list[str]:
    """The texts a prompt's note embeds, as its callers cut them: the page and claim re-rank's window
    (``hook_recall.SEMANTIC_CHARS``) and the questions' (``question_meaning.MESSAGE_CHARS``)."""
    from api.services import hook_recall, question_meaning

    texts = [hook_recall.prompt_window(prompt)[:hook_recall.SEMANTIC_CHARS],
             " ".join(str(prompt or "").split())[:question_meaning.MESSAGE_CHARS]]
    return [t for t in dict.fromkeys(texts) if t]


def prefetch(memory_root: Path, prompt: str, answer_by: float, pool) -> dict | None:
    """Ask the backend for the prompt's vectors at once, beside the word work, so its answer has the whole budget less
    :data:`EMBED_RESERVE_S`. ``None`` when there is nothing to ask (no bank, no local model recorded, an empty prompt)."""
    from api.services import hook_recall

    texts = prompt_texts(prompt)
    if not texts or not hook_recall.typed(prompt) or not hook_recall.prompt_terms(prompt)[1]:
        return None   # no word to find (`no_terms`) or nobody typed it (`not_typed`): no note, so no vector is wanted

    def fetch():
        from api.services import bank_registry, hook_recall, providers

        target = bank_registry.capture_bank(Path(memory_root))
        if target is None:
            return None
        model = (hook_recall._recorded_model(target.path) or "").strip()
        if not model or providers.warm_local_embed_fn(model) is None:
            return None
        timeout = answer_by - time.monotonic() - EMBED_RESERVE_S
        if timeout <= 0.005:
            return None
        return model, _post_embed(model, texts, True, timeout)

    return {"texts": texts, "future": pool.submit(fetch)}


def _backend_embedder(model: str):
    """An embed function backed by the backend's model (``/capture/hook-embed``). Inside an answer it serves only the
    vectors fetched when the answer started, waiting no later than the budget less :data:`EMBED_RESERVE_S`; anything
    else there raises at once. Outside an answer (the questions' vectors, in the background) it asks the backend.
    Every caller catches and keeps its word order."""
    import numpy as np

    def embed(texts, *, is_query: bool = False):
        items = [str(t) for t in texts]
        by = ANSWER_BY.get()
        if by is None:
            got = _post_embed(model, items, is_query, BACKGROUND_EMBED_S)
            if not got:
                raise RuntimeError("the backend holds no search model")
            return np.asarray(got, dtype=np.float32)
        held = _PREFETCH.get()
        if not is_query or held is None or not all(t in held["texts"] for t in items):
            raise TimeoutError("no vector fetched for this inside the answer")
        wait = by - time.monotonic() - EMBED_RESERVE_S
        if wait <= 0:
            raise TimeoutError("no time left for a vector")
        result = held["future"].result(timeout=wait)
        if not result or result[0] != model or not result[1]:
            raise RuntimeError("no vector from the backend")
        return np.asarray([result[1][held["texts"].index(t)] for t in items], dtype=np.float32)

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
        from api.services import bank_registry, hook_recall, question_meaning, search_index, sensitive_hold

        target = bank_registry.capture_bank(Path(memory_root))
        if target is None:
            return
        # G274: a session's start first (its primers, the session list, the reading counts). Its modules were first read
        # in by the first start after every update, and behind the index walk below a start in the first two minutes
        # after a restart waited for them: 14 of 37 late starts (brief start_latency, 2026-12-15).
        hook_recall.keep_start_ready(Path(memory_root), target.path)
        search_index.ensure_fresh(target.path, wait=True)
        search_index.warm_reads(target.path)
        sensitive_hold.warm_for_agent(target.path)     # a note waits for this check, so it is ready before the first
        with search_index.serving_as_is():
            hook_recall.prompt_context(target.path, "warm up the recall process", deadline=None)
        question_meaning.warm(target.path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"hook server: warm-up skipped ({type(exc).__name__})")


def keep_warm(memory_root: Path) -> None:
    """A light note on a fixed message, read-only, with no vector asked and no bank walk started: it touches what a
    real note reads so the machine does not page it out between messages. Never raises."""
    try:
        from api.services import bank_registry, hook_recall, search_index

        target = bank_registry.capture_bank(Path(memory_root))
        if target is None:
            return
        token = ANSWER_BY.set(time.monotonic())   # no time for a vector: the word order only
        try:
            with search_index.deferring_catch_up(), search_index.serving_as_is():
                hook_recall.prompt_context(target.path, "keep the recall process warm", deadline=None)
                hook_recall.keep_start_ready(Path(memory_root), target.path)
        finally:
            ANSWER_BY.reset(token)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"hook server: keep-warm skipped ({type(exc).__name__})")


class CatchUp:
    """The catch-up of a stale index, held until the answers are out (:data:`QUIET_S`). Event loop only."""

    def __init__(self) -> None:
        self.answering = 0
        self._banks: list = []
        self._since = 0.0
        self._timer: asyncio.TimerHandle | None = None

    def later(self, banks) -> None:
        """``capture.hook_context_answer`` names the banks its note found stale, once its answer is built."""
        if banks and not self._banks:
            self._since = time.monotonic()
        self._banks.extend(banks)
        self._again()

    def _again(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = asyncio.get_running_loop().call_later(QUIET_S, self._run) if self._banks else None

    def _run(self) -> None:
        from api.services import search_index

        self._timer = None
        if self.answering and time.monotonic() - self._since < CATCH_UP_WITHIN_S:
            self._again()
            return
        banks, self._banks = self._banks, []
        search_index.catch_up(banks)


def every_thread_for_the_person() -> None:
    """In this process only: every thread runs as work a person waits on (``osproc.for_the_person``). On a Mac with 40
    builds running, a note's 60-100 ms of work got an ordinary thread's turn and took 0.3-1.5 s. The background threads
    too: one of them holding the interpreter while the system runs a build in its place holds every note up. The
    process's whole day is about 3% of one core."""
    run = threading.Thread.run

    def raised(self) -> None:
        osproc.for_the_person()
        run(self)

    osproc.for_the_person()
    threading.Thread.run = raised


async def _keep_warm_loop(memory_root: Path, last_answer: list) -> None:
    while True:
        await asyncio.sleep(KEEP_WARM_S)
        if time.monotonic() - last_answer[0] >= KEEP_WARM_S:
            await asyncio.to_thread(keep_warm, memory_root)


async def _watch_parent(parent: int) -> None:
    """Exit once the backend that started this process is gone: it no longer runs, or (when it is this process's own
    parent, as when the backend starts it) this process was handed to another parent."""
    adopted = os.getppid() == parent
    while True:
        await asyncio.sleep(PARENT_CHECK_S)
        gone = not osproc.alive(parent) or (adopted and os.getppid() != parent)
        if gone:
            logger.warning("hook server: the backend that started it is gone; exiting")
            os._exit(0)


def create_app(parent: int | None = None) -> FastAPI:
    from api.config import get_settings
    from api.routers import capture
    from api.services import auth, hook_recall

    from concurrent.futures import ThreadPoolExecutor

    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cicada-hook-embed")
    last_answer = [0.0]
    catch_up = CatchUp()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        install_backend_embedder()
        loop = asyncio.get_running_loop()
        tasks = [loop.create_task(_watch_parent(parent))] if parent else []
        loop.create_task(asyncio.to_thread(warm_up, get_settings().memory_root))
        tasks.append(loop.create_task(_keep_warm_loop(get_settings().memory_root, last_answer)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            pool.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/capture/hook-context")
    async def hook_context(req: capture.HookContextRequest, authorization: str | None = Header(None)):
        if auth.auth_enabled() and not hmac.compare_digest(auth.credential(authorization), auth.get_token()):
            raise HTTPException(status_code=401, detail="The backend's own token only.")
        budget = hook_recall.PRIMER_BUDGET_S if req.event == "session_start" else hook_recall.PROMPT_BUDGET_S
        answer_by = time.monotonic() + budget
        last_answer[0] = time.monotonic()
        token = ANSWER_BY.set(answer_by)
        held = None
        if req.event == "user_prompt_submit" and req.prompt:
            try:
                held = prefetch(get_settings().memory_root, req.prompt, answer_by, pool)
            except Exception as exc:  # noqa: BLE001 — the word order stands
                logger.debug(f"hook server: prefetch skipped ({type(exc).__name__})")
        held_token = _PREFETCH.set(held)
        catch_up.answering += 1
        try:
            return await capture.hook_context_answer(req, get_settings().memory_root, catch_up_later=catch_up.later)
        finally:
            catch_up.answering -= 1
            _PREFETCH.reset(held_token)
            ANSWER_BY.reset(token)
            last_answer[0] = time.monotonic()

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

    sys.setswitchinterval(SWITCH_S)
    every_thread_for_the_person()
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
