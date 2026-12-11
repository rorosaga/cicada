"""The person's other devices (G181 phase 2, owner ruling 1, 2026-10-16): issue, list and revoke per-device tokens.

Issuing and revoking are the master token's alone (``auth.MASTER_ONLY_PREFIXES``): a device token is refused there
with 403, so a device can never mint another device or keep itself alive past a revoke. Reading the list is open to a
device token (G181 phase 3), so the person can see from any of their devices which ones reach this server. Machine-global, outside every bank, so none of these routes is
pinned to or checked against a bank (``bank_binding.NO_BANK_WRITE``). The token is in exactly one answer — the
``POST`` that issued it — and is never logged.
"""
from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.services import device_tokens

router = APIRouter()


class DeviceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


@router.get("/devices")
async def list_devices(request: Request):
    """Every device the person issued, newest first: ids, names and times only (``lastUsedAt`` is when its token last
    reached this server, stamped at most once a minute). Readable by a device token too (G181 phase 3: a device's app
    shows the person their devices); ``current`` marks the device whose token asked, so its app can say "this Mac"."""
    devices = await run_in_threadpool(lambda: device_tokens.store().list())
    asking = getattr(request.state, "device", None)
    asking_id = asking.id if asking is not None else None
    return {"devices": [{**d.wire(), "current": d.id == asking_id} for d in devices]}


@router.get("/devices/status")
async def devices_status(request: Request, settings: Settings = Depends(get_settings)):
    """G212: this server and each active device, by its own name — connected or not, how it connects (local, SSH,
    Tailscale, LAN; read from its requests), when it was last seen, and how many of its conversations wait for Sleep.
    One list for the Sleep page's strip and Settings → Devices. Readable by a device token too (``current`` marks the
    asking device). Each row also says ``home`` (the machine that runs Sleep), ``keepsCopy``, ``behind`` and ``revoked``
    (a removed device whose conversations still wait); the rows' ``queue`` add up to the Waiting tab's total, and
    ``connected`` is the same rule ``GET /sync/home`` uses (``device_status.is_connected``). Not a Store domain, no
    ETag: a small body that changes by the minute; poll it while visible."""
    from api.services import device_status

    asking = getattr(request.state, "device", None)
    return await run_in_threadpool(device_status.snapshot, settings.memory_path,
                                   asking_device=asking.id if asking is not None else None)


@router.post("/devices", status_code=201)
async def create_device(req: DeviceCreateRequest):
    """Issue a token. ``sameName`` lists the ACTIVE devices already called that (case and spaces aside): two devices
    may share a name — it is the person's label, never an identity — but the client says so (headless QA, 2026-10-16),
    since a list of two "laptop" rows cannot say which one to revoke."""
    store = device_tokens.store()

    def work():
        wanted = " ".join(req.name.split()).casefold()
        same = [d.id for d in store.list() if d.active and " ".join(d.name.split()).casefold() == wanted]
        device, token = store.create(req.name)
        return device, token, same

    try:
        device, token, same = await run_in_threadpool(work)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"device": device.wire(), "token": token, "sameName": same}


@router.delete("/devices/{device_id}")
async def revoke_device(device_id: str):
    try:
        device = await run_in_threadpool(device_tokens.store().revoke, device_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such device.") from None
    # G132 phase 3b: it leaves the relay group too (a new epoch; the relay closes its socket). Nothing without a relay.
    from api.services import sync_net

    await sync_net.on_revoke(device)
    # The address book it posted for its own Contacts page (`contacts_book`) stays with no one.
    from api.services import contacts_book

    await run_in_threadpool(contacts_book.forget_device, device_id)
    ended = await run_in_threadpool(_end_approved_apps, device_id)
    return {"device": device.wire(), "endedApps": [c.label for c in ended],
            "text": " ".join([REVOKE_TEXT, *([ended_apps_text(ended)] if ended else [])])}


def _end_approved_apps(device_id: str) -> list:
    """The apps this phone approved go with it. After its own token, so it can approve no more; asked again, a revoke
    that stopped half way finishes here."""
    from api.remote import store as remote_store
    from api.routers.remote import auth_event

    ended = remote_store.ConnectorStore().revoke_approved_by(device_id)
    for connector in ended:
        auth_event(connector, "revoked")
    return ended


def ended_apps_text(ended: list) -> str:
    names = ", ".join(c.label for c in ended)
    return f"{'The app' if len(ended) == 1 else 'The apps'} it approved can no longer connect: {names}."


#: The id that names this machine's own row (``id: null`` in ``GET /devices/status``); never a device id (8 characters).
THIS_MACHINE = "this"


class DeviceLabel(BaseModel):
    """The Edit sheet (owner 2026-12-04, after Rex's Edit Host): a name, a picture, or both. A field left out is kept;
    ``icon: null`` goes back to the default picture."""
    name: str | None = Field(None, min_length=1, max_length=200)
    icon: str | None = Field(None, max_length=40)


@router.patch("/devices/{device_id}")
async def relabel_device(device_id: str, body: DeviceLabel):
    """Rename a device or change its picture (one of ``device_tokens.ICONS``, the symbols Rex's host picker uses), or
    this machine's own row with ``this``. Saved here, outside every bank, so the Mac's Settings, the Sleep page and the
    phone all show the same. The master token's alone (``/devices`` writes, ``auth.MASTER_ONLY_PREFIXES``). Answers
    the row's new ``name`` and ``icon``; 400 for an empty name or a picture not on the list, 404 for no such device."""
    from api.services import device_status

    set_icon = "icon" in body.model_fields_set

    def work():
        if device_id == THIS_MACHINE:
            return device_status.set_this_machine(name=body.name, icon=body.icon, set_icon=set_icon)
        device = device_tokens.store().relabel(device_id, name=body.name, icon=body.icon, set_icon=set_icon)
        return {"name": device.name, "icon": device.wire()["icon"]}

    try:
        return await run_in_threadpool(work)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such device.") from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


#: G132 phase 3b: what revoking means, in words the Devices page shows beside its confirmation.
REVOKE_TEXT = ("This device can no longer read or change your memory, and nothing new reaches it. Revoking cannot "
               "take back the copy it already holds.")


# ── G212: pairing a new device with a one-time code ─────────────────────────────
# The person's own screen shows the code (the app draws it as a QR, `{v, url, code}`); the new device posts it to
# `POST /pair` — open, the code being its credential — and gets its own device token, exactly as `POST /devices`
# would have issued it. Making a code is the master token's alone (under `/devices`, `auth.MASTER_ONLY_PREFIXES`):
# a device can never mint another device. Possession of a code shown on the person's screen is the person's act
# (ruling 28.1), the trust shape of ruling 32's typed sign-in code.

_WRONG_CODES = None


def _wrong_codes():
    global _WRONG_CODES
    if _WRONG_CODES is None:
        from api.remote.oauth import Bucket

        _WRONG_CODES = Bucket(10, 10)   # a typo is fine; a guessing loop is not
    return _WRONG_CODES


class PairingCreateRequest(BaseModel):
    #: Where the new device will reach this server — the person's overlay address (`https://…`, or `http://` to a
    #: loopback address only, the client rule of ruling 28). Carried in the QR; never fetched. Omit and the app fills it.
    url: str | None = Field(None, max_length=300)
    #: What the device it mints may do (owner 2026-10-22): ``capture`` — a phone: send links and notes and read back
    #: its own captures, nothing else (the default); ``full`` — another computer, as `cicada device add` issues.
    kind: Literal["capture", "full"] = "capture"


class PairRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    #: The device's own name for itself (its host name, the phone's name) — what the person sees in Devices.
    name: str = Field(..., min_length=1, max_length=200)
    #: 2026-10-29: what the device asks to be. It may only narrow the code (a phone asks for ``capture``, so a computer's
    #: code shown by mistake still mints a capture-only phone), never widen it. Omitted: the code's own kind.
    kind: Literal["capture", "full"] | None = None
    #: G187: the web UI pairing its browser (`routers/web_ui`). A browser reaches this API only, so its pairing opens
    #: no home-network door (``device_tokens``, ``browser``).
    browser: bool = False


class BindKeyRequest(BaseModel):
    #: ``capture`` also narrows the asking device to capture-only (a phone paired before kinds existed). Never widens.
    narrow: Literal["capture"] | None = None


def _pair_url(raw: str | None) -> str | None:
    from urllib.parse import urlparse

    value = (raw or "").strip().rstrip("/")
    if not value:
        return None
    parsed = urlparse(value)
    loopback = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or not (parsed.scheme == "https" or (parsed.scheme == "http" and loopback))):
        raise HTTPException(status_code=400, detail="Use the https:// address your overlay gives this server "
                                                    "(plain http only to this machine itself).")
    return value


def _home_key() -> str | None:
    from api.services import carried_door

    try:
        return carried_door.home_fingerprint()
    except Exception as exc:  # noqa: BLE001 - a pairing without it is the pairing of before
        logger.warning(f"pairing: the home's key could not be read ({type(exc).__name__})")
        return None


@router.post("/devices/pairing", status_code=201)
async def create_pairing(req: PairingCreateRequest, request: Request, settings: Settings = Depends(get_settings)):
    """A one-time code. ``qr`` is ``{v: 1, url, code, home}``: ``home`` (G279, ``carried_door``) names this home's keys, so
    the phone that scans it can tell this home from another at the same address; a phone app from before it ignores it, and
    a home that can't read its keys leaves it out. With no ``url`` given,
    the backend fills it with Cicada's own tailnet node's HTTPS address when the node serves (ruling 51g,
    ``tailnet_node``), else with this machine's tailnet address for the backend's port when — and only when — the
    person's own ``tailscale serve`` already proves one (``reach.tailnet_backend``: one bounded, read-only ServeConfig
    read, the one `GET /remote/status` makes); otherwise ``url`` is null and ``reach`` says what the person would run.
    An address goes in only once it answered (2026-12-11): the node's after a real handshake, the served one after this
    backend read its own ``/healthz`` through it. One left out is in ``reach.skipped`` (``{via, url, why}``).
    A funnelled backend port is never put in a QR (G181: the backend has no public port)."""
    url = _pair_url(req.url)
    reach_info = None
    skipped: list[dict] = []
    if url is None:
        # Ruling 51g: Cicada's own tailnet node first (its HTTPS name serves the backend to the person's devices only).
        from api.services import tailnet_node

        url, left_out = await run_in_threadpool(tailnet_node.pairing_address)
        if url:
            reach_info = {"tailscale": "node", "url": url, "public": False, "serveCommand": None, "via": "node",
                          "skipped": skipped}
        elif left_out:
            skipped.append(left_out)
    if url is None:
        from api.remote import reach
        from api.routers.status import _active_bank_id

        found = await run_in_threadpool(reach.tailnet_backend, settings.port)
        # A backend port that is also funnelled is open to the internet: no address goes in a QR until it is closed.
        url = None if found.public else found.url
        if url:
            check = await run_in_threadpool(lambda: reach.self_check(
                url, version=request.app.version, bank_id=_active_bank_id(settings), timeout=reach.PAIR_CHECK_TIMEOUT))
            if not check["ok"]:
                skipped.append({"via": "serve", "url": url, "why": reach.check_words(check["failed"])})
                url = None
        reach_info = {"tailscale": found.tailscale, "url": url, "public": found.public,
                      "serveCommand": None if found.url else reach.serve_command(settings.port),
                      "via": "serve" if url else None, "skipped": skipped}
    try:
        pairing, code = await run_in_threadpool(lambda: device_tokens.store().create_pairing(kind=req.kind))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    # Ruling 51f: pairing a device is sharing this memory — the home-network door opens, and the pairing carries what
    # a phone needs to reach it with no address of its own (``door``; the phone app's later QR v2). ``qr`` is unchanged.
    from api.services import sync_net

    door = None
    if pairing.kind == "capture":
        await sync_net.ensure_door(request.app, settings.memory_path, shared=await run_in_threadpool(
            sync_net.may_open_door, settings.memory_path))
        door = await run_in_threadpool(sync_net.pairing_door, pairing.id)
    home = await run_in_threadpool(_home_key)
    if home:
        from api.services import carried_door

        carried_door.get(request.app, settings.memory_path).expect(pairing.id, code)
    return {"pairing": pairing.wire(), "code": code, "kind": pairing.kind, "reach": reach_info,
            "qr": {"v": 1, "url": url, "code": code, **({"home": home} if home else {})}, "door": door}


@router.get("/devices/pairing/{pairing_id}")
async def get_pairing(pairing_id: str):
    pairing = await run_in_threadpool(device_tokens.store().pairing, pairing_id)
    if pairing is None:
        raise HTTPException(status_code=404, detail="No such pairing.")
    device = None
    if pairing.device_id:
        found = await run_in_threadpool(device_tokens.store().get, pairing.device_id)
        device = found.wire() if found else None
    return {"pairing": pairing.wire(), "device": device}


@router.delete("/devices/pairing/{pairing_id}")
async def cancel_pairing(pairing_id: str):
    try:
        pairing = await run_in_threadpool(device_tokens.store().cancel_pairing, pairing_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such pairing.") from None
    return {"pairing": pairing.wire()}


@router.post("/pair", status_code=201)
async def redeem_pairing(req: PairRequest, request: Request):
    """Open (``auth._STATIC_OPEN_PATHS``): the code is the credential. Any code that matches nothing waiting is one
    404, whatever the reason, and ten a minute is the most this door answers.

    2026-10-29: a ``DPoP`` header with a proof of the device's own key for this request (``device_proof``, no ``ath``:
    there is no token yet) makes the token **key-bound** from birth. A proof that is there but does not pass is a 400
    that spends nothing — the code still waits — so a phone with a wrong clock can be told so and try again."""
    if not _wrong_codes().take():
        raise HTTPException(status_code=429, detail="Too many codes. Wait a minute.", headers={"Retry-After": "60"})
    from api.services import device_proof

    jkt = None
    proof = request.headers.get(device_proof.HEADER)
    if proof:
        try:
            jkt = device_proof.verify(proof, method="POST", path=request.url.path)
        except device_proof.ProofError as exc:
            raise HTTPException(status_code=400, detail=f"This device's key proof did not pass ({exc.reason}). "
                                                        "Check its clock and scan again.") from None
    try:
        device, token = await run_in_threadpool(
            lambda: device_tokens.store().redeem(req.code, req.name, key_thumbprint=jkt, kind=req.kind,
                                                browser=req.browser))
    except device_tokens.FullDeviceKey:
        # The code still waits (the redeem rolled back): pair the computer without a key, or the phone as capture.
        return JSONResponse(status_code=409, content={"code": FULL_DEVICE, "detail": FULL_DEVICE_TEXT})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except KeyError:
        raise HTTPException(status_code=404, detail="No pairing waits with that code. It was used, cancelled or "
                                                    "expired. Ask for a new one.") from None
    # Ruling 51f: a paired device is a memory shared — the home-network door opens for it (a phone's captures).
    from api.config import get_settings
    from api.services import sync_net

    await sync_net.ensure_door(request.app, get_settings().memory_path)
    return {"device": device.wire(), "token": token}


# ── 2026-10-29: a device binds itself to its key; this machine's reach on the person's overlay ────────────────────

#: A full device (a computer) is never key-bound yet: every one of its clients would have to sign, and they cannot.
FULL_DEVICE = "full_device"
FULL_DEVICE_TEXT = ("A computer's token can't be locked to a key yet: its hooks, agents and command line can't sign "
                    "requests. Nothing changed; it keeps working with its token.")

@router.post("/devices/me/key")
async def bind_own_key(req: BindKeyRequest, request: Request):
    """An already-paired device upgrades itself to key-bound (``auth.DEVICE_SELF_ROUTES``: any device token, about the
    asking device only). The request carries its bearer token and a ``DPoP`` proof of the key, with ``ath``; the
    server keeps the key's thumbprint and from the next request on the token works only with a proof. Binding the key
    it already has is ``changed: false``; another key is 409 (a new key is a new pairing). ``narrow: "capture"`` also
    makes the device capture-only. The master token has no device: 400."""
    from api.services import auth, device_proof

    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a paired device binds its own key.")
    if device.kind == "full" and req.narrow != "capture":
        # Review 2026-10-29: a computer's hooks, MCP server and command line share its one token and cannot sign yet,
        # so locking that token to a key could only break the computer's capture. Refused, nothing changed.
        return JSONResponse(status_code=409, content={"code": FULL_DEVICE, "detail": FULL_DEVICE_TEXT})
    jkt = getattr(request.state, "device_jkt", None)
    if jkt is None:   # not yet bound: the gate checked no proof, so this route does
        try:
            jkt = device_proof.verify(request.headers.get(device_proof.HEADER), method="POST",
                                      path=request.url.path, token=auth.credential(request.headers.get("authorization")))
        except device_proof.ProofError as exc:
            raise auth.proof_refusal(exc.reason) from None
    try:
        bound, changed = await run_in_threadpool(
            lambda: device_tokens.store().bind_key(device.id, jkt, narrow_to=req.narrow))
    except KeyError:
        raise HTTPException(status_code=401, detail="missing or invalid bearer token") from None
    except device_tokens.FullDeviceKey:
        return JSONResponse(status_code=409, content={"code": FULL_DEVICE, "detail": FULL_DEVICE_TEXT})
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"device": bound.wire(), "changed": changed}


class PresenceKeyRequest(BaseModel):
    """The public half of the phone's Face ID key (a P-256 JWK)."""
    jwk: dict


@router.post("/devices/me/presence-key")
async def set_presence_key(req: PresenceKeyRequest, request: Request):
    """Ruling 111b: a paired phone hands over the key it uses only after Face ID or its passcode, once. From then on the
    home checks that key's signature before the phone lets an app in, starts a source's sign-in or changes the engine
    (``auth.PRESENCE_ROUTES``). The request is proven by the phone's own device key, so nobody with a copy of the token
    can set it; a different key later is 409 (pair again), and a key nobody holds only locks the phone out of those."""
    from api.services import device_proof

    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a paired phone sends its Face ID key.")
    try:
        jkt = device_proof.public_thumbprint(req.jwk)
    except device_proof.ProofError:
        raise HTTPException(status_code=400, detail="That is not a key this server can check.") from None
    if jkt == device.key_thumbprint:
        raise HTTPException(status_code=400, detail="The Face ID key must be its own key.")
    try:
        kept, changed = await run_in_threadpool(device_tokens.store().set_presence_key, device.id, jkt)
    except KeyError:
        raise HTTPException(status_code=401, detail="missing or invalid bearer token") from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"device": kept.wire(), "changed": changed}


class SelfReport(BaseModel):
    #: ``build_info.report`` shape: ``{version, commit?, committedAt?, updater?}``.
    build: dict | None = None
    #: ``device_unsent`` shape: ``{waiting, held, rejected}``, counts only.
    unsent: dict | None = None


@router.post("/devices/me/report")
async def report_self(body: SelfReport, request: Request):
    """2026-11-30: any device — a phone's capture token too (``auth.DEVICE_SELF_ROUTES``) — says what Cicada it runs and
    what it holds and has not sent, for the Sleep page's Devices row. Versions, ids, times and counts only; a field in
    another shape is dropped, never stored. The master token has no device: 400."""
    from api.services import device_builds, device_unsent

    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a paired device reports about itself.")
    kept = {"build": False, "unsent": False}
    if body.build is not None:
        kept["build"] = await run_in_threadpool(device_builds.record, device.id, body.build)
    if body.unsent is not None:
        kept["unsent"] = await run_in_threadpool(device_unsent.record, device.id, body.unsent)
    # G279: pairing again here makes the phone check this home's key; the phone tells its person once.
    return {"ok": True, "kept": kept, "homeKey": True}


UPDATE_REFUSED = "update_not_possible"


@router.post("/devices/{device_id}/update", status_code=202)
async def request_device_update(device_id: str):
    """2026-11-30, the Devices row's one-press Update: the person asks a computer that is behind to update now. Nothing
    is sent to it: the press is kept as a time, and the computer starts its OWN updater when it next checks in
    (``POST /sync/devices/me`` answers ``update``) — the same updater that already runs there every few minutes, so
    the press adds no power the main machine did not have. Master token only (``/devices`` prefix). 409
    ``update_not_possible`` with the reason in words: a phone (it updates from its store), an install whose updater
    the request cannot start (a release app updates itself), or a computer already current."""
    from api.services import build_info, device_builds

    try:
        device = await run_in_threadpool(device_tokens.store().get, device_id)
    except KeyError:
        device = None
    if device is None or not device.active:
        raise HTTPException(status_code=404, detail="No such device.")

    def refused(text: str) -> JSONResponse:
        return JSONResponse(status_code=409, content={"code": UPDATE_REFUSED, "detail": text})

    if device.kind != "full":
        return refused("A phone updates from its app store, not from here.")
    said = (await run_in_threadpool(device_builds.builds)).get(device_id)
    if not said:
        return refused("This computer hasn't said which version it runs yet. It will the next time it syncs.")
    if not said.get("updatable"):
        return refused("This computer updates itself from its Cicada app, not from here.")
    if device_builds.compare(said, build_info.report()) != "behind":
        return refused("This computer already runs the same Cicada as this one.")
    at = await run_in_threadpool(device_builds.request_update, device_id)
    from datetime import datetime, timezone

    return {"requestedAt": datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


class DeviceKey(BaseModel):
    #: ``"main"``: the key this machine uses for that provider. Else ``key``: the one the person pasted.
    source: Literal["main"] | None = Field(None, alias="from")
    key: str | None = Field(None, max_length=512)


KEY_REFUSED = "key_change_not_possible"


async def _key_target(device_id: str, provider: str):
    from api.services import device_keys

    if provider not in device_keys.providers():
        raise HTTPException(status_code=404, detail="No such provider.")
    try:
        device = await run_in_threadpool(device_tokens.store().get, device_id)
    except KeyError:
        device = None
    if device is None or not device.active:
        raise HTTPException(status_code=404, detail="No such device.")
    if device.kind != "full":
        return None, JSONResponse(status_code=409, content={"code": KEY_REFUSED,
                                                            "detail": "A phone holds no API keys."})
    said = await run_in_threadpool(device_keys.said, device_id)
    if said is not None and said.get("managed") is False:
        return None, JSONResponse(status_code=409, content={
            "code": KEY_REFUSED, "detail": "This computer manages its own keys. Turn on \"main may manage my keys\" "
                                           "on it to change them from here."})
    return device, None


@router.put("/devices/{device_id}/keys/{provider}", status_code=202)
async def set_device_key(device_id: str, provider: str, body: DeviceKey):
    """2026-11-30: give a computer an API key from the main machine — the one this machine uses (``{"from": "main"}``)
    or a pasted one (``{"key": ...}``). Held in memory until the computer asks for it on its next check-in (it checks
    the key with the provider and saves it only when not refused); never written here, never shown back. 202
    ``{requestedAt}``. 404 unknown device or provider; 409 ``key_change_not_possible`` in words (a phone, a computer
    that manages its own keys, no key here to copy); 422 a key that is not one line. Master token only."""
    from datetime import datetime, timezone

    from api.services import device_keys
    from api.services.connections import secrets

    device, refused = await _key_target(device_id, provider)
    if refused is not None:
        return refused
    if body.source == "main":
        value = (os.environ.get(device_keys.providers()[provider].env) or "").strip()
        if not value:
            return JSONResponse(status_code=409, content={"code": KEY_REFUSED,
                                                          "detail": "This computer has no key for that provider."})
    else:
        value = (body.key or "").strip()
        try:
            secrets.validate_secret_value(value)
        except ValueError:
            raise HTTPException(status_code=422, detail="Paste the key as one line.") from None
    at = device_keys.offer(device.id, provider, "set", value)
    return {"requestedAt": datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


@router.delete("/devices/{device_id}/keys/{provider}", status_code=202)
async def remove_device_key(device_id: str, provider: str):
    """2026-11-30: remove a computer's API key for one provider, carried out on its next check-in. 202
    ``{requestedAt}``; the same refusals as setting one."""
    from datetime import datetime, timezone

    from api.services import device_keys

    device, refused = await _key_target(device_id, provider)
    if refused is not None:
        return refused
    at = device_keys.offer(device.id, provider, "remove")
    return {"requestedAt": datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


class ReadHere(BaseModel):
    on: bool


@router.put("/devices/{device_id}/read")
async def set_device_read(device_id: str, body: ReadHere):
    """Ruling 89: the main machine's side of "Cicada's agent may read this computer" — off stops asking it (and cancels
    what waits for it), whatever that computer allows; on lets it be asked again when its own switch allows it (on by
    default there). That computer's own switch (``cicada jobs off read``) stays authoritative. Master token only."""
    from api.services.device_jobs import remote

    try:
        device = await run_in_threadpool(device_tokens.store().get, device_id)
    except KeyError:
        device = None
    if device is None or not device.active or device.kind != "full":
        raise HTTPException(status_code=404, detail="No such computer.")
    await run_in_threadpool(remote.set_stopped_here, device.id, "read", not body.on)
    return {"on": body.on, "allowedThere": remote.said_allows(device.id, "read")}


class SetupCheck(BaseModel):
    #: A device id, or ``null`` for this server.
    device: str | None = Field(None, max_length=64)


@router.post("/devices/setup/check")
async def check_device_setup(body: SetupCheck, settings: Settings = Depends(get_settings)):
    """2026-11-30, a machine's Devices detail: Check again. For this server, probe now and answer ``{setup}`` (200).
    For another computer, nothing is sent to it: the press is kept as a time and the computer probes again when it next
    checks in (``POST /sync/devices/me`` answers ``setupCheck``), then sends its new list — 202 ``{requestedAt}``.
    404 for an unknown or removed device; 409 ``setup_check_not_possible`` for a phone (it has no such list). Master
    token only (``/devices`` prefix)."""
    from api.services import device_setup

    if body.device is None:
        device_setup.forget()
        items = await run_in_threadpool(device_setup.own, settings, wait=True)
        return {"setup": device_setup.wire_own(items)}
    try:
        device = await run_in_threadpool(device_tokens.store().get, body.device)
    except KeyError:
        device = None
    if device is None or not device.active:
        raise HTTPException(status_code=404, detail="No such device.")
    if device.kind != "full":
        return JSONResponse(status_code=409, content={"code": "setup_check_not_possible",
                                                      "detail": "A phone has nothing to check here."})
    at = await run_in_threadpool(device_setup.request_check, device.id)
    from datetime import datetime, timezone

    return JSONResponse(status_code=202, content={
        "requestedAt": datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})


@router.get("/devices/reach")
async def device_reach(request: Request, check: bool = False, settings: Settings = Depends(get_settings)):
    """Settings → Devices' guided reach step (master token: under ``/devices``). Where this machine stands on the
    person's overlay — ``tailscale`` (missing, not-running, logged-out, stopped, running), ``step`` (one of
    ``reach.GUIDE_STEPS``), ``command`` (the exact command to copy, when one is the step), ``url`` (the served address
    a QR carries, ``ready`` only) and ``dnsName``. ``check=true`` also fetches this machine's own ``/healthz`` through
    that address, the way a phone would (``reach.self_check``), and names where it stopped. Cicada only looks: two
    bounded read-only CLI reads, and the one fetch on the person's ask. Not a Store domain; no ETag."""
    from api.remote import reach
    from api.routers.status import _active_bank_id

    answer = await run_in_threadpool(reach.guide, settings.port)
    answer["check"] = None
    if check and answer.get("url"):
        answer["check"] = await run_in_threadpool(
            lambda: reach.self_check(answer["url"], version=request.app.version, bank_id=_active_bank_id(settings)))
    return answer


class ReachServeBody(BaseModel):
    #: ``serve`` (the ``serve`` step's command) or ``stop`` (the ``ready`` step's ``stopCommand``). Never an argv.
    action: str


@router.post("/devices/reach/serve")
async def device_reach_serve(body: ReachServeBody, request: Request, settings: Settings = Depends(get_settings)):
    """The person's click (owner 2026-10-29, "Yes, one click"; the dated amendment to G132 (c)): run exactly the
    command the guide showed — ``tailscale serve --bg --https=8443 <port>`` on the ``serve`` step, or that one
    mapping's off on ``ready`` — then answer the fresh guide, checked the way a phone would. The argv is built by
    ``reach.run_serve`` from this backend's own port and the person's own ServeConfig, never from the request; never
    ``funnel`` or ``up``; 10 s cap. ``{ok, message, ran, reach}``; a step with nothing to run answers ``ok: false``
    with the sentence and runs nothing. Master token (under ``/devices``)."""
    from api.remote import reach
    from api.routers.status import _active_bank_id

    action = str(body.action or "").strip().lower()
    if action not in reach.SERVE_ACTIONS:
        raise HTTPException(status_code=422, detail="action must be 'serve' or 'stop'.")
    result = await run_in_threadpool(reach.run_serve, action, settings.port)
    answer = dict(result.pop("guide"))
    answer["check"] = None
    if result["ok"] and answer.get("url"):
        answer["check"] = await run_in_threadpool(
            lambda: reach.self_check(answer["url"], version=request.app.version, bank_id=_active_bank_id(settings)))
    return {**result, "reach": answer}


# --- Cicada's own tailnet node (G132, ruling 51g) ----------------------------------------------------------------------
# Under `/devices`, so the master token's alone (`auth.MASTER_ONLY_PREFIXES`): a paired device never turns it on or off.


class TailnetOnRequest(BaseModel):
    #: A Headscale (or other control server) the person named under Advanced; ``""`` goes back to Tailscale's own.
    controlUrl: str | None = Field(None, max_length=300)


@router.get("/devices/tailnet")
async def get_tailnet():
    from api.services import tailnet_node

    return await run_in_threadpool(tailnet_node.status)


@router.post("/devices/tailnet/on")
async def tailnet_on(req: TailnetOnRequest | None = None, settings: Settings = Depends(get_settings)):
    """The person's *Connect*: starts Cicada's node; its answer carries ``authUrl`` while it needs a sign-in."""
    from api.services import tailnet_node

    control = (req.controlUrl if req else None)
    if control and not tailnet_node.control_url_ok(control.strip()):
        raise HTTPException(status_code=400, detail="Use the https:// address of your control server.")
    return await run_in_threadpool(
        lambda: tailnet_node.turn_on(settings.port, control_url=control.strip() if control is not None else None))


class TailnetHostnameRequest(BaseModel):
    #: The person's preferred name on the tailnet; ``null`` or ``""`` goes back to the default.
    hostname: str | None = Field(None, max_length=100)


@router.put("/devices/tailnet/hostname")
async def tailnet_hostname(req: TailnetHostnameRequest, settings: Settings = Depends(get_settings)):
    """Owner 2026-12-05 (Rex's *Preferred Hostname*): the name this computer asks Tailscale for."""
    from api.services import tailnet_node

    try:
        return await run_in_threadpool(lambda: tailnet_node.set_hostname(req.hostname, settings.port))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/devices/tailnet/off")
async def tailnet_off():
    from api.services import tailnet_node

    return await run_in_threadpool(tailnet_node.turn_off)


@router.post("/devices/tailnet/logout")
async def tailnet_logout(settings: Settings = Depends(get_settings)):
    from api.services import tailnet_node

    return await run_in_threadpool(lambda: tailnet_node.log_out(settings.port))
