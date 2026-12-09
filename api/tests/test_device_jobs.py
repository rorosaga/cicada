"""G252 slice 3: jobs agents may run on a computer — its own switch, caps, the sandbox, the registry proxy, the trace.

The sandbox runs for real only where this computer has one (sandbox-exec on a Mac; bwrap on Linux): those tests skip
elsewhere. Placeholder names only; no real repository, no network except the proxy's refusals (answered locally).
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from api.services import auth, device_jobs, github_access, github_clones, mcp_tools
from api.services.connectors import github, tier2
from api.services.device_jobs import proxy as proxy_mod
from api.services.device_jobs import sandbox, test_kind
from api.tests._modes import has_mode

#: A real run needs this computer's own sandbox: sandbox-exec on a Mac, bwrap on Linux (skipped where there is none).
REAL_SANDBOX = sandbox.system() in ("Darwin", "Linux") and sandbox.available()[0]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    for name in github.SECRET_NAMES:
        monkeypatch.delenv(name, raising=False)
    device_jobs._JOBS.clear()
    yield tmp_path
    for job in device_jobs.running():
        device_jobs.cancel(job.id, "test over")
    device_jobs._JOBS.clear()
    for name in github.SECRET_NAMES:
        os.environ.pop(name, None)


def _repo(path: Path, makefile: str, files: dict[str, str] | None = None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "Makefile").write_text(makefile)
    for name, text in (files or {}).items():
        (path / name).write_text(text)
        os.chmod(path / name, 0o755)
    return path


def _run(source: Path, repo="bob-example/alpha-project", script=None) -> device_jobs.Job:
    job = device_jobs.launch("test", repo, {"harness": "claude-code"},
                             lambda j: test_kind.run(j, repo=repo, source=source, script=script))
    assert job.finished.wait(300)
    return job


# --- the switch and the caps --------------------------------------------------------------------------------------


def test_off_by_default_and_refused_in_words(home):
    assert device_jobs.allowed("test") is False
    with pytest.raises(device_jobs.Refused) as err:
        device_jobs.admit("test")
    assert err.value.outcome == "switched_off" and "cicada jobs on test" in err.value.words
    device_jobs.set_allowed("test", True)
    device_jobs.admit("test")
    settings = device_jobs.home() / "sync" / device_jobs.SETTINGS_FILE
    assert has_mode(settings, 0o600)


def test_the_switch_is_this_computers_own_token_only():
    assert auth._master_only("/sync/jobs-allowed", "PUT")


def test_the_caps_refuse_past_the_limit(home, monkeypatch):
    device_jobs.set_allowed("test", True)
    monkeypatch.setitem(device_jobs.KINDS, "test", device_jobs.Kind("test", "run tests", 1, 60, 600))
    job = device_jobs.launch("test", "o/r", {}, lambda j: {"state": "passed"})
    job.finished.wait(5)
    with pytest.raises(device_jobs.Refused) as err:
        device_jobs.admit("test")
    assert err.value.outcome == "cap_jobs"
    assert device_jobs.status()["test"]["jobsToday"] == 1


def test_the_trace_has_no_content_and_is_private(home):
    device_jobs.set_allowed("test", True)
    job = device_jobs.launch("test", "o/r", {"harness": "codex", "session": "s-1"},
                             lambda j: {"state": "passed", "tail": "SECRET OUTPUT", "output_bytes": 13})
    job.finished.wait(5)
    raw = device_jobs.trace_path().read_text()
    assert "SECRET OUTPUT" not in raw
    ops = [json.loads(line)["op"] for line in raw.splitlines()]
    assert ops == ["switch", "start", "end"]
    assert has_mode(device_jobs.trace_path(), 0o600)


# --- the sandbox's shape ------------------------------------------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="a Mac sandbox-exec profile: its paths are a Mac's, never built on Windows")
def test_the_mac_profile_denies_the_never_list_after_every_allow(home):
    layout = sandbox.Layout.make(device_jobs.jobs_root() / "j1", device_jobs.jobs_root() / "cache" / "x")
    text = sandbox.mac_profile(layout, denied_ports=(8000, 8765))
    lines = text.splitlines()
    ssh = next(i for i, ln in enumerate(lines) if "deny file-read* file-write*" in ln and "/.ssh\"" in ln)
    first_toolchain_allow = next(i for i, ln in enumerate(lines) if ln.startswith("(allow file-read* (subpath"))
    assert ssh > first_toolchain_allow
    assert "(deny network-outbound)" in lines and '(deny network-outbound (remote ip "localhost:8000"))' in lines
    assert not any("local ip" in ln for ln in lines)          # an outbound socket's own end would let all out


def test_the_linux_command_has_its_own_namespaces_and_no_inherited_environment(home, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-placeholder")
    layout = sandbox.Layout.make(device_jobs.jobs_root() / "j2", device_jobs.jobs_root() / "cache" / "y")
    env = sandbox.base_env(layout)
    argv = sandbox.linux_argv(layout, ["/bin/sh", "-c", "true"], env, socket_dir=None)
    for flag in ("--unshare-all", "--clearenv", "--die-with-parent", "--new-session"):
        assert flag in argv
    assert argv[argv.index("--ro-bind") + 1:argv.index("--ro-bind") + 3] == ["/", "/"]
    pairs = list(zip(argv, argv[1:]))
    home_mask = pairs.index(("--tmpfs", str(sandbox.person_home())))
    assert home_mask < pairs.index(("--bind", str(layout.work)))       # the job's copy is bound in after the mask
    assert "sk-placeholder" not in " ".join(argv)


def test_no_sandbox_means_nothing_runs(home, monkeypatch, tmp_path):
    device_jobs.set_allowed("test", True)
    monkeypatch.setattr(sandbox, "available", lambda: (False, "bubblewrap (bwrap) is not installed"))
    job = _run(_repo(tmp_path / "src", "test:\n\ttrue\n"))
    assert job.state == "refused" and job.result["outcome"] == "no_sandbox"


# --- the proxy ----------------------------------------------------------------------------------------------------


def _connect(port: int, target: str) -> bytes:
    with socket.create_connection(("127.0.0.1", port), 5) as s:
        s.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode())
        return s.recv(200)


def test_the_proxy_reaches_registries_only(home):
    seen = []
    proxy = proxy_mod.Proxy(lambda *a: seen.append(a)).start()
    try:
        assert _connect(proxy.port, "github.com:443").startswith(b"HTTP/1.1 403")
        assert _connect(proxy.port, "pypi.org:80").startswith(b"HTTP/1.1 403")
        with socket.create_connection(("127.0.0.1", proxy.port), 5) as s:
            s.sendall(b"GET http://pypi.org/ HTTP/1.1\r\n\r\n")
            assert s.recv(100).startswith(b"HTTP/1.1 405")
    finally:
        proxy.stop()
    assert [(op, host, outcome) for op, host, _n, outcome, _r in seen] == [
        ("connect", "github.com", "refused"), ("connect", "pypi.org", "refused"), ("connect", "http://pypi.org/",
                                                                                    "refused")]


def test_the_proxy_tunnels_to_the_address_it_checked(home, monkeypatch):
    echo = socket.socket()
    echo.bind(("127.0.0.1", 0))
    echo.listen()
    port = echo.getsockname()[1]

    def serve():
        conn, _ = echo.accept()
        conn.sendall(conn.recv(100))
        conn.close()

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(proxy_mod, "PORT", port)
    monkeypatch.setattr(proxy_mod, "_public", lambda host: "127.0.0.1")
    seen = []
    proxy = proxy_mod.Proxy(lambda *a: seen.append(a)).start()
    try:
        with socket.create_connection(("127.0.0.1", proxy.port), 5) as s:
            s.sendall(f"CONNECT pypi.org:{port} HTTP/1.1\r\n\r\n".encode())
            assert s.recv(100).startswith(b"HTTP/1.1 200")
            s.sendall(b"ping")
            assert s.recv(10) == b"ping"
    finally:
        proxy.stop()
        echo.close()
    assert seen and seen[0][:2] == ("connect", "pypi.org") and seen[0][3] == "allowed"


def test_a_private_address_is_never_a_registry(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.0.0.5", 443))])
    assert proxy_mod._public("pypi.org") is None


# --- what runs and what comes back --------------------------------------------------------------------------------


def test_only_the_repositorys_own_commands_are_offered(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"test": "echo \"Error: no test specified\""}}))
    (tmp_path / "Makefile").write_text("build:\n\ttrue\ntest: build\n\ttrue\n")
    assert [c.key for c in test_kind.detect(tmp_path)] == ["pytest", "make"]


def test_failing_names_and_a_scrubbed_tail():
    out = ("FAILED tests/test_a.py::test_one - assert 1\n--- FAIL: TestThing (0.00s)\ntest parse::bad ... FAILED\n"
           "token=ghp_0123456789abcdefghijklmnopqrstuvwxyzAB\n")
    assert test_kind.failing_tests(out) == ["tests/test_a.py::test_one", "TestThing", "parse::bad"]
    assert "ghp_0123456789abcdefghijklmnopqrstuvwxyzAB" not in test_kind.tail(out)


# --- the real sandbox (sandbox-exec on a Mac, bwrap on Linux) ---------------------------------------------------

PROBE = r"""#!/bin/sh
fail=0
for f in "$PERSON/.ssh/canary" "$PERSON/Documents/canary" "$SEEN_HOME/canary" /etc/shadow; do
  cat "$f" >/dev/null 2>&1 && { echo "LEAK $f"; fail=1; }
done
if [ "$(uname)" = Linux ]; then
  ls /home/*/.ssh >/dev/null 2>&1 && { echo "LEAK other homes"; fail=1; }
else
  ls /Users/Shared >/dev/null 2>&1 && { echo "LEAK other homes"; fail=1; }
  ls /Volumes >/dev/null 2>&1 && { echo "LEAK volumes"; fail=1; }
fi
touch "/tmp/$TMP_PROBE" 2>/dev/null
python3 -c "import socket; socket.create_connection(('1.1.1.1', 443), 3)" 2>/dev/null && { echo "LEAK internet"; fail=1; }
env | grep -E "TOKEN|API_KEY|CICADA_" && { echo "LEAK env"; fail=1; }
echo "edited" > in-copy.txt || { echo "cannot write own copy"; fail=1; }
exit $fail
"""


@pytest.mark.skipif(not REAL_SANDBOX, reason="needs this computer's sandbox (sandbox-exec or bwrap)")
def test_a_real_job_sees_nothing_of_the_person_and_changes_only_its_copy(home, tmp_path, monkeypatch):
    import uuid

    device_jobs.set_allowed("test", True)
    monkeypatch.setenv("GITHUB_TOKEN_PROBE", "placeholder")
    person = sandbox.person_home()
    for canary in (person / ".ssh" / "canary", person / "Documents" / "canary", device_jobs.home() / "canary"):
        canary.parent.mkdir(parents=True, exist_ok=True)
        canary.write_text("secret")
    tmp_probe = f"cicada-job-probe-{uuid.uuid4().hex[:8]}"
    src = _repo(tmp_path / "src", f"test:\n\tPERSON={person} SEEN_HOME={device_jobs.home()} TMP_PROBE={tmp_probe} "
                f"./probe.sh\n", {"probe.sh": PROBE})
    job = _run(src)
    assert job.result["state"] == "passed", job.result["tail"]
    assert not Path("/tmp", tmp_probe).exists()                  # nothing written to this computer's /tmp
    assert not (src / "in-copy.txt").exists()                    # the clone is never changed
    assert not (device_jobs.jobs_root() / job.id).exists()      # the copy is gone


@pytest.mark.skipif(not REAL_SANDBOX, reason="needs this computer's sandbox (sandbox-exec or bwrap)")
def test_failing_tests_are_named_and_turning_off_stops_a_running_job(home, tmp_path):
    device_jobs.set_allowed("test", True)
    failing = _run(_repo(tmp_path / "a", "test:\n\t@echo 'FAILED tests/test_x.py::test_y - boom'; exit 1\n"))
    assert failing.result["state"] == "failed" and failing.result["failed"] == ["tests/test_x.py::test_y"]
    slow = device_jobs.launch("test", "o/slow", {}, lambda j: test_kind.run(
        j, repo="o/slow", source=_repo(tmp_path / "b", "test:\n\tsleep 60\n")))
    deadline = time.time() + 10
    while slow.pgid is None and time.time() < deadline:
        time.sleep(0.1)
    started = time.time()
    device_jobs.set_allowed("test", False)
    assert slow.finished.wait(15) and time.time() - started < 10
    assert slow.result["state"] == "killed" and "turned off" in slow.result["why"]


# --- the tool -----------------------------------------------------------------------------------------------------


def test_the_tool_refuses_in_words_when_this_computer_does_not_allow_it(home):
    ctx = mcp_tools.ToolContext(memory_path=lambda: home / "bank", session_id="s-9", harness="claude-code")
    reply = mcp_tools.github(ctx, "test", "bob-example/alpha-project")
    assert reply.code == "refused" and "cicada jobs on test" in reply
    assert github_access.read_log()[0]["outcome"] == "switched_off"
    assert not github_clones.root().exists()                     # nothing cloned for a refused run


@pytest.mark.skipif(not REAL_SANDBOX, reason="needs this computer's sandbox (sandbox-exec or bwrap)")
def test_the_tool_runs_the_clones_tests_and_reports(home, tmp_path, monkeypatch):
    device_jobs.set_allowed("test", True)
    origin = tmp_path / "github" / "bob-example" / "alpha-project"
    _repo(origin, "test:\n\t@echo all good\n")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}
    for args in (["init", "-q", "-b", "main"], ["-c", "user.email=t@example.com", "-c", "user.name=t", "add", "-A"],
                 ["-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "one"]):
        subprocess.run(["git", *args], cwd=origin, check=True, env=env, capture_output=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(origin), str(origin) + ".git"], check=True, env=env)
    monkeypatch.setattr(github_clones, "CLONE_BASE", f"file://{tmp_path / 'github'}/")
    monkeypatch.setattr(github_clones, "PROTOCOLS", "file")

    async def record(method, url, *, headers, params=None, json=None):
        return tier2.Response(200, {"size": 1}, {})

    monkeypatch.setattr(github, "TRANSPORT", record)
    ctx = mcp_tools.ToolContext(memory_path=lambda: home / "bank", session_id="s-9", harness="claude-code")
    reply = mcp_tools.github(ctx, "test", "bob-example/alpha-project")
    assert "passed: exit 0" in reply and "all good" in reply
    assert [r["op"] for r in github_access.read_log()] == ["test", "clone"] or \
        github_access.read_log()[0]["op"] == "test"
