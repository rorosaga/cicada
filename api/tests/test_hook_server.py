"""G149, ruling 86 (a): the recall process — the same note on its own door, the token, the catch-up after the answer,
the vectors asked of the backend, the hook's socket-first post and the process's life. Synthetic bank only
(alpha-project, bob-example); no real bank, no network beyond loopback and a unix socket in tmp."""
from __future__ import annotations

import http.server
import json
import os
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api import config, hook_server, main
from api.hooks import recall
from api.services import hook_recall, hook_worker, providers, search_index
from test_hook_recall import _index, _page, bank  # noqa: F401 — the same synthetic bank

URL = "/capture/hook-context"
REPO = Path(__file__).resolve().parents[2]


def _body(prompt="How is the Alpha Project going?", *, event="user_prompt_submit", session="s-1"):
    return {"event": event, "harness": "claude-code", "session_id": session, "cwd": "/home/example/alpha-project",
            "prompt": prompt}


@pytest.fixture(autouse=True)
def _clean():
    hook_recall.reset()
    yield
    hook_recall.reset()
    config.get_settings.cache_clear()


@pytest.fixture
def worker(bank, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    monkeypatch.setattr(hook_server, "install_backend_embedder", lambda: None)   # the suite's embedders stay as set
    monkeypatch.setattr(hook_server, "warm_up", lambda root: None)
    with TestClient(hook_server.create_app()) as client:
        yield client


def test_the_recall_process_gives_the_backends_note(worker, bank, monkeypatch):  # noqa: F811
    mine = worker.post(URL, json=_body()).json()
    hook_recall.reset()
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    theirs = TestClient(main.app).post(URL, json=_body()).json()
    for data in (mine, theirs):
        data.pop("latencyMs")
    assert mine == theirs and mine["reason"] == "injected" and mine["injected"] == ["alpha-project"]


def test_its_window_holds_like_the_backends(worker):
    assert worker.post(URL, json=_body()).json()["reason"] == "injected"
    assert worker.post(URL, json=_body("alpha project budget?")).json()["reason"] == "recently_shown"
    assert worker.post(URL, json=_body(None, event="session_start")).json()["reason"] == "primer"
    assert worker.post(URL, json=_body("alpha project")).json()["reason"] == "injected"


def test_only_the_backends_own_token(worker, monkeypatch):
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.setenv("CICADA_API_TOKEN", "tok-own")
    assert worker.post(URL, json=_body()).status_code == 401
    assert worker.post(URL, json=_body(), headers={"Authorization": "Bearer tok-other"}).status_code == 401
    assert worker.post(URL, json=_body(), headers={"Authorization": "Bearer tok-own"}).status_code == 200


def test_a_stale_index_is_caught_up_after_the_answer_not_beside_it(bank, monkeypatch):  # noqa: F811
    _index(bank)
    search_index.ensure_fresh(bank, wait=True)
    state = search_index._state(bank)
    state.checked_at = 0.0   # older than any freshness window
    spawned: list = []
    monkeypatch.setattr(search_index, "_spawn", lambda path, st: spawned.append(Path(path)))
    with search_index.deferring_catch_up() as held, search_index.serving_as_is():
        assert search_index.ensure_fresh(bank, max_age_s=30) == "stale"
    assert spawned == [] and held == [bank]
    search_index.catch_up(held + held)
    assert spawned == [bank]
    with search_index.serving_as_is():   # without the deferral, as before: the walk starts at once
        search_index.ensure_fresh(bank, max_age_s=30)
    assert spawned == [bank, bank]


# ── the vectors: asked of the backend, never loaded in the recall process ─────────────────────────────────────────


def test_hook_embed_answers_only_from_a_model_already_held(bank, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    client = TestClient(main.app)
    asked: list = []

    def warm(model_id):
        asked.append(model_id)
        if model_id != "held-model":
            return None
        return lambda texts, *, is_query=False: np.ones((len(texts), 3), dtype=np.float32) * (2 if is_query else 1)

    monkeypatch.setattr(providers, "warm_local_embed_fn", warm)
    got = client.post("/capture/hook-embed", json={"model": "held-model", "texts": ["a", "b"], "is_query": True})
    assert got.status_code == 200 and got.json()["vectors"] == [[2.0, 2.0, 2.0], [2.0, 2.0, 2.0]]
    assert client.post("/capture/hook-embed", json={"model": "other", "texts": ["a"]}).json() == {"vectors": None}
    assert asked == ["held-model", "other"]
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.setenv("CICADA_API_TOKEN", "tok-own")
    assert client.post("/capture/hook-embed", json={"model": "held-model", "texts": ["a"]},
                       headers={"Authorization": "Bearer tok-own"}).status_code == 200
    assert client.post("/capture/hook-embed", json={"model": "held-model", "texts": ["a"]},
                       headers={"Authorization": "Bearer tok-device"}).status_code in (401, 403)


def _fake_backend(monkeypatch, posted: list, delay: float = 0.0):
    class _Resp:
        def __init__(self, body):
            self._body = body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Opener:
        def open(self, req, timeout):
            body = json.loads(req.data)
            posted.append((req.full_url, body["model"], list(body["texts"]), body["is_query"], timeout))
            time.sleep(delay)
            return _Resp(json.dumps({"vectors": [[1.0, float(len(t))] for t in body["texts"]]}).encode())

    import urllib.request

    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: _Opener())
    monkeypatch.setenv("CICADA_PORT", "8123")
    monkeypatch.setenv("CICADA_API_TOKEN", "tok-own")
    for name in ("warm_local_embed_fn", "cached_embed_fn_for_model"):
        monkeypatch.setattr(providers, name, getattr(providers, name))   # restored after the test
    hook_server.install_backend_embedder()


def test_outside_an_answer_the_recall_process_asks_the_backend(monkeypatch):
    posted: list = []
    _fake_backend(monkeypatch, posted)
    assert providers.warm_local_embed_fn("text-embedding-3-small") is None   # a hosted model: never asked
    embed = providers.warm_local_embed_fn("local-model")
    assert providers.cached_embed_fn_for_model("local-model")[0] is embed
    assert embed([f"t{i}" for i in range(70)]).shape == (70, 2)   # the questions' vectors, in two batches
    assert [len(p[2]) for p in posted] == [64, 6] and posted[0][0] == "http://127.0.0.1:8123/capture/hook-embed"
    assert posted[0][4] == hook_server.BACKGROUND_EMBED_S


def test_inside_an_answer_only_the_vector_fetched_at_its_start_is_used(bank, monkeypatch):  # noqa: F811
    from concurrent.futures import ThreadPoolExecutor

    posted: list = []
    _fake_backend(monkeypatch, posted)
    monkeypatch.setattr(hook_recall, "_recorded_model", lambda path: "local-model")
    pool = ThreadPoolExecutor(max_workers=1)
    prompt = "How is the Alpha Project going?"
    by = time.monotonic() + 0.3
    held = hook_server.prefetch(bank.parent, prompt, by, pool)
    assert held is not None and held["texts"] == hook_server.prompt_texts(prompt)
    embed = providers.warm_local_embed_fn("local-model")
    a, b = hook_server.ANSWER_BY.set(by), hook_server._PREFETCH.set(held)
    try:
        got = embed([held["texts"][0]], is_query=True)
        assert got.shape == (1, 2) and got[0][1] == len(held["texts"][0])
        with pytest.raises(TimeoutError):
            embed(["something else"], is_query=True)   # never a new request inside an answer
    finally:
        hook_server.ANSWER_BY.reset(a)
        hook_server._PREFETCH.reset(b)
    assert len(posted) == 1 and posted[0][2] == held["texts"] and posted[0][3] is True
    # a hair over on Windows, whose clock can read the same instant twice (0.18000000000001 against 0.18)
    assert posted[0][4] <= 0.3 - hook_server.EMBED_RESERVE_S + 1e-9
    assert hook_server.prefetch(bank.parent, "ok go", by, pool) is None   # no word to find: no vector asked


def test_a_late_vector_is_not_waited_for_past_what_the_note_needs(bank, monkeypatch):  # noqa: F811
    from concurrent.futures import ThreadPoolExecutor

    posted: list = []
    _fake_backend(monkeypatch, posted, delay=0.5)   # the backend is busy
    monkeypatch.setattr(hook_recall, "_recorded_model", lambda path: "local-model")
    by = time.monotonic() + 0.3
    held = hook_server.prefetch(bank.parent, "How is the Alpha Project going?", by, ThreadPoolExecutor(max_workers=1))
    embed = providers.warm_local_embed_fn("local-model")
    a, b = hook_server.ANSWER_BY.set(by), hook_server._PREFETCH.set(held)
    started = time.monotonic()
    try:
        with pytest.raises(TimeoutError):
            embed([held["texts"][0]], is_query=True)
    finally:
        hook_server.ANSWER_BY.reset(a)
        hook_server._PREFETCH.reset(b)
    assert time.monotonic() - started < 0.3 - hook_server.EMBED_RESERVE_S + 0.05


def test_keep_warm_reads_without_a_vector_or_a_walk(bank, monkeypatch):  # noqa: F811
    posted: list = []
    _fake_backend(monkeypatch, posted)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setattr(hook_recall, "_recorded_model", lambda path: "local-model")
    spawned: list = []
    monkeypatch.setattr(search_index, "_spawn", lambda path, st: spawned.append(path))
    called: list = []
    real = hook_recall.prompt_context
    monkeypatch.setattr(hook_recall, "prompt_context", lambda *a, **k: called.append(a[1]) or real(*a, **k))
    hook_server.keep_warm(bank.parent)
    assert called == ["keep the recall process warm"] and posted == [] and spawned == []


# ── the hook: the recall process first, the backend's route when it is not there ─────────────────────────────────


#: The recall process listens on a unix socket, which Python lacks on Windows: there it stays off and the hook asks the
#: backend's own route (G187).
unix_only = pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="no unix socket in Python on Windows: no recall process")

if hasattr(socketserver, "UnixStreamServer"):
    class _UnixHTTP(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True


def _serve(path: Path, answer: dict, seen: list):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, self.headers["Authorization"], json.loads(body)["event"]))
            out = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    server = _UnixHTTP(str(path), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _short_dir():
    import tempfile

    return Path(tempfile.mkdtemp(prefix="ch-", dir="/tmp"))   # a pytest tmp_path can pass a socket's 104 bytes


def _hook(home: Path, monkeypatch, tcp: list):
    monkeypatch.setattr(recall, "_default_post", lambda url, body, token, timeout: (
        tcp.append((url, timeout)) or (200, json.dumps({"additionalContext": "From Cicada (tcp)", "reason": "injected",
                                                         "injected": ["alpha-project"]}))))
    stdin = __import__("io").StringIO(json.dumps({"session_id": "s-1", "hook_event_name": "UserPromptSubmit",
                                                  "prompt": "alpha?", "cwd": "/tmp"}))
    out = __import__("io").StringIO()
    env = {"CICADA_HOME": str(home), "CICADA_API_TOKEN": "tok-own", "CICADA_PORT": "8999"}
    assert recall.main(["--harness", "claude-code"], stdin=stdin, stdout=out, environ=env,
                       log_path=home / "recall.log") == 0
    return out.getvalue()


@unix_only
def test_the_hook_asks_the_recall_process_first(monkeypatch):
    home = _short_dir()
    sock = home.joinpath(*recall.SOCKET_PATH)
    sock.parent.mkdir(parents=True)
    seen, tcp = [], []
    server = _serve(sock, {"additionalContext": "From Cicada (socket)", "reason": "injected", "injected": ["a"]}, seen)
    try:
        printed = json.loads(_hook(home, monkeypatch, tcp))
    finally:
        server.shutdown()
        server.server_close()
    assert printed["hookSpecificOutput"]["additionalContext"] == "From Cicada (socket)"
    assert seen == [("/capture/hook-context", "Bearer tok-own", "user_prompt_submit")] and tcp == []


@unix_only
def test_no_socket_or_a_dead_one_falls_back_to_the_backend(monkeypatch):
    home = _short_dir()
    tcp: list = []
    assert "From Cicada (tcp)" in _hook(home, monkeypatch, tcp)   # no socket at all
    sock = home.joinpath(*recall.SOCKET_PATH)
    sock.parent.mkdir(parents=True)
    dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    dead.bind(str(sock))
    dead.close()   # the file stays, nobody listens: a process that was killed
    assert "From Cicada (tcp)" in _hook(home, monkeypatch, tcp)
    assert [u for u, _t in tcp] == ["http://127.0.0.1:8999/capture/hook-context"] * 2
    assert all(0.05 <= t <= recall.TIMEOUT_S for _u, t in tcp)


def test_a_hook_on_another_machine_never_looks_for_the_socket(monkeypatch, tmp_path):
    home = tmp_path / "h"
    monkeypatch.setattr(recall, "_local_post", lambda sock: pytest.fail("a client machine has no recall process"))
    monkeypatch.setattr(recall, "_client", lambda environ: True)
    import hook_client

    monkeypatch.setattr(hook_client, "target", lambda environ: ("https://home.example.com", "tok-device", None))
    monkeypatch.setattr(recall, "_default_post", lambda url, body, token, timeout: (200, json.dumps({"reason": "no_match"})))
    stdin = __import__("io").StringIO(json.dumps({"session_id": "s-1", "hook_event_name": "UserPromptSubmit",
                                                  "prompt": "alpha?"}))
    assert recall.main(["--harness", "claude-code"], stdin=stdin, stdout=__import__("io").StringIO(),
                       environ={"CICADA_HOME": str(home)}, log_path=home / "recall.log") == 0


# ── its life ───────────────────────────────────────────────────────────────────────────────────────────────────


@unix_only
def test_a_path_too_long_for_a_socket_runs_no_recall_process(tmp_path):
    assert hook_worker.usable(Path("/tmp/ch/sockets/hook-recall.sock"))
    assert not hook_worker.usable(Path("/" + "d" * 120) / "hook-recall.sock")
    assert not hook_worker.enabled({"CICADA_HOOK_SERVER": "off"}) and hook_worker.enabled({})


@unix_only
@pytest.mark.slow
def test_the_real_process_answers_on_its_socket_and_leaves_with_its_parent(bank):  # noqa: F811
    """The process the backend starts, for real: its socket answers a note, and it exits by itself when the process that
    started it is gone (a killed backend leaves nothing behind)."""
    home = _short_dir()
    sock = hook_worker.socket_path(home)
    sock.parent.mkdir(parents=True, mode=0o700)
    env = {**os.environ, "CICADA_HOME": str(home), "CICADA_MEMORY_PATH": str(bank), "CICADA_API_TOKEN": "tok-own",
           "CICADA_API_AUTH": "on", "CICADA_PORT": "1", "PYTHONPATH": str(REPO)}
    # A stand-in parent that lives until we end it; the recall process watches it.
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    child = subprocess.Popen([sys.executable, "-m", "api.hook_server", "--uds", str(sock), "--parent", str(parent.pid)],
                             cwd=str(REPO), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 60
        while not sock.exists() and time.monotonic() < deadline:
            time.sleep(0.2)
        assert sock.exists(), "the recall process never opened its socket"
        status, text = recall._unix_post(sock, json.dumps(_body()).encode(), "tok-own", 10.0)
        assert status == 200 and json.loads(text)["injected"] == ["alpha-project"]
        assert recall._unix_post(sock, json.dumps(_body()).encode(), "tok-other", 10.0)[0] == 401
        parent.kill()
        parent.wait()
        child.wait(timeout=hook_server.PARENT_CHECK_S * 5)
    finally:
        for proc in (parent, child):
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def test_a_capture_between_two_notes_never_costs_the_next_one_a_scan(bank, monkeypatch):  # noqa: F811
    """Each capture writes the index (a new generation). Inside a note the unread, saved and common-name reads serve
    their last answer and are renewed after it; outside a note they read the index as it is now."""
    from api.services import saved_lookup

    _index(bank)
    with search_index.Reader(bank) as reader:
        unread, saved = reader.unread_episodes(), saved_lookup._saved_no_page(reader.conn)
        common = hook_recall.common_name_words(reader, bank)
    _page(bank, "carol-example", "Carol Example", "person")
    search_index.ensure_fresh(bank, wait=True, max_age_s=0)   # the index moved on
    scans: list = []
    with search_index.Reader(bank) as reader:
        real = reader.conn

        class Counting:
            def execute(self, sql, *a):
                scans.append(sql)
                return real.execute(sql, *a)

            def __getattr__(self, name):
                return getattr(real, name)

        reader.conn = Counting()
        with search_index.deferring_catch_up() as held, search_index.serving_as_is():
            assert reader.unread_episodes() == unread
            assert saved_lookup._saved_no_page(reader.conn) == saved
            hook_recall._COMMON[str(bank)] = (0.0, common)   # past its time
            assert hook_recall.common_name_words(reader, bank) == common
        assert not [q for q in scans if q.lstrip().upper().startswith("SELECT ID, REF") or "LIKE" in q
                    or "kind = 'entity'" in q]
        assert held and all(Path(p).resolve() == bank.resolve() for p in held)
        reader.unread_episodes()   # outside a note: the index as it is now
        assert any("instr(meta" in q for q in scans)


def test_the_recall_process_hands_the_interpreter_over_quickly(tmp_path, monkeypatch):
    import uvicorn

    before, seen = sys.getswitchinterval(), []
    monkeypatch.setattr(hook_server, "create_app", lambda parent: None)
    monkeypatch.setattr(hook_server, "logger", type("L", (), {"remove": staticmethod(lambda: None),
                                                              "add": staticmethod(lambda *a, **k: None)}))
    monkeypatch.setattr(hook_server, "every_thread_for_the_person", lambda: None)   # never in the suite's process
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: seen.append(sys.getswitchinterval()))
    try:
        assert hook_server.main(["--uds", str(tmp_path / "s.sock")]) == 0
    finally:
        sys.setswitchinterval(before)
    assert seen == [pytest.approx(hook_server.SWITCH_S)] and hook_server.SWITCH_S < before
