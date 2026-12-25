"""Saved-content connectors (G71 §2): status, credentials, OAuth, sync-now.

Deliberately NOT part of ``/connections`` (G50): that registry describes LLM
engines — ``engine_role``, ``billing``, ``plan_label`` — and ``/status`` picks
the first connected ``engine_role`` as the engine. A Pinterest account is not
an engine, and registering it there would corrupt engine selection.

Credential values enter through ``PUT .../credentials`` and are written to
``$CICADA_HOME/secrets.env`` (0600). They are never returned, never logged, and
never included in an error message.

``ADAPTERS`` (the shared registry, ``api/services/connectors/__init__.py``) is
keyed by ``CHANNEL_ID``, so Pinterest (``oauth``), Reddit (``credentials`` — a
browser sign-in this build may not offer yet), and X (``oauth`` again, but PKCE —
a public client, no client secret) sit side by side as peer connectors.
``LOGIN_MODE`` is a per-adapter module constant, not a second parallel dict.

Every OAuth connector shares ``_pending_states`` — one in-process nonce table
keyed by ``(connector_id, state)``, mapping to its expiry timestamp. Keying by
the pair (rather than a bare ``state`` plus a ``connector`` field to check
separately) means a state minted for one connector is rejected by
construction if replayed against another's callback — there is no second
check to remember. Any adapter-specific state (X's PKCE verifier) lives
inside that adapter module instead of here (Task 15 §3) — this router treats
every OAuth adapter identically through ``authorize_url(state, *, base_url)``
and ``exchange_code(code, *, state, base_url)``, with ONE generic callback
route rather than one per connector.

Phone parity slice 7 (ruling 104, DECISION 5): a paired phone may start a sign-in (``authorize``) and finish it
(``finish``). The vendor still redirects to the loopback address the Mac minted; on the phone that address is the
phone itself, whose app catches ``code`` and ``state`` and posts them here, and this backend exchanges them with the
verifier (and any client secret) it never sent anywhere. A state a phone started is that phone's alone: the GET
callback refuses it, ``finish`` accepts it only from that device, and refuses every state the Mac started.
"""

from __future__ import annotations

import html
import inspect
import secrets as pysecrets
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from loguru import logger
from pydantic import BaseModel

from api.config import Settings, get_settings
from api.models.schemas import (
    ConnectorAuthorizeResponse,
    ConnectorContainers,
    ConnectorScope,
    ConnectorScopeBody,
    ConnectorField,
    ConnectorStatus,
    ConnectorSyncResult,
    ConnectorsResponse,
)
from api.services import sync_state
from api.services.auth import phone_device, request_device
from api.services.connections import secrets as secret_store
from api.services.connectors import ADAPTERS, base, scope as scope_store
from api.routers.capture import refuse_capture_into_demo

router = APIRouter(prefix="/sources/connectors")

# Single-use OAuth nonces: {(connector_id, state): expires_ts}. In-process and
# deliberately not persisted — an interrupted sign-in is retried, not resumed.
_pending_states: dict[tuple[str, str], float] = {}
_STATE_TTL_SECONDS = 600
#: Ruling 104 (slice 7): the states a paired phone started, ``(connector_id, state) -> device id``. Beside
#: ``_pending_states`` (whose shape stays as it was), never instead of it: a state is valid only while it is there too.
_phone_states: dict[tuple[str, str], str] = {}
#: How often one phone may start a sign-in: a few a minute (a lost phone cannot mint states in a loop).
_PHONE_AUTHORIZE_PER_MINUTE = 5
_phone_authorizes: dict[str, list[float]] = {}


class CredentialsBody(BaseModel):
    fields: dict[str, str]


def _adapter(connector_id: str):
    adapter = ADAPTERS.get(connector_id)
    if adapter is None:
        raise HTTPException(status_code=404, detail=f"unknown connector '{connector_id}'")
    return adapter


def _chooses(adapter) -> bool:
    """This connection has containers to pick from (a signed-in Notion or Linear), and is connected."""
    can = getattr(adapter, "can_choose", None)
    return bool(can is not None and can() and adapter.is_connected())


SIGN_IN_AGAIN = "The saved sign-in can't be opened on this computer. Connect it again."


def _status(connector_id: str, memory_path) -> ConnectorStatus:
    adapter = _adapter(connector_id)
    entry = sync_state.read_sync_state(memory_path).get(connector_id) or {}
    chooses = _chooses(adapter)
    can = base.can_connect(adapter)
    scope_now = scope_store.summary(connector_id) if chooses else None
    connected = adapter.is_connected()
    # G281: its sign-in is kept here, sealed, and can't be opened: never shown as one that was not made.
    out_of_reach = not connected and any(secret_store.sealed_away(n) for n in adapter.SECRET_NAMES)
    return ConnectorStatus(
        id=connector_id,
        label=adapter.LABEL,
        connected=connected,
        fields=[ConnectorField(**f) for f in adapter.credential_fields()],
        last_sync=entry.get("last_sync") or None,
        # A connection this build can't make has no failure to fix: only why it ended, when Cicada ended it.
        last_error=(SIGN_IN_AGAIN if out_of_reach and can
                    else (base.ended_words(adapter) if not connected else None)
                    or (entry.get("last_error") if connected or can else None) or None),
        detail=None,
        login_mode=adapter.LOGIN_MODE,
        reads=getattr(adapter, "READS", None),
        token_help=getattr(adapter, "TOKEN_HELP", None),
        tier=int(getattr(adapter, "TIER", 1)),
        app_sign_in=bool(getattr(adapter, "app_available", lambda: False)()),
        how=getattr(adapter, "how", lambda: None)(),
        reconnect=bool(getattr(adapter, "needs_reconnect", lambda: False)()),
        chooses=chooses,
        scope=scope_now["mode"] if scope_now else None,
        scope_count=scope_now["count"] if scope_now else 0,
        choose_noun=getattr(adapter, "CHOOSE_NOUN", None) if chooses else None,
        choose_everything=getattr(adapter, "CHOOSE_EVERYTHING", None) if chooses else None,
        choose_chosen=getattr(adapter, "CHOOSE_CHOSEN", None) if chooses else None,
        client_needed=bool(getattr(adapter, "needs_client", lambda: False)()),
        setup_url=getattr(adapter, "setup_url", lambda: None)(),
    )


@router.get("", response_model=ConnectorsResponse)
async def list_connectors(settings: Settings = Depends(get_settings)):
    return ConnectorsResponse(
        connectors=[_status(cid, settings.memory_path) for cid in ADAPTERS]
    )


@router.get("/{connector_id}", response_model=ConnectorStatus)
async def get_connector(connector_id: str, settings: Settings = Depends(get_settings)):
    return _status(connector_id, settings.memory_path)


@router.put("/{connector_id}/credentials", response_model=ConnectorStatus)
async def set_credentials(
    connector_id: str, body: CredentialsBody, settings: Settings = Depends(get_settings)
):
    """Store this connector's credentials in ``secrets.env`` (0600).

    Only field names the adapter declares are accepted — an unknown name is a
    422, not a silent write, so this endpoint can never be used to set an
    arbitrary environment variable (an LLM API key, say) by name.

    All-or-nothing (Devin round-1, finding 3): every submitted field's VALUE
    shape is validated before ANY of them are written. Previously validation
    (via ``set_secret``'s own ``ValueError``) and the write happened in the
    same loop iteration, so a request with one valid field followed by one
    invalid one (blank, multiline) left the valid field persisted even
    though the request as a whole came back 422 — the caller had no way to
    tell a credential had partially changed underneath a failed response.
    """
    adapter = _adapter(connector_id)
    # Ruling 128: an old client may still send the Reddit form. Said in words; nothing of it is read, kept or logged.
    if set(body.fields).intersection(secret_store.RETIRED):
        from api.services.connectors import reddit

        raise HTTPException(status_code=422, detail=reddit.REFUSED_WORDS)
    allowed = {f["name"] for f in adapter.FIELDS}
    unknown = sorted(set(body.fields) - allowed)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"unknown field(s) for {connector_id}: {', '.join(unknown)}",
        )
    for name, value in body.fields.items():
        try:
            secret_store.validate_secret_value(value)
        except ValueError as exc:
            # `exc` describes the shape, never the value.
            raise HTTPException(status_code=422, detail=f"{name}: {exc}")
    if getattr(adapter, "TIER", 1) == 2:
        # Ruling 47 tier 2: the token is checked with the service before it is saved — the person's Save, so never
        # gated; a refused or unchecked token is never written, and the answer says why in words.
        from api.services.connectors import tier2

        try:
            await tier2.check_before_save(adapter, body.fields)
        except tier2.Refused as exc:
            raise HTTPException(status_code=422, detail=exc.words)
    for name, value in body.fields.items():
        secret_store.set_secret(name, value)
    # A pasted token replaces whatever sign-in came before it (GitHub: the code sign-in's refresh token, expiry and
    # install state), so nothing later swaps the person's token back for the old one.
    if (saved := getattr(adapter, "on_token_saved", None)) is not None:
        saved()
    logger.info(f"{connector_id}: stored {len(body.fields)} credential field(s)")
    # Fix round 1, M2: a credential save lands only in secrets.env, outside
    # memory_path — bump sync_state.json so the "sources" SSE component
    # actually changes and the Feed page's channel badge doesn't go stale.
    sync_state.record_credentials_changed(settings.memory_path, connector_id)
    return _status(connector_id, settings.memory_path)


@router.delete("/{connector_id}/credentials", response_model=ConnectorStatus)
async def forget_credentials(connector_id: str, settings: Settings = Depends(get_settings)):
    adapter = _adapter(connector_id)
    # G232: an adapter that can end its grant at the service (Reddit's installed app) does so first — the person's
    # one click is both Disconnect and revoke. Never fails the forget.
    if (revoke := getattr(adapter, "revoke", None)) is not None:
        try:
            await revoke()
        except Exception as exc:  # noqa: BLE001 — the class only
            logger.info(f"{connector_id}: revoke failed ({type(exc).__name__})")
    adapter.forget()
    # Fix round 1, M2: same reasoning as `set_credentials` — disconnect must
    # also be visible to the SSE version vector.
    sync_state.record_credentials_changed(settings.memory_path, connector_id)
    return _status(connector_id, settings.memory_path)


@router.post("/{connector_id}/client", response_model=ConnectorStatus)
async def set_client(connector_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """The file a sign-in on the person's own OAuth client needs (G155: the JSON Google offers to download; the app
    posts its bytes, the person never pastes text). Checked and stored in ``secrets.env`` (0600); nothing about it is
    returned or logged. A file that is not the right shape is a 422 in words."""
    adapter = _adapter(connector_id)
    save = getattr(adapter, "save_client", None)
    if save is None:
        raise HTTPException(status_code=400, detail=f"{connector_id} does not take a file")
    raw = await request.body()
    try:
        save(raw)
    except base.ConnectorError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    logger.info(f"{connector_id}: stored a client file")
    sync_state.record_credentials_changed(settings.memory_path, connector_id)
    return _status(connector_id, settings.memory_path)


def _set_up_on_the_mac(adapter) -> HTTPException:
    return HTTPException(status_code=409, detail=f"Set up {adapter.LABEL} on the Mac first.")


def _phone_may_start(adapter, device_id: str) -> None:
    """Ruling 104: a phone starts only a sign-in that needs nothing typed or chosen on the Mac first (a Google client
    file, an app's own id and secret), and only a few a minute."""
    if not base.signs_in(adapter):
        raise _set_up_on_the_mac(adapter)
    if getattr(adapter, "needs_client", lambda: False)():
        raise _set_up_on_the_mac(adapter)
    if adapter.LOGIN_MODE == "oauth" and any(not secret_store.has_secret(f["name"]) for f in adapter.FIELDS):
        raise _set_up_on_the_mac(adapter)
    now = time.time()
    recent = [t for t in _phone_authorizes.get(device_id, []) if now - t < 60]
    if len(recent) >= _PHONE_AUTHORIZE_PER_MINUTE:
        _phone_authorizes[device_id] = recent
        raise HTTPException(status_code=429, detail="Too many sign-ins started. Try again in a minute.")
    _phone_authorizes[device_id] = recent + [now]


def _redirect(connector_id: str, settings: Settings) -> str:
    """The loopback address every sign-in returns to (each adapter's callback path is this one)."""
    return f"http://{settings.host}:{settings.port}/sources/connectors/{connector_id}/callback"


@router.post("/{connector_id}/authorize", response_model=ConnectorAuthorizeResponse)
async def authorize(connector_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """Mint the vendor consent URL the app opens in the user's own browser. A paired phone may ask too (ruling 104):
    the state is then that phone's, and ``redirect`` is the loopback address its app listens on."""
    adapter = _adapter(connector_id)
    phone = phone_device(request)
    if phone is not None:
        _phone_may_start(adapter, phone.id)
    if not base.signs_in(adapter):
        raise HTTPException(
            status_code=400,
            detail=f"{connector_id} uses credentials, not an authorization flow",
        )
    # An OAuth adapter on the person's own app needs its fields first; Cicada's own app (G232) needs none.
    missing = [f["name"] for f in adapter.FIELDS if not secret_store.has_secret(f["name"])]
    if missing and adapter.LOGIN_MODE == "oauth":
        raise HTTPException(status_code=422, detail="Save the app credentials first")

    now = time.time()
    for key, expires in list(_pending_states.items()):
        if expires < now:
            _pending_states.pop(key, None)
            _phone_states.pop(key, None)

    state = pysecrets.token_urlsafe(24)
    base_url = f"http://{settings.host}:{settings.port}"
    try:
        url = adapter.authorize_url(state, base_url=base_url)
        if inspect.isawaitable(url):
            url = await url
    except base.ConnectorError as exc:
        # Words the person can act on (G232: this build has no app, or the backend is off the registered address).
        raise HTTPException(status_code=422, detail=str(exc))
    _pending_states[(connector_id, state)] = now + _STATE_TTL_SECONDS
    if phone is not None:
        _phone_states[(connector_id, state)] = phone.id
        logger.info(f"{connector_id}: a sign-in started on a phone")
    return ConnectorAuthorizeResponse(authorize_url=url, state=state, redirect=_redirect(connector_id, settings))


def _pop_valid_state(connector_id: str, state: str) -> None:
    """Pop and validate a pending OAuth state, or raise the standard 400.

    Keyed by ``(connector_id, state)``: a state minted for one OAuth
    connector cannot be looked up successfully against another's callback —
    the tuple key rejects the mismatch by construction, no separate
    "which connector minted this" check needed.
    """
    expires = _pending_states.pop((connector_id, state), None)
    if not state or expires is None or expires < time.time():
        raise HTTPException(status_code=400, detail="Invalid or expired sign-in state")


#: A first read that started when a sign-in finished (strong references, so a task is never collected mid-run).
_reads: set = set()


def _read_now(adapter, memory_path) -> None:
    """The person just signed in and is looking at the row: read at once instead of at the next scheduled sync. Their
    own click, so never gated; a sync never raises."""
    import asyncio

    task = asyncio.get_running_loop().create_task(adapter.sync(memory_path, allow_fetch=True))
    _reads.add(task)
    task.add_done_callback(_reads.discard)


@router.get("/{connector_id}/callback", response_class=HTMLResponse)
async def connector_callback(
    connector_id: str,
    code: str = Query(""),
    state: str = Query(""),
    settings: Settings = Depends(get_settings),
):
    """The one OAuth redirect target every OAuth adapter shares (Task 15 §3
    — replaces the previous ``/pinterest/callback`` + ``/x/callback`` pair).

    No bearer token here (the browser cannot send one), so it is gated by
    the single-use ``state`` nonce minted by ``authorize()`` above: an
    unknown, expired, or cross-connector-replayed state exchanges nothing.
    """
    adapter = _adapter(connector_id)
    if not base.signs_in(adapter):
        raise HTTPException(
            status_code=400,
            detail=f"{connector_id} uses credentials, not an authorization flow",
        )
    if (connector_id, state) in _phone_states:
        # Ruling 104: a phone's sign-in finishes only through that phone (``finish``), never on this loopback.
        raise HTTPException(status_code=400, detail="Invalid or expired sign-in state")
    _pop_valid_state(connector_id, state)
    await _complete(adapter, connector_id, code, state, settings, device_id=None)

    # Devin round-1, finding 6: escape any interpolated value before it lands
    # in raw HTML — `adapter.LABEL` is our own hardcoded constant today
    # ("Pinterest", "Reddit", "X (Twitter)"), so the severity is theoretical,
    # but a future adapter (or a LABEL sourced from config someday) must not
    # be able to inject markup into a page served with no bearer-token gate.
    safe_label = html.escape(adapter.LABEL)
    return HTMLResponse(
        f"<html><body style='font:14px -apple-system;padding:40px'>"
        f"<h2>{safe_label} connected</h2>"
        f"<p>You can close this tab and go back to Cicada.</p>"
        f"</body></html>"
    )


async def _complete(adapter, connector_id: str, code: str, state: str, settings: Settings, *,
                    device_id: str | None) -> None:
    """The end of every sign-in, the Mac's callback and a phone's ``finish`` alike: exchange the code (with the
    verifier this backend kept), stamp the change, start the first read. Never logs or echoes the code or a body."""
    if not code:
        raise HTTPException(status_code=400, detail="No authorization code returned")

    base_url = f"http://{settings.host}:{settings.port}"
    try:
        await adapter.exchange_code(code, state=state, base_url=base_url)
    except base.ConnectorError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        # Never echo the response body: a token error can carry app-secret/client context.
        logger.warning(f"{connector_id} code exchange failed: {type(exc).__name__}")
        raise HTTPException(status_code=502, detail=f"Could not complete {adapter.LABEL} sign-in")

    # Fix round 1, M2: the token landed in secrets.env, outside memory_path —
    # bump sync_state.json so "sources" (and the SSE version vector) reflects
    # the freshly-connected account instead of staying stale forever.
    sync_state.record_credentials_changed(settings.memory_path, connector_id)
    sync_state.record_connected_via(settings.memory_path, connector_id, device_id)
    if device_id:
        logger.info(f"{connector_id}: connected from a phone")
    if getattr(adapter, "SYNC_AFTER_CONNECT", False):
        _read_now(adapter, settings.memory_path)


@router.post("/{connector_id}/finish", response_model=ConnectorStatus)
async def finish(connector_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """Ruling 104 (slice 7): the phone hands over what its own loopback caught, ``{state, code}`` or
    ``{state, error}``. Only the device that started that state, once, inside its time; a state the Mac started is
    refused here. The body is read by hand so no refusal can echo it (a code never appears in an answer or a log)."""
    adapter = _adapter(connector_id)
    device = request_device(request)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — the class only; the body is never echoed
        body = None
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Send the state and the code")
    state, code, error = body.get("state"), body.get("code"), body.get("error")
    if not isinstance(state, str) or not state or len(state) > 200:
        raise HTTPException(status_code=400, detail="Invalid or expired sign-in state")
    key = (connector_id, state)
    if device is None or _phone_states.get(key) != device.id:
        raise HTTPException(status_code=400, detail="Invalid or expired sign-in state")
    _phone_states.pop(key, None)
    _pop_valid_state(connector_id, state)
    if error is not None or not isinstance(code, str) or not code or len(code) > 4096:
        logger.info(f"{connector_id}: a phone's sign-in ended without a code")
        raise HTTPException(status_code=400, detail=f"{adapter.LABEL} did not finish the sign-in. Try again.")
    await _complete(adapter, connector_id, code, state, settings, device_id=device.id)
    return _status(connector_id, settings.memory_path)


@router.post("/{connector_id}/sync", response_model=ConnectorSyncResult, dependencies=[Depends(refuse_capture_into_demo)])
async def sync_now(connector_id: str, settings: Settings = Depends(get_settings)):
    """Run one poll immediately, user-initiated — NOT a mirror of the nightly
    Sleep-tail poll (final-review H2: that claim was false). ``allow_fetch=True``
    always bypasses ``CICADA_ALLOW_CONNECTOR_FETCH`` — that gate exists only to
    let an UNATTENDED background poll be turned off; a user who just pressed
    "sync now" always gets the real network call, gate or no gate.
    """
    adapter = _adapter(connector_id)
    result = await adapter.sync(settings.memory_path, allow_fetch=True)
    return ConnectorSyncResult(
        status=result.get("status", "error"),
        reason=result.get("reason"),
        new=int(result.get("new") or 0),
        seen=int(result.get("seen") or 0),
        error=result.get("error"),
        resources_read=int(result.get("resources_read") or 0),
    )


# --- choosing what is read (owner 2026-11-09) ----------------------------------------------------------------------


def _client(adapter):
    """The one request client of the picker's listing (the person's own click, so never gated). Tests replace this."""
    from api.services.connectors import tier2

    return tier2.Client(adapter, tier2.token(adapter), None)


def _choosable(connector_id: str):
    adapter = _adapter(connector_id)
    if not _chooses(adapter):
        raise HTTPException(status_code=400, detail=f"{adapter.LABEL} has nothing to choose from; connect it first.")
    return adapter


@router.get("/{connector_id}/scope", response_model=ConnectorScope)
async def get_scope(connector_id: str):
    """What is chosen now: ``pending`` right after a sign-in (nothing is read yet), ``everything``, or ``chosen`` with
    the list. A connection made before choosing existed reads ``everything``."""
    _choosable(connector_id)
    now = scope_store.read(connector_id)
    return ConnectorScope(mode=now["mode"], items=now["items"], unchoose_words=scope_store.UNCHOOSE_WORDS)


@router.put("/{connector_id}/scope", response_model=ConnectorScope)
async def set_scope(connector_id: str, body: ConnectorScopeBody, settings: Settings = Depends(get_settings)):
    """The person's choice: Everything, or the items they picked. Takes effect at the next sync (the app starts one);
    what an earlier choice already saved stays (``scope.UNCHOOSE_WORDS``)."""
    _choosable(connector_id)
    try:
        now = scope_store.write(connector_id, body.mode, [i.model_dump() for i in body.items])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    sync_state.record_credentials_changed(settings.memory_path, connector_id)     # the Sources row re-reads
    logger.info(f"{connector_id}: scope set to {now['mode']} ({len(now['items'])} item(s))")
    return ConnectorScope(mode=now["mode"], items=now["items"], unchoose_words=scope_store.UNCHOOSE_WORDS)


@router.get("/{connector_id}/containers", response_model=ConnectorContainers)
async def list_containers(connector_id: str, q: str = Query("", max_length=100)):
    """What the person can pick from, searchable (``q``): Notion's pages and databases, Linear's teams and projects.
    Reads the service live, with the sign-in; nothing is saved."""
    from api.services.connectors import tier2

    adapter = _choosable(connector_id)
    try:
        if (prepare := getattr(adapter, "prepare", None)) is not None:
            await prepare()
        found = await adapter.containers(_client(adapter), q)
    except tier2.Refused as exc:
        raise HTTPException(status_code=409, detail=exc.words)
    except Exception as exc:  # noqa: BLE001 — words, never the exception's message
        words, _kind = base.describe_failure(exc, adapter.LABEL)
        logger.warning(f"{connector_id}: listing containers failed: {type(exc).__name__}")
        raise HTTPException(status_code=502, detail=words)
    return ConnectorContainers(items=found.get("items") or [], more=bool(found.get("more")))
