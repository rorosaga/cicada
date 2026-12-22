#!/usr/bin/env python3
"""Cicada implicit-recall hook (G149): the read side of G105's Stop hook.

Registered by ``install.sh`` (and by the app's the Agents page → Remembers
automatically) under ``hooks.SessionStart`` AND ``hooks.UserPromptSubmit`` in
``~/.claude/settings.json`` and ``~/.codex/hooks.json`` as::

    "<venv python>" "<repo>/api/hooks/recall.py" --harness claude-code

One command for both events: the harness's own stdin names the event
(``hook_event_name``, a common input field in Claude Code; Codex's
``SessionStartCommandInput`` / ``UserPromptSubmitCommandInput``, openai/codex
``codex-rs/hooks/src/schema.rs`` @ c098f97). This script POSTs the event, the
session id, for SessionStart the harness's ``source`` (G110), and, for UserPromptSubmit only, the prompt (``prompt`` in both
harnesses, windowed exactly as ``hook_recall.prompt_window`` reads it) to
``POST /capture/hook-context`` as a JSON body, never a query string. It
prints ``{"hookSpecificOutput": {"hookEventName": …, "additionalContext": …}}``
when the backend has something to say, the one output shape both harnesses
parse (Claude Code's hook reference, read 2026-09-24; Codex's
``output_parser.rs``). Otherwise it prints nothing.

It never blocks and never erases a prompt: exit 0 always, never 2 (exit 2 on
UserPromptSubmit blocks the prompt and erases it). The one request has a
0.9 s timeout, so the whole script stays under about a second; the backend
holds itself to 300 ms and answers "nothing" past that (R-H6).

``CICADA_RECALL=off`` exits before any request: the person's switch, and every CLI Cicada itself spawns (with
``CICADA_CAPTURE=off``, G105 R8). 2026-10-23: ``CICADA_CAPTURE=off`` alone no longer silences recall — capture and
recall are different consents (saving a session vs. reading memory into it), so a test or worker session run with
capture off can now show the start-of-session note, while Cicada's own spawns set both and stay silent on both
(``connections.base.scrubbed_env``), so Sleep's own model calls never get memory injected. A Codex
sub-agent's prompt (``agent_id`` set) is the parent agent talking, not the
person, and is skipped (R-H15).

One line per firing goes to ``~/.cicada/logs/recall.log`` (0600, rotated at
1 MB): the time, the harness, the session id's first 8 characters, the event,
the HTTP status, the backend's reason enum, the number of pages and the
latency. It NEVER holds the prompt, a page id or a response body (FastAPI's
422 echoes its input). An error line names the exception class only, because
a message can carry the input (R-H10).

Antigravity (``--harness antigravity``, registered by the Antigravity plugin Cicada builds): its hooks send camelCase
and have no prompt event. ``SessionStart`` is the session start; ``PreInvocation`` fires before every model call, so
only its first in a turn (``invocationNum`` 0) is read as the person's prompt, taken from ``lastUserInput``. Antigravity
reads a hook's stdout as JSON and takes a note as an injected system message
(``{"injectSteps": [{"systemMessage": {"systemMessage": …}}]}``), which its log keeps as a step of its own — so the
capture never reads Cicada's note back as the person's words. With nothing to say this script prints ``{}``. Verified
against agy 1.5.18 (2026-11-30).

Stdlib only, run by path: a hook has no cwd guarantee and no venv on its
``sys.path``, so nothing here imports ``api.*`` (G105 R14).
"""

from __future__ import annotations

import os
import sys

if __name__ == "__main__":   # a tool's event comes often and ends here, before the rest is loaded (`at_work.py`)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import at_work

    _INPUT = at_work.standard_input()

import io
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import hook_os  # noqa: F401 — stdlib sibling: on Windows, UTF-8 and LF before anything is read or printed (G187)
from workspace_identity import observe_if_needed, remember  # stdlib sibling, run by path

TIMEOUT_S = 0.9
LOG_MAX_BYTES = 1024 * 1024
HEAD_CHARS = 6000
TAIL_CHARS = 2000
EVENTS = {"SessionStart": "session_start", "UserPromptSubmit": "user_prompt_submit",
          "Interrupt": "turn_interrupted", "StopFailure": "turn_failed", "AtWork": "at_work"}
#: Ruling 119 (2): a turn that ended with no reply, or one still under way (`at_work.py`). Which app, which session and which event leave this script, never
#: the rest of the payload (a path, a folder, the error's words); the backend's clock is the time. Nothing is printed.
TURN_TIMES = ("turn_interrupted", "turn_failed", "at_work")


def antigravity_payload(payload: dict) -> dict:
    """An Antigravity hook payload as the fields this script reads. A ``PreInvocation`` after the turn's first model
    call is no event (``hook_event_name`` left empty): the agent working, not the person asking."""
    event = payload.get("hookEventName")
    if event == "PreInvocation":
        event = "UserPromptSubmit" if payload.get("invocationNum") in (0, None) else ""
    return {"session_id": payload.get("conversationId"), "hook_event_name": event, "cwd": payload.get("cwd"),
            "model": payload.get("modelName"), "prompt": payload.get("lastUserInput")}


def antigravity_output(context: str | None, shown: str | None) -> dict:
    """The note as Antigravity takes it: a system message the agent reads; the line the person sees, when there is
    one, as the message's ``user_markdown`` (Antigravity shows it in place of the note)."""
    if not (isinstance(context, str) and context.strip()):
        return {}
    message: dict = {"systemMessage": context}
    if isinstance(shown, str) and shown.strip():
        message["metadata"] = {"user_markdown": shown}
    return {"injectSteps": [{"systemMessage": message}]}
_REASON_RE = re.compile(r"[a-z_]{1,32}")


def _default_post(url: str, body: bytes, token: str, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    import hook_client  # stdlib sibling: no proxy, and no redirect followed with the token (G181 phase 2)

    try:
        with hook_client.opener().open(req, timeout=timeout) as resp:  # noqa: S310 - loopback or the person's server
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        # A 4xx body can echo the prompt back (FastAPI's 422): never read it.
        return exc.code, ""


SOCKET_PATH = ("sockets", "hook-recall.sock")   # `hook_worker.socket_path`, restated: this script imports nothing


def _unix_post(sock: Path, body: bytes, token: str, timeout: float) -> tuple[int, str]:
    """``POST /capture/hook-context`` to the backend's recall process over its unix socket (``api.hook_server``).
    Raises ``OSError`` when nobody answers there, so the caller can ask the backend itself."""
    import http.client
    import socket

    class _Conn(http.client.HTTPConnection):
        def connect(self) -> None:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(timeout)
            try:
                s.connect(str(sock))
            except OSError:
                s.close()
                raise
            self.sock = s

    conn = _Conn("localhost", timeout=timeout)
    try:
        conn.request("POST", "/capture/hook-context", body=body,
                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        resp = conn.getresponse()
        # A 4xx body can echo the prompt back (FastAPI's 422): never read it.
        return resp.status, resp.read().decode("utf-8", "replace") if resp.status == 200 else ""
    finally:
        conn.close()


def _local_post(sock: Path):
    """The post for a hook on the backend's own machine: its recall process first (its own interpreter, so the
    backend's other work never eats the budget), then the backend's route with what is left of :data:`TIMEOUT_S` when
    the socket is not there or refuses. A recall process that answered, even slowly, is never asked twice."""
    def post(url: str, body: bytes, token: str, timeout: float) -> tuple[int, str]:
        started = time.monotonic()
        if sock.exists():
            try:
                return _unix_post(sock, body, token, timeout)
            except (ConnectionRefusedError, FileNotFoundError):
                pass   # a socket left by a process that is gone: the backend answers
        return _default_post(url, body, token, max(0.05, timeout - (time.monotonic() - started)))
    return post


def _log(path: Path, message: str) -> None:
    """Append one line, 0600, rotating once past :data:`LOG_MAX_BYTES`.
    A log failure must never become a hook failure, so ``OSError`` is swallowed."""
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


def _window(prompt: str) -> str:
    """``hook_recall.prompt_window``'s rule, restated because this script
    imports nothing: a 1 MB paste never crosses the loopback."""
    if len(prompt) <= HEAD_CHARS + TAIL_CHARS:
        return prompt
    return prompt[:HEAD_CHARS] + "\n" + prompt[-TAIL_CHARS:]


def _client(environ) -> bool:
    """G181 phase 2: ``CICADA_API_BASE`` (or, phase 3, the app's ``api_base`` file) names a backend on another machine
    (``hook_client.py``, stdlib at import)."""
    import hook_client as remote_client

    return remote_client.is_client(environ)


def agent_browser_line(environ, harness: str) -> str | None:
    """ROR-162: when the browser kept for agents is set up on this machine and the person's switch is on, point this
    session at it and say so in one line. Claude Code gets ``BU_CDP_URL``/``BU_NAME`` through its own ``CLAUDE_ENV_FILE``
    (exports run before each shell command of the session: browser-harness attaches there with no word from the agent);
    another harness gets the line with the variables to set. ``None`` when it is not set up, turned off, or the session
    already names a browser of its own (``BU_CDP_URL`` / ``BU_CDP_WS``). Never starts the browser; reads no page."""
    import agent_browser  # stdlib sibling: the one folder, port and switch

    if environ.get("BU_CDP_URL") or environ.get("BU_CDP_WS"):
        return None
    if not agent_browser.set_up(environ) or not agent_browser.for_agents(environ):
        return None
    pairs = agent_browser.harness_env()
    exported = False
    env_file = str(environ.get("CLAUDE_ENV_FILE") or "")
    if harness == "claude-code" and env_file:
        try:
            try:
                held = Path(env_file).read_text(encoding="utf-8")
            except FileNotFoundError:
                held = ""
            lines = [f"export {k}={v}" for k, v in pairs.items()]
            missing = [ln for ln in lines if ln not in held.splitlines()]
            if missing:
                with open(env_file, "a", encoding="utf-8") as fh:
                    fh.write(("" if not held or held.endswith("\n") else "\n") + "\n".join(missing) + "\n")
            exported = True
        except OSError:
            exported = False
    release = agent_browser.home(environ) / "bin" / "cicada-agent-browser"
    start = str(release) if release.is_file() else f'"{sys.executable}" "{Path(__file__).with_name("agent_browser.py")}"'
    where = agent_browser.address()
    if exported:
        how = "browser-harness already attaches to it in this session"
    else:
        how = "point browser-harness at it with " + " ".join(f"{k}={v}" for k, v in pairs.items())
    return (f"Browser: a Chrome kept for agents runs at {where} and never asks the person to allow debugging; {how}. "
            f"The person signs in there only to the sites agents may read. If it does not answer, start it: {start}")


def _off(environ, key: str) -> bool:
    return str(environ.get(key, "")).strip().lower() == "off"


def _emit(stdout, hook_event: str, line: str | None, harness: str = "") -> None:
    """Print the browser line alone, when the backend could not be asked, in the harness's own shape."""
    if line:
        out = antigravity_output(line, None) if harness == "antigravity" else \
            {"hookSpecificOutput": {"hookEventName": hook_event, "additionalContext": line}}
        stdout.write(json.dumps(out))
        stdout.flush()


def main(argv=None, *, stdin=None, stdout=None, environ=None, post=None, log_path=None, token_path=None) -> int:
    """Ask the backend for a note and print it; return 0 unconditionally.
    Every collaborator is injectable so the tests run the whole path with no
    network and no real home directory."""
    argv = list(sys.argv[1:] if argv is None else argv)
    environ = os.environ if environ is None else environ
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    post = _default_post if post is None else post
    home = Path(environ.get("CICADA_HOME") or (Path.home() / ".cicada"))
    log_path = log_path or home / "logs" / "recall.log"
    token_path = token_path or home / "api_token"

    harness = "claude-code"
    if "--harness" in argv:
        try:
            harness = argv[argv.index("--harness") + 1]
        except IndexError:
            pass
    tag = f"{harness} ?"
    browser_line, hook_event, printed = None, "", False
    if harness == "antigravity":
        # Antigravity parses a hook's stdout as JSON: something is always printed, ``{}`` when there is no note.
        real_stdout, stdout = stdout, io.StringIO()
    try:
        if _off(environ, "CICADA_RECALL"):
            _log(log_path, f"{tag} skipped: CICADA_RECALL=off")
            return 0
        try:
            payload = json.loads(stdin.read() or "{}")
        except ValueError:
            _log(log_path, f"{tag} skipped: stdin is not JSON")
            return 0
        if not isinstance(payload, dict):
            _log(log_path, f"{tag} skipped: stdin is not an object")
            return 0
        if harness == "antigravity":
            payload = antigravity_payload(payload)
        session_id = str(payload.get("session_id") or "")
        tag = f"{harness} {session_id[:8] or '?'}"
        hook_event = str(payload.get("hook_event_name") or "")
        event = EVENTS.get(hook_event)
        if event is None or not session_id:
            _log(log_path, f"{tag} skipped: not a recall event")
            return 0
        if event == "user_prompt_submit" and payload.get("agent_id"):
            _log(log_path, f"{tag} {event} skipped: a sub-agent's prompt")
            return 0
        if event in TURN_TIMES and payload.get("agent_id"):
            _log(log_path, f"{tag} {event} skipped: a sub-agent's turn")
            return 0
        if event == "session_start":
            try:
                browser_line = agent_browser_line(environ, harness)
            except Exception as exc:  # noqa: BLE001 - the browser line never costs the note
                _log(log_path, f"{tag} agent browser: {type(exc).__name__}")
        if _client(environ):
            # G181 phase 2: the backend is on another machine (CICADA_API_BASE), reached with this device's token.
            import hook_client as remote_client

            base, token, problem = remote_client.target(environ)
            if problem:
                _log(log_path, f"{tag} {event} skipped: {problem}")
                _emit(stdout, hook_event, browser_line, harness)
                return 0
            url = f"{base}/capture/hook-context"
        else:
            token = str(environ.get("CICADA_API_TOKEN") or "").strip()
            if not token:
                try:
                    token = token_path.read_text(encoding="utf-8").strip()
                except OSError:
                    token = ""
            port = str(environ.get("CICADA_PORT") or "8000")
            url = f"http://127.0.0.1:{port}/capture/hook-context"
            if post is _default_post:
                post = _local_post(home.joinpath(*SOCKET_PATH))
        if not token:
            _log(log_path, f"{tag} {event} skipped: no api_token at {token_path.name}")
            _emit(stdout, hook_event, browser_line, harness)
            return 0
        if event in TURN_TIMES:
            status, _ = post(url, json.dumps({"event": event, "harness": harness, "session_id": session_id}).encode("utf-8"),
                             token, TIMEOUT_S)
            _log(log_path, f"{tag} {event} http {status}")
            return 0
        prompt = payload.get("prompt")
        body = {
            "event": event,
            "harness": harness,
            "session_id": session_id,
            "cwd": payload.get("cwd") if isinstance(payload.get("cwd"), str) else None,
            "model": payload.get("model") if isinstance(payload.get("model"), str) else None,
            "prompt": _window(prompt) if event == "user_prompt_submit" and isinstance(prompt, str) else None,
        }
        source = payload.get("source")
        if event == "session_start" and isinstance(source, str) and source:
            # G110: how the session started (startup/resume/clear/compact/fork in
            # both harnesses). The backend sends a continuity block only for
            # startup and clear, and treats a missing value as unknown.
            body["source"] = source[:32]
        workspace = observe_if_needed(body["cwd"], home=home, environ=environ, harness=harness,
                                      session_id=session_id, startup=event == "session_start")
        if workspace is not None:
            body["workspace"] = workspace
        started = time.monotonic()
        status, text = post(url, json.dumps(body).encode("utf-8"), token, TIMEOUT_S)
        ms = int((time.monotonic() - started) * 1000)
        reason, pages, context, shown = "-", 0, None, None
        if status == 200:
            remember(home, harness, session_id, workspace, environ=environ)
            try:
                parsed = json.loads(text)
                raw = str(parsed.get("reason") or "")
                reason = raw if _REASON_RE.fullmatch(raw) else "other"
                pages = len(parsed.get("injected") or [])
                context = parsed.get("additionalContext")
                shown = parsed.get("shown")
            except (ValueError, AttributeError, TypeError):
                reason = "unparseable"
        if browser_line:
            context = f"{context.rstrip()}\n\n{browser_line}" if isinstance(context, str) and context.strip() else browser_line
        if harness == "antigravity":
            stdout.write(json.dumps(antigravity_output(context, shown)))
            printed = True
        elif isinstance(context, str) and context.strip():
            output = {"hookSpecificOutput": {"hookEventName": hook_event, "additionalContext": context}}
            if harness == "claude-code" and isinstance(shown, str) and shown.strip():
                # The line the person sees; the note itself stays between Cicada and the agent. Claude Code's common
                # hook field; Codex's parser has not been checked for it, so only this harness gets it.
                output["systemMessage"] = shown
            stdout.write(json.dumps(output))
            stdout.flush()
            printed = True
        _log(log_path, f"{tag} {event} http {status} {reason} pages={pages} {ms}ms")
    except Exception as exc:  # noqa: BLE001 - the harness must never see a failure
        _log(log_path, f"{tag} error: {type(exc).__name__}")
        if not printed:   # the backend did not answer: the browser line still reaches the session
            try:
                _emit(stdout, hook_event, browser_line, harness)
            except Exception:  # noqa: BLE001
                pass
    finally:
        if harness == "antigravity":
            try:
                real_stdout.write(stdout.getvalue() or "{}")
                real_stdout.flush()
            except (OSError, ValueError):
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main(stdin=io.StringIO(_INPUT.decode("utf-8", "replace"))))
