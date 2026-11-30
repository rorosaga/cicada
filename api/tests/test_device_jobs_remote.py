"""G252 slice 3b: the home asks another computer of the group to run a test, and gets back only the result.

The home never pushes: the computer learns of the job in its announce answer, takes it with its own token, downloads
the code (checked by its SHA-256) and posts the result. Its own switch decides. Synthetic bank, a paired placeholder
computer in the same process; the real sandbox only on a Mac.
"""
from __future__ import annotations

import io
import os
import tarfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import device_jobs, github_access
from api.services.device_jobs import remote, sandbox

#: A real run needs this computer's own sandbox: sandbox-exec on a Mac, bwrap on Linux (skipped where there is none).
REAL_SANDBOX = sandbox.system() in ("Darwin", "Linux") and sandbox.available()[0]


@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app
    from api.routers import devices as devices_router
    from api.services import home_move

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    monkeypatch.setattr(devices_router, "_WRONG_CODES", None)
    monkeypatch.setattr(home_move, "role", lambda *a, **k: "home")
    config.get_settings.cache_clear()
    remote._REQUESTS.clear()
    remote._ALLOWS.clear()
    device_jobs._JOBS.clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, tmp_path
    for job in device_jobs.running():
        device_jobs.cancel(job.id, "test over")
    remote._REQUESTS.clear()
    remote._ALLOWS.clear()
    device_jobs._JOBS.clear()
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, kind="full", name="server-example"):
    made = client.post("/devices/pairing", json={"kind": kind}, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return paired["device"]["id"], paired["token"]


def _source(root: Path, makefile: str) -> Path:
    root.mkdir(parents=True)
    (root / "Makefile").write_text(makefile)
    return root


def _announce(client, token, jobs):
    return client.post("/sync/devices/me", json={"jobs": jobs}, headers=_auth(token)).json()


def _device_side(client, token):
    def fetch(job_id, dest):
        r = client.get(f"/sync/devices/me/jobs/{job_id}/archive", headers=_auth(token))
        if r.status_code != 200:
            return False
        dest.write_bytes(r.content)
        return True

    def post(job_id, result):
        keep = {k: v for k, v in result.items() if v is not None and k in remote.RESULT_KEYS}
        assert client.post(f"/sync/devices/me/jobs/{job_id}/result", json=keep, headers=_auth(token)).status_code == 200

    return fetch, post


def test_the_home_keeps_the_job_and_the_computer_takes_it_once(server):
    client, master, tmp = server
    device_id, token = _pair(client, master)
    other_id, other_token = _pair(client, master, name="laptop-example")
    _announce(client, token, {"test": True})
    assert remote.candidates("test") == [device_id]
    req = remote.send(device_id, "test", "bob-example/alpha-project", _source(tmp / "src", "test:\n\ttrue\n"), {})
    assert _announce(client, token, {"test": True})["jobs"] == {"waiting": 1, "cancel": []}
    assert "jobs" not in _announce(client, other_token, {"test": True})
    taken = client.post("/sync/devices/me/jobs", json={}, headers=_auth(token)).json()["jobs"]
    assert [j["id"] for j in taken] == [req.id] and taken[0]["sha256"] == req.sha256
    assert client.post("/sync/devices/me/jobs", json={}, headers=_auth(token)).json()["jobs"] == []
    # only that computer gets its code; the home's own token is not a computer of the group
    assert client.get(f"/sync/devices/me/jobs/{req.id}/archive", headers=_auth(other_token)).status_code == 404
    assert client.get(f"/sync/devices/me/jobs/{req.id}/archive", headers=_auth(master)).status_code in (400, 403)
    assert client.get(f"/sync/devices/me/jobs/{req.id}/archive", headers=_auth(token)).status_code == 200
    assert oct(req.archive.stat().st_mode & 0o777) == "0o600"


def test_the_computers_own_switch_decides(server):
    client, master, tmp = server
    device_id, token = _pair(client, master)
    req = remote.send(device_id, "test", "bob-example/alpha-project", _source(tmp / "src", "test:\n\ttrue\n"), {})
    spec = client.post("/sync/devices/me/jobs", json={}, headers=_auth(token)).json()["jobs"][0]
    assert device_jobs.allowed("test") is False                     # this process stands in for the computer
    remote.run_taken(spec, *_device_side(client, token))
    assert req.finished.is_set() and req.result["outcome"] == "switched_off"
    assert not req.archive.exists()                                  # nothing ran, nothing kept


@pytest.mark.skipif(not REAL_SANDBOX, reason="needs this computer's sandbox (sandbox-exec or bwrap)")
def test_a_computer_runs_it_in_its_own_sandbox_and_only_the_result_comes_back(server, monkeypatch):
    client, master, tmp = server
    device_id, token = _pair(client, master)
    device_jobs.set_allowed("test", True)
    src = _source(tmp / "src", "test:\n\t@echo 'FAILED tests/test_x.py::test_y - nope'; echo token=ghp_0123456789abcdefghijklmnopqrstuvwxyzAB; exit 1\n")
    req = remote.send(device_id, "test", "bob-example/alpha-project", src, {"harness": "claude-code"})
    spec = client.post("/sync/devices/me/jobs", json={}, headers=_auth(token)).json()["jobs"][0]
    remote.run_taken(spec, *_device_side(client, token))
    assert req.finished.wait(5)
    assert req.result["state"] == "failed" and req.result["failed"] == ["tests/test_x.py::test_y"]
    assert "ghp_0123456789abcdefghijklmnopqrstuvwxyzAB" not in req.result["tail"]
    ops = [r["op"] for r in device_jobs.read_trace(50)][::-1]
    assert ops[:1] == ["switch"] and "send" in ops and "result" in ops and "start" in ops and "end" in ops


def _tar(entries) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_unpack_refuses_a_path_outside_and_code_that_is_not_what_was_named(tmp_path):
    import hashlib

    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(_tar([("src/ok.txt", b"x"), ("../escape.txt", b"y")]))
    sha = hashlib.sha256(bad.read_bytes()).hexdigest()
    with pytest.raises(device_jobs.Refused):
        remote.unpack(bad, tmp_path / "out", sha, bad.stat().st_size)
    assert not (tmp_path / "escape.txt").exists()
    good = tmp_path / "good.tar.gz"
    good.write_bytes(_tar([("src/ok.txt", b"x")]))
    with pytest.raises(device_jobs.Refused) as err:
        remote.unpack(good, tmp_path / "out2", "0" * 64, good.stat().st_size)
    assert "not the code the home sent" in err.value.words
    src = remote.unpack(good, tmp_path / "out3", hashlib.sha256(good.read_bytes()).hexdigest(), good.stat().st_size)
    assert (src / "ok.txt").read_text() == "x"


def test_a_cancel_from_the_home_reaches_the_computer(server):
    client, master, tmp = server
    device_id, token = _pair(client, master)
    req = remote.send(device_id, "test", "o/r", _source(tmp / "src", "test:\n\ttrue\n"), {})
    client.post("/sync/devices/me/jobs", json={}, headers=_auth(token))
    assert remote.cancel(req.id)
    assert _announce(client, token, {"test": True})["jobs"]["cancel"] == [req.id]
    killed = []
    remote.REMOTE_LOCAL[req.id] = "local-1"
    orig = device_jobs.cancel
    try:
        device_jobs.cancel = lambda jid, why: killed.append((jid, why)) or True
        remote.cancel_from_home([req.id])
    finally:
        device_jobs.cancel = orig
        remote.REMOTE_LOCAL.clear()
    assert killed == [("local-1", "cancelled by the home")]


def test_the_tool_asks_the_computer_that_allows_it(server, monkeypatch):
    client, master, tmp = server
    device_id, token = _pair(client, master)
    _announce(client, token, {"test": True})
    from api.services import github_clones

    monkeypatch.setattr(github_clones, "exists", lambda repo: True)
    monkeypatch.setattr(github_clones, "folder", lambda repo: _source(tmp / "clone", "test:\n\ttrue\n"))
    monkeypatch.setattr(github_access, "TEST_WAIT_S", 0.2)
    reply = asyncio_run(github_access.read(tmp / "bank", "test", repo="bob-example/alpha-project", harness="codex"))
    assert f"still running on {device_id}" in reply.head
    req = remote.latest("test", "bob-example/alpha-project")
    assert req is not None and req.device == device_id and req.requester["harness"] == "codex"


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)


def test_a_request_nobody_took_lapses(server):
    client, master, tmp = server
    device_id, _token = _pair(client, master)
    req = remote.send(device_id, "test", "o/r", _source(tmp / "src", "test:\n\ttrue\n"), {})
    remote.lapse(now=time.time() + remote.LAPSE_S + 1)
    assert req.finished.is_set() and req.result["outcome"] == "lapsed" and not req.archive.exists()
    assert os.listdir(remote.out_dir()) == []
