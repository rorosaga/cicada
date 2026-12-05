"""The one question every process outside the backend asks: "does Sleep hold the pages right now?" (write_gate2).

The flag lives in the backend's memory (`sleep_cycle.is_writing`), so the stdio MCP server, the command line and the
recovery tools ask over loopback. They used to ask for the whole ``GET /sleep/status`` (queue walk, git log, the Sleep
page's meters): ~1 s idle, seconds under load, so a 2 s timeout read as "unknown" and a write was refused while Sleep
was idle. The question is now ``GET /sleep/status?brief=1`` (the flag, from memory), and every caller shares this one
copy of the asking, so none of them can disagree about what a timeout, a refusal or a missing backend means.

Answers: ``running`` (Sleep holds the pages), ``idle``, ``unknown`` (a backend that did not answer in time), ``down``
(nothing listens: no backend means no cycle), ``error`` (it answered with an HTTP error or a body that is not the
answer). A caller decides what ``unknown`` and ``down`` mean for its own write:
the stdio door refuses on unknown (its probe is its only gate) and writes on down or error; a recovery tool writes only
on idle.
The backend's own routes never come here: `write_admission` is the authority for them.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request

RUNNING, IDLE, UNKNOWN, DOWN, ERROR = "running", "idle", "unknown", "down", "error"

#: The first ask is quick; a loaded backend that missed it gets one patient ask (4-11 s measured on 2026-12-04).
QUICK_S = 2.0
PATIENT_S = 15.0

BRIEF = "/sleep/status?brief=1"


def _running(body: dict) -> bool:
    # `writing` (G177) is "Sleep holds the bank's pages": a drain between batches is running but not writing, and a
    # claim committed then is not swept into a batch commit. An older backend sends only `status`.
    return bool(body["writing"]) if "writing" in body else body.get("status") == "running"


def ask(backend_url: str, headers: dict[str, str], timeout: float, *, need_writing: bool = False) -> str:
    """One ask. A timeout is ``unknown``, never ``running``; a refused connection is ``down``; any other failure
    (an HTTP error, a body that is not JSON) is ``error``: the caller decides (the stdio door reads it as idle, so a
    probe never blocks a write on a backend that is not holding the pages). ``need_writing``: an answer without the
    ``writing`` key (an older backend) is ``error``, for a caller that fails closed."""
    req = urllib.request.Request(f"{backend_url}{BRIEF}", headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if need_writing and not (isinstance(body, dict) and "writing" in body):
                return ERROR
            return RUNNING if _running(body) else IDLE
    except (TimeoutError, socket.timeout):
        return UNKNOWN
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            return UNKNOWN
        return DOWN if isinstance(exc.reason, ConnectionRefusedError) else ERROR
    except Exception:  # noqa: BLE001 — a probe never raises into a write
        return ERROR


def state(backend_url: str, headers: dict[str, str]) -> str:
    """Ask quickly; if that timed out, ask once more, patiently. Still nothing → ``unknown``."""
    answer = ask(backend_url, headers, QUICK_S)
    return ask(backend_url, headers, PATIENT_S) if answer == UNKNOWN else answer
