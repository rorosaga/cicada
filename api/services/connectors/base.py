"""Injectable HTTP seam + network gate shared by every connector."""

from __future__ import annotations

import asyncio
import contextvars
import inspect
import os
import re
from pathlib import Path
from typing import Any, Awaitable, Callable

from loguru import logger

# Called as ``http_fn(method, url, *, headers=None, params=None, data=None,
# auth=None) -> dict``. May be sync or async: tests inject plain functions, the
# real default is async.
HttpFn = Callable[..., Any]

# ``fetch(fn) -> (items, extra)``: the one per-platform coroutine `run_sync`
# wraps. `items` is the list of `RawItem`s to ingest; `extra` is whatever
# `sync_state.record_sync` should persist alongside the count (a cursor dict,
# e.g. ``{"last_seen_id": ...}``) or `None`.
FetchFn = Callable[[HttpFn], Awaitable[tuple[list, dict | None]]]

GATE_ENV = "CICADA_ALLOW_CONNECTOR_FETCH"
TIMEOUT_SECONDS = 15.0

_URL_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://\S+")


class ConnectorError(RuntimeError):
    """A sync could not complete — recorded, never raised past ``sync()``. Its message is already in the person's
    words; ``kind`` is the typed code beside it (see :func:`describe_failure`)."""

    kind: str | None = None

    def __init__(self, message: str = "", *, kind: str | None = None):
        super().__init__(message)
        if kind:
            self.kind = kind


def _label_of(channel_id: str) -> str:
    try:
        from api.services.connectors import ADAPTERS

        return str(getattr(ADAPTERS.get(channel_id), "LABEL", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def rate_limited(status: int, headers: dict | None) -> bool:
    """A 429 is a rate limit; so is a 403 that carries the rate-limit signals (GitHub and others answer a limit with a
    403 and ``x-ratelimit-remaining: 0`` or a ``retry-after``). Any other 403 is a refusal of the account."""
    if status == 429:
        return True
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    return status == 403 and (h.get("x-ratelimit-remaining") == "0" or "retry-after" in h)


def describe_failure(e: Exception, label: str = "") -> tuple[str, str]:
    """``(words, kind)`` for a failed sync — plain words with what to do, never an exception's name or message.

    ``sync_state.json`` lives INSIDE the bank and is git-committed, so nothing URL-shaped or raw is kept (an
    ``httpx.HTTPStatusError``'s own ``str()`` embeds the full request URL). ``kind`` is the typed code the app reads:
    ``sign-in`` (a refused account: 401, or a 403 that is not a rate limit), ``rate`` (slow down), ``network``,
    ``server`` (the service's own trouble) or ``other``. A :class:`ConnectorError` is already written in words."""
    name = label or "the service"
    if isinstance(e, ConnectorError):
        words = _URL_RE.sub("<url>", str(e))
        kind = getattr(e, "kind", None) or (
            "sign-in" if re.search(r"reconnect|sign[ -]in|connect \w+ again|expired|no (?:lasting|access) |token is missing",
                                   words, re.I) else "other")
        return words, kind
    try:
        import httpx

        if isinstance(e, httpx.HTTPStatusError):
            status = e.response.status_code if e.response is not None else 0
            headers = dict(e.response.headers) if e.response is not None else {}
            if rate_limited(status, headers):
                return (f"{name} asked Cicada to slow down. Nothing is lost; the next sync tries again.", "rate")
            if status in (401, 403):
                return (f"{name} refused Cicada's access. Connect {name} again in Sources.", "sign-in")
            if status >= 500:
                return (f"{name} had a problem on its side. Nothing is lost; the next sync tries again.", "server")
            return (f"{name} turned the request down. The next sync tries again; if it keeps failing, connect {name} "
                    "again in Sources.", "other")
        if isinstance(e, httpx.TransportError):
            return (f"Cicada couldn't reach {name}. Check the internet connection; the next sync tries again.", "network")
    except ImportError:  # pragma: no cover — httpx is a hard dependency
        pass
    return (f"{name}'s sync stopped for a reason Cicada couldn't name. The next sync tries again; if it keeps "
            "failing, connect it again in Sources.", "other")


def _sanitize_error(e: Exception) -> str:
    """The words of :func:`describe_failure`, for a log line or a caller that keeps no code."""
    return describe_failure(e)[0]


def network_allowed(allow_fetch: bool | None = None) -> bool:
    """Whether the DEFAULT transport may run for an UNATTENDED BACKGROUND
    fetch — the Sleep-tail poll, specifically (final-review H2). Opt-OUT,
    mirroring ``logo_service.fetch_allowed()``: on by default,
    ``CICADA_ALLOW_CONNECTOR_FETCH=off`` disables it.

    This gate exists to let a user (or the test suite) stop an UNATTENDED
    nightly poll from reaching the network on its own — it deliberately does
    NOT cover a call the user just triggered themselves: ``sync_now`` passes
    ``allow_fetch=True`` explicitly (bypassing this check regardless of the
    env value, so a manual "sync now" always works even with the background
    gate off), and every OAuth adapter's ``authorize_url``/``exchange_code``
    calls the default transport directly with no gate check at all — a sign-
    in the user just started in their browser always needs the network to
    finish. An injected ``http_fn`` bypasses this function entirely either
    way: the caller supplied the mechanism, so there is nothing left to gate.
    """
    if allow_fetch is not None:
        return bool(allow_fetch)
    return os.environ.get(GATE_ENV, "on").strip().lower() not in {"off", "0", "false"}


def lookups_allowed() -> bool:
    """Whether Sleep may look things up with public services on its own: the gate above and the person's *Lookups*
    switch in Settings → Privacy & data (``outbound``). An account the person connected polls on
    :func:`network_allowed` alone: it is their own service, and Disconnect is its Off."""
    from api.services import outbound

    return network_allowed() and outbound.chosen(outbound.LOOKUPS)


async def default_http(
    method: str,
    url: str,
    *,
    headers: dict | None = None,
    params: dict | None = None,
    data: dict | None = None,
    auth: tuple[str, str] | None = None,
) -> dict:
    """The gated live-HTTP transport. Only ever invoked when the gate is open."""
    import httpx

    async with httpx.AsyncClient(follow_redirects=True) as client:
        resp = await client.request(
            method, url, headers=headers, params=params, data=data,
            auth=auth, timeout=TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        return resp.json()


async def call_http(http_fn: HttpFn, method: str, url: str, **kwargs) -> dict:
    """Call ``http_fn`` and await it if it returned a coroutine."""
    result = http_fn(method, url, **kwargs)
    if inspect.isawaitable(result):
        result = await result
    return result


# Devin round-1, finding 1: a manual `POST /sources/connectors/{id}/sync`
# can overlap the Sleep-tail poll — both read-modify-write the SAME
# `url_index.json` / `sync_state.json` / git tree, for potentially the SAME
# channel or two different ones running concurrently. One module-level lock,
# held for the ENTIRE `run_sync` body regardless of channel: single process,
# personal scale, so a single global lock is fine — a caller queues and
# waits its turn rather than a `sync_now` racing the nightly poll for the
# same `url_index.json` write. Waiting beats an "already running" error the
# caller would then have to handle specially.
_sync_lock = asyncio.Lock()

#: Set by the backend's own poll job (``source_polls``) around a scheduled poll: this sync was started by a timer, not
#: the person, so its ingest and commit run through this (an admitted transaction that yields to a Sleep that is
#: writing). Every other caller (a click, the Sleep tail, which already holds the window) leaves it ``None``.
INGEST_ADMISSION: contextvars.ContextVar[Callable[[Path, Callable[[], Awaitable[dict]]], Awaitable[dict | None]] | None] = (
    contextvars.ContextVar("connector_ingest_admission", default=None))
#: What a poll that waited for Sleep records on the channel's row.
WAITED_FOR_SLEEP = "Sleep was reading your memory, so nothing was saved this time; the next poll picks it up."


async def run_sync(
    channel_id: str,
    memory_path: Path,
    fetch: FetchFn,
    *,
    http_fn: HttpFn | None = None,
    allow_fetch: bool | None = None,
    is_connected: Callable[[], bool],
) -> dict:
    """The ``sync()`` skeleton every connector shares (Task 15 §2).

    ``fetch(fn) -> (items, extra)`` is the ONLY per-platform coroutine a
    connector still writes by hand — everything else (the not-connected
    skip, the network-gate skip, the try/except that turns any exception
    into a recorded, never-raised error, the ingest + ``record_sync`` on
    success) lives here exactly once instead of duplicated three times.

    The entire body runs under ``_sync_lock`` (Devin round-1, finding 1) —
    a concurrent call (a manual ``sync_now`` overlapping the Sleep-tail poll,
    say) queues rather than racing another one's ``url_index.json``/
    ``sync_state.json``/git writes.

    Canonical return: ``{"status": "ok"|"skipped"|"error", "reason",
    "new", "seen", "error"}``. No platform-specific counters (a
    ``boards``/``pages`` count) ride this dict — a connector that wants to
    surface one logs it at the ``fetch`` call site instead; a caller that
    wants an ADDITIONAL field (X's ``resources_read``, billed-read honesty)
    adds it to the dict this returns after calling in.
    """
    async with _sync_lock:
        return await _run_sync_locked(
            channel_id, memory_path, fetch,
            http_fn=http_fn, allow_fetch=allow_fetch, is_connected=is_connected,
        )


async def _run_sync_locked(
    channel_id: str,
    memory_path: Path,
    fetch: FetchFn,
    *,
    http_fn: HttpFn | None,
    allow_fetch: bool | None,
    is_connected: Callable[[], bool],
) -> dict:
    """The actual ``run_sync`` body — always called with ``_sync_lock`` held."""
    from api.services import media_ingestor, sync_state

    empty = {"new": 0, "seen": 0, "error": None}
    if not is_connected():
        return {"status": "skipped", "reason": "not connected", **empty}
    if http_fn is None and not network_allowed(allow_fetch):
        # Final-review H2: a gate-skipped BACKGROUND poll must stay visible —
        # not connected is already visible via `connected: false`, but this
        # branch previously vanished with no trace at all. Never an error:
        # the connector is configured and working, the unattended poll just
        # chose not to reach the network this run.
        sync_state.record_skip(memory_path, channel_id, "network fetch disabled")
        return {"status": "skipped", "reason": "network disabled", **empty}

    fn = http_fn or default_http
    try:
        items, extra = await fetch(fn)
    except Exception as e:
        message, kind = describe_failure(e, _label_of(channel_id))
        logger.warning(f"{channel_id} sync failed: {type(e).__name__}")
        sync_state.record_error(memory_path, channel_id, message, kind=kind)
        return {"status": "error", "reason": None, **empty, "error": message}

    async def ingest_and_record() -> dict:
        # Final-review H3: chunk in MAX_BATCH-sized slices until every fetched
        # item is ingested, instead of a single `items[:MAX_BATCH]` call that
        # silently dropped the tail of a >MAX_BATCH pull (Pinterest, with enough
        # boards, routinely exceeds it) while still reporting `count`/`seen` as
        # if nothing was lost and advancing the connector's own cursor past the
        # dropped items forever. Each connector's own fetch caps (PAGE_SIZE x
        # MAX_PAGES) still bound the total, so this loop runs a small, known
        # number of times, not an unbounded one.
        created = 0
        failed = 0
        try:
            # Ruling 80: a poll that brings more than a few new saves is a bulk (a first whole read of a list), however
            # its slices fall; a small poll's saves are read tonight.
            with media_ingestor.bulk_door(media_ingestor.count_new(items, media_ingestor.load_url_index(memory_path))):
                for start in range(0, len(items), media_ingestor.MAX_BATCH):
                    chunk = items[start : start + media_ingestor.MAX_BATCH]
                    chunk_created, chunk_duplicates = await media_ingestor.ingest_batch(
                        chunk, memory_path, from_bookmark_file=False,
                    )
                    created += chunk_created
                    # Devin round-1, finding 2: `ingest_batch`'s own worker
                    # SUPPRESSES a per-item `ingest_one` failure (catches, logs a
                    # warning, returns — never raises past `ingest_batch` or the
                    # `asyncio.gather` inside it), so an item that failed to ingest
                    # is invisible to both of `ingest_batch`'s two return values
                    # UNLESS accounted for by elimination: every item in `chunk` is
                    # either freshly created, already a duplicate (`chunk_duplicates`
                    # — pre-existing in url_index, or a same-batch dup, or url-less),
                    # or silently dropped by a raised exception — there is no fourth
                    # outcome, so whatever is left over after subtracting the first
                    # two from the chunk size failed.
                    failed += len(chunk) - chunk_created - chunk_duplicates
        except Exception as e:
            message, kind = describe_failure(e, _label_of(channel_id))
            logger.warning(f"{channel_id} sync failed: {type(e).__name__}")
            sync_state.record_error(memory_path, channel_id, message, kind=kind)
            return {"status": "error", "reason": None, "new": created, "seen": 0, "error": message}

        if failed:
            # A chunk that lost items to a suppressed failure must NOT advance
            # the cursor (`extra`, computed by the connector's `fetch()` from the
            # FULL fetched list): the failed item was never re-fetched, so a
            # cursor that jumped past it would lose it permanently. Skip
            # `record_sync` entirely — the stored cursor stays exactly where it
            # was, so next run re-fetches everything from there; the items that
            # DID succeed this run are safe from being re-created on that retry
            # (url_index dedup), only the failed one(s) actually re-ingest.
            message = (f"{failed} item(s) couldn't be saved this time. The next sync tries them again; nothing already "
                       "saved is lost.")
            logger.warning(f"{channel_id} sync: {failed} item(s) failed to ingest")
            sync_state.record_error(memory_path, channel_id, message, kind="other")
            return {"status": "error", "reason": None, "new": created, "seen": len(items), "error": message}

        sync_state.record_sync(memory_path, channel_id, count=len(items), extra=extra)
        return {"status": "ok", "reason": None, "new": created, "seen": len(items), "error": None}

    admit = INGEST_ADMISSION.get()
    if admit is None:
        return await ingest_and_record()
    # G245 (track C1): the backend's own timer fetched above holding nothing; what it ingests and commits runs as one
    # admitted transaction (``source_polls.admitted_ingest``, tier2's shape). ``None`` back = Sleep holds the pages:
    # nothing saved, the cursor stays where it was and the next poll reads the same items again.
    try:
        done = await admit(memory_path, ingest_and_record)
    except Exception as e:  # noqa: BLE001 — a sync never raises
        message, kind = describe_failure(e, _label_of(channel_id))
        logger.warning(f"{channel_id} sync failed: {type(e).__name__}")
        sync_state.record_error(memory_path, channel_id, message, kind=kind)
        return {"status": "error", "reason": None, **empty, "error": message}
    if done is None:
        sync_state.record_skip(memory_path, channel_id, WAITED_FOR_SLEEP)
        return {"status": "skipped", "reason": "sleep is reading", **empty}
    return done


def forget(secret_names: tuple[str, ...]) -> None:
    """Remove every credential an adapter declares (Task 15 §4).

    Shared by every adapter's ``forget()`` so a FIELDS-vs-what's-actually-
    stored drift (a derived token an adapter forgot to list separately from
    FIELDS) can't leave an orphaned secret behind after a disconnect — the
    single ``SECRET_NAMES`` tuple each adapter declares is both "what
    ``forget()`` deletes" and "what the registry completeness test checks",
    so the two can never drift apart.
    """
    from api.services.connections import secrets

    for name in secret_names:
        secrets.remove_secret(name)


def can_connect(adapter) -> bool:
    """Whether this build has a way to connect the account at all: a sign-in, or a field the person fills in."""
    return signs_in(adapter) or bool(adapter.FIELDS)


def ended_words(adapter) -> str | None:
    """The adapter's one sentence for a connection Cicada itself ended (Reddit's, ruling 128), else None."""
    return getattr(adapter, "ended_words", lambda: None)()


def signs_in(adapter) -> bool:
    """Whether a connector finishes an OAuth sign-in through the one callback route: an ``oauth`` adapter always, and
    an adapter whose own app sign-in this build offers (Reddit's installed app, G232: ``app_available()``) — never a
    credentials-only adapter, so its callback stays closed (``auth._is_oauth_callback_path``)."""
    if getattr(adapter, "LOGIN_MODE", None) == "oauth":
        return True
    available = getattr(adapter, "app_available", None)
    return bool(available is not None and available())
