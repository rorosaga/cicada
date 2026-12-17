"""The ``read`` kind: Cicada's own agent reads THIS whole computer, read-only, for one question (owner 2026-11-30, remote
access v2; machine_sync's design ~/code/cicada-work/bench/briefs/machine-sync-remote-read-design.md).

**What runs here.** The main machine sends one question (its brief, already written by ``harness_questions``) and a
deadline. This computer starts Claude Code on its OWN plan sign-in (never a key: the environment is ``scrubbed_env``'s,
and a computer whose plan is not signed in refuses in words) with the private compartment's tools only (``Read``,
``Glob``, ``Grep``; ``harness_agent.DEVICE``), the whole disk as its one root and the never-list refused by Claude Code's
own rules, inside this computer's own sandbox (:func:`.sandbox.linux_read_argv` / :func:`.sandbox.mac_read_argv`):

* nothing writable but the job's temp folder and Claude Code's own state (``~/.claude``, which its tools are refused);
* the never-list masked at the OS level besides (keys, credentials, Cicada's home with its tokens, pairing keys and the
  copy of the memory, tailscale state, browser profiles, histories, other people's homes);
* no root: no new privileges, its own user and PID namespaces, ``sudo`` refused;
* no network but the job's proxy, which reaches the model's API and the sign-in's refresh only (:data:`.proxy.ANTHROPIC`).

**What leaves this computer.** Only what ``harness_agent.verify`` located in what a tool call really returned: up to
:data:`harness_agent.MAX_EVIDENCE` quotes, each with the path it was read at and the text around it
(:data:`WINDOW_CHARS`), key-shaped text scrubbed, anything under the never-list dropped. No file, no listing, no
transcript, no session words beyond the answer's own fields. Every tool call is one line in this computer's trace
(``agent_access.jsonl``, ``job_kind: read``): the tool, the path, the bytes, allowed or refused; never content.

**When.** Only while the main machine's own agent run is on (the request's ``deadline``, at most :data:`MAX_WINDOW_S`
ahead), only when this computer's person turned ``read`` on here (``cicada jobs on read``), within its caps.
"""
from __future__ import annotations

import fnmatch
import os
import shlex
import shutil
import time
from pathlib import Path

from api.services import device_jobs, private_store
from api.services.device_jobs import proxy as proxy_mod
from api.services.device_jobs import sandbox

WINDOW_CHARS = 1200
MAX_WINDOW_S = 15 * 60
FORWARD_PORT = 3129
MAX_PROMPT = 20_000
MAX_SYSTEM = 20_000
#: Paths a read job's tools never get, besides the never-list: the kernel's views and the session's own state.
SYSTEM_DENIED = ("/proc", "/sys", "/dev")


def person_home() -> Path:
    return sandbox.person_home()


def denied_paths() -> tuple[str, ...]:
    """Every path the tools are refused, absolute: the never-list (``~/.claude`` included: Claude Code reaches its own
    state, its tools never do), Cicada's own home and the kernel's views."""
    home = person_home()
    out = [str(home / p) for p in device_jobs.NEVER_HOME]
    out += [*device_jobs.NEVER_ABS, str(device_jobs.home().resolve()), *SYSTEM_DENIED]
    return tuple(dict.fromkeys(out))


def name_rules() -> tuple[str, ...]:
    """The never-list's file names, refused wherever they sit (``.env``, key files, credentials)."""
    return tuple(f"Read(//**/{pattern})" for pattern in device_jobs.NEVER_NAMES)


def policy():
    from api.services import harness_agent as ha

    return ha.Policy(ha.DEVICE, roots=("/",), refused=denied_paths(), deny=name_rules())


def never(path: str) -> bool:
    """Whether a path a finding names falls under the never-list (by place or by name). Checked again on what leaves."""
    if not path or not path.startswith("/"):
        return True
    real = os.path.realpath(path)
    for denied in denied_paths():
        for p in (path, real):
            if p == denied or p.startswith(denied.rstrip("/") + "/"):
                return True
    parts = Path(path).parts
    return any(fnmatch.fnmatch(part, pattern) for part in parts for pattern in device_jobs.NEVER_NAMES)


def window(text: str, quote: str, size: int = WINDOW_CHARS) -> str:
    """The text around a located quote, at most ``size`` characters, in the file's own words and case (whitespace folded):
    enough for the home's sentence checks, never the file."""
    flat, q = " ".join((text or "").split()), " ".join((quote or "").split())
    at = flat.find(q)
    if at < 0:
        at = flat.lower().find(q.lower())
    if at < 0:
        return q[:size]
    pad = max(0, (size - len(q)) // 2)
    return flat[max(0, at - pad): at + len(q) + pad][:size]


def _plan_signed_in(settings) -> str:
    """'' when this computer's Claude plan is signed in; else the refusal in words. Never a key: the session's environment
    holds none (``harness_agent.session_env``)."""
    import asyncio

    from api.services.connections.registry import Registry

    try:
        status = asyncio.run(Registry(settings).status("claude-plan", fresh=True))
    except Exception:  # noqa: BLE001
        return "This computer could not tell whether its Claude plan is signed in."
    if not status.available:
        return "Claude Code is not installed on this computer."
    if not status.connected:
        return "This computer's Claude plan is not signed in. Run `claude` there and sign in with /login."
    return ""


def _denied_ports() -> tuple[int, ...]:
    from api.remote import store
    from api.services import runtime_layout

    return tuple(sorted({runtime_layout.port(), store.remote_port()}))


def _scrub(text: str) -> str:
    from api.services import episode_scrub

    return episode_scrub.scrub(text or "")[0]


def run(job: device_jobs.Job, payload: dict, *, settings=None, binary: str | None = None) -> dict:
    """The job's body (``device_jobs.launch``). ``binary`` replaces ``claude`` in a test (a fake that prints a stream)."""
    from api.services import harness_agent as ha
    from api.services import harness_files as hf

    deadline = payload.get("deadline")
    if not isinstance(deadline, (int, float)) or deadline < time.time() or deadline > time.time() + MAX_WINDOW_S:
        raise device_jobs.Refused("The main machine's agent run is not on, so nothing was read here.", "window")
    prompt, system, model = (str(payload.get("prompt") or ""), str(payload.get("system") or ""),
                             str(payload.get("model") or ""))
    if not prompt or not system or len(prompt) > MAX_PROMPT or len(system) > MAX_SYSTEM:
        raise device_jobs.Refused("The question did not arrive whole.", "bad_request")
    ok, why = sandbox.available()
    if not ok:
        raise device_jobs.Refused(f"This computer can't read sandboxed: {why}. Nothing was read.", "no_sandbox")
    claude = binary or shutil.which("claude")
    if not claude:
        raise device_jobs.Refused("Claude Code is not installed on this computer.", "no_binary")
    if binary is None:
        if settings is None:
            from api.config import get_settings

            settings = get_settings()
        refused = _plan_signed_in(settings)
        if refused:
            raise device_jobs.Refused(refused, "not_signed_in")

    root = device_jobs.jobs_root() / job.id
    layout = sandbox.Layout.make(root, root / "cache")
    proxy = None
    try:
        pol = policy()
        settings_file = root / "settings.json"
        import json

        private_store.write_text(settings_file, json.dumps(ha.settings_for(pol)))
        argv = ha.build_argv(model=model, system_prompt=system, policy=pol, binary=claude,
                             settings_file=str(settings_file))

        def trace(op, host, nbytes, outcome, reason):
            device_jobs.trace(kind="job", op=op, job=job.id, job_kind="read", path=host, nbytes=nbytes,
                              outcome=outcome, reason=reason)

        home = person_home()
        extra = {"HOME": str(home), "TMPDIR": str(layout.tmp), "CICADA_CAPTURE": "off", "CICADA_RECALL": "off",
                 "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1", "NO_PROXY": ""}
        if sandbox.system() == "Linux":
            sock_dir = root / "net"
            sock_dir.mkdir(mode=0o700, exist_ok=True)
            proxy = proxy_mod.Proxy(trace, unix_path=sock_dir / "proxy.sock", hosts=proxy_mod.ANTHROPIC).start()
            forwarder = root / "forward.py"
            private_store.write_text(forwarder, proxy_mod.FORWARDER)
            url = f"http://127.0.0.1:{FORWARD_PORT}"
            env = ha.session_env({**extra, "HTTPS_PROXY": url, "HTTP_PROXY": url})
            script = (f"python3 {shlex.quote(str(forwarder))} {FORWARD_PORT} {shlex.quote(str(sock_dir / 'proxy.sock'))} "
                      f"& sleep 0.5; exec {shlex.join(argv)}")
            wrapped = sandbox.linux_read_argv(layout, ["/bin/sh", "-c", script], env, socket_dir=sock_dir)
            spawn_env = {"PATH": "/usr/bin:/bin"}
        else:
            proxy = proxy_mod.Proxy(trace, hosts=proxy_mod.ANTHROPIC).start()
            url = f"http://127.0.0.1:{proxy.port}"
            spawn_env = ha.session_env({**extra, "HTTPS_PROXY": url, "HTTP_PROXY": url})
            wrapped = sandbox.mac_read_argv(layout, argv, denied_ports=_denied_ports())
        if job.cancel_reason:
            raise device_jobs.Refused(f"The read was stopped before it started ({job.cancel_reason}).", "killed")

        def started(pid: int) -> None:
            job.pgid = pid
            if job.cancel_reason:
                device_jobs.kill_group(job)

        limit = min(ha.SESSION_TIMEOUT_S, max(5.0, float(deadline) - time.time()),
                    float(device_jobs.KINDS["read"].job_seconds))
        session = ha.run(wrapped, prompt, cwd=str(home), env=spawn_env, timeout=limit,
                         expected_tools=ha.COMPARTMENT_TOOLS[ha.DEVICE], compartment=ha.DEVICE, folders=("/",),
                         on_start=started)
        total = 0
        for call in session.calls:
            total += len(call.result)
            device_jobs.trace(kind="job", op=call.kind, job=job.id, job_kind="read", path=call.what,
                              nbytes=len(call.result), outcome="refused" if call.denied else "allowed",
                              reason="denied by the session's rules" if call.denied else "")
        evidence, why = ha.verify(session.answer, session)
        findings = []
        for e in evidence:
            if e.kind != "file" or never(e.where) or hf.looks_like_key(e.quote) or hf.looks_like_key(e.where):
                continue
            findings.append({"where": e.where[:500], "quote": e.quote, "side": e.side,
                             "text": _scrub(window(e.text, e.quote))})
        answer = session.answer if isinstance(session.answer, dict) else {}
        kept = {k: answer.get(k) for k in ("status", "option", "confidence") if answer.get(k) is not None}
        if isinstance(answer.get("answer"), str):
            kept["answer"] = _scrub(answer["answer"])[:300]
        kept["evidence"] = [{"where": f["where"], "quote": f["quote"], **({"side": f["side"]} if f["side"] else {})}
                            for f in findings]
        state = "killed" if job.cancel_reason else ("stopped" if session.stopped else "done")
        return {"state": state, "findings": findings, "answer": kept, "stopped": session.stopped,
                "calls": len(session.calls), "seconds": session.seconds, "output_bytes": total,
                "why": job.cancel_reason or ("" if findings else why)}
    finally:
        if proxy is not None:
            proxy.stop()
        with private_store.raw("the job's sandbox goes"):
            shutil.rmtree(root, ignore_errors=True)
