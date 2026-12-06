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


def test_the_recall_process_embeds_through_the_backend_within_what_is_left(monkeypatch):
    posted: list = []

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
            posted.append((req.full_url, body["model"], len(body["texts"]), body["is_query"], timeout))
            return _Resp(json.dumps({"vectors": [[1.0, 0.0]] * len(body["texts"])}).encode())

    import urllib.request

    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: _Opener())
    monkeypatch.setenv("CICADA_PORT", "8123")
    monkeypatch.setenv("CICADA_API_TOKEN", "tok-own")
    for name in ("warm_local_embed_fn", "cached_embed_fn_for_model"):
        monkeypatch.setattr(providers, name, getattr(providers, name))   # restored after the test
    hook_server.install_backend_embedder()
    assert providers.warm_local_embed_fn("text-embedding-3-small") is None   # a hosted model: never asked
    embed = providers.warm_local_embed_fn("local-model")
    assert providers.cached_embed_fn_for_model("local-model")[0] is embed
    assert embed(["q"], is_query=True).shape == (1, 2)
    assert embed([f"t{i}" for i in range(70)]).shape == (70, 2)   # two batches
    assert [p[2] for p in posted] == [1, 64, 6] and posted[0][0] == "http://127.0.0.1:8123/capture/hook-embed"
    assert posted[0][4] == hook_server.BACKGROUND_EMBED_S
    token = hook_server.ANSWER_BY.set(time.monotonic() + 0.2)
    try:
        embed(["q"], is_query=True)
        assert 0.1 < posted[-1][4] < 0.2
        hook_server.ANSWER_BY.set(time.monotonic() + 0.01)
        with pytest.raises(TimeoutError):
            embed(["q"], is_query=True)
    finally:
        hook_server.ANSWER_BY.reset(token)


# ── the hook: the recall process first, the backend's route when it is not there ─────────────────────────────────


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


def test_a_path_too_long_for_a_socket_runs_no_recall_process(tmp_path):
    assert hook_worker.usable(Path("/tmp/ch/sockets/hook-recall.sock"))
    assert not hook_worker.usable(Path("/" + "d" * 120) / "hook-recall.sock")
    assert not hook_worker.enabled({"CICADA_HOOK_SERVER": "off"}) and hook_worker.enabled({})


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
