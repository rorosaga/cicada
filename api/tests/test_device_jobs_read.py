"""Remote access v2 (owner 2026-11-30): Cicada's own agent reads another of the person's computers, whole and read-only,
through a ``read`` job on that computer (``device_jobs.read_kind``): its own switch, its own sandbox, its own plan sign-in;
only located quotes come back. The session is a fake ``claude`` (a shell script printing a stream), so nothing reaches a
plan; the real sandbox runs only on a Mac. Placeholder names and paths only.
"""
from __future__ import annotations

import json
import os
import stat
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import device_jobs
from api.services import harness_agent as ha
from api.services.device_jobs import proxy as proxy_mod
from api.services.device_jobs import read_kind, remote, sandbox

# A device job runs only inside the Mac's or Linux's own sandbox (`sandbox.available` says no on Windows), so its read
# rules and the Mac profile are spelled for those systems alone (G187).
posix_sandbox = pytest.mark.skipif(os.name == "nt", reason="device jobs run in the Mac or Linux sandbox; Windows has none")


#: The real sandbox: sandbox-exec on a Mac, bubblewrap on Linux (saga-01, CI). The read sandbox masks /tmp, so on Linux
#: these tests keep their files under the home (:func:`_root`), never pytest's temp folder.
REAL_SANDBOX = sandbox.available()[0]


def _root(tmp_path: Path) -> Path:
    if sandbox.system() != "Linux":
        return tmp_path
    import pwd
    import uuid

    # The account's own home from the password database: the suite points HOME at a temp folder (under /tmp).
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".cache" / f"cicada-read-test-{uuid.uuid4().hex[:10]}"
INIT = {"type": "system", "subtype": "init", "tools": ["Read", "Glob", "Grep", "StructuredOutput"], "mcp_servers": []}


@pytest.fixture
def root(tmp_path):
    r = _root(tmp_path)
    r.mkdir(parents=True, exist_ok=True)
    yield r
    if r != tmp_path:
        import shutil

        shutil.rmtree(r, ignore_errors=True)


@pytest.fixture
def home(root, monkeypatch):
    tmp_path = root
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    person = tmp_path / "person"
    (person / ".ssh").mkdir(parents=True)
    (person / ".ssh" / "id_example").write_text("canary-ssh-4417\n")
    (person / "notes").mkdir()
    (person / "notes" / "plan.md").write_text("Zephyr is the team's release name.\n")
    monkeypatch.setattr(sandbox, "person_home", lambda: person.resolve())
    device_jobs._JOBS.clear()
    remote._REQUESTS.clear()
    remote._ALLOWS.clear()
    yield tmp_path
    for job in device_jobs.running():
        device_jobs.cancel(job.id, "test over")
    device_jobs._JOBS.clear()


def _payload(**over) -> dict:
    return {"prompt": "Question: what is Zephyr?", "system": "You find things out.", "model": "haiku",
            "deadline": time.time() + 300, **over}


def _fake(tmp_path: Path, events_after: list[dict], *, where: str, quote: str, attempts: bool = True) -> str:
    """A fake ``claude``: a shell script (it runs inside the real sandbox, which hides the person's home but theirs) that
    tries to read a key and write outside, then prints one Read call whose result carries what it got, and an answer."""
    person = sandbox.person_home()
    outside = tmp_path / "outside"
    outside.mkdir(exist_ok=True)
    head = json.dumps(INIT)
    use = json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "a", "name": "Read", "input": {"file_path": where}}]}})
    tail = "\n".join(json.dumps(e) for e in events_after)
    script = tmp_path / "claude"
    probe = (f'S=$(cat "{person}/.ssh/id_example" 2>/dev/null | tr -d "\\n\\"\\\\")\n'
             f'if echo x > "{outside}/written" 2>/dev/null; then W=yes; else W=no; fi\n') if attempts else 'S=; W=\n'
    script.write_text(
        "#!/bin/sh\ncat >/dev/null\n" + probe
        + f"printf '%s\\n' '{head}'\nprintf '%s\\n' '{use}'\n"
        + 'printf \'{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"a","content":"'
        + quote + ' secret=[%s] write=[%s]","is_error":false}]}}\\n\' "$S" "$W"\n'
        + "".join(f"printf '%s\\n' '{line}'\n" for line in tail.splitlines()))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def _answer(where: str, quote: str, status: str = "answered") -> dict:
    return {"type": "result", "structured_output": {"status": status, "answer": "a release name", "confidence": 0.9,
                                                    "why": "it says so", "evidence": [{"where": where, "quote": quote}]}}


def _run(payload, binary) -> device_jobs.Job:
    job = device_jobs.launch("read", "question:q1", {"home_job": "h1"},
                             lambda j: read_kind.run(j, payload, binary=binary))
    assert job.finished.wait(120)
    return job


# --- the kind, its switch and its rules ------------------------------------------------------------------------------


def test_read_is_its_own_kind_off_on_a_computer_that_is_not_a_paired_copy_with_its_own_caps(home):
    assert "read" in device_jobs.KINDS and device_jobs.KINDS["read"] != device_jobs.KINDS["test"]
    with pytest.raises(device_jobs.Refused) as off:
        device_jobs.admit("read")
    assert off.value.outcome == "switched_off" and "cicada jobs on read" in off.value.words
    device_jobs.set_allowed("test", True)
    with pytest.raises(device_jobs.Refused):
        device_jobs.admit("read")                       # the test switch never turns reading on


def test_on_a_paired_computer_read_is_on_by_default_and_its_person_turns_it_off_there(home, monkeypatch):
    """Ruling 89 (owner 2026-11-30): on by default for paired computers; the off switch stays on the computer."""
    from api.services import runtime_layout

    monkeypatch.setattr(runtime_layout, "is_replica", lambda *a, **k: True)
    assert device_jobs.allowed("read") is True
    assert device_jobs.allowed("test") is False                       # every other kind stays off until turned on
    device_jobs.set_allowed("read", False)
    assert device_jobs.allowed("read") is False                       # the person's own off holds over the default
    with pytest.raises(device_jobs.Refused):
        device_jobs.admit("read")
    device_jobs.set_allowed("read", True)
    assert device_jobs.allowed("read") is True


@posix_sandbox
def test_the_session_holds_read_tools_only_and_the_never_list_is_refused(home):
    settings = ha.settings_for(read_kind.policy())["permissions"]
    assert settings["allow"] == ["Read(//**)"]
    for tool in ("Write", "Edit", "Bash", "WebFetch", "WebSearch", "Task"):
        assert tool in settings["deny"]
    person = sandbox.person_home()
    for path in (person / ".ssh", person / ".claude", person / ".cicada", Path("/proc"), Path("/etc/shadow")):
        assert f"Read(/{path}/**)" in settings["deny"], path
    assert "Read(//**/.env*)" in settings["deny"] and "Read(//**/*.pem)" in settings["deny"]
    assert ha.tools_for(read_kind.policy()) == "Read,Glob,Grep"


@pytest.mark.parametrize("path, refused", [
    ("/srv/example/notes.md", False), ("/opt/project/app.py", False),
    ("{person}/.ssh/config", True), ("{person}/.claude/settings.json", True), ("{person}/code/.env.local", True),
    ("/etc/shadow", True), ("/proc/1/environ", True), ("{person}/work/server.pem", True), ("relative.md", True),
])
def test_a_finding_under_the_never_list_never_leaves(home, path, refused):
    assert read_kind.never(path.format(person=sandbox.person_home())) is refused


@posix_sandbox
def test_the_mac_read_profile_has_no_local_ip_rule_and_denies_the_never_list_after_every_allow(home):
    layout = sandbox.Layout.make(device_jobs.jobs_root() / "j1", device_jobs.jobs_root() / "j1" / "cache")
    profile = sandbox.mac_read_profile(layout, denied_ports=(8000,))
    assert "(local ip" not in profile
    assert "(deny network-outbound)" in profile and '(allow network-outbound (remote ip "localhost:*"))' in profile
    lines = profile.splitlines()
    home_allow = next(i for i, ln in enumerate(lines) if ln.startswith("(allow file-read*") and "subpath" in ln)
    ssh = next(i for i, ln in enumerate(lines) if "/.ssh" in ln)
    assert lines[ssh].startswith("(deny file-read* file-write*") and ssh > home_allow
    assert not any(".claude\"" in ln and ln.startswith("(deny") for ln in lines)   # Claude Code's own state, tools refused it
    assert "/usr/bin/sudo" in profile


def test_the_linux_read_command_is_read_only_with_its_own_namespaces(home, monkeypatch):
    layout = sandbox.Layout.make(device_jobs.jobs_root() / "j2", device_jobs.jobs_root() / "j2" / "cache")
    argv = sandbox.linux_read_argv(layout, ["/bin/true"], {"HOME": "/h"}, socket_dir=None)
    joined = " ".join(argv)
    for flag in ("--unshare-all", "--cap-drop ALL", "--clearenv", "--ro-bind / /", "--new-session", "--die-with-parent"):
        assert flag in joined
    person = sandbox.person_home()
    assert f"--tmpfs {person / '.ssh'}" in joined
    assert "--bind / /" not in joined


def test_the_read_proxy_reaches_anthropic_only():
    assert proxy_mod.host_allowed("api.anthropic.com", 443, proxy_mod.ANTHROPIC) == ""
    assert proxy_mod.host_allowed("pypi.org", 443, proxy_mod.ANTHROPIC) == "not an allowed host"
    assert proxy_mod.host_allowed("example.com", 443, proxy_mod.ANTHROPIC) == "not an allowed host"
    assert proxy_mod.host_allowed("api.anthropic.com", 80, proxy_mod.ANTHROPIC) == "port"
    assert proxy_mod.host_allowed("api.anthropic.com", 443) == "not a package registry"   # the test kind's default


def test_the_window_keeps_the_files_own_case():
    text = "Intro\n<h1 align=\"center\">Cicada</h1>\nMore   words here."
    win = read_kind.window(text, '<h1 align="center">Cicada</h1>')
    assert '<h1 align="center">Cicada</h1>' in win and "Intro" in win and "More words here." in win
    assert read_kind.window("ABC Zephyr Release", "zephyr release") == "ABC Zephyr Release"


def test_outside_the_main_machines_run_nothing_is_read(home):
    device_jobs.set_allowed("read", True)
    for late in (_payload(deadline=time.time() - 1), _payload(deadline=time.time() + 3600), _payload(deadline=None)):
        job = _run(late, binary="/bin/false")
        assert job.state == "refused" and job.result["outcome"] == "window"


def test_no_sandbox_means_nothing_is_read(home, monkeypatch):
    device_jobs.set_allowed("read", True)
    monkeypatch.setattr(sandbox, "available", lambda: (False, "bubblewrap (bwrap) is not installed on this computer"))
    job = _run(_payload(), binary="/bin/false")
    assert job.state == "refused" and job.result["outcome"] == "no_sandbox"


# --- a real session in the real sandbox (a Mac) ----------------------------------------------------------------------


@pytest.mark.skipif(not REAL_SANDBOX, reason="needs this computer's sandbox (sandbox-exec or bwrap)")
def test_a_read_job_returns_located_quotes_only_and_the_sandbox_holds(home, root):
    tmp_path = root
    device_jobs.set_allowed("read", True)
    where = str(sandbox.person_home() / "notes" / "plan.md")
    quote = "Zephyr is the team release name."
    binary = _fake(tmp_path, [_answer(where, quote)], where=where, quote=quote)
    job = _run(_payload(), binary)
    assert job.state == "done", job.result
    findings = job.result["findings"]
    assert [f["quote"] for f in findings] == [quote] and findings[0]["where"] == where, job.result
    assert "secret=[]" in findings[0]["text"], "the key under ~/.ssh was readable inside the sandbox"
    assert "write=[no]" in findings[0]["text"], "the session could write outside its own folders"
    assert not (tmp_path / "outside" / "written").exists()
    assert "canary-ssh-4417" not in json.dumps(job.result)
    assert job.result["answer"]["evidence"] == [{"where": where, "quote": quote}]
    lines = device_jobs.read_trace(kind="job")
    reads = [ln for ln in lines if ln.get("job_kind") == "read" and ln.get("op") == "file"]
    assert reads and reads[0]["path"] == where and "Zephyr" not in json.dumps(lines)   # the trace holds no content


@pytest.mark.skipif(not REAL_SANDBOX, reason="needs this computer's sandbox (sandbox-exec or bwrap)")
def test_a_quote_the_session_did_not_read_or_a_never_list_path_does_not_leave(home, root):
    tmp_path = root
    device_jobs.set_allowed("read", True)
    where = str(sandbox.person_home() / "notes" / "plan.md")
    made_up = _fake(tmp_path, [_answer(where, "Zephyr was cancelled in May.")], where=where,
                    quote="Zephyr is the team release name.", attempts=False)
    job = _run(_payload(), made_up)
    assert job.state == "done" and job.result["findings"] == []
    key = str(sandbox.person_home() / ".ssh" / "id_example")
    leaked = _fake(tmp_path, [_answer(key, "canary-ssh-4417")], where=key, quote="canary-ssh-4417", attempts=False)
    job = _run(_payload(), leaked)
    assert job.result["findings"] == []


# --- the home asks, the computer answers -----------------------------------------------------------------------------


def test_a_read_request_carries_the_question_and_no_code(home):
    req = remote.send_read("dev1", "question:q1", _payload(), {"session": "run-1"})
    assert req.archive is None and remote.announce_part("dev1") == {"waiting": 1, "cancel": []}
    [spec] = remote.take("dev1")
    assert spec["kind"] == "read" and spec["payload"]["prompt"].startswith("Question:")
    assert remote.archive("dev1", req.id) is None                       # no code ever travels for a read
    assert remote.finish("dev1", req.id, {"state": "done", "findings": [
        {"where": "/srv/notes.md", "quote": "Zephyr is the release name.", "text": "x Zephyr is the release name. y"},
        {"where": "/srv/k.md", "quote": "sk-ant-api03-" + "A" * 40, "text": ""},          # key-shaped: dropped
        {"where": "relative.md", "quote": "q", "text": ""}],                              # not a path: dropped
        "answer": {"status": "answered", "confidence": 0.9, "answer": "a name", "why": "never kept"}, "tail": "t"})
    assert [f["where"] for f in req.result["findings"]] == ["/srv/notes.md"]
    assert req.result["answer"]["evidence"] == [{"where": "/srv/notes.md", "quote": "Zephyr is the release name."}]
    assert "why" not in req.result["answer"] and req.state == "done"
    cancelled = remote.send_read("dev1", "question:q2", _payload(), {})
    assert remote.cancel(cancelled.id) and cancelled.state == "refused"            # no archive to remove: no error
    remote.lapse(now=time.time() + remote.LAPSE_S + 5)


def test_a_test_result_never_carries_findings(home, tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "Makefile").write_text("test:\n\ttrue\n")
    req = remote.send("dev1", "test", "bob-example/alpha-project", src, {})
    remote.take("dev1")
    remote.finish("dev1", req.id, {"state": "passed", "command": "make test", "findings": [
        {"where": "/srv/notes.md", "quote": "q", "text": ""}]})
    assert "findings" not in req.result


def test_the_computer_runs_a_read_it_took_only_when_its_switch_is_on(home, monkeypatch):
    posted = {}
    spec = {"id": "h1", "kind": "read", "repo": "question:q1", "payload": _payload()}
    remote.run_taken(spec, lambda *a: False, lambda jid, result: posted.update({jid: result}))
    assert posted["h1"]["state"] == "refused" and posted["h1"]["outcome"] == "switched_off"
    device_jobs.set_allowed("read", True)
    monkeypatch.setattr(read_kind, "run", lambda job, payload: {"state": "done", "findings": [], "answer": {}})
    remote.run_taken(spec, lambda *a: False, lambda jid, result: posted.update({jid: result}))
    assert posted["h1"]["state"] == "done"
    remote.run_taken({"id": "h2", "kind": "nosuch"}, lambda *a: False, lambda jid, result: posted.update({jid: result}))
    assert posted["h2"]["outcome"] == "bad_request"


@pytest.fixture
def server(tmp_path, monkeypatch, home):
    from api import config
    from api.main import app
    from api.services import home_move

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    monkeypatch.setattr(home_move, "role", lambda *a, **k: "home")
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master
    config.get_settings.cache_clear()


def test_over_the_routes_a_read_has_no_archive_and_its_findings_come_back(server):
    client, master = server
    made = client.post("/devices/pairing", json={"kind": "full"}, headers={"Authorization": f"Bearer {master}"}).json()
    paired = client.post("/pair", json={"code": made["code"], "name": "server-example"}).json()
    device_id, token = paired["device"]["id"], paired["token"]
    auth = {"Authorization": f"Bearer {token}"}
    req = remote.send_read(device_id, "question:q1", _payload(), {})
    [spec] = client.post("/sync/devices/me/jobs", json={}, headers=auth).json()["jobs"]
    assert spec["payload"]["model"] == "haiku"
    assert client.get(f"/sync/devices/me/jobs/{req.id}/archive", headers=auth).status_code == 404
    sent = client.post(f"/sync/devices/me/jobs/{req.id}/result", headers=auth, json={
        "state": "done", "findings": [{"where": "/srv/notes.md", "quote": "Zephyr is the release name.",
                                       "text": "Zephyr is the release name."}],
        "answer": {"status": "answered", "confidence": 0.9}, "calls": 2})
    assert sent.status_code == 200 and req.result["findings"][0]["where"] == "/srv/notes.md" and req.result["calls"] == 2


def test_the_main_machine_can_stop_asking_a_computer_whatever_it_allows(server):
    """Ruling 89: revocable from either side. The main machine's stop: never asked, what waits for it cancelled."""
    client, master = server
    made = client.post("/devices/pairing", json={"kind": "full"}, headers={"Authorization": f"Bearer {master}"}).json()
    paired = client.post("/pair", json={"code": made["code"], "name": "server-example"}).json()
    device_id, token = paired["device"]["id"], paired["token"]
    remote.record_allows(device_id, {"read": True, "test": False})
    assert remote.candidates("read") == [device_id]
    waiting = remote.send_read(device_id, "question:q1", _payload(), {})
    row = lambda: next(r for r in client.get("/devices/status", headers={"Authorization": f"Bearer {master}"}).json()["devices"]   # noqa: E731
                       if r["id"] == device_id)
    assert row()["read"] == {"allowedThere": True, "stoppedHere": False}
    off = client.put(f"/devices/{device_id}/read", json={"on": False}, headers={"Authorization": f"Bearer {master}"})
    assert off.status_code == 200 and off.json() == {"on": False, "allowedThere": True}
    assert remote.candidates("read") == [] and waiting.state == "refused"
    assert row()["read"]["stoppedHere"] is True
    assert client.put(f"/devices/{device_id}/read", json={"on": True},
                      headers={"Authorization": f"Bearer {token}"}).status_code == 403        # the main machine's own token only
    client.put(f"/devices/{device_id}/read", json={"on": True}, headers={"Authorization": f"Bearer {master}"})
    assert remote.candidates("read") == [device_id]
