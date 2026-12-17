"""Big responses are encoded, and the Sleep page's commits classified, off the event loop (loop_rest, 2026-12-07).

`off_loop` hands FastAPI's own `serialize_response` to a thread when the value is big, so a response's bytes, headers
and ETag must be exactly what they were; a small value stays on the loop. The remote gzip compresses a big body in a
thread too. `commit_changes.classify_commit` (the Sleep page's counts) parses and classifies in worker threads.
"""
from __future__ import annotations

import asyncio
import gzip
import sys
import threading

import fastapi.routing
import httpx
import pytest
from fastapi import FastAPI, Response
from pydantic import BaseModel, Field, field_serializer

from api.services import off_loop, response_compression


class Row(BaseModel):
    id: str
    label_text: str = Field(alias="labelText")
    tags: list[str]
    extra: dict[str, int]
    note: str | None = None

    model_config = {"populate_by_name": True}


#: The thread that encoded each `Seen` row.
SEEN: set[int] = set()


class Seen(BaseModel):
    id: str

    @field_serializer("id")
    def _who(self, value: str) -> str:
        SEEN.add(threading.get_ident())
        return value


def _rows(n: int) -> list[Row]:
    return [Row(id=f"alpha-{i:05d}", labelText=f"Alpha {i} — ünïcode", tags=["x", "y"], extra={"a": i},
                note=None if i % 2 else "n") for i in range(n)]


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/rows", response_model=list[Row])
    async def rows(response: Response, n: int = 3000):
        response.headers["ETag"] = '"tag-1"'
        return _rows(n)

    @app.get("/plain")
    async def plain(n: int = 3000):
        return {"items": [{"id": i, "name": f"bob-example {i}"} for i in range(n)]}

    @app.get("/seen", response_model=list[Seen])
    async def seen(n: int = 3000):
        return [Seen(id=str(i)) for i in range(n)]

    @app.get("/sync-def", response_model=list[Row])
    def sync_def(n: int = 3000):
        return _rows(n)

    return app


async def _get(app, path: str, *, loop_ident: list | None = None, headers=None, client=("127.0.0.1", 1)):
    if loop_ident is not None:
        loop_ident.append(threading.get_ident())
    transport = httpx.ASGITransport(app=app, client=client)
    async with httpx.AsyncClient(transport=transport, base_url="http://cicada.test") as c:
        return await c.get(path, headers=headers or {})


@pytest.fixture
def original():
    """FastAPI's serialize_response as it ships, for the bytes it makes."""
    off_loop.install()
    real = fastapi.routing.serialize_response
    assert hasattr(real, "original"), "the backend installs off_loop at import (api.main)"
    return real.original


def _expected(app, original, path: str) -> bytes:
    fastapi.routing.serialize_response, held = original, fastapi.routing.serialize_response
    try:
        return asyncio.run(_get(app, path)).content
    finally:
        fastapi.routing.serialize_response = held


@pytest.mark.parametrize("path", ["/rows", "/rows?n=3", "/plain", "/plain?n=2", "/sync-def", "/sync-def?n=2"])
def test_a_response_is_the_same_bytes_and_headers_as_fastapi_makes(original, path):
    app = _app()
    want = _expected(app, original, path)
    got = asyncio.run(_get(app, path))
    assert got.status_code == 200
    assert got.content == want
    if path.startswith("/rows"):
        assert got.headers["etag"] == '"tag-1"', "a header the route set on its Response still reaches the client"
        assert got.headers["content-length"] == str(len(want))


def test_a_big_value_is_encoded_in_a_thread_and_a_small_one_on_the_loop(original):
    app = _app()
    loop: list[int] = []
    SEEN.clear()
    asyncio.run(_get(app, "/seen?n=3000", loop_ident=loop))
    assert SEEN and loop[0] not in SEEN, "a big value is encoded off the loop"
    SEEN.clear()
    asyncio.run(_get(app, "/seen?n=3", loop_ident=loop))
    assert SEEN == {loop[1]}, "a small value costs less than a hop to a thread"


def test_a_response_that_fails_validation_still_fails_the_same_way(original):
    app = FastAPI()

    @app.get("/bad", response_model=list[Row])
    async def bad():
        return [{"id": str(i)} for i in range(off_loop.BIG_NODES + 10)]

    with pytest.raises(fastapi.exceptions.ResponseValidationError):
        asyncio.run(_get(app, "/bad"))


def test_is_big_counts_down_lists_dicts_and_models_and_stops_early():
    assert not off_loop.is_big(None)
    assert not off_loop.is_big({"a": [1, 2, 3]})
    assert not off_loop.is_big(_rows(20))
    assert off_loop.is_big(list(range(off_loop.BIG_NODES + 1)))
    assert off_loop.is_big({"items": _rows(200)})
    assert off_loop.is_big(Row(id="x", labelText="y", tags=["t"] * (off_loop.BIG_NODES + 1), extra={}))


def test_a_coroutine_that_awaits_cannot_be_finished_in_a_thread_and_says_so():
    """A FastAPI whose encoding awaits something falls back to encoding on the loop, as it ships (`install`)."""
    async def plain():
        return b"[]"

    async def awaiting():
        await asyncio.sleep(0)
        return b"[]"

    assert off_loop._finish(plain()) == b"[]"
    with pytest.raises(off_loop._Suspended):
        off_loop._finish(awaiting())


def test_the_remote_gzip_of_a_big_body_is_made_in_a_thread_and_reads_back_the_same(monkeypatch):
    app = _app()
    app.add_middleware(response_compression.RemoteGZipMiddleware)
    plain = asyncio.run(_get(app, "/rows")).content
    assert len(plain) >= off_loop.BIG_BODY_BYTES
    where: list[int] = []
    real = response_compression.GZipResponder.apply_compression

    def spy(self, body, *, more_body):
        where.append(threading.get_ident())
        return real(self, body, more_body=more_body)

    monkeypatch.setattr(response_compression.GZipResponder, "apply_compression", spy)
    loop: list[int] = []
    r = asyncio.run(_get(app, "/rows", loop_ident=loop, client=("100.64.0.7", 52000),
                         headers={"Accept-Encoding": "gzip"}))
    assert r.headers["content-encoding"] == "gzip" and r.headers["etag"] == '"tag-1"'
    assert r.content == plain   # httpx decodes it
    assert where and loop[0] not in where


def test_the_backend_hands_the_interpreter_lock_over_every_millisecond(monkeypatch):
    monkeypatch.setattr(sys, "getswitchinterval", lambda: 0.005)
    set_to = []
    monkeypatch.setattr(sys, "setswitchinterval", set_to.append)
    off_loop.share_the_lock()
    assert set_to == [off_loop.SWITCH_INTERVAL_S] and off_loop.SWITCH_INTERVAL_S <= 0.001


def test_the_backend_installs_off_loop_encoding():
    import api.main  # noqa: F401

    assert hasattr(fastapi.routing.serialize_response, "original")


def test_raw_gzip_body_is_a_valid_stream(monkeypatch):
    """The precomputed body is Starlette's own: one gzip member, nothing appended twice."""
    app = _app()
    app.add_middleware(response_compression.RemoteGZipMiddleware)

    async def raw():
        transport = httpx.ASGITransport(app=app, client=("100.64.0.7", 52000))
        async with httpx.AsyncClient(transport=transport, base_url="http://cicada.test") as c:
            async with c.stream("GET", "/rows", headers={"Accept-Encoding": "gzip"}) as r:
                return b"".join([chunk async for chunk in r.aiter_raw()]), r.headers

    body, headers = asyncio.run(raw())
    assert int(headers["content-length"]) == len(body)
    assert gzip.decompress(body) == asyncio.run(_get(_app(), "/rows")).content


def _git(repo, *args):
    import subprocess

    import os

    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com"}
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env)


def test_classifying_a_commit_parses_and_reads_nothing_on_the_loop(tmp_path, monkeypatch):
    """A Sleep page over commits nobody had classified held a restarted backend's loop for 18 s (2026-12-07)."""
    import builtins
    import subprocess

    from api.services import commit_changes, page_change

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    repo = tmp_path / "bank"
    (repo / "entities").mkdir(parents=True)
    page = repo / "entities" / "alpha-project.md"
    page.write_text("---\nid: alpha-project\ntype: project\nstatus: active\n---\n# Alpha\n\nOne line.\n")
    other = repo / "entities" / "bob-example.md"
    other.write_text("---\nid: bob-example\ntype: person\n---\n# Bob\n\nA line.\n")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "seed")
    page.write_text("---\nid: alpha-project\ntype: project\nstatus: archived\n---\n# Alpha\n\nOne line, changed.\n")
    other.write_text("---\nid: bob-example\ntype: person\nupdated: '2026-12-07'\n---\n# Bob\n\nA line.\n")
    _git(repo, "commit", "-qam", "change")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()

    on_loop: list[str] = []

    def watch(name, real):
        def wrapped(*args, **kwargs):
            try:
                asyncio.get_running_loop()
                on_loop.append(name)
            except RuntimeError:
                pass
            return real(*args, **kwargs)
        return wrapped

    for owner, name in ((page_change, "parse_patch"), (page_change, "classify"), (page_change, "fast_verdict"),
                        (builtins, "open"), (subprocess.Popen, "__init__")):
        monkeypatch.setattr(owner, name, watch(f"{name}", getattr(owner, name)))

    first = asyncio.run(commit_changes.classify_commit(repo, sha))
    again = asyncio.run(commit_changes.classify_commit(repo, sha))   # from the cache file
    assert first and first["pages"].get("alpha-project") and again["pages"] == first["pages"]
    assert on_loop == [], f"run on the event loop's thread: {sorted(set(on_loop))}"


def test_status_reads_the_last_sleep_without_counting_every_runs_pages(tmp_path, monkeypatch):
    """`/status` wants one date; the figures classified 50 entries' commits on each HEAD move (2026-12-07)."""
    from api.routers import status
    from api.services import git_service, sleep_consolidated

    repo = tmp_path / "bank"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "a.md").write_text("a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "Sleep cycle: 1 episode")
    counted = []

    async def figures(*args, **kwargs):
        counted.append(1)

    monkeypatch.setattr(sleep_consolidated, "apply_figures", figures)
    status._last_sleep_cache.clear()
    assert asyncio.run(status._last_sleep_at(repo)) is not None
    assert counted == []
    entries = asyncio.run(git_service.get_sleep_history(repo, limit=5))
    assert entries and counted == [1], "the Sleep page's history still counts them"
