"""The client half of the tool door (G181 phase 2): an MCP tool call from this machine, run on the server.

When ``CICADA_API_BASE`` names a backend on another machine, the stdio MCP server never touches a local bank: every
tool goes to ``POST /tools/call`` (``api/routers/tools.py``, ``tool_door``) with this device's token, carrying the
caller's identity (the G48 session, the client's name) and the stdio process's own per-session state (skipped inbox
ids, the once-per-conversation now-view, the revisions ``cicada_pending`` listed), and gets back the same text a local
call would have produced plus the updated state. One body per tool still: the server runs the same ``mcp_tools`` body
a stdio process on the server would.

What stays on this machine is only what lives here: a picture or screenshot an agent saved is read here and sent as
base64 (the server never opens a path a client names), and ``cicada_repo_context`` probes git here, where the
repository is.

Two things ride on a call that answered (G202, the 2026-10-22 two-device test): the captures this machine's hooks left
waiting for that server are sent in the background (D3, ``hook_client.flush_waiting``), and when the server or its
bank is not the one the previous call reached — the app moved ``api_base`` while this session ran — the reply says so
once, in one line (D7, :func:`where_changed`), so an agent never switches memories without being told.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import threading
from pathlib import Path
from urllib.parse import urlsplit

from api.services import runtime_layout

DEFAULT_TIMEOUT_S = 60.0
#: Tools that may wait on a model or a fetch on the server.
SLOW_TOOLS = {"cicada_ask": 120.0, "cicada_save_url": 30.0, "cicada_record_watch": 30.0, "cicada_save_design": 60.0,
              # G252: a clone waits on git (`github_clones.GIT_TIMEOUT_S`), a test on its job
              # (`github_access.TEST_WAIT_S`).
              "cicada_github": 200.0}


class ToolClientError(RuntimeError):
    """The server did not run the call. The message is a sentence for the agent; never a token or a body.

    ``kind`` says what happened, for a caller that can do something else (the stdio server's local proxy): ``not_sent``
    (no connection, or one that failed before the request went out whole: nothing ran), ``unanswered`` (sent, then no
    answer in time or the connection dropped: a write may have run), ``http`` (the server answered ``status`` before
    running the body: nothing ran), ``answer`` (the body ran there and failed, or the answer was unreadable)."""

    def __init__(self, message: str, *, kind: str = "answer", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


def _read_picture(raw_path, cap: int) -> bytes | str:
    """An agent's own file, read on this machine by the same rule a local call uses (``mcp_tools._design_read_file``:
    refused folders by identity, a regular PNG or JPEG under the cap)."""
    from api.services import mcp_tools

    given = Path(os.path.expanduser(str(raw_path)))
    if not given.is_absolute():
        return "Not saved: give the screenshot's absolute path."
    return mcp_tools._design_read_file(given, runtime_layout.cicada_home(), cap)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _inline_specimens(holder) -> None:
    if not isinstance(holder, dict) or not isinstance(holder.get("specimens"), list):
        return
    from api.services import design_refs

    for item in holder["specimens"]:
        if isinstance(item, dict) and item.get("path") and not item.get("base64"):
            got = _read_picture(item["path"], design_refs.MAX_SPECIMEN_BYTES)
            item.pop("path", None)
            if isinstance(got, bytes):
                item["base64"] = _b64(got)


def _inline_shots(shots) -> str | None:
    from api.services import site_captures

    for shot in shots if isinstance(shots, list) else []:
        if isinstance(shot, dict) and shot.get("path") and not shot.get("base64"):
            got = _read_picture(shot["path"], site_captures.MAX_SHOT_BYTES)
            if isinstance(got, str):
                return got
            shot.pop("path", None)
            shot["base64"] = _b64(got)
    return None


def inline_files(tool: str, arguments: dict) -> dict | str:
    """The arguments with every file the agent named read here and carried as base64; a refusal sentence when a file
    cannot be read (the same sentence a local call gives)."""
    args = json.loads(json.dumps(arguments or {}))      # a deep copy of plain JSON
    if tool in ("cicada_save_design", "cicada_design_search") and args.get("image_path") \
            and not args.get("image_base64"):
        from api.services import design_refs

        got = _read_picture(args.pop("image_path"), design_refs.MAX_IMAGE_BYTES)
        if isinstance(got, str):
            return got
        args["image_base64"] = _b64(got)
    if tool == "cicada_save_design":
        _inline_specimens(args.get("tokens"))
        paths = args.pop("more_image_paths", None)
        if isinstance(paths, list) and paths:   # a save's other pictures (G196, 2026-12-05), carried like the first
            from api.services import design_refs

            carried = list(args.get("more_images_base64") or [])
            for path in paths[:design_refs.MAX_MORE_IMAGES]:
                got = _read_picture(path, design_refs.MAX_IMAGE_BYTES)
                if isinstance(got, str):
                    return got
                carried.append(_b64(got))
            args["more_images_base64"] = carried
    if tool == "cicada_record_capture":
        refusal = _inline_shots(args.get("shots"))
        if refusal:
            return f"Not recorded: {refusal.removeprefix('Not saved: ').rstrip('.')}."
        _inline_specimens(args.get("design"))
        for page in args.get("pages") if isinstance(args.get("pages"), list) else []:
            if isinstance(page, dict):
                if _inline_shots(page.get("shots")):
                    page["shots"] = []          # one unreadable page drops its pictures, never the visit
                _inline_specimens(page.get("design"))
    return args


def local_token(environ=os.environ) -> str:
    """This computer's own backend's token (``CICADA_API_TOKEN``, else ``$CICADA_HOME/api_token``)."""
    token = (environ.get("CICADA_API_TOKEN") or "").strip()
    if token:
        return token
    try:
        return (runtime_layout.cicada_home(environ) / "api_token").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def timeout_for(tool: str) -> float:
    """How long a call to ``tool`` waits for its answer."""
    return SLOW_TOOLS.get(tool, DEFAULT_TIMEOUT_S)


def call(tool: str, arguments: dict, *, caller: dict, state: dict, surface: str = "mcp", options: dict | None = None,
         environ=os.environ, timeout: float | None = None, local: bool = False, headers: dict | None = None) -> dict:
    """POST one call to the server's tool door; the decoded answer ``{text, code, data, state, error}``. ``local``
    (G132 phase 1 B): this computer's own backend instead, which keeps a copy and sends the write to its home.
    ``headers``: extra request headers (the bank a local call is for, ``bank_binding``)."""
    import urllib.error
    import urllib.request

    if local:
        base, token = runtime_layout.local_backend_url(environ), local_token(environ)
    else:
        try:
            base = runtime_layout.api_base(environ)
        except ValueError as exc:
            raise ToolClientError(f"Cicada's server address is not usable: {exc}.") from None
        token = runtime_layout.client_token(environ)
    local_auth_off = local and (environ.get("CICADA_API_AUTH") or "").strip().lower() in ("off", "0", "false", "no")
    if not token and local and not local_auth_off:
        raise ToolClientError("This computer's Cicada backend has no token yet; open the Cicada app once.")
    if not token and not local:
        raise ToolClientError("This device has no Cicada token (CICADA_API_TOKEN or ~/.cicada/device_token). "
                              "The person issues one on the server with `cicada device add`.")
    body = json.dumps({"tool": tool, "arguments": arguments or {}, "caller": caller, "state": state,
                       "surface": surface, "options": options or {}}).encode("utf-8")
    sent = {**(headers or {}), "Content-Type": "application/json"}
    if token:
        sent["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{base}/tools/call", data=body, method="POST", headers=sent)
    opener = runtime_layout.opener()   # no proxy, and no redirect followed with this device's token
    try:
        with opener.open(req, timeout=timeout or timeout_for(tool)) as resp:
            answer = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        redirected = runtime_layout.redirect_text(exc)
        if redirected:
            raise ToolClientError(redirected, kind="http", status=exc.code) from None
        if exc.code in (401, 403):
            raise ToolClientError("Cicada's server did not accept this device's token; the person may have "
                                  "revoked it (`cicada device list` on the server).", kind="http",
                                  status=exc.code) from None
        detail = ""
        try:
            parsed = json.loads(exc.read().decode("utf-8"))
            detail = parsed.get("detail") if isinstance(parsed.get("detail"), str) else ""
        except Exception:  # noqa: BLE001
            pass
        raise ToolClientError(detail or f"Cicada's server could not run this (HTTP {exc.code}).", kind="http",
                              status=exc.code) from None
    except (urllib.error.URLError, ConnectionError, OSError) as exc:
        # urllib wraps what fails while connecting and sending (`URLError`): the request never went out whole, so
        # nothing ran. A failure after it went out (no answer in time, the connection dropped) may have run there.
        kind = "not_sent" if isinstance(exc, urllib.error.URLError) else "unanswered"
        raise ToolClientError(_no_answer_text(tool, exc), kind=kind) from None
    except ValueError:
        raise ToolClientError("Cicada's server answered something that is not JSON.") from None
    if not isinstance(answer, dict):
        raise ToolClientError("Cicada's server answered something unexpected.")
    if local:
        return answer
    _flush_spool_soon(environ)
    bank = answer.get("bank") if isinstance(answer.get("bank"), str) else ""
    ident = answer.get("bankId") if isinstance(answer.get("bankId"), str) else ""
    notice = where_changed((host_of(base), bank, ident or bank))
    if notice and isinstance(answer.get("text"), str):
        answer["text"] = f"{notice}\n\n{answer['text']}"
    return answer


def host_of(base: str) -> str:
    """What may be said about a server: its host, with its port when it has one — never a path or a token."""
    try:
        parts = urlsplit(base)
        host = parts.hostname or ""
        return f"{host}:{parts.port}" if host and parts.port else host or "the server"
    except ValueError:
        return "the server"


#: This MCP session's memory as of its last call: ``(where, bank name, identity)`` — where is a server's host or
#: :data:`THIS_MACHINE`. Per process, so per conversation; a `cicada` command is one call and never sees a switch.
_LAST_WHERE: tuple[str, str, str] | None = None
_WHERE_LOCK = threading.Lock()
THIS_MACHINE = "this machine"


def where_changed(where: tuple[str, str, str]) -> str | None:
    """D7 (G202): one line when this call's memory is not the previous call's — another server, or another bank on it
    (compared by id when the server gives one) — else None. The first call says nothing: the handshake named it."""
    global _LAST_WHERE
    with _WHERE_LOCK:
        before, _LAST_WHERE = _LAST_WHERE, where
    if before is None or (before[0], before[2]) == (where[0], where[2]):
        return None

    def label(w: tuple[str, str, str]) -> str:
        return f"{w[0]}/{w[1]}" if w[1] else w[0]

    return (f"Cicada: memory now comes from {label(where)}, not {label(before)}. What you recalled earlier in "
            "this conversation came from the other one.")


def _flush_spool_soon(environ) -> None:
    """D3 (G202): the server just answered, so what the hooks left waiting for it goes now, in the background — the
    reply never waits on it. One flusher at a time (``hook_spool``'s lock); never raises."""
    try:
        from api.hooks import hook_client

        home = runtime_layout.cicada_home(environ)
        if not hook_client.spool_module().pending(home):
            return
    except Exception:  # noqa: BLE001
        return

    def run():
        try:
            hook_client.flush_waiting(home, environ, surface="mcp")
        except Exception:  # noqa: BLE001 - a flush is never worth a failed tool call
            pass

    threading.Thread(target=run, name="cicada-spool-flush", daemon=True).start()


NOT_REACHED_TEXT = ("Cicada's server could not be reached. Nothing was read or written; try again when it is "
                    "reachable.")
TIMED_OUT_READ_TEXT = "Cicada's server did not answer in time. Nothing was written; try again."
TIMED_OUT_WRITE_TEXT = ("Cicada's server did not answer in time, and it may still have written this: check before "
                        "trying again (a repeated save is a second copy).")


def _no_answer_text(tool: str, exc: BaseException) -> str:
    """Backend hunt (2026-10-16): only a connection that was never made proves nothing was written. A request sent and
    not answered in time may have run to completion on the server, so a tool that writes says so — an agent that
    retries a `cicada_save_episode` on "nothing was written" saves it twice."""
    reason = getattr(exc, "reason", exc)
    timed_out = isinstance(reason, (socket.timeout, TimeoutError)) or isinstance(exc, (socket.timeout, TimeoutError))
    if not timed_out:
        return NOT_REACHED_TEXT
    try:
        from api.services import cli_map

        row = cli_map.by_tool().get(tool)
        writes = row is None or row.mutates
    except Exception:  # noqa: BLE001 — unknown reads as "may have written": the safe sentence
        writes = True
    return TIMED_OUT_WRITE_TEXT if writes else TIMED_OUT_READ_TEXT
