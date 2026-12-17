"""The ``test`` kind: run a repository's own tests on a copy of Cicada's clone, sandboxed (G252 slice 3).

**What runs** is never a command an agent wrote: :func:`detect` reads the copy's own files and offers the test commands
its ecosystem defines (pytest for a Python project, ``npm test`` when ``package.json`` names a test script, ``cargo
test``, ``go test ./...``, ``make test`` when the Makefile has a ``test`` target). An agent may only pick one of those
by name. Each is a fixed script of Cicada's (dependencies, then the tests), run in one sandboxed process
(:mod:`.sandbox`) with its downloads going through the registry proxy (:mod:`.proxy`).

**On what.** A fresh copy of the clone as it is now, the agent's own edits in it included, so the clone itself is never
changed by a test; the copy is removed when the job ends. Downloads are cached per repository in
``$CICADA_HOME/jobs/cache/<owner>__<name>`` so a second run is quicker; a cache goes with its clone.

**What comes back** is the exit code, how long it took, which step failed (dependencies or tests), the names of failing
tests (at most :data:`MAX_FAILED`) and the last :data:`TAIL_CHARS` characters of the output with key-shaped text
scrubbed (``episode_scrub``). Never the whole log, never a file.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from api.services import device_jobs, osproc, private_store
from api.services.device_jobs import proxy as proxy_mod
from api.services.device_jobs import sandbox

MAX_FAILED = 50
TAIL_CHARS = 4000
KEEP_OUTPUT = 256 * 1024
FORWARD_PORT = 3128
STEP = "::cicada-step::"


@dataclass(frozen=True)
class Candidate:
    key: str
    label: str
    script: str


def _has(path: Path, *names: str) -> bool:
    return any((path / n).exists() for n in names)


def _python_tests(path: Path) -> bool:
    if _has(path, "pytest.ini", "conftest.py", "tox.ini"):
        return True
    for d in ("tests", "test"):
        if (path / d).is_dir():
            return True
    return bool(private_store.paths(path, "test_*.py"))


def _npm_test(path: Path) -> bool:
    try:
        scripts = json.loads(private_store.read_text(path / "package.json")).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        return False
    test = str(scripts.get("test") or "")
    return bool(test) and "no test specified" not in test


def _make_test(path: Path) -> bool:
    try:
        text = private_store.read_text(path / "Makefile", errors="replace")
    except OSError:
        return False
    return re.search(r"^test\s*:", text, re.M) is not None


PY = (f'echo "{STEP}deps"; python3 -m venv .cicada-venv || exit 90; . .cicada-venv/bin/activate; '
      'pip install -q --disable-pip-version-check pytest || exit 91; '
      'if [ -f pyproject.toml ] || [ -f setup.py ]; then pip install -q -e ".[test]" 2>/dev/null || '
      'pip install -q -e ".[dev]" 2>/dev/null || pip install -q -e . || exit 91; fi; '
      'for r in requirements.txt requirements-dev.txt requirements-test.txt requirements/test.txt; do '
      '[ -f "$r" ] && { pip install -q -r "$r" || exit 91; }; done; '
      f'echo "{STEP}tests"; python -m pytest -q -rf -p no:cacheprovider')
NPM = (f'echo "{STEP}deps"; if [ -f package-lock.json ]; then npm ci --no-audit --no-fund || exit 91; '
       'else npm install --no-audit --no-fund || exit 91; fi; '
       f'echo "{STEP}tests"; npm test')
CARGO = f'echo "{STEP}deps"; cargo fetch || exit 91; echo "{STEP}tests"; cargo test'
GO = f'echo "{STEP}deps"; go mod download || exit 91; echo "{STEP}tests"; go test ./...'
MAKE = f'echo "{STEP}tests"; make test'


def detect(path: Path) -> list[Candidate]:
    """The test commands this copy's own files define, in the order the default is picked."""
    found = []
    if _has(path, "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt") and _python_tests(path):
        found.append(Candidate("pytest", "pytest", PY))
    if _npm_test(path):
        found.append(Candidate("npm", "npm test", NPM))
    if (path / "Cargo.toml").is_file():
        found.append(Candidate("cargo", "cargo test", CARGO))
    if (path / "go.mod").is_file():
        found.append(Candidate("go", "go test ./...", GO))
    if _make_test(path):
        found.append(Candidate("make", "make test", MAKE))
    return found


_FAILED = (
    re.compile(r"^FAILED (\S+)", re.M),                      # pytest -rf
    re.compile(r"^--- FAIL: (\S+)", re.M),                   # go
    re.compile(r"^test (\S+) \.\.\. FAILED$", re.M),         # cargo
    re.compile(r"^\s+[✕×] (.+?)(?: \(\d+ ?m?s\))?$", re.M),  # jest
)


def failing_tests(output: str) -> list[str]:
    names: list[str] = []
    for pattern in _FAILED:
        for m in pattern.finditer(output):
            name = m.group(1).strip()[:200]
            if name and name not in names:
                names.append(name)
    return names[:MAX_FAILED]


def tail(output: str) -> str:
    from api.services import episode_scrub

    text = output.replace(STEP, "· ")[-TAIL_CHARS:]
    cleaned, _ = episode_scrub.scrub(text)
    return cleaned


def _last_step(output: str) -> str:
    steps = re.findall(re.escape(STEP) + r"(\w+)", output)
    return steps[-1] if steps else ""


def cache_dir(repo: str) -> Path:
    owner, name = repo.split("/", 1)
    return device_jobs.jobs_root() / "cache" / f"{owner.lower()}__{name.lower()}"


def _env(layout: sandbox.Layout, proxy_url: str) -> dict[str, str]:
    c = layout.cache
    extra = {
        "HTTPS_PROXY": proxy_url, "HTTP_PROXY": proxy_url, "https_proxy": proxy_url, "http_proxy": proxy_url,
        "npm_config_proxy": proxy_url, "npm_config_https_proxy": proxy_url, "NO_PROXY": "localhost,127.0.0.1",
        "no_proxy": "localhost,127.0.0.1", "PIP_CACHE_DIR": str(c / "pip"), "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "npm_config_cache": str(c / "npm"), "npm_config_update_notifier": "false", "CARGO_HOME": str(c / "cargo"),
        "GOPATH": str(c / "go"), "GOMODCACHE": str(c / "go" / "mod"), "GOCACHE": str(c / "go-build"),
        "GOFLAGS": "-modcacherw", "GOTOOLCHAIN": "local", "XDG_CACHE_HOME": str(c / "xdg"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    rustup = sandbox.person_home() / ".rustup"
    if rustup.is_dir():
        extra["RUSTUP_HOME"] = str(rustup)
    return sandbox.base_env(layout, extra)


def _denied_ports() -> tuple[int, ...]:
    from api.remote import store
    from api.services import runtime_layout

    return tuple(sorted({runtime_layout.port(), store.remote_port()}))


def run(job: device_jobs.Job, *, repo: str, source: Path, script: str | None = None) -> dict:
    """The job's body (``device_jobs.launch``): copy, detect, sandbox, run, read."""
    kind = device_jobs.KINDS["test"]
    ok, why = sandbox.available()
    if not ok:
        raise device_jobs.Refused(f"Tests can't run sandboxed here: {why}. Nothing was run.", "no_sandbox")
    root = device_jobs.jobs_root() / job.id
    layout = sandbox.Layout.make(root, cache_dir(repo))
    proxy = None
    try:
        with private_store.raw("the repository's copy goes into the job's sandbox as it is"):
            shutil.copytree(source, layout.work, symlinks=True)
        found = detect(layout.work)
        if not found:
            raise device_jobs.Refused("This repository defines no test command Cicada knows (pytest, npm test, cargo "
                                      "test, go test, make test).", "no_tests")
        pick = next((c for c in found if c.key == script), None) if script else found[0]
        if pick is None:
            raise device_jobs.Refused(f"'{script}' is not one of this repository's test commands: "
                                      f"{', '.join(c.key for c in found)}.", "bad_request")

        def trace(op, host, nbytes, outcome, reason):
            device_jobs.trace(kind="job", op=op, job=job.id, job_kind="test", path=host, nbytes=nbytes,
                              outcome=outcome, reason=reason)

        linux = sandbox.system() == "Linux"
        if linux:
            sock_dir = root / "net"
            sock_dir.mkdir(mode=0o700, exist_ok=True)
            proxy = proxy_mod.Proxy(trace, unix_path=sock_dir / "proxy.sock").start()
            forwarder = root / "forward.py"
            private_store.write_text(forwarder, proxy_mod.FORWARDER)
            url = f"http://127.0.0.1:{FORWARD_PORT}"
            script_text = (f"python3 {forwarder} {FORWARD_PORT} {sock_dir / 'proxy.sock'} & sleep 0.5; "
                           + pick.script)
            env = _env(layout, url)
            argv = sandbox.linux_argv(layout, ["/bin/sh", "-c", script_text], env, socket_dir=sock_dir)
            spawn_env = {"PATH": "/usr/bin:/bin"}
        else:
            proxy = proxy_mod.Proxy(trace).start()
            env = _env(layout, f"http://127.0.0.1:{proxy.port}")
            argv = sandbox.mac_argv(layout, ["/bin/sh", "-c", pick.script], denied_ports=_denied_ports())
            spawn_env = env
        if job.cancel_reason:
            raise device_jobs.Refused(f"The run was stopped before it started ({job.cancel_reason}).", "killed")
        trace("run", pick.label, 0, "allowed", "")
        return _execute(job, argv, spawn_env, layout.work, kind.job_seconds, pick)
    finally:
        if proxy is not None:
            proxy.stop()
        with private_store.raw("the job's sandbox goes"):
            shutil.rmtree(root, ignore_errors=True)


def _execute(job: device_jobs.Job, argv: list[str], env: dict, cwd: Path, limit: int, pick: Candidate) -> dict:
    started = time.time()
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, **osproc.group())
    job.pgid = proc.pid
    if job.cancel_reason:                      # turned off (or cancelled) while the job was being set up
        device_jobs.kill_group(job)
    buf = bytearray()
    total = [0]

    def read() -> None:
        assert proc.stdout is not None
        for chunk in iter(lambda: proc.stdout.read(8192), b""):
            total[0] += len(chunk)
            buf.extend(chunk)
            if len(buf) > KEEP_OUTPUT:
                del buf[: len(buf) - KEEP_OUTPUT]

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    timed_out = False
    try:
        proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        timed_out = True
        job.cancel_reason = job.cancel_reason or f"over its {limit // 60}-minute limit"
        device_jobs.kill_group(job)
        proc.wait()
    reader.join(timeout=5)
    output = buf.decode("utf-8", errors="replace")
    code = proc.returncode
    step = _last_step(output)
    if job.cancel_reason and not timed_out:
        state = "killed"
    elif timed_out:
        state = "timeout"
    elif code == 0:
        state = "passed"
    else:
        state = "failed"
    return {"state": state, "exit": code, "seconds": round(time.time() - started, 1), "command": pick.label,
            "step": "dependencies" if step == "deps" and code != 0 else step or "", "failed": failing_tests(output),
            "tail": tail(output), "output_bytes": total[0], "why": job.cancel_reason}
