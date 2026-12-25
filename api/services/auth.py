"""Bearer-token auth for the localhost API.

Cicada's backend will start holding provider API keys (connections layer) and
writing files on the user's behalf, so an unauthenticated port 8000 is not
acceptable (claude-mem's port-37777 audit is the cautionary tale). The token
is generated once into ``$CICADA_HOME/api_token`` (0600); the companion app,
the MCP server and ``doctor.sh`` read the same file. ``CICADA_API_TOKEN``
overrides the file; ``CICADA_API_AUTH=off`` disables the check (tests/dev only
— logged loudly at startup).

**Device tokens (G181 phase 2, owner ruling 1, 2026-10-16).** Besides the master token, a request may carry a
per-device token the person issued on this server (``device_tokens``: named, hashed, revocable). It opens every route
but issuing and revoking under ``/devices`` (the master token's alone; reading the list is open, G181 phase 3) and the
writes under ``/remote`` that mint or open a G135 connector (a credential that would outlive the device's revocation),
and the device it names is recorded on ``request.state.device`` and bound for the request (``device_context``, so a
new episode records ``device``) — the only way the server learns a call came from one of the person's other machines.

Open paths (no bearer token required): ``GET /healthz`` (installer/doctor
liveness probe; without a token it says only ``status``, ``version`` and the bank ids — the memory's path, its counts
and the search index's state need the token, owner decision 3, 2026-10-16: through an overlay any device on the
person's tailnet could otherwise read the server's account name from the path), ``POST /capture/telegram`` (Telegram's servers hit this
webhook through a public tunnel and cannot send our bearer header), and
``GET /sources/connectors/<id>/callback`` for every OAuth connector in the
registry (G71, generalized Task 15 §3 — Pinterest and X today) — each OAuth
redirect lands in the user's own browser, which likewise cannot send it, so
each is gated instead by its own single-use, 10-minute ``state`` nonce; and
``GET /connections/byok-openrouter/callback/<nonce>`` (R-AG10), OpenRouter's
sign-in landing in the same browser, gated by its own single-use 10-minute
nonce carried in the PATH (OpenRouter appends only ``code``). The
Telegram route is gated by Telegram being *configured*
(``CICADA_TELEGRAM_BOT_TOKEN`` set) plus, when ``CICADA_TELEGRAM_WEBHOOK_SECRET``
is set in the same ``~/.cicada/secrets.env`` seam, a per-request constant-time
check of Telegram's ``X-Telegram-Bot-Api-Secret-Token`` header (set via
``setWebhook?secret_token=...``) — both checked in ``api/routers/capture.py``.
**The secret is provisioned automatically, not opt-in** (Devin PR #24 round 1,
finding 5): the first request that arrives with none configured triggers
``telegram_capture.ensure_webhook_secret``, which generates one, asks
Telegram what URL is currently registered (``getWebhookInfo``), and
re-registers it with the new ``secret_token`` (``setWebhook``) — only on
success is it persisted. Only if that auto-provisioning fails (no webhook
registered yet, no network, a Telegram API error) does the endpoint fall back
to the old token-only gate, logged loudly once so the gap is visible rather
than silently kept as the happy path — see G57.
"""
from __future__ import annotations

import os
import re
import secrets
from pathlib import Path

from fastapi import Header, HTTPException, Request
from loguru import logger

TOKEN_FILE_NAME = "api_token"

# The two literal always-open paths. The OAuth callback path is NOT a fixed
# literal here — see `_is_oauth_callback_path` below.
_STATIC_OPEN_PATHS = frozenset({
    "/healthz",
    "/capture/telegram",
    # G213: the agent API's how-to, the same text at both spellings; static, nothing about the person.
    "/llms.txt",
    # G212: a device redeems a one-time pairing code the person's own screen showed; the code is its credential.
    "/pair",
    # G132 phase 2: another device of the group asks which home this computer knows. The route checks the bearer
    # itself against this computer's store AND the registry it mirrored (a replica's own store does not hold the
    # group), and answers ids and numbers only.
    "/sync/peer",
    # G132 phase 3b: a device proves who it is before another trusts an address it found on the LAN — a fresh nonce,
    # signed by its registered key. Answers a signature and a device id only, never a name or a token.
    "/sync/hello",
    # G279: the sealed door inside this same HTTPS address. Its handshake is the credential (`carried_door`), and a
    # caller that fails it learns nothing `/healthz` does not say.
    "/door/keys",
    "/door/hello",
})


def _is_oauth_callback_path(path: str) -> bool:
    """``/sources/connectors/<id>/callback`` for an ``id`` currently in the
    connectors registry whose ``LOGIN_MODE`` is ``"oauth"`` (Task 15 §3), and
    ``/connections/<id>/callback/<nonce>`` for a provider sign-in (R-AG10) —
    only an OAuth connection id with a nonce of the exact minted shape, so a
    stray path under ``/connections`` never loses its bearer check.

    Import is local: ``api.services.connections.secrets`` (which every
    connector module uses for credential storage) imports ``cicada_home``
    from THIS module, so a top-level import of the connectors registry here
    would be circular.
    """
    from api.services.connectors import ADAPTERS

    parts = path.split("/")
    if len(parts) == 5 and parts[1] == "connections" and parts[3] == "callback":
        from api.services.connections import openrouter

        return parts[2] in openrouter.OAUTH_CONNECTION_IDS and bool(openrouter.NONCE_RE.match(parts[4]))
    if len(parts) != 5 or parts[1:3] != ["sources", "connectors"] or parts[4] != "callback":
        return False
    adapter = ADAPTERS.get(parts[3])
    if adapter is None:
        return False
    from api.services.connectors import base

    return base.signs_in(adapter)


class _OpenPaths:
    """Supports ``path in _OPEN_PATHS`` like the frozenset it replaces, but
    resolves the OAuth-callback half live against the connectors registry
    instead of hardcoding one literal per adapter — so a new OAuth connector
    is auth-exempt on its callback route for free, and a credentials-only
    adapter (Reddit) never gets one."""

    def __contains__(self, path: object) -> bool:
        if not isinstance(path, str):
            return False
        return (path in _STATIC_OPEN_PATHS or _is_oauth_callback_path(path)
                # G132 bring-in: the second home answers the home it was paired with; each route checks the caller
                # itself (`home_move.peer_caller`, as `/sync/peer` does) and serves only the device it sealed for.
                or path.startswith("/sync/bring-in/source/")
                # G213: the agent API checks its own bearer — a connector token, never this one (`routers/agent_api`).
                or path.startswith("/v1/")
                # G187: the web UI's own files — code, never memory; every read it makes sends its device token.
                or path == "/ui" or path.startswith("/ui/")
                # G279: a sealed session's frames; a session that is not open is a 404 before a byte is read.
                or path.startswith("/door/frames/"))


_OPEN_PATHS = _OpenPaths()


def cicada_home() -> Path:
    """Machine-global Cicada state dir (``~/.cicada`` or ``$CICADA_HOME``), 0700."""
    raw = os.environ.get("CICADA_HOME") or str(Path.home() / ".cicada")
    home = Path(raw).expanduser()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    return home


def auth_enabled() -> bool:
    return os.environ.get("CICADA_API_AUTH", "on").strip().lower() not in {"off", "0", "false"}


def credential(authorization: str | None) -> str:
    """The token an ``Authorization`` header carries: ``Bearer <token>``, or ``DPoP <token>`` — the scheme RFC 9449
    gives a key-bound token (2026-10-29). Either scheme reaches the same check; what makes a bound token work is the
    proof beside it, never the word in front of it. "" for anything else."""
    if not authorization:
        return ""
    scheme, _, rest = authorization.partition(" ")
    return rest.strip() if scheme.lower() in ("bearer", "dpop") else ""


def bearer_token(authorization: str | None) -> str:
    """The token of an ``Authorization: Bearer <token>`` header, "" for any other scheme. The remote connector and
    the agent API take only Bearer; :func:`credential` also takes DPoP for a device's key-bound token."""
    value = (authorization or "").strip()
    return value[7:].strip() if value.lower().startswith("bearer ") else ""


def hash_token(secret: str) -> str:
    """The sha256 a stored token, link secret, pairing code or OAuth value is kept as (never the value itself). Every
    secret reaching it is ASCII (each store's pattern checks first), so UTF-8 gives the digests already stored."""
    import hashlib

    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


#: 2026-10-29: the words a refused proof answers (the reason itself rides ``WWW-Authenticate``, an enum).
PROOF_REFUSED = ("This device's token works only with its own key, and this request's proof did not pass. "
                 "Check the device's clock, or pair it again.")


def proof_refusal(reason: str) -> HTTPException:
    return HTTPException(status_code=401, detail=PROOF_REFUSED, headers={
        "WWW-Authenticate": f'DPoP error="invalid_dpop_proof", error_description="{reason}"',
        "Cache-Control": "no-store"})


def check_proof(device, token: str, request: Request) -> str | None:
    """A key-bound device's request must carry a proof of that key for this very request (``device_proof``): the
    thumbprint, else :class:`HTTPException` 401 — never a fall back to bearer. An unbound device: None, nothing
    checked (the proof header, if any, is ignored)."""
    if not getattr(device, "key_thumbprint", None):
        return None
    from api.services import device_proof

    try:
        jkt = device_proof.verify(request.headers.get(device_proof.HEADER), method=request.method,
                                  path=request.url.path, token=token)
    except device_proof.ProofError as exc:
        raise proof_refusal(exc.reason) from None
    if not secrets.compare_digest(jkt, device.key_thumbprint):
        raise proof_refusal("wrong_key")
    return jkt


def bearer_admits(authorization: str | None, request: Request | None = None) -> bool:
    """Whether an ``Authorization`` header carries the master token or an active device token — for an OPEN route that
    says more to a caller who holds one (``/healthz``'s paths, owner decision 3, 2026-10-16). True when auth is off.
    A key-bound device admits only with its proof (``request`` carries it; without one it never admits). Never raises;
    an unreadable device store admits nothing."""
    if not auth_enabled():
        return True
    supplied = credential(authorization)
    if not supplied:
        return False
    if secrets.compare_digest(supplied.encode("utf-8"), get_token().encode("utf-8")):
        return True
    from api.services import device_tokens

    if not device_tokens.looks_like(supplied):
        return False
    try:
        device = device_tokens.store().verify(supplied)
    except Exception:  # noqa: BLE001 — fail closed
        return False
    # G212: a capture-only device (a phone) gets the open answer — liveness and identity, never the memory's path.
    if device is None or device.kind == "capture":
        return False
    if device.key_bound:
        if request is None:
            return False
        try:
            check_proof(device, supplied, request)
        except HTTPException:
            return False
    return True


def get_token() -> str:
    env = (os.environ.get("CICADA_API_TOKEN") or "").strip()
    if env:
        return env
    path = cicada_home() / TOKEN_FILE_NAME
    if path.exists():
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    token = secrets.token_urlsafe(32)
    path.write_text(token + "\n", encoding="utf-8")
    path.chmod(0o600)
    logger.info(f"Generated API token at {path}")
    return token


#: Paths only the master token may use (G181 phase 2, owner ruling 1): issuing and revoking device tokens is an act of
#: the person on the server, never of a device. Reading the list is not (G181 phase 3): a device's app shows the
#: person which of their devices reach this server (ids, names and times only), and still cannot add or revoke one.
#: Ruling 84 (2026-11-26): the folders Cicada's own agent may read are this computer's, and their names say what is on its disk, so
#: the list is the server's own token alone for reading as well as for changing (the CLI on this computer holds it; another device's
#: Settings answers that this is the server's).
#: 2026-12-05: Settings → Storage (`storage_usage`) — what this computer holds; a device and the remote connector never see it.
#: G283, ruling 115: what Cicada asked its models is this computer's, so its switch, its size and its delete are too.
MASTER_ONLY_PREFIXES = ("/devices", "/settings/agent-folders", "/settings/training-record", "/storage")
#: G212: a device's app also reads the devices' status (names, connected, how, queue) — reading, never minting.
_DEVICE_READABLE = frozenset({("GET", "/devices"), ("GET", "/devices/status")})
#: Writes only the master token may make under these prefixes: minting, rotating or turning on a G135 remote
#: connector. A connector token a device minted would outlive the device's own revocation (and the listener it turns
#: on faces the person's tunnel), so a device may read the connector state and revoke, never create or open.
#: G132 phase 1: turning publishing on or off, and "publish from here", are the person's acts on the home, never a
#: device's (a device reads the switch and, as a full device, the log).
#: G132 phase 2: a take-over is this computer's own act on the person's OK (never a device's); a move is not listed —
#: the person's Sleep page on any of their full devices asks the home to move (`POST /sync/home/move`).
#: G132 phase 3b: the relay setting, joining over the relay and the app's LAN finds are this computer's own acts.
MASTER_ONLY_WRITE_PREFIXES = ("/sleep/update", "/remote", "/agent-api", "/sync/publish", "/sync/replica", "/sync/home/take-over",
                              "/sync/relay", "/sync/discovered", "/sync/network", "/sync/keys-managed",
                              "/sync/jobs-allowed",
                              # G132 bring-in: the person's own act on the home; it mints the other computer a token.
                              "/sync/bring-in",
                              # G282: the backup computer, Back up now and restore are the person's acts.
                              "/backup/place", "/backup/now", "/backup/restore")
_MASTER_ONLY_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH"})


#: G212 (owner 2026-10-22): everything a capture-only device token (a paired phone's) may reach — send a link with a
#: note, send a note, send a photo or a file (G91, ruling 38, 2026-10-23), read back its own recent captures, and see what waits for
#: Sleep as counts per source plus its own waiting items (`GET /capture/queue`, 2026-11-30) and, since ruling 101
#: (owner 2026-12-06), every waiting item by title (its `items`, never a body, a preview or a link). Exact
#: paths, never prefixes; `/healthz` is open to anyone. Every other route answers 403 to it, the device routes included.
CAPTURE_ROUTES = frozenset({("POST", "/sources/save"), ("POST", "/capture/note"), ("POST", "/capture/file"),
                            ("POST", "/capture/isbn"),
                            ("GET", "/capture/mine"), ("GET", "/capture/queue"),
                            # 2026-12-02: the phone's Devices screen (names, dots, last seen; never a key or a setup).
                            ("GET", "/capture/devices"),
                            # 2026-12-05: the share sheet's save choices (the four reasons and his taste chips),
                            # read-only, so the phone's sheet offers the same choices as the Mac (ruling 95: reads).
                            ("GET", "/capture/save-options"),
                            # 2026-12-06 (phone parity slice 1, ruling 95: reads): Sleep's state for the phone's room
                            # and Queue, counts and words only, with the worm's mood worked out on the server.
                            ("GET", "/capture/sleep"),
                            # 2026-12-06 (phone parity slice 5, ruling 102 / DECISION 2, owner 2026-12-06: the phone may write a
                            # LISTED set, each an exact route, each stamped with the phone): Settings → You, Sleep's
                            # schedule, run options and engine (an engine already connected, `sleep_phone_guard`), the
                            # engine list, and the three outbound gates. `/connections`, `/devices/{id}`, `/storage`,
                            # keys and the memory home stay the Mac's.
                            ("GET", "/settings/owner"), ("PUT", "/settings/owner"),
                            ("GET", "/sleep/schedule"), ("PUT", "/sleep/schedule"),
                            ("GET", "/sleep/run-options"), ("PUT", "/sleep/run-options"),
                            ("GET", "/sleep/engine"), ("PUT", "/sleep/engine"),
                            ("GET", "/providers"), ("GET", "/capture/privacy"),
                            # 2026-12-06 (ruling 102, amending ruling 95's "writes stay the Mac's"): Sleep's run buttons,
                            # the Mac's own handlers, each stamped as the phone's in the log (`sleep_phone_stamp`).
                            ("POST", "/sleep/trigger"), ("POST", "/sleep/cancel"), ("POST", "/sleep/run/end"),
                            ("POST", "/sleep/parked/retry"),
                            # 2026-12-06 (phone parity slice 4, owner D2: the phone may answer Sleep's questions): the
                            # questions Cicada asks in a sentence with their one-tap answers (a read), one turn of the
                            # catch-up chat on his own engine (writes nothing) and the chat kept as one episode. Each
                            # answer is stamped `via: phone` with the device (see CAPTURE_ROUTE_PATTERNS).
                            ("GET", "/inbox/catchup/queue"), ("POST", "/inbox/catchup/turn"),
                            ("POST", "/inbox/catchup/record"),
                            # 2026-12-06 (phone parity slice 6, ruling 103 amending ruling 32, on ruling 102's list):
                            # Settings → Devices → Connected apps. The connector state and its list (never a token),
                            # and a sign-in approved by the code the person typed. See `PHONE_REMOTE_ROUTES`.
                            ("GET", "/remote/status"), ("GET", "/remote/connectors"),
                            ("POST", "/remote/oauth/match"), ("POST", "/remote/oauth/approve"),
                            # Ruling 104 (owner 2026-12-06, DECISION 5 of the phone parity plan, slice 7): Settings →
                            # Sources. The rows the Mac shows (never a credential's value), and GitHub's sign-in by its
                            # device code (the device code stays on the server; the phone shows the user code). The
                            # per-connector routes are in `_phone_source_route`; credentials, the client file, Sync
                            # now, Disconnect and the GET callback stay the Mac's.
                            ("GET", "/sources/connectors"),
                            ("GET", "/sources/github/connect"), ("POST", "/sources/github/connect"),
                            ("DELETE", "/sources/github/connect"),
                            ("POST", "/sources/github/connect/poll"),
                            ("POST", "/sources/github/connect/installation"),
                            # Ruling 108 (G272, owner 2026-12-09: "i would only have notifications appear from my
                            # cicada phone app"): the reminders the phone schedules as local notifications.
                            ("GET", "/reminders"),
                            ("POST", "/capture/pages/check"),
                            # Ruling 117 (owner 2026-12-21, amending 38 and 95): the phone may search, ask and list page
                            # names. Names, titles and what Ask wrote; never a conversation's text (`phone_memory`).
                            ("GET", "/capture/memory"), ("POST", "/capture/find"), ("POST", "/capture/ask")})
#: 2026-12-02: one of the asking device's OWN captures in detail (`GET /capture/mine/{episode}`): the route answers 404
#: for any episode another device or source wrote, so the line above still holds. A pattern, never a bare prefix.
#: Ruling 95 (owner 2026-12-02, "FULL READ"): a paired phone reads every page, read-only, through its own route
#: (`GET /capture/pages/{page}`); that supersedes the capture-only line of ruling 38 / G212 for reads, never for
#: writes. Revoking the phone ends it at once: every request checks the token against the store first.
CAPTURE_ROUTE_PATTERNS = (("GET", re.compile(r"/capture/mine/ep_[A-Za-z0-9._-]{1,200}")),
                          # Ruling 97: a phone deletes only what it sent (the route answers 404 for any other).
                          ("DELETE", re.compile(r"/capture/mine/ep_[A-Za-z0-9._-]{1,200}")),
                          ("GET", re.compile(r"/capture/pages/[A-Za-z0-9_-][A-Za-z0-9._-]{0,199}")),
                          # Ruling 117: one group's page names, and the asking phone's own question.
                          ("GET", re.compile(r"/capture/memory/[a-z]{1,20}")),
                          ("GET", re.compile(r"/capture/ask/[A-Za-z0-9-]{8,64}")),
                          # 2026-12-06 (phone parity slice 4, owner D2): answering one of Sleep's questions, by its
                          # file's own id only (`inbox-012`): never an agent's request, a group or a decision (their
                          # ids are other shapes). The answer is stamped as the phone's.
                          ("POST", re.compile(r"/inbox/inbox-[0-9]{1,9}/resolve")),
                          # Ruling 103 (slice 6): remove a connected app, and deny the sign-in the phone just matched
                          # by its code (a `ref` only `POST /remote/oauth/match` hands it).
                          ("DELETE", re.compile(r"/remote/connectors/[a-z0-9]{8}")),
                          # Ruling 108 (G272): the person's tap on a reminder's notification or row, by its id only.
                          ("POST", re.compile(r"/reminders/R[0-9]{1,6}/(?:done|drop|later)")),
                          # G272 slice c: the person's tap on a save the weekly pick offered.
                          ("POST", re.compile(r"/reminders/later/[\w.:-]{1,200}/(?:done|skip|drop)")),
                          ("POST", re.compile(r"/remote/oauth/requests/rq_[0-9a-f]{16}/deny")))


#: Ruling 103 (owner 2026-12-06, DECISION 3 of the phone parity plan, amending ruling 32's "consent happens in the
#: Cicada app on the Mac"): the `/remote` WRITES a paired phone may make, though `/remote` is the master token's write
#: prefix. Approving a sign-in by the code his own browser shows (the phone asks for Face ID first), and denying the one
#: it matched. Only a capture-kind device (the phone) passes here; a full device is held to the master-only line as
#: before, and every other `/remote` write (Funnel, the listener, a link connector's create and rotate, deny-all) stays
#: the Mac's. A test walks the router and holds this.
PHONE_REMOTE_WRITES = frozenset({("POST", "/remote/oauth/match"), ("POST", "/remote/oauth/approve")})
_PHONE_REMOTE_WRITE_PATTERNS = (("POST", re.compile(r"/remote/oauth/requests/rq_[0-9a-f]{16}/deny")),)


#: Ruling 104 (slice 7): the per-connector routes a paired phone may reach, for a connector id in the registry only
#: (an exact id, never a prefix): start a sign-in, hand back what its loopback caught, and choose what a new connection
#: reads. Built on first use (the registry imports this module, as `_is_oauth_callback_path` says).
_PHONE_SOURCE_ACTIONS = (("POST", "authorize"), ("POST", "finish"), ("GET", "containers"), ("PUT", "scope"))
_phone_source_rx: re.Pattern | None = None


def _phone_source_route(method: str, path: str) -> bool:
    global _phone_source_rx
    if _phone_source_rx is None:
        from api.services.connectors import ADAPTERS

        ids = "|".join(re.escape(i) for i in sorted(ADAPTERS))
        _phone_source_rx = re.compile(rf"/sources/connectors/(?:{ids})/(authorize|finish|containers|scope)")
    m = _phone_source_rx.fullmatch(path)
    return bool(m) and (method, m.group(1)) in _PHONE_SOURCE_ACTIONS


def capture_route(method: str, path: str) -> bool:
    """Whether a capture-only device token may reach this route."""
    method = method.upper()
    return (method, path) in CAPTURE_ROUTES or any(
        m == method and rx.fullmatch(path) for m, rx in CAPTURE_ROUTE_PATTERNS) or _phone_source_route(method, path)
def phone_remote_write(method: str, path: str) -> bool:
    """Whether this is one of the `/remote` writes a paired phone may make (ruling 103)."""
    method = method.upper()
    return (method, path) in PHONE_REMOTE_WRITES or any(
        m == method and rx.fullmatch(path) for m, rx in _PHONE_REMOTE_WRITE_PATTERNS)


#: 2026-10-29: what any device token may do to ITSELF, whatever its kind: bind its own key (and narrow itself to
#: capture-only). Under `/devices`, but about the asking device alone — never another, never a new one.
DEVICE_SELF_ROUTES = frozenset({("POST", "/devices/me/key"), ("POST", "/devices/me/report"),
                                ("POST", "/devices/me/presence-key")})


#: Ruling 111b (owner 2026-12-10): what a phone whose token is not tied to its own key may do — send, and see what it
#: sent. A copy of such a token works anywhere, so it reads no page and changes nothing. The phone app ties itself to
#: its key the first time it opens (``POST /devices/me/key``), and then has the whole list above.
UNBOUND_PHONE_ROUTES = frozenset({("POST", "/sources/save"), ("POST", "/capture/note"), ("POST", "/capture/file"),
                                  ("POST", "/capture/isbn"), ("GET", "/capture/mine")})
#: Ruling 111b: where the home itself checks that the person said yes on the phone (``check_presence``): letting an app
#: in, starting a source's sign-in, and changing which engine reads the memory. With `_phone_source_route`'s authorize.
PRESENCE_ROUTES = frozenset({("POST", "/remote/oauth/approve"), ("PUT", "/sleep/engine"),
                             ("POST", "/sources/github/connect")})
PRESENCE_REFUSED = "Confirm it's you on the phone, then try again."


def presence_route(method: str, path: str) -> bool:
    method = method.upper()
    return (method, path) in PRESENCE_ROUTES or (
        method == "POST" and path.endswith("/authorize") and _phone_source_route(method, path))


async def check_presence(device, token: str | None, request: Request) -> None:
    """403 unless this request carries the phone's Face ID proof, by whichever way it came in: ``token`` is None for a
    request the relay or the door carried, which brings no token for the proof to name. A phone that has not sent its Face ID key yet (an app
    from before it) is let through on its own device key, as it was: it sends the key the first time an updated app
    opens, and from then on can never go back."""
    expected = getattr(device, "presence_thumbprint", None)
    if not expected or device.kind != "capture" or not presence_route(request.method, request.url.path):
        return
    from api.services import device_proof

    try:
        jkt = device_proof.verify(request.headers.get(device_proof.PRESENCE_HEADER), method=request.method,
                                  path=request.url.path, token=token, body=await request.body())
        if not secrets.compare_digest(jkt, expected):
            raise device_proof.ProofError("wrong_key")
    except device_proof.ProofError as exc:
        raise HTTPException(status_code=403, detail=PRESENCE_REFUSED, headers={
            "Cicada-Presence-Error": exc.reason, "Cache-Control": "no-store"}) from None


#: Ruling 111b: a phone unused for 60 days. A 401, which every phone app already answers by offering to pair again.
LAPSED_TEXT = "This phone wasn't used for 60 days, so it has to be paired again: on the computer, Settings, Devices."


def _refuse_lapsed(device) -> None:
    if device.lapsed():
        raise HTTPException(status_code=401, detail=LAPSED_TEXT)


#: G279: said only to the device itself (its own token, or its own key over a carrier): the person removed it, so a phone
#: may delete what it keeps. Any other refusal says nothing like it, and a phone keeps everything.
REMOVED_HEADERS = {"Cicada-Device": "removed"}


def _not_admitted(device=None) -> HTTPException:
    """One 401 for every caller; ``device``: the removed row this caller proved to be."""
    removed = device is not None and bool(device.revoked_at)
    return HTTPException(status_code=401, detail="missing or invalid bearer token",
                         headers=dict(REMOVED_HEADERS) if removed else None)


def _master_only(path: str, method: str = "GET") -> bool:
    if (method.upper(), path) in _DEVICE_READABLE:
        return False
    if any(path == p or path.startswith(p + "/") for p in MASTER_ONLY_PREFIXES):
        return True
    return method.upper() in _MASTER_ONLY_WRITE_METHODS and any(
        path == p or path.startswith(p + "/") for p in MASTER_ONLY_WRITE_PREFIXES)


def _refusal(device, method: str, path: str, *, proven: bool) -> str | None:
    """Why a device token is refused this route, or None. Its own key and report always pass; then the master-only
    paths (a phone's ruling-103 sign-in writes excepted); then, for a capture-kind device, its exact list, which is
    :data:`UNBOUND_PHONE_ROUTES` until its requests are ``proven`` (its key's proof, or the relay frame's signature)."""
    route = (method.upper(), path)
    if route in DEVICE_SELF_ROUTES:
        return None
    phone = device.kind == "capture"
    if _master_only(path, method) and not (phone and phone_remote_write(*route)):
        return "only the server's own token may do this"
    if phone and not (capture_route(*route) if proven else route in UNBOUND_PHONE_ROUTES):
        return "this device may only send captures"
    return None


async def _admit_relay_device(request: Request, device_id: str) -> None:
    """A request a relay frame carried (G132 phase 3b): the device is the one whose relay key signed the frame, looked
    up again here (a revoke between the frame and this request is a 401), and held to every rule a device token is —
    the master-only paths, a capture device's routes, the person's Face ID (ruling 111b). The frame's signature stands
    in for a bound key's proof, never for the person's yes. The door's requests come here too (``sync_door``)."""
    from api.services import device_context, device_tokens

    try:
        device = device_tokens.store().get(str(device_id))
    except Exception:  # noqa: BLE001 — fail closed
        device = None
    if device is None or not device.active:
        raise _not_admitted(device)
    _refuse_lapsed(device)
    refused = _refusal(device, request.method, request.url.path, proven=True)
    if refused:
        raise HTTPException(status_code=403, detail=refused)
    await check_presence(device, None, request)
    request.state.device = device
    device_context.bind(device.id)
    try:
        device_tokens.store().touch(device.id)   # ruling 111b: a phone that only comes over the relay is in use too
    except Exception:  # noqa: BLE001 - a usage stamp never fails a request
        pass
    from api.services import device_live

    device_live.heard(device.id)   # 2026-11-30: a relay-carried request is a sign of life too (the live link)


def request_device(request: Request):
    """The device whose token signed this request (``device_tokens.Device``), or None for the master token, an open
    path, or auth turned off. Set only by :func:`require_token` from the token itself — never from anything the client
    says about itself."""
    return getattr(request.state, "device", None)


def phone_device(request: Request):
    """The paired phone (a capture-kind device) that signed this request, or None for the master token or a full device.
    Phone parity slice 5 (DECISION 2): a settings write a phone makes is stamped with it (``via: phone`` + its id) and
    held to the listed rules (an engine already connected, no extra-usage switch); the Mac's own writes are unchanged."""
    device = request_device(request)
    return device if device is not None and getattr(device, "kind", None) == "capture" else None


#: G132 phase 3b: keys ``sync_relay_link`` alone sets on the ASGI scope of a request it runs in process for a relay
#: frame it verified (membership, signature, counter, epoch key): the sender's relay signing key and, at a home, the
#: device row it belongs to. A network server never sets a custom scope key, so no client can claim either.
RELAY_SENDER_SCOPE = "cicada.relay_sender"
RELAY_DEVICE_SCOPE = "cicada.relay_device"
#: G132 ruling 51f (D3): the device the home-network door's handshake proved (its signing key against the registry),
#: set by ``sync_door`` alone on a request it runs in process. Read by the open peer routes (``/sync/peer``) the way
#: a relay frame's sender is; a device route is admitted through ``RELAY_DEVICE_SCOPE`` as before.
DOOR_DEVICE_SCOPE = "cicada.door_device"


async def require_token(
    request: Request,
    authorization: str | None = Header(default=None),
) -> None:
    """App-wide dependency: 401 unless the bearer token is the master token or an active device token
    (``device_tokens``, G181 phase 2). A device token is refused (403) on the master-only paths."""
    from api.services import device_context

    request.state.device = None
    device_context.bind(None)
    if not auth_enabled() or request.url.path in _OPEN_PATHS:
        return
    relay_device = request.scope.get(RELAY_DEVICE_SCOPE)
    if relay_device is not None:
        await _admit_relay_device(request, relay_device)
        return
    supplied = credential(authorization)
    if supplied and secrets.compare_digest(supplied.encode("utf-8"), get_token().encode("utf-8")):
        return
    from api.services import device_tokens

    device = None
    if device_tokens.looks_like(supplied):
        try:
            device = device_tokens.store().verify(supplied)
        except Exception:  # noqa: BLE001 - an unreadable store admits no device (fail closed)
            device = None
    if device is None:
        try:
            removed = device_tokens.store().removed(supplied) if device_tokens.looks_like(supplied) else None
        except Exception:  # noqa: BLE001 - unreadable: say nothing more
            removed = None
        raise _not_admitted(removed)
    # 2026-10-29: a key-bound token is checked against its proof before anything else is said about it (a copied
    # bound token learns nothing from a 403 either).
    request.state.device_jkt = check_proof(device, supplied, request)
    _refuse_lapsed(device)
    refused = _refusal(device, request.method, request.url.path, proven=request.state.device_jkt is not None)
    if refused:
        raise HTTPException(status_code=403, detail=refused)
    await check_presence(device, supplied, request)
    request.state.device = device
    device_context.bind(device.id)
    try:
        device_tokens.store().touch(device.id)
    except Exception:  # noqa: BLE001 - a usage stamp never fails a request
        pass
    from api.services import agent_seen

    # G212: how the device reached this server (loopback = its tunnel, a tailnet address or Serve header = Tailscale),
    # read from the request alone. Throttled to a write a minute; never fails a request.
    agent_seen.stamp_device(device.id, agent_seen.how_from_request(
        peer=request.client.host if request.client else None, headers=request.headers, device=True))
