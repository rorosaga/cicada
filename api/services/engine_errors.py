"""G74(a) — the failure taxonomy for the `claude -p` Sleep engine.

The rung's failures are subprocess-shaped, so nothing above it can branch on
litellm exception types (``entity_extractor._EXTRACT_RETRYABLE`` matched
*nothing* and gave a CLI failure zero retries). These failure types are the
contract every layer above branches on: the extractor's retry tuple, its
per-episode classifier, the resolver's failure-vs-uncertainty split, and the
Sleep page's honest engine copy.

Only failure classes and transport-message detection, with stdlib imports — this module is safe to
import from anywhere, including ``providers`` at seam-resolution time.
"""
from __future__ import annotations

import re


class EngineError(Exception):
    """Base: the Sleep engine could not answer. Never a model's opinion."""


class EngineUnavailable(EngineError):
    """The engine cannot be reached at all: binary missing, signed out, or
    stdout that isn't the JSON envelope. Not retryable — retrying a signed-out
    CLI 200 times is just 200 spawns."""


class EngineKeyRefused(EngineUnavailable):
    """The provider refused the stored API key (a 401 or 403 on a key). Its own class so Ask and Sleep say "the API
    key was refused" rather than "isn't signed in" (2026-12-05: a key refused overnight read as a sign-out)."""


class EngineBlocked(EngineUnavailable):
    """The provider refused where the request came from (a region, a VPN, a proxy's block page): the key and the
    sign-in are not the fault."""


class EngineSignedOut(EngineUnavailable):
    """The person chose to sign in for the API and this machine holds no sign-in (no profile, or an unreadable one)."""


class EngineSignInExpired(EngineUnavailable):
    """The person's API sign-in was refused or could no longer be renewed: they sign in again."""


class EngineTimeout(EngineError):
    """The subprocess exceeded its wall-clock budget (rc 124)."""


class EngineThrottled(EngineError):
    """The plan is rate-limited right now. Trips the circuit breaker: after
    the first one the cycle stops cleanly rather than re-hitting it once per
    remaining episode.

    ``resets_at`` (R-E12): the vendor's own unix reset time when a rate-limit
    signal carried one — measured, never estimated."""

    def __init__(self, *args, resets_at: int | None = None):
        super().__init__(*args)
        self.resets_at = resets_at


class EngineExhausted(EngineError):
    """``terminal_reason: budget_exhausted`` — the plan window is spent.

    ``resets_at`` (R-E12): the vendor's own unix reset time when a rate-limit
    signal carried one — measured, never estimated."""

    def __init__(self, *args, resets_at: int | None = None):
        super().__init__(*args)
        self.resets_at = resets_at


class SpendLimitReached(EngineExhausted):
    """The person's spending limit (``sleep_spend``): this call was never sent, so it cost nothing and is nobody's
    failure. A read goes back to wait; a paid step past the line stops the way it stops at a plan's limit."""


class EngineOverage(EngineExhausted):
    """The plan's included usage is spent and the CLI is billing (or would
    bill) extra usage the person has not opted into — G117's explicit choice,
    R-E12/R-E13. Never retried; stops the cycle like an exhaustion."""


class EngineModelNotFound(EngineError):
    """The model id/alias is unusable. A configuration bug, not a transient.

    Raised either after the fact (the CLI rejected the model id — an
    ``api_error_status == 404``/"model not found" envelope) or pre-flight, in
    ``agent_engine.build_argv``, when a caller-supplied value fails the
    conservative id/alias charset check before any subprocess spawns (review
    fix round 1, M1: a value beginning with ``-`` would otherwise be appended
    as a raw argv token right after ``--model`` with no validation)."""


class EngineProtocolError(EngineError):
    """A well-formed JSON envelope of an unexpected shape (no ``result`` and
    no ``structured_output``). Worth one retry — a truncated stream produces
    this."""


class EngineFailed(EngineError):
    """``is_error: true`` with a ``terminal_reason`` we cannot yet classify.

    The spec (§9, "still unverified") could not produce a real 429/quota
    envelope on demand, so an unrecognised failure is logged in full and given
    one extraction retry rather than being silently mapped onto a class it may
    not be. Retry eligibility is not evidence of a transient engine outage.
    """


class EngineConnectionLost(EngineFailed):
    """The CLI could not finish its request because its transport went away.

    Retryable like an unnamed failure, but never a conversation's timeout:
    continuing during an outage must not park the episodes it was reading.
    """


class EngineRefused(ValueError):
    """The model declined this one conversation (G237: ``stop_reason: refusal``, HTTP 200). No usable answer, never an
    engine failure: a ``ValueError`` so the later stages take their no-answer path, and ``sleep_drain`` files it as
    the conversation's ``refused``. Not retried."""


def is_connectivity_error(message: str) -> bool:
    """Recognize transport diagnoses on failed CLI output, never successful reply text."""
    text = message.lower()
    return any(marker in text for marker in (
        "workspace routing discovery failed", "enotfound", "eai_again", "econnrefused", "econnreset",
        "enetunreach", "ehostunreach", "etimedout", "getaddrinfo failed", "name or service not known",
        "temporary failure in name resolution", "nodename nor servname", "could not resolve host",
        "dns resolution failed", "network is unreachable", "network unreachable", "no route to host",
        "connection refused", "connection reset", "connection error", "connection failed",
        "could not connect", "unable to connect", "failed to connect", "network error", "fetch failed",
        "error sending request", "failed to send request", "connection_error", "network_error",
        # The transport's own timeouts (2026-11-03: `claude -p` after a wake printed `terminal_reason: api_error`,
        # no status, "Request timed out" — its HTTP client's timeout, never Sleep's subprocess budget).
        "request timed out", "connection timed out", "connect timeout", "socket hang up", "econnaborted",
        "network connection was lost", "und_err_connect_timeout", "und_err_socket",
    )) or bool(re.search(r"\boffline\b|\breconnecting\s*(?:\.{3}|…)\s*\d+\s*/\s*\d+", text))


#: Engine failures worth exactly one retry inside a single call. Deliberately
#: excludes ``EngineThrottled`` (the breaker handles it — a retry would spawn
#: again), ``EngineUnavailable``, ``EngineExhausted`` and
#: ``EngineModelNotFound`` (all of which need a human, not a second attempt).
RETRYABLE: tuple[type[Exception], ...] = (EngineTimeout, EngineProtocolError, EngineFailed)

#: Positively diagnosed interruptions eligible for a drain pause and the
#: later-stage seam retry. An unnamed failure retains extraction's legacy
#: retry, but cannot promise that continuing will fix an account or input.
TRANSIENT: tuple[type[Exception], ...] = (EngineTimeout, EngineProtocolError, EngineConnectionLost)
