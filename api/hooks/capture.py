#!/usr/bin/env python3
"""Cicada session-capture hook (G105 R1, R2, R8, R14).

Registered by ``install.sh`` under ``hooks.Stop`` — and, as a flush,
``hooks.PreCompact`` and ``hooks.SessionEnd`` (G110 gate A) — in
``~/.claude/settings.json`` (and ``~/.codex/hooks.json`` when Codex is installed) as::

    "<venv python>" "<repo>/api/hooks/capture.py" --harness claude-code

The harness pipes its hook JSON to stdin (``session_id``, ``transcript_path``,
``cwd``, ``hook_event_name``); this script POSTs exactly those fields — and,
when the harness sends one, ``effort.level`` as ``effort`` (round 4 C1) — to
``POST /capture/transcript`` and exits 0 — always, within 4 s, printing
nothing to stdout (a Stop hook's stdout is parsed by the harness). It never
opens the transcript: the backend validates the path against the harness
root and does the one read (R2).

No answer is not an error (2026-10-29): the backend answers within 2 s —
``202 accepted`` when the write takes longer, and it finishes on its own — so
a request that still gets no answer in :data:`TIMEOUT_S` (backend down, hung,
or starved) logs ``no answer (timed out at 3s)``, and the request itself (the
fields above: a path, never the transcript's words) waits in the same spool a
client uses (``hook_spool``, one entry per session, the newest). The session's
own next landed firing drops it; any other session's landed firing sends it
while this firing's budget lasts. So a session's last turn is never left to a
Stop that may not come. Every answered line carries the round trip in ms.

Why ``Stop`` and not ``SessionEnd`` (R1): ``SessionEnd`` only fires on a
graceful exit and shares a 1.5 s budget with every other SessionEnd hook; a
closed terminal or a killed process never reaches it. ``Stop`` fires after
every reply, and the endpoint is idempotent by content hash (R3), so the LAST
Stop of a session is the session's end however it ended — volume is cost,
never noise.

G110 gate A (ruling 2026-10-07): the same script is ALSO registered under
``PreCompact`` and ``SessionEnd`` as a best-effort flush. Stop stays the
trigger; a flush is the same idempotent request (``unchanged`` after a Stop
with no new turn), and it is the only capture of a turn the person interrupted
— no Stop fires — before compacting, clearing or quitting. A SessionEnd flush
bounds its REQUEST with :data:`SESSION_END_TIMEOUT_S` (a socket timeout, not a
whole-process deadline). Claude Code's SessionEnd budget is 1.5 s by default
but is raised to the largest per-hook ``timeout`` in the settings files, and
Cicada registers 5 s (``registry.DEFAULT_TIMEOUT_S``) — so a slow exit is
bounded by that request timeout plus interpreter start, not by 1.5 s. A
concurrent or delayed capture never overwrites a newer one: the writer refuses
a read of fewer transcript bytes than the episode stores (``superseded``).
Every log line names its event, so ruling 7's revisit
signal (a Stop ``no answer`` line, and the ``in <n>ms`` figure) never mixes with a flush's.

Stdlib only, run by path: a hook has no cwd guarantee and no venv on its
``sys.path``, so nothing here imports ``api.*`` (R14) — with one exception,
G181 phase 2: when ``CICADA_API_BASE`` names a server on another machine, the
transcript is read HERE, on the machine it lives on, by Cicada's own extractor
(``hook_client.py`` imports ``session_post`` from this checkout; owner ruling 2,
2026-10-16), and only what the extractor keeps — scrubbed, capped turns — is
posted to ``POST /capture/session`` with this device's token. A post that does
not land is spooled under ``$CICADA_HOME/spool/capture`` and sent by a later
firing (``hook_spool.py``). Unset, nothing below changes.

``CICADA_CAPTURE=off`` in the environment exits before any request: every
CLI Cicada itself spawns (Sleep's ``claude -p`` engine, doctor probes) runs
under ``connections/base.scrubbed_env()`` which sets it, so Cicada's own
extraction prompts are never captured back into the bank (R8) — without it a
Sleep cycle on a plan engine would fire this hook on its own prompts and
write them back as episodes, a feedback loop.

Gemini CLI (capture-everywhere): registered under ``AfterAgent`` as
``--harness gemini-cli``. Its payload carries the exchange itself — ``prompt``
and ``prompt_response``, plus ``stop_hook_active`` on a retry of the same
prompt — so this script posts those two strings to ``POST /capture/turn``
(``turn_capture``) instead of a transcript path: Gemini CLI does send one, but
documents neither its format nor a confined root, while the two strings already
are what is kept — so the path is never forwarded and the backend opens nothing. Gemini CLI reads a hook's
stdout as JSON, so for it this script prints ``{}``. Unverified against an
installed Gemini CLI; the log line is the verification signal.

Antigravity (its CLI ``agy``, its desktop app and its IDE): registered under ``Stop`` as ``--harness antigravity``
through the Antigravity plugin Cicada builds (``antigravity_plugin``). Its hooks send camelCase — ``conversationId``,
``transcriptPath``, ``hookEventName``, ``cwd`` — which this script reads as the four fields above and nothing else
(``lastUserInput`` is never forwarded), so the rest is Claude Code's path exactly: the backend validates the log under
``~/.gemini`` and does the one read. Antigravity parses a hook's stdout as JSON, so for it this script prints ``{}``,
which lets the agent stop. Verified against agy 1.5.18 (2026-11-30).

Codex (R9): its Stop payload is unverified, so a payload without
``transcript_path`` is logged as ``skipped: no transcript_path`` and exits 0
— nothing breaks, and that log line is the verification signal.

A host app (G228, ``host_identity``): when an app such as T3 Code launched the
harness, the same firing names it — ``host: t3code`` in the body and ``via t3code``
in the log line — read from this process's own launch chain (parent pid and exec path
only; never another process's arguments or environment), never from the app's files.
The session is still the harness's one episode; the host is a label on it.

One line per firing goes to ``~/.cicada/logs/capture.log`` (0600): a
timestamp, the harness, the first 8 characters of the session id, the event
(``Stop`` | ``PreCompact`` | ``SessionEnd`` | ``other``), and the outcome — plus, when the demo memory was open, the name of the bank the
session was saved into (G141 capture-side track) — never a path, never
content. The token comes from
``~/.cicada/api_token``, never from an env-embedded key.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from workspace_identity import observe_if_needed, remember  # stdlib sibling, run by path
import hook_client as remote_client  # stdlib sibling: a client of a server elsewhere (G181 phase 2)
import hook_spool as spool  # stdlib sibling: what a client could not deliver yet
from hook_lock import oslock  # stdlib sibling: Cicada's one file lock, loaded by path (G187)
import memory_notes  # stdlib sibling: the agent's own memory notes (ruling 43)
import host_identity  # stdlib sibling: the app that launched this harness, if any (G228)

TIMEOUT_S = 3.0
#: G110 gate A: a SessionEnd flush delays the session's exit, so its request
#: gives up early and says so in the log (the backend finishes the write regardless).
SESSION_END_TIMEOUT_S = 1.2
#: The events this script is registered under; anything else logs as ``other``.
EVENTS = ("Stop", "PreCompact", "SessionEnd", "AfterAgent")
LOG_MAX_BYTES = 1024 * 1024
#: Harnesses whose hook carries the turn's words, posted to ``/capture/turn``.
TURN_HARNESSES = ("gemini-cli",)
#: Harnesses that parse a hook's stdout as JSON: each gets ``{}``, which changes nothing.
JSON_STDOUT_HARNESSES = ("gemini-cli", "antigravity")
#: Antigravity's camelCase hook fields → the names every other harness sends (agy 1.5.18, 2026-11-30). Only these.
ANTIGRAVITY_FIELDS = (("conversationId", "session_id"), ("transcriptPath", "transcript_path"),
                      ("hookEventName", "hook_event_name"), ("cwd", "cwd"))


def antigravity_payload(payload: dict) -> dict:
    """An Antigravity hook payload in the shape the rest of this script reads; a payload already in that shape (the
    detached child of a long read gets the parent's) is returned as it is."""
    if "conversationId" not in payload:
        return payload
    return {snake: payload[camel] for camel, snake in ANTIGRAVITY_FIELDS if camel in payload}
#: A turn payload holds the person's prompt and the reply; read at most this much.
TURN_INPUT_BYTES = 1024 * 1024
#: What one turn may post (the backend's ``turn_capture.TEXT_MAX_CHARS``).
TEXT_MAX_CHARS = 256 * 1024


def _post_exchange(payload: dict, *, harness: str, session_id: str, home: Path, environ, post, token: str,
                   host: str | None = None):
    """Gemini CLI's ``AfterAgent``: the prompt and the final reply, as one exchange."""
    prompt, reply = payload.get("prompt"), payload.get("prompt_response")
    messages = [{"speaker": speaker, "text": text[:TEXT_MAX_CHARS]}
             for speaker, text in (("user", prompt), ("assistant", reply))
             if isinstance(text, str) and text.strip()]
    if not messages:
        return None, "skipped: no prompt"
    body = {"harness": harness, "session_id": session_id, "messages": messages,
            "retry": payload.get("stop_hook_active") is True,
            "cwd": payload.get("cwd") if isinstance(payload.get("cwd"), str) else None,
            "hook_event": payload.get("hook_event_name")}
    if host:
        body["host"] = host
    port = str(environ.get("CICADA_PORT") or "8000")
    return post(f"http://127.0.0.1:{port}/capture/turn", json.dumps(body).encode("utf-8"), token, TIMEOUT_S), None


#: G181 phase 2: a client's whole firing — read, post, flush — stays inside this, under the 5 s the hook is registered
#: with (``registry.DEFAULT_TIMEOUT_S``).
CLIENT_BUDGET_S = 4.0


#: A transcript past this size is read by a detached child (``_detach``): Cicada's extractor reads ~11 MB/s, so a
#: larger one would not finish inside :data:`CLIENT_BUDGET_S`. The child's own budget is :data:`DETACHED_BUDGET_S`.
DETACH_BYTES = 16 * 1024 * 1024
DETACHED_ENV = "CICADA_HOOK_DETACHED"
DETACHED_BUDGET_S = 120.0


def _large(path: str) -> bool:
    try:
        return Path(path).stat().st_size > DETACH_BYTES
    except (OSError, ValueError):
        return False


def _detach(payload: dict, *, harness: str, environ, host: str | None = None) -> bool:
    """Run this same hook on ``payload`` in a child that outlives the harness's wait. True when it started."""
    import subprocess

    try:
        child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--harness", harness],
                                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 env={**environ, DETACHED_ENV: "1", **({host_identity.ENV: host} if host else {})},
                                 start_new_session=True, close_fds=True)
        child.stdin.write(json.dumps(payload).encode("utf-8"))
        child.stdin.close()
        return True
    except (OSError, ValueError):
        return False


def _client_post(post, url: str, body: bytes, token: str, timeout: float) -> tuple[int | None, str]:
    """``post``, with "no answer" (refused, unreachable, timed out) as ``(None, "")`` — the spool's signal."""
    try:
        return post(url, body, token, timeout)
    except Exception:  # noqa: BLE001 - urllib's URLError / socket timeouts: the server is away
        return None, ""


def _client_capture(payload: dict, *, harness: str, session_id: str, event: str, tag: str, home: Path, environ,
                    post, log_path: Path, started: float, host: str | None = None) -> int:
    """G181 phase 2 — this machine is a client (``CICADA_API_BASE``): read the session HERE with Cicada's own
    extractor and post what it keeps to ``/capture/session`` (a turn harness posts ``/capture/turn``, as on one
    machine). A post that does not land is spooled under ``$CICADA_HOME`` and sent by a later firing; nothing is lost
    and the firing stays inside :data:`CLIENT_BUDGET_S`."""
    detached = str(environ.get(DETACHED_ENV) or "") == "1"
    budget = SESSION_END_TIMEOUT_S + 0.5 if event == "SessionEnd" else CLIENT_BUDGET_S
    deadline = started + (DETACHED_BUDGET_S if detached else budget)
    transcript = payload.get("transcript_path")
    if not detached and harness not in TURN_HARNESSES and transcript and _large(str(transcript)):
        # Reading a very long session takes longer than the harness waits for this hook: hand the same payload to a
        # child that outlives this process (its own session, nothing on our stdout) and return at once.
        if _detach(payload, harness=harness, environ=environ, host=host):
            _log(log_path, f"{tag} reading a long session in the background")
            return 0
    base, token, problem = remote_client.target(environ)
    if harness in TURN_HARNESSES:
        if event != "AfterAgent":
            _log(log_path, f"{tag} skipped: not an AfterAgent payload")
            return 0
        prompt, reply = payload.get("prompt"), payload.get("prompt_response")
        messages = [{"speaker": speaker, "text": text[:TEXT_MAX_CHARS]}
                    for speaker, text in (("user", prompt), ("assistant", reply))
                    if isinstance(text, str) and text.strip()]
        if not messages:
            _log(log_path, f"{tag} skipped: no prompt")
            return 0
        route, key, transcript_path = "/capture/turn", None, None
        body = {"harness": harness, "session_id": session_id, "messages": messages,
                "retry": payload.get("stop_hook_active") is True,
                "cwd": payload.get("cwd") if isinstance(payload.get("cwd"), str) else None,
                "hook_event": payload.get("hook_event_name")}
        offset = remote_client.utc_offset_minutes()
        if offset is not None:
            body["utc_offset_minutes"] = offset   # ruling 34: the id's day is this machine's, not the server's
    else:
        transcript_path = payload.get("transcript_path")
        if not transcript_path:
            _log(log_path, f"{tag} skipped: no transcript_path")
            return 0
        conversation, read_bytes, refused = remote_client.read_session(harness, session_id, str(transcript_path),
                                                                       host=host)
        if refused:
            _log(log_path, f"{tag} refused: {refused}")
            return 0
        route, key = "/capture/session", f"{harness}:{session_id}"
        body = {"harness": harness, "session_id": session_id, "conversation": conversation,
                "transcript_bytes": read_bytes, "cwd": payload.get("cwd"),
                "hook_event": payload.get("hook_event_name")}
        offset = remote_client.utc_offset_minutes(remote_client.first_stamp(conversation))
        if offset is not None:
            body["utc_offset_minutes"] = offset   # ruling 34: the id's day is this machine's, not the server's
        effort = payload.get("effort")
        level = effort.get("level") if isinstance(effort, dict) else None
        if isinstance(level, str) and level.strip():
            body["effort"] = level.strip()[:32]
        workspace = observe_if_needed(body["cwd"], home=home, environ=environ, harness=harness,
                                      session_id=session_id)
        if workspace is not None:
            body["workspace"] = workspace

    def size_of(path, fallback: int) -> int:
        try:
            return Path(path or "").stat().st_size
        except (OSError, ValueError):
            return fallback

    if host:
        body["host"] = host   # G228: the app the person typed into; an older server ignores the field
    if "transcript_bytes" in body:
        body["transcript_size"] = size_of(transcript_path, body["transcript_bytes"])
    # D1 (G202): what waits names the server — and, once heard, the bank — it was captured for, and goes only there.
    meant = spool.target_for(home, base)
    if problem:
        dropped = spool.put(home, route, body, key=key, transcript_path=transcript_path, target=meant)
        _log(log_path, f"{tag} spooled: {problem}" + (f" (dropped {dropped} oldest)" if dropped else ""))
        return 0

    def send(r: str, b: dict) -> tuple[int | None, str]:
        remaining = deadline - time.monotonic()
        if remaining <= 0.2:
            return None, ""
        timeout = min(TIMEOUT_S, remaining - 0.1)
        return _client_post(post, base + r, json.dumps(remote_client.with_unsent(home, b)).encode("utf-8"), token,
                            timeout)

    # A turn waits behind turns already waiting for this server, so the episode keeps their order.
    flushed = ""
    if key is None and spool.has_turns(home, base):
        # The waiting turns go first; this one follows them, or waits behind those that still cannot land — stamped
        # only after the flush, so a bank the server just refused is never written onto it (#408 review).
        sent, final, left = spool.flush(home, send, deadline=deadline, keep=remote_client.keep, size_of=size_of,
                                        base=base)
        meant = spool.target_for(home, base)
        if spool.has_turns(home, base):
            spool.put(home, route, body, target=meant)
            _log(log_path, f"{tag} queued behind waiting turns: sent {sent}, {left} waiting"
                 + remote_client.elsewhere_note(home, base))
            return 0
        flushed = f"; spool: sent {sent}, 0 waiting"
    remaining = deadline - time.monotonic()
    status, text = _client_post(post, base + route, json.dumps(remote_client.with_unsent(home, body)).encode("utf-8"),
                                token, max(0.1, min(SESSION_END_TIMEOUT_S if event == "SessionEnd" else TIMEOUT_S,
                                                    remaining - 0.2)))
    if status == 202 and key:
        # B3: "accepted" is not "written": the server was still at it, and a write that then fails, or a server that
        # restarts, would leave this session nowhere. The post stays in the spool until a send is answered with the
        # finished write; the session's own next firing replaces it, and the retrier below confirms it.
        spool.remember_bank(home, base, remote_client.bank_in(text))
        spool.put(home, route, body, key=key, transcript_path=transcript_path, target=meant, accepted=True)
        remember(home, harness, session_id, body.get("workspace"), environ=environ)
        _log(log_path, f"{tag} http 202 {_outcome(text)}".rstrip() + "; kept until the write is confirmed" + flushed)
        _retry_later(post, environ, home, harness)
        return 0
    if remote_client.landed(status):
        filed = remote_client.bank_in(text)
        spool.remember_bank(home, base, filed)
        if key:
            # The newer snapshot landed: an older one waiting for this server and the bank it was filed in is
            # obsolete. One waiting for another server — or another of this server's banks — stays (D1).
            spool.drop(home, key, base, tuple(b for b in (filed or meant.get("bank_id"),) if b))
            remember(home, harness, session_id, body.get("workspace"), environ=environ)
        line = f"{tag} http {status} {_outcome(text)}".rstrip() + flushed
        if event != "SessionEnd" and spool.pending_for(home, base):
            sent, _final, left = spool.flush(home, send, deadline=deadline, keep=remote_client.keep,
                                             size_of=size_of, base=base)
            line += f"; spool: sent {sent}, {left} waiting"
        line += remote_client.elsewhere_note(home, base)
        _log(log_path, line)
        return 0
    if remote_client.keep(status):
        dropped = spool.put(home, route, body, key=key, transcript_path=transcript_path, target=meant)
        _log(log_path, f"{tag} spooled: {remote_client.why(status)}" + (f" (dropped {dropped} oldest)" if dropped else ""))
        _retry_later(post, environ, home, harness)
        return 0
    _log(log_path, f"{tag} http {status} {_outcome(text)}".rstrip())
    return 0


#: B3: a plain client has no process of its own to send what waited. When a post did not land (or was only accepted),
#: one detached retrier is started: it sends the spool as soon as the server answers, backing off, and exits when
#: nothing waits for this server or after :data:`RETRY_LIFETIME_S`. One at a time (a lock in the spool folder). A
#: machine that keeps a copy never starts one: its backend's follower sends the spool (``replica``).
RETRY_ARG = "--retry-spool"
#: The marker the retrier itself carries, apart from :data:`DETACHED_ENV`: a long-session child (``_detach``) is
#: detached too and must still start a retrier when its post does not land, while the retrier starts no other.
RETRIER_ENV = "CICADA_HOOK_RETRIER"
RETRY_FIRST_ENV = "CICADA_SPOOL_RETRY_FIRST_S"
RETRY_FIRST_S = 20.0
RETRY_MAX_S = 300.0
RETRY_LIFETIME_S = 2 * 3600.0
#: A test shortens the retrier's life so a scratch run leaves no process behind.
RETRY_LIFETIME_ENV = "CICADA_SPOOL_RETRY_LIFETIME_S"
RETRY_BUDGET_S = 25.0
RETRY_LOCK = ".retry.lock"


def _retry_lock(home: Path):
    """The retrier's lock (an open fd holding it), or None when another retrier has it."""

    try:
        fd = os.open(spool.spool_dir(home) / RETRY_LOCK, os.O_WRONLY | os.O_CREAT, 0o600)
    except OSError:
        return None
    try:
        oslock.flock(fd, oslock.LOCK_EX | oslock.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _retry_later(post, environ, home: Path, harness: str) -> bool:
    """Start the detached retrier when this machine is a plain client and none runs. Only for the real network
    ``post`` (a test's injected one never starts a process). True when one was started."""

    if post is not _client_send or not remote_client.is_client(environ) or str(environ.get(RETRIER_ENV) or "") == "1":
        return False
    if str(environ.get("CICADA_SPOOL_RETRY") or "").strip().lower() == "off":
        return False
    fd = _retry_lock(home)
    if fd is None:
        return False                    # one is running: it will see this entry
    try:
        oslock.flock(fd, oslock.LOCK_UN)  # the child takes it
    finally:
        os.close(fd)
    try:
        import subprocess

        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), RETRY_ARG, "--harness", harness],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**{k: v for k, v in environ.items() if k != DETACHED_ENV}, RETRIER_ENV: "1"},
                         start_new_session=True, close_fds=True)
        return True
    except (OSError, ValueError):
        return False


def retry_spool(environ, *, home: Path | None = None, post=None, sleep=time.sleep, lifetime: float | None = None) -> int:
    """The detached retrier's loop: wait, send what waits for this server, repeat with a longer wait until nothing
    waits for it. Returns the number of posts that landed."""
    home = home or Path(environ.get("CICADA_HOME") or (Path.home() / ".cicada"))
    fd = _retry_lock(home)
    if fd is None:
        return 0
    landed = 0
    try:
        try:
            delay = float(environ.get(RETRY_FIRST_ENV) or RETRY_FIRST_S)
        except ValueError:
            delay = RETRY_FIRST_S
        if lifetime is None:
            try:
                lifetime = float(environ.get(RETRY_LIFETIME_ENV) or RETRY_LIFETIME_S)
            except ValueError:
                lifetime = RETRY_LIFETIME_S
        end = time.monotonic() + min(lifetime, RETRY_LIFETIME_S)
        while time.monotonic() < end:
            base, _token, problem = remote_client.target(environ)
            if problem or not spool.waiting(home, base)["here"]:
                break                   # nothing (more) waits for this server, or it cannot be sent to
            sleep(delay)
            result = remote_client.flush_waiting(home, environ, budget=RETRY_BUDGET_S, post=post, surface="retry")
            if result:
                landed += result[0]
            delay = min(delay * 2, RETRY_MAX_S)
    finally:
        os.close(fd)
    return landed


def _default_post(url: str, body: bytes, token: str, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - loopback only
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        # A 4xx/5xx is an outcome to log (the endpoint's enum refusal reason
        # rides in ``detail``), not a hook failure.
        return exc.code, exc.read().decode("utf-8", "replace")


def _client_send(url: str, body: bytes, token: str, timeout: float) -> tuple[int | None, str]:
    return remote_client.send(url, body, token, timeout)


def _log(path: Path, message: str) -> None:
    """Append one line, 0600, rotating once past :data:`LOG_MAX_BYTES`.
    A log failure must never become a hook failure — swallow ``OSError``."""
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
            os.replace(path, path.with_suffix(".log.1"))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {message}\n".encode("utf-8"))
        finally:
            os.close(fd)
    except OSError:
        pass


def _ms(since: float) -> str:
    return f"{round((time.monotonic() - since) * 1000)}ms"


def _no_answer(exc: BaseException, timeout: float) -> str:
    """What the log says when the backend did not answer: a timeout by its budget, anything else by its class and
    reason (``Connection refused``) — never a path or a body."""
    reason = getattr(exc, "reason", None)
    if isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError):
        return f"timed out at {timeout:g}s"
    return f"{type(exc).__name__}: {reason if reason is not None else exc}"


#: The route a local capture's spooled request goes back to; a client's ``/capture/session`` entries are never sent
#: by :func:`_flush_local`.
LOCAL_ROUTE = remote_client.LOCAL_ROUTE
#: At most this many waiting sessions are sent by one firing: after a long outage the backlog drains over a few
#: replies instead of holding one reply's hook for its whole budget.
LOCAL_FLUSH_MAX = 3


def _spool_local(home: Path, fields: dict, *, key: str, base: str, accepted: bool = False) -> None:
    """Keep a local capture request that got no answer (one entry per session, the newest — ``hook_spool``). The
    entry holds the hook's own fields: the transcript's path, never its words. ``accepted``: the backend answered 202
    (B3) — kept until a later send is answered with the finished write."""
    try:
        spool.put(home, LOCAL_ROUTE, fields, key=key, target={"base": base, "bank_id": None}, accepted=accepted)
    except OSError:
        pass


def _flush_local(home: Path, post, token: str, *, base: str, key: str, event: str, started: float,
                 keep_own: bool = False) -> str:
    """After a local capture landed: its own waiting entry is obsolete (unless the backend only accepted it,
    ``keep_own``: it waits for the write's confirmation), and any other session's that waits is sent while the firing's
    budget lasts (never on SessionEnd, whose budget is the harness's exit). Returns the log suffix."""
    if not (Path(home) / "spool" / "capture").is_dir():
        return ""             # nothing ever waited: no folder is made on a machine that never needed one
    try:
        if not keep_own:
            spool.drop(home, key, base)
        if event == "SessionEnd":
            return ""
        paths = [p for p in spool.entries(home) if p.name.startswith("s-")]
    except OSError:
        return ""
    sent = left = 0
    for path in paths:
        stamp = spool.signature(path)      # which file is sent: a newer snapshot landing during the post is not marked
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        target = entry.get("target") if isinstance(entry, dict) else None
        if entry.get("route") != LOCAL_ROUTE or not isinstance(target, dict) \
                or not spool.same_server(target.get("base"), base):
            continue          # a client's entry, or one for another port: never sent from here
        if not spool.due(entry) or (keep_own and entry.get("key") == key):
            continue          # accepted a moment ago (its write is still finishing), or this firing's own
        remaining = started + CLIENT_BUDGET_S - time.monotonic()
        if remaining <= 0.5 or sent >= LOCAL_FLUSH_MAX:
            left += 1
            continue
        try:
            status, _text = post(base + LOCAL_ROUTE, json.dumps(entry.get("body") or {}).encode("utf-8"), token,
                                 min(TIMEOUT_S, remaining - 0.3))
        except Exception:  # noqa: BLE001 - still no answer: it keeps waiting
            left += 1
            break
        if status == 202:
            spool.accept(path, entry, stamp)   # accepted, not written: it stays until a send is answered with the write
            left += 1
        elif remote_client.landed(status) or not remote_client.keep(status):
            sent += 1 if remote_client.landed(status) else 0
            if spool.remove(path, stamp) and not remote_client.landed(status):
                # landed, or refused for good (the transcript is gone): never resent — unless a newer firing of the
                # session replaced the entry during the post. A refusal is counted, like the home's (never silent).
                spool.count_rejected(home)
        else:
            left += 1
    return f"; spool: sent {sent}, {left} waiting" if sent or left else ""


def _outcome(text: str) -> str:
    try:
        parsed = json.loads(text)
        outcome = parsed.get("status") or parsed.get("detail") or ""
        # A validation error's `detail` is a list that echoes the request — the
        # person's words, for a turn — so only a plain string reason is logged.
        outcome = outcome if isinstance(outcome, str) else "invalid request"
        if parsed.get("redirectedFrom"):
            # R-CS12: the demo bank was open, so the backend saved this
            # session into a real bank — say which (a name, never a path).
            outcome += f" into {parsed.get('bank')} (the demo memory is open)"
        return outcome
    except (ValueError, AttributeError):
        return ""


def _memory_notes(environ, *, harness: str, event: str, tag: str, log_path: Path, spawn=None) -> None:
    """Ruling 43: after a Claude Code Stop or PreCompact, start a detached sweep of the agent's memory notes when one
    changed (``memory_notes.maybe_start``: a stat of each note, never a read here). Never fails the hook."""
    try:
        started = memory_notes.maybe_start(environ, harness=harness, event=event, spawn=spawn)
    except Exception as exc:  # noqa: BLE001 - the harness must never see a failure
        started = f"memory notes: error: {type(exc).__name__}"
    if started:
        _log(log_path, f"{tag} {started}")


def main(argv=None, *, stdin=None, stdout=None, environ=None, post=None, log_path=None, token_path=None,
         memory_spawn=None) -> int:
    """Forward the harness payload; return 0 unconditionally.

    Every collaborator is injectable (``stdin``, ``environ``, ``post``,
    ``log_path``, ``token_path``) so the tests exercise the whole path with no
    network and no real home directory (R14).
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    environ = os.environ if environ is None else environ
    stdin = sys.stdin if stdin is None else stdin
    post = _default_post if post is None else post
    home = Path(environ.get("CICADA_HOME") or (Path.home() / ".cicada"))
    log_path = log_path or home / "logs" / "capture.log"
    token_path = token_path or home / "api_token"
    started = time.monotonic()

    if RETRY_ARG in argv:
        try:
            retry_spool(environ, home=home)
        except Exception as exc:  # noqa: BLE001 - a background retry never fails a session
            _log(log_path, f"retry-spool error: {type(exc).__name__}")
        return 0

    harness = "claude-code"
    if "--harness" in argv:
        try:
            harness = argv[argv.index("--harness") + 1]
        except IndexError:
            pass
    tag = f"{harness} ? ?"
    turn_harness = harness in TURN_HARNESSES
    if harness in JSON_STDOUT_HARNESSES:
        # Gemini CLI and Antigravity parse a hook's stdout as JSON; an empty object changes nothing.
        stdout = sys.stdout if stdout is None else stdout
        try:
            stdout.write("{}\n")
            stdout.flush()
        except (OSError, ValueError):
            pass
    try:
        if str(environ.get("CICADA_CAPTURE", "")).strip().lower() == "off":
            _log(log_path, f"{tag} skipped: CICADA_CAPTURE=off")
            return 0
        try:
            raw = stdin.read(TURN_INPUT_BYTES + 1) if turn_harness else stdin.read()
            if turn_harness and len(raw.encode("utf-8")) > TURN_INPUT_BYTES:
                _log(log_path, f"{tag} skipped: payload too large")
                return 0
            payload = json.loads(raw or "{}")
        except ValueError:
            _log(log_path, f"{tag} skipped: stdin is not JSON")
            return 0
        if not isinstance(payload, dict):
            _log(log_path, f"{tag} skipped: stdin is not an object")
            return 0
        if harness == "antigravity":
            payload = antigravity_payload(payload)
        session_id = str(payload.get("session_id") or "")
        event = str(payload.get("hook_event_name") or "")
        event = event if event in EVENTS else "other"
        host = host_identity.detect(environ)
        tag = f"{harness} {session_id[:8] or '?'} {event}" + (f" via {host}" if host else "")
        transcript_path = payload.get("transcript_path")
        if remote_client.captures_elsewhere(environ):   # a client's server, or a copy's home (G132 phase 1 B)
            if not session_id:
                _log(log_path, f"{tag} skipped: no session_id")
                return 0
            outcome = _client_capture(payload, harness=harness, session_id=session_id, event=event, tag=tag,
                                      home=home, environ=environ,
                                      post=post if post is not _default_post else _client_send,
                                      log_path=log_path, started=started, host=host)
            _memory_notes(environ, harness=harness, event=event, tag=tag, log_path=log_path, spawn=memory_spawn)
            return outcome
        if turn_harness:
            if not session_id or event != "AfterAgent":
                _log(log_path, f"{tag} skipped: not an AfterAgent payload")
                return 0
            try:
                token = token_path.read_text(encoding="utf-8").strip()
            except OSError:
                token = ""
            if not token:
                _log(log_path, f"{tag} skipped: no api_token at {token_path.name}")
                return 0
            answer, skipped = _post_exchange(payload, harness=harness, session_id=session_id, home=home,
                                             environ=environ, post=post, token=token, host=host)
            if skipped:
                _log(log_path, f"{tag} {skipped}")
                return 0
            status, text = answer
            _log(log_path, f"{tag} http {status} {_outcome(text)}".rstrip())
            return 0
        if not session_id or not transcript_path:
            _log(log_path, f"{tag} skipped: no transcript_path")
            return 0
        try:
            token = token_path.read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
        if not token:
            _log(log_path, f"{tag} skipped: no api_token at {token_path.name}")
            return 0
        port = str(environ.get("CICADA_PORT") or "8000")
        url = f"http://127.0.0.1:{port}/capture/transcript"
        fields = {
            "harness": harness,
            "session_id": session_id,
            "transcript_path": str(transcript_path),
            "cwd": payload.get("cwd"),
            "hook_event": payload.get("hook_event_name"),
        }
        if host:
            fields["host"] = host
        effort = payload.get("effort")
        workspace = observe_if_needed(fields["cwd"], home=home, environ=environ, harness=harness,
                                      session_id=session_id)
        if workspace is not None:
            fields["workspace"] = workspace
        level = effort.get("level") if isinstance(effort, dict) else None
        if isinstance(level, str) and level.strip():
            # Round 4 D1 (C1): the reasoning effort of the reply this Stop fired
            # after, so the last turn has it even when its transcript line does
            # not. Only this one field is added; the backend validates it.
            fields["effort"] = level.strip()[:32]
        body = json.dumps(fields).encode("utf-8")
        timeout = SESSION_END_TIMEOUT_S if event == "SessionEnd" else TIMEOUT_S
        base = f"http://127.0.0.1:{port}"
        key = f"{harness}:{session_id}"
        sent_at = time.monotonic()
        try:
            status, text = post(url, body, token, timeout)
        except Exception as exc:  # noqa: BLE001 - refused, unreachable or timed out: no answer, never a crash
            # 2026-10-29: a timeout is "no answer", not an error — the backend often finished the write a moment
            # later. Either way the request (a path, never the transcript) waits in the spool and a later firing of
            # any session sends it again, so a session's last turn is not left to a Stop that may never come.
            _spool_local(home, fields, key=key, base=base)
            _log(log_path, f"{tag} no answer ({_no_answer(exc, timeout)}) after {_ms(sent_at)}; spooled for a later "
                           "firing")
        else:
            line = f"{tag} http {status} {_outcome(text)}".rstrip() + f" in {_ms(sent_at)}"
            if remote_client.landed(status):
                remember(home, harness, session_id, workspace, environ=environ)
                accepted = status == 202
                if accepted:
                    # B3: accepted is not written. A backend that fails the write, or restarts, after this answer would
                    # leave the session's last turn nowhere; keep the request until a send says it was written.
                    _spool_local(home, fields, key=key, base=base, accepted=True)
                    line += "; kept until the write is confirmed"
                line += _flush_local(home, post, token, base=base, key=key, event=event, started=started,
                                     keep_own=accepted)
            elif status is not None and status >= 500:
                _spool_local(home, fields, key=key, base=base)   # the backend failed this one: a later firing resends
                line += "; spooled for a later firing"
            _log(log_path, line)
        _memory_notes(environ, harness=harness, event=event, tag=tag, log_path=log_path, spawn=memory_spawn)
    except Exception as exc:  # noqa: BLE001 - the harness must never see a failure
        _log(log_path, f"{tag} error: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
