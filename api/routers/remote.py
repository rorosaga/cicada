"""The app's side of the remote connector (G135 R-R7, R-R20, R-R31..R-R33) —
loopback only, behind the existing bearer like every other route.

`GET /remote/status` detects, never changes, a tunnel, and self-probes the
public URL only when asked (`?probe=true`, 3 s). `POST /remote/funnel` is the one
route that changes one: the person's click, this listener's port only (ruling 59).
`PUT /remote/settings` starts or stops the listener live. A connector's token appears in exactly one
response: the create or the rotate that minted it. A listing never carries a
token or a hash. Not a sync domain (R-R33): the Settings window polls, so no
ETag or `VersionVector` changes ride with this router.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from loguru import logger
from starlette.concurrency import run_in_threadpool

from api.config import get_settings
from api.models.schemas import (RemoteConnectorCreatedOut, RemoteConnectorIn, RemoteConnectorOut,
                                RemoteEarlierConnectionOut, RemoteFunnelIn, RemoteScopesIn, RemoteSettingsIn,
                                RemoteSignInApproveIn, RemoteSignInCodeIn, RemoteSignInOut,
                                RemoteSignInWaitingOut, RemoteStatusOut)
from api.remote import catalog, oauth, reach, store
from api.remote.listener import LISTENER
from api.services import auth, telemetry

router = APIRouter(prefix="/remote")


def _out(connector: catalog.Connector) -> RemoteConnectorOut:
    return RemoteConnectorOut(
        id=connector.id, label=connector.label, app=connector.app, scopes=sorted(connector.scopes),
        created_at=connector.created_at, expires_at=connector.expires_at, revoked_at=connector.revoked_at,
        last_used_at=connector.last_used_at, last_client=connector.last_client, state=connector.state(),
        auth=connector.auth, approved_via="phone" if connector.approved_device else None,
        approved_device=connector.approved_device,
    )


def auth_event(connector: catalog.Connector, event: str, phone=None) -> None:
    """The ledger's line for a connector's life, as ids. Ruling 103: one a paired phone made says so (`via`, `device`)."""
    refs = {"connector_id": connector.id, "app": connector.app, "event": event}
    if phone is not None:
        refs.update(via="phone", device=phone.id)
        logger.info("Remote connector {} {} from the phone (device {})", connector.id, event, phone.id)
    telemetry.record(telemetry.UsageEvent(
        kind="connector_auth", stage="remote", connection=None, engine=None, model=None, bank=None,
        billing="free", invocations=0, refs=refs,
    ))


async def _reach() -> tuple[reach.Reach, str | None]:
    found = await run_in_threadpool(reach.detect, store.remote_port())
    return found, (store.load_settings().public_base_url or found.funnel_url)


NO_ADDRESS = "no public address yet: set up a way to reach this Mac first"


async def _base_or_409() -> str:
    """The public base a token is about to be shown against, or a 409 BEFORE
    anything is minted (G135 final review). With no base — the tunnel down, or
    the 2 s tailscale detection timing out — create/rotate used to mint anyway
    and return a null `link`/`mcpUrl`: a link app's shown-once sheet then had
    nothing to show, and a rotate had already killed the old secret."""
    _, base = await _reach()
    if not base:
        raise HTTPException(409, NO_ADDRESS)
    return base


def _created(connector: catalog.Connector, token: str, base: str | None) -> RemoteConnectorCreatedOut:
    return RemoteConnectorCreatedOut(
        connector=_out(connector), token=token,
        link=f"{base}/c/{token}/mcp" if base else None, mcp_url=f"{base}/mcp" if base else None,
    )


@router.get("/status", response_model=RemoteStatusOut)
async def get_status(request: Request, probe: bool = False) -> RemoteStatusOut:
    settings = store.load_settings()
    port = store.remote_port()
    found, effective = await _reach()
    reachable = await run_in_threadpool(reach.probe, effective) if (probe and effective) else None
    copy = reach.FUNNEL_COPY_PORT if (port <= 0 or port in _closed_ports(request)) else found.funnel_copy
    return RemoteStatusOut(
        enabled=settings.enabled, port=port, listener_up=LISTENER.up, listener_error=LISTENER.error,
        public_base_url=settings.public_base_url, detected_url=found.funnel_url, effective_url=effective,
        tailscale=found.tailscale, ngrok_installed=found.ngrok, reachable=reachable,
        funnel_command=copy, ngrok_command=f"ngrok http {port} --inspect=false",
        sign_in_waiting=settings.enabled and bool(await run_in_threadpool(lambda: _oauth().waiting())),
    )


@router.put("/settings", response_model=RemoteStatusOut)
async def put_settings(req: RemoteSettingsIn, request: Request) -> RemoteStatusOut:
    current = store.load_settings()
    enabled, url = current.enabled, current.public_base_url
    if "public_base_url" in req.model_fields_set:
        try:
            url = store.normalize_public_url(req.public_base_url)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if "enabled" in req.model_fields_set and req.enabled is not None:
        enabled = bool(req.enabled)
    store.save_settings(store.RemoteSettings(enabled=enabled, public_base_url=url))
    note = None
    if enabled and not LISTENER.up:
        await LISTENER.start()
    elif not enabled:
        if "enabled" in req.model_fields_set and req.enabled is False:
            note = await _close_funnel_with_the_switch(request)  # first: the address never points at a freed port
        await LISTENER.stop()
    out = await get_status(request, probe=False)
    out.funnel_note = note
    return out


# ── One click to the internet (ruling 59, owner 2026-11-04) ──────────────────────────────────────────────────────
# Nothing here is stored: whether the door is open is read from Tailscale each time, so a restart or a reboot can only
# ever show what is true. The port is this listener's own (`store.remote_port`); the body has no port and no argv.

_FUNNEL_LOCK = asyncio.Lock()


def _closed_ports(request: Request) -> tuple[int, ...]:
    """Never public, however the connector's port was configured: the backend's API and the door (ruling 51f). The API's
    port is the one this very request arrived on (the socket's own, `scope["server"]`) as well as the configured one,
    which stays 8000 under `uvicorn --port`."""
    from api.services import sync_door

    door = getattr(sync_door.SERVER, "port", None) if sync_door.SERVER is not None else None
    server = request.scope.get("server")
    bound = server[1] if isinstance(server, (list, tuple)) and len(server) == 2 else None
    return tuple(p for p in dict.fromkeys((get_settings().port, bound, door)) if p)


def _funnel_kwargs(request: Request) -> dict:
    return {"closed_ports": _closed_ports(request), "saved_url": store.load_settings().public_base_url}


async def _funnel_wire(state: reach.FunnelState, *, check: bool, fix_url: str | None = None) -> dict:
    """With the listener down the port is asked, every time: whatever holds it is what the mapping serves to the internet.
    With it up, ``answers`` is the probe's, only on a real ask, and never with an address of the person's own saved, since
    the listener then names that one and a probe here would say nothing."""
    answers, other_program = None, False
    if state.step in ("on", "terminal") and not LISTENER.up:
        answers = False
        other_program = await run_in_threadpool(reach.port_accepts, store.remote_port())
    elif state.step == "on" and check and not store.load_settings().public_base_url:
        answers = await run_in_threadpool(reach.probe, state.mapped_url)
    return reach.funnel_wire(state, answers=answers, listener_up=LISTENER.up, other_program=other_program,
                             fix_url=fix_url)


async def _close_funnel_with_the_switch(request: Request) -> str | None:
    """Turning the connector off closes its public address, in the same act (coordinator's review of #607, 2026-11-04). The
    mapping names a port, and with the listener gone anyone local may take that port and be public with no auth. Turning
    the connector back on never reopens it: that stays the person's click. Only the connector's own door, every mapping of
    it; other mappings are the person's. The answer is one sentence for the person, or None if there was nothing to say."""
    port = store.remote_port()
    async with _FUNNEL_LOCK:
        kwargs = _funnel_kwargs(request)
        closed = False
        for _ in reach.FUNNEL_HTTPS_PORTS + (8443,):
            state = await run_in_threadpool(lambda: reach.funnel_state(port, **kwargs))
            if state.step == "terminal":
                return f"The connector is off, but its public address is still open. {state.message}"
            if state.step in reach.FUNNEL_UNREAD_STEPS:  # also after closing one: another may be there
                return ("The connector is off, but its public address couldn't be checked and may still be open. "
                        f"{state.message}")
            if state.step != "on":
                break
            result = await run_in_threadpool(lambda: reach.run_funnel("off", port, **kwargs))
            if not result["ok"]:
                return f"The connector is off, but its public address is still open. {result['message']}"
            closed = True
    return "The public address closed too. Turning the connector on again won't reopen it." if closed else None


@router.get("/funnel")
async def get_funnel(request: Request, check: bool = False) -> dict:
    """Where the connector's public door stands: ``step`` (`reach.FUNNEL_STEPS`), ``message``, ``command`` (exactly what
    a click on ``off`` runs), ``stopCommand``, ``url`` (only when a probe just passed, ``check=true``), ``answers``,
    ``otherProgram`` (the listener is down and something else holds the port) and ``others`` (every other public mapping
    on this machine, each with the off to copy)."""
    state = await run_in_threadpool(lambda: reach.funnel_state(store.remote_port(), **_funnel_kwargs(request)))
    return await _funnel_wire(state, check=check)


@router.post("/funnel")
async def set_funnel(req: RemoteFunnelIn, request: Request) -> dict:
    """The person's click (master token: `auth.MASTER_ONLY_WRITE_PREFIXES`). ``on`` with the connector off turns it on
    first and, if the door then doesn't open, back off, so a failed click changes nothing. ``off`` removes that one
    mapping and leaves the connector as it is. ``{ok, message, fixUrl, ran, funnel}``."""
    action = str(req.action or "").strip().lower()
    if action not in reach.FUNNEL_ACTIONS:
        raise HTTPException(422, "action must be 'on' or 'off'.")
    port = store.remote_port()
    async with _FUNNEL_LOCK:
        kwargs = _funnel_kwargs(request)
        turned_on = False
        if action == "on":
            before = await run_in_threadpool(lambda: reach.funnel_state(port, **kwargs))
            if before.step == "off" and req.shown == before.command:
                current = store.load_settings()
                if not current.enabled:
                    store.save_settings(store.RemoteSettings(enabled=True, public_base_url=current.public_base_url))
                    turned_on = True
                if not LISTENER.up:
                    await LISTENER.start()
        result = await run_in_threadpool(lambda: reach.run_funnel(action, port, shown=req.shown,
                                                                  listener_up=LISTENER.up, **kwargs))
        if action == "on" and not LISTENER.up and LISTENER.error:
            result["message"] = f"The connector could not start: {LISTENER.error}. Nothing was opened."
        if turned_on and not result["ok"]:
            store.save_settings(store.RemoteSettings(enabled=False,
                                                     public_base_url=store.load_settings().public_base_url))
            await LISTENER.stop()
    state = result.pop("state")
    return {**result, "funnel": await _funnel_wire(state, check=result["ok"], fix_url=result["fixUrl"])}


@router.get("/connectors", response_model=list[RemoteConnectorOut])
def list_connectors() -> list[RemoteConnectorOut]:
    # G213: an agent token lives in the same table but is listed at `GET /agent-api/tokens`, never as a connector.
    return [_out(c) for c in store.ConnectorStore().list() if c.auth != "api"]


@router.post("/connectors", response_model=RemoteConnectorCreatedOut)
async def create_connector(req: RemoteConnectorIn) -> RemoteConnectorCreatedOut:
    base = await _base_or_409()
    try:
        connector, token = store.ConnectorStore().create(
            app=req.app, label=req.label, scopes=req.scopes, expires_in_days=req.expires_in_days)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    auth_event(connector, "created")
    return _created(connector, token, base)


@router.post("/connectors/{connector_id}/rotate", response_model=RemoteConnectorCreatedOut)
async def rotate_connector(connector_id: str) -> RemoteConnectorCreatedOut:
    db = store.ConnectorStore()
    existing = db.get(connector_id)
    if existing is None:
        raise HTTPException(404, "no such connector")
    if existing.state() != "active":
        raise HTTPException(409, f"this connector is {existing.state()}. Make a new one instead")
    if existing.auth == "oauth":
        raise HTTPException(409, "this app signed in. It renews its own access; revoke it to end it")
    base = await _base_or_409()  # the old secret keeps working until a new one can be shown
    try:
        connector, token = db.rotate(connector_id)
    except KeyError as exc:
        raise HTTPException(404, "no such connector") from exc
    except ValueError as exc:
        raise HTTPException(409, f"this connector is {exc}. Make a new one instead") from exc
    auth_event(connector, "rotated")
    return _created(connector, token, base)


@router.patch("/connectors/{connector_id}", response_model=RemoteConnectorOut)
def change_permissions(connector_id: str, req: RemoteScopesIn) -> RemoteConnectorOut:
    """What a live connection may do, changed by the person without connecting again (owner 2026-12-21). The Mac's
    alone: no phone and no device token reaches it. A permission it gains needs ``widen``, the person's confirmation."""
    try:
        connector = store.ConnectorStore().set_scopes(connector_id, req.scopes, widen=req.widen)
    except KeyError as exc:
        raise HTTPException(404, "no such connector") from exc
    except PermissionError as exc:
        raise HTTPException(409, "this gives the app more than it has. Confirm it first") from exc
    except RuntimeError as exc:
        raise HTTPException(409, f"this connector is {exc}. Connect it again instead") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    auth_event(connector, "changed")
    return _out(connector)


@router.delete("/connectors/{connector_id}", response_model=RemoteConnectorOut)
def revoke_connector(connector_id: str, request: Request) -> RemoteConnectorOut:
    phone = auth.phone_device(request)
    db = store.ConnectorStore()
    # Ruling 103: a phone removes a connected app, the rows `GET /remote/connectors` lists; an agent token (G213) is
    # never one of them, so to a phone it does not exist.
    if phone is not None and (found := db.get(connector_id)) is not None and found.auth == "api":
        raise HTTPException(404, "no such connector")
    try:
        connector = db.revoke(connector_id)
    except KeyError as exc:
        raise HTTPException(404, "no such connector") from exc
    auth_event(connector, "revoked", phone)
    return _out(connector)


# ── Sign-in requests (ruling 32) ─────────────────────────────────────────────
# The person's yes or no to an app that started OAuth sign-in on the public listener. Only here — loopback, behind
# the API token — can a request be approved, and only by the code the person's own browser page shows them, typed in:
# whoever starts a sign-in collects its result, so a list to click would let a stranger's request be approved
# (security review of #359). Waiting requests are listed as "one waits", to deny.

_WRONG_CODES = oauth.Bucket(10, 10)  # a typo is fine; a guessing loop on this machine is not
#: Ruling 103: each paired phone has a bucket of its own, the Mac's shape, so a lost phone guessing codes neither gets
#: more tries than the Mac nor locks the Mac's own typing out. By device id; a revoked phone is refused before this.
_PHONE_WRONG_CODES: dict[str, oauth.Bucket] = {}


def _oauth() -> oauth.OAuthServer:
    db = store.ConnectorStore()
    return oauth.OAuthServer(db.path, connectors=db)


def _bucket(request: Request) -> oauth.Bucket:
    phone = auth.phone_device(request)
    if phone is None:
        return _WRONG_CODES
    return _PHONE_WRONG_CODES.setdefault(phone.id, oauth.Bucket(10, 10))


_TOO_MANY = "too many codes that matched nothing. Wait a minute"


def _code_or_429(request: Request) -> None:
    if not _bucket(request).take():
        raise HTTPException(429, _TOO_MANY)


def _not_spent_or_429(request: Request) -> None:
    """A phone whose wrong codes used up its bucket is not asked about another code until it refills, so a guessing
    loop learns nothing from a 429 (ruling 103). The Mac's own typing keeps today's answer."""
    if auth.phone_device(request) is not None and not _bucket(request).ready():
        raise HTTPException(429, _TOO_MANY)


@router.get("/oauth/requests", response_model=list[RemoteSignInWaitingOut])
def list_sign_ins() -> list[RemoteSignInWaitingOut]:
    return [RemoteSignInWaitingOut(**vars(w)) for w in _oauth().waiting()]


@router.post("/oauth/match", response_model=RemoteSignInOut)
def match_sign_in(req: RemoteSignInCodeIn, request: Request) -> RemoteSignInOut:
    _not_spent_or_429(request)
    found = _oauth().match(req.user_code)
    if found is None:
        _code_or_429(request)
        raise HTTPException(404, "no sign-in is waiting with that code")
    earlier = [RemoteEarlierConnectionOut(id=c.id, label=c.label, app=c.app, created_at=c.created_at)
               for c in found.earlier]
    return RemoteSignInOut(**{**vars(found), "earlier": earlier})


@router.post("/oauth/approve", response_model=RemoteConnectorOut)
def approve_sign_in(req: RemoteSignInApproveIn, request: Request) -> RemoteConnectorOut:
    _not_spent_or_429(request)
    phone = auth.phone_device(request)
    try:
        connector = _oauth().approve(req.user_code, scopes=req.scopes, expires_in_days=req.expires_in_days,
                                     label=req.label, app=req.app or None, device=phone.id if phone else None,
                                     replaces=req.replaces)
    except KeyError as exc:
        _code_or_429(request)
        raise HTTPException(404, "no sign-in is waiting with that code: it was answered or it expired") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    auth_event(connector, "created", phone)
    for old in filter(None, map(store.ConnectorStore().get, dict.fromkeys(req.replaces))):
        auth_event(old, "revoked", phone)
    return _out(connector)


@router.post("/oauth/requests/deny-all")
def deny_all_sign_ins() -> dict:
    return {"status": "denied", "count": _oauth().deny_all()}


@router.post("/oauth/requests/{ref}/deny")
def deny_sign_in(ref: str, request: Request) -> dict:
    try:
        _oauth().deny(ref)
    except KeyError as exc:
        raise HTTPException(404, "this sign-in is gone: it was answered or it expired") from exc
    if (phone := auth.phone_device(request)) is not None:
        logger.info("Remote sign-in {} denied from the phone (device {})", ref, phone.id)
    return {"status": "denied"}
