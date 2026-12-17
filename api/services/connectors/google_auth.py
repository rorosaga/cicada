"""Google's sign-in for a source, on the person's own OAuth client (G155).

**Why there is no Cicada client.** Gmail's read scope is a *restricted* scope: an app that asks other people for it
needs Google's verification and a yearly security assessment, which an open-source, local-first app cannot carry. Google's
**Personal mode** (the one-click page :func:`setup_url` opens) makes, for the signed-in account alone, a private Cloud
project and a *Desktop* OAuth client that works only for that account and needs no verification. The person downloads
its JSON and chooses the file in Cicada (never pastes text: ROR-113). Cicada keeps the client id and secret in
``secrets.env`` (0600), as it keeps every credential; nothing about a client is in the repo, a bank, a log or a reply.
The approach and Google's behaviour follow gbrain (MIT, ``src/core/creds/providers/google.ts``); the code is our own.

**The sign-in.** Authorization code + PKCE (S256), ``access_type=offline`` and ``prompt=consent`` so Google gives a
refresh token, ``include_granted_scopes=false`` so no other tool's earlier grant rides in. The redirect is this backend's
own loopback callback (``/sources/connectors/<id>/callback``; a desktop client accepts any loopback port and path).
Refresh happens before a sync (:func:`prepare`); Disconnect revokes at Google (:func:`revoke`) then forgets.

**One sign-in, several things read (G155, 2026-12-01).** Gmail, Google Calendar and Google Drive are separate Sources
rows (each its own status, count, Disconnect) that share *this* sign-in and the one client file. Adding a second row is
one more Google consent through incremental authorization (``include_granted_scopes=true`` plus the one new scope), never
a second client file. The services in use are kept in ``CICADA_GOOGLE_SERVICES``; a row reads only with its own scope
granted *and* its name in that list, so disconnecting Calendar while Gmail stays on stops Calendar's reads without
touching Gmail's sign-in, and the last Disconnect ends the grant at Google and forgets the lot. A sign-in as another
Google account than the one already connected is refused (one account per client file).

**Read-only, three times over.** Cicada asks only for scopes in :data:`READ_ONLY_SCOPES` (:data:`SCOPES` is Gmail's:
``openid email gmail.readonly``; a service adds only its own read scope); it records the scopes Google *says* it granted (``CICADA_GOOGLE_SCOPES``); and
:func:`assert_ingest_only` refuses, before anything is stored, a grant holding **any** scope outside the read-only set,
unknown ones included, and revokes it. The same check runs on every refresh. A grant that left out Gmail (granular
consent) is refused in words too.

**Errors in the person's words.** ``invalid_grant`` on a refresh is "connect again" (the sign-in is marked lapsed); a
client Google no longer accepts says to choose the file again; nothing here puts a URL, a body, a token or an address in
an error, a log or ``sync_state``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets as pysecrets
import time
from urllib.parse import urlencode, urlparse

from loguru import logger

from api.services.connections import secrets
from api.services.connectors import base, tier2

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
HOSTS = frozenset({"accounts.google.com", "oauth2.googleapis.com", "openidconnect.googleapis.com"})

#: Google's one-click Personal-mode page: a private Cloud project and a Desktop client for the signed-in account.
SETUP_URL = ("https://console.cloud.google.com/auth/overview/personal?apis=ws,wsmcp,tasksmcp&clientType=desktop"
             "&isAgent=true")

GMAIL_READ = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR_READ = "https://www.googleapis.com/auth/calendar.readonly"
DRIVE_READ = "https://www.googleapis.com/auth/drive.readonly"
#: Gmail's first sign-in (``SCOPES`` stays the name Gmail's tests and docs use); a service adds only its own scope.
SCOPES = ("openid", "email", GMAIL_READ)
#: The things one Google sign-in can read, each with the one read scope it needs and the words for it.
SERVICES: dict[str, str] = {"gmail": GMAIL_READ, "calendar": CALENDAR_READ, "drive": DRIVE_READ}
SERVICE_WORDS = {"gmail": "Gmail", "calendar": "Google Calendar", "drive": "Google Drive"}
#: Every scope a stored grant may hold. Anything else is write-capable (or unknown) and is refused.
IDENTITY_SCOPES = frozenset({"openid", "email", "profile", "https://www.googleapis.com/auth/userinfo.email",
                             "https://www.googleapis.com/auth/userinfo.profile"})
READ_ONLY_SCOPES = IDENTITY_SCOPES | {GMAIL_READ, CALENDAR_READ, DRIVE_READ}

CLIENT_ID_ENV = "CICADA_GOOGLE_CLIENT_ID"
CLIENT_SECRET_ENV = "CICADA_GOOGLE_CLIENT_SECRET"
TOKEN_ENV = "CICADA_GOOGLE_TOKEN"
REFRESH_ENV = "CICADA_GOOGLE_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_GOOGLE_TOKEN_EXPIRES"
SCOPES_ENV = "CICADA_GOOGLE_SCOPES"
EMAIL_ENV = "CICADA_GOOGLE_EMAIL"
HOW_ENV = "CICADA_GOOGLE_AUTH"
#: Which of :data:`SERVICES` the person has connected (space separated). Absent on a sign-in made before services were
#: named: then the granted scopes say (:func:`services`).
SERVICES_ENV = "CICADA_GOOGLE_SERVICES"
HOW_APP, HOW_RECONNECT = "app", "reconnect"
SECRET_NAMES = (CLIENT_ID_ENV, CLIENT_SECRET_ENV, TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, SCOPES_ENV, EMAIL_ENV, HOW_ENV,
                SERVICES_ENV)

REFRESH_MARGIN_S = 300
STATE_TTL_S = 600
MAX_CLIENT_BYTES = 16_384

NEEDS_FILE = "Choose the file you downloaded from Google first."
NOT_REACHED = "Google did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Google's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Google ended Cicada's access. Connect again in Sources."
WRONG_CLIENT = ("That file is for a website, not a desktop app. Open Google again and download the file it makes for "
                "your account.")
UNREADABLE_CLIENT = "That is not the file Google gave you. Open Google again and download it from there."
REFUSED_CLIENT = "Google no longer accepts the file Cicada has. Open Google again and choose the new one."
OTHER_ACCOUNT = "Google made that file for another account. Sign in to Google as that account, or open Google again."
CODE_EXPIRED = "That sign-in was already used or took too long. Start again."
NO_LASTING = "Google did not give Cicada lasting access. Connect again and keep every box ticked."
NO_MAIL = "Gmail was left unticked on Google's page. Connect again and keep it ticked."
DIFFERENT_ACCOUNT = ("That is not the Google account Cicada is already connected to. Sign in with the same account, or "
                     "disconnect Google there first.")


def unticked_words(service: str) -> str:
    return NO_MAIL if service == "gmail" else (f"{SERVICE_WORDS.get(service, 'Google')} was left unticked on Google's "
                                               "page. Connect again and keep it ticked.")
NO_ACCOUNT = "Google did not say which account signed in. Connect again."


WRITE_REFUSED = "Google gave more access than Cicada asked for (it would be able to change things), so Cicada kept none of it."


# --- the client the person downloaded ----------------------------------------------------------------------------


def parse_client(raw: bytes | str) -> tuple[str, str]:
    """``(client_id, client_secret)`` from the JSON Google offers to download, or a :class:`base.ConnectorError` in
    words. Only the ``installed`` (Desktop) shape is taken: a ``web`` client cannot use a loopback redirect."""
    data = raw.encode("utf-8") if isinstance(raw, str) else bytes(raw or b"")
    if not data.strip() or len(data) > MAX_CLIENT_BYTES:
        raise base.ConnectorError(UNREADABLE_CLIENT)
    try:
        parsed = json.loads(data.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise base.ConnectorError(UNREADABLE_CLIENT)
    if not isinstance(parsed, dict):
        raise base.ConnectorError(UNREADABLE_CLIENT)
    if "web" in parsed:
        raise base.ConnectorError(WRONG_CLIENT)
    installed = parsed.get("installed")
    if not isinstance(installed, dict):
        raise base.ConnectorError(UNREADABLE_CLIENT)
    client_id = str(installed.get("client_id") or "").strip()
    client_secret = str(installed.get("client_secret") or "").strip()
    if not client_id.endswith(".apps.googleusercontent.com") or any(c.isspace() for c in client_id) or not client_secret \
            or any(c.isspace() for c in client_secret):
        raise base.ConnectorError(UNREADABLE_CLIENT)
    return client_id, client_secret


def has_client() -> bool:
    values = secrets.load_secrets()
    return bool((values.get(CLIENT_ID_ENV) or "").strip() and (values.get(CLIENT_SECRET_ENV) or "").strip())


def save_client(raw: bytes | str) -> None:
    """Store the downloaded client. A different client than the one a sign-in was made with ends that sign-in (its
    tokens belong to the old client), so the person signs in again with the new one."""
    client_id, client_secret = parse_client(raw)
    if (secrets.load_secrets().get(CLIENT_ID_ENV) or "").strip() not in ("", client_id):
        for name in (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, SCOPES_ENV, EMAIL_ENV, HOW_ENV, SERVICES_ENV):
            secrets.remove_secret(name)
    secrets.set_secret(CLIENT_ID_ENV, client_id)
    secrets.set_secret(CLIENT_SECRET_ENV, client_secret)


def _client() -> tuple[str, str]:
    values = secrets.load_secrets()
    client_id, client_secret = (values.get(CLIENT_ID_ENV) or "").strip(), (values.get(CLIENT_SECRET_ENV) or "").strip()
    if not client_id or not client_secret:
        raise base.ConnectorError(NEEDS_FILE)
    return client_id, client_secret


# --- the guard on a grant ----------------------------------------------------------------------------------------


def scopes_of(value) -> list[str]:
    """The scopes in a token response's ``scope`` (space separated), or a stored list."""
    return [s for s in str(value or "").split() if s]


def write_capable(scopes) -> list[str]:
    """What in ``scopes`` could change data: everything that is not a read-only scope, unknown scopes included."""
    return [s for s in scopes if s not in READ_ONLY_SCOPES]


def assert_ingest_only(scopes) -> None:
    """The guard in front of every stored grant (gbrain's ``assertIngestOnly``): raises when any scope could write."""
    if write_capable(scopes):
        raise base.ConnectorError(WRITE_REFUSED)


# --- the transport (Google's own hosts only) ---------------------------------------------------------------------


async def oauth_transport(method: str, url: str, *, data: dict | None = None, json: dict | None = None,
                          headers: dict | None = None) -> tier2.Response:
    """The only live path of the sign-in: Google's own hosts, https, no redirect, no cookie, 15 s (tests replace this)."""
    import httpx

    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in HOSTS:
        raise base.ConnectorError(BAD_ENDPOINT)
    async with httpx.AsyncClient(follow_redirects=False, timeout=tier2.TIMEOUT_SECONDS) as client:
        resp = await client.request(method, url, data=data, json=json, headers={"Accept": "application/json", **(headers or {})})
    try:
        body = resp.json() if resp.content else None
    except ValueError:
        body = None
    return tier2.Response(resp.status_code, body, {k.lower(): v for k, v in resp.headers.items()})


TRANSPORT = oauth_transport


async def _send(method: str, url: str, *, data: dict | None = None, headers: dict | None = None) -> tier2.Response:
    out = TRANSPORT(method, url, data=data, headers=headers)
    if hasattr(out, "__await__"):
        out = await out
    return out


# --- the sign-in -------------------------------------------------------------------------------------------------

#: ``state -> {"verifier", "redirect", "expires", "required"}``: one sign-in at a time per state, in this process.
_pending: dict[str, dict] = {}


def authorize_url(state: str, *, base_url: str, callback_path: str, required: str | None = None,
                  scopes: tuple[str, ...] | None = None, service: str = "gmail") -> str:
    """Google's consent page for the person's own client (PKCE S256, offline, always a consent prompt). ``service`` is
    the one being connected: its read scope joins those of the services already on (incremental authorization,
    ``include_granted_scopes=true``), so a second service is one more consent, never a second client file."""
    client_id, _ = _client()
    redirect = base_url.rstrip("/") + callback_path
    now = time.time()
    for key in [k for k, v in _pending.items() if v["expires"] < now]:
        _pending.pop(key, None)
    verifier = pysecrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    on = services()
    wanted = SERVICES[service]
    if scopes is None:
        scopes = ("openid", "email", *dict.fromkeys([*(SERVICES[s] for s in on), wanted]))
    _pending[state] = {"verifier": verifier, "redirect": redirect, "expires": now + STATE_TTL_S,
                       "required": required or wanted, "service": service}
    query = {"client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(scopes),
             "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline",
             "prompt": "consent", "include_granted_scopes": "true" if on else "false"}
    hint = (secrets.load_secrets().get(EMAIL_ENV) or "").strip()
    if hint:
        query["login_hint"] = hint
    return AUTH_URL + "?" + urlencode(query)


def _error_words(body, *, refreshing: bool) -> tuple[str, str]:
    """``(words, kind)`` for a refused token request. ``invalid_grant`` is a lapsed sign-in on a refresh, a used-up
    code on an exchange; nothing of the body is repeated."""
    code = str((body or {}).get("error") or "") if isinstance(body, dict) else ""
    detail = str((body or {}).get("error_description") or "") if isinstance(body, dict) else ""
    if "client_user_mismatch" in (code + " " + detail):
        return OTHER_ACCOUNT, "sign-in"
    if code == "invalid_client":
        return REFUSED_CLIENT, "sign-in"
    if code == "invalid_grant":
        return (SIGNED_OUT, "sign-in") if refreshing else (CODE_EXPIRED, "sign-in")
    return NOT_REACHED, "other"


def _save_tokens(payload: dict, granted: list[str]) -> None:
    token = payload.get("access_token")
    try:
        lifetime = max(60, int(payload.get("expires_in") or 3600))
    except (TypeError, ValueError):
        lifetime = 3600
    secrets.set_secret(TOKEN_ENV, str(token).strip())
    secrets.set_secret(EXPIRES_ENV, str(int(time.time()) + lifetime))
    if granted:
        secrets.set_secret(SCOPES_ENV, " ".join(granted))
    secrets.set_secret(HOW_ENV, HOW_APP)


async def exchange_code(code: str, *, state: str = "") -> None:
    pending = _pending.pop(state, None)
    if pending is None or pending["expires"] < time.time():
        raise base.ConnectorError("The Google sign-in expired. Start again.")
    client_id, client_secret = _client()
    resp = await _send("POST", TOKEN_URL, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": pending["redirect"], "client_id": client_id,
        "client_secret": client_secret, "code_verifier": pending["verifier"]})
    body = resp.body if isinstance(resp.body, dict) else {}
    if resp.status >= 400 or not isinstance(body.get("access_token"), str) or not body["access_token"].strip():
        words, kind = _error_words(body, refreshing=False)
        raise base.ConnectorError(words, kind=kind)
    token = body["access_token"].strip()
    granted = scopes_of(body.get("scope"))
    # Nothing is stored before the grant is checked; a refused grant is also ended at Google.
    try:
        assert_ingest_only(granted)
    except base.ConnectorError:
        await _end(body.get("refresh_token") or token)
        raise
    if not granted or pending["required"] not in granted:
        await _end(body.get("refresh_token") or token)
        raise base.ConnectorError(unticked_words(pending.get("service") or "gmail"))
    refresh = body.get("refresh_token")
    if not isinstance(refresh, str) or not refresh.strip():
        await _end(token)
        raise base.ConnectorError(NO_LASTING)
    email = await _email(token)
    if not email:
        await _end(refresh)
        raise base.ConnectorError(NO_ACCOUNT)
    before = services()
    if before and account_email() and email != account_email():
        await _end(refresh)         # another account's grant is never mixed into this sign-in
        raise base.ConnectorError(DIFFERENT_ACCOUNT)
    _save_tokens(body, granted)
    secrets.set_secret(REFRESH_ENV, refresh.strip())
    secrets.set_secret(EMAIL_ENV, email)
    now_on = [s for s in SERVICES if (s in before or s == (pending.get("service") or "gmail")) and SERVICES[s] in granted]
    secrets.set_secret(SERVICES_ENV, " ".join(now_on))


async def _email(token: str) -> str:
    """The account that signed in: Google's own answer for this access token (never typed, never a guess)."""
    try:
        resp = await _send("GET", USERINFO_URL, headers={"Authorization": f"Bearer {token}"})
    except Exception as exc:  # noqa: BLE001 — the class only
        logger.info(f"google: account lookup failed ({type(exc).__name__})")
        return ""
    body = resp.body if resp.status < 400 and isinstance(resp.body, dict) else {}
    email = str(body.get("email") or "").strip().lower()
    verified = body.get("email_verified")
    if not email or "@" not in email or verified is False or str(verified).lower() == "false":
        return ""
    return email


# --- what is connected -------------------------------------------------------------------------------------------


def how() -> str | None:
    """``app`` (signed in), ``reconnect`` (the sign-in lapsed), or None."""
    values = secrets.load_secrets()
    signed = (values.get(HOW_ENV) or "").strip()
    if signed == HOW_RECONNECT and (values.get(REFRESH_ENV) or values.get(TOKEN_ENV) or "").strip():
        return HOW_RECONNECT
    if signed == HOW_APP and (values.get(TOKEN_ENV) or "").strip():
        return HOW_APP
    return None


def needs_reconnect() -> bool:
    return how() == HOW_RECONNECT


def services() -> list[str]:
    """The :data:`SERVICES` this sign-in is connected for: the stored list, else (a sign-in made before services were
    named) the ones its granted scopes cover. Empty when nothing is signed in."""
    values = secrets.load_secrets()
    if (values.get(HOW_ENV) or "").strip() not in (HOW_APP, HOW_RECONNECT):
        return []
    named = (values.get(SERVICES_ENV) or "").split()
    if named:
        return [s for s in SERVICES if s in named]
    granted = scopes_of(values.get(SCOPES_ENV))
    return [s for s, scope in SERVICES.items() if scope in granted]


def has_service(service: str) -> bool:
    return service in services() and bool(access_token())


def account_email() -> str:
    return (secrets.load_secrets().get(EMAIL_ENV) or "").strip().lower()


def granted_scopes() -> list[str]:
    return scopes_of(secrets.load_secrets().get(SCOPES_ENV))


def access_token() -> str:
    return (secrets.load_secrets().get(TOKEN_ENV) or "").strip()


async def prepare() -> None:
    """Before a sync: renew an access token that is about to lapse. A refusal marks the sign-in lapsed; a grant that
    comes back holding a write scope is dropped, never stored."""
    values = secrets.load_secrets()
    if (values.get(HOW_ENV) or "").strip() != HOW_APP:
        return
    try:
        due = float(values.get(EXPIRES_ENV) or 0) - time.time() < REFRESH_MARGIN_S
    except ValueError:
        due = True
    if not due:
        return
    refresh = (values.get(REFRESH_ENV) or "").strip()
    if not refresh:
        return          # no refresh grant: the token runs until Google refuses it
    client_id, client_secret = (values.get(CLIENT_ID_ENV) or "").strip(), (values.get(CLIENT_SECRET_ENV) or "").strip()
    if not client_id or not client_secret:
        secrets.set_secret(HOW_ENV, HOW_RECONNECT)
        raise tier2.Refused(REFUSED_CLIENT, kind="sign-in")
    try:
        resp = await _send("POST", TOKEN_URL, data={"grant_type": "refresh_token", "refresh_token": refresh,
                                                    "client_id": client_id, "client_secret": client_secret})
    except Exception as exc:  # noqa: BLE001 — a network miss keeps the token; the sync says what failed
        logger.info(f"google: token renewal not reached ({type(exc).__name__})")
        return
    body = resp.body if isinstance(resp.body, dict) else {}
    if resp.status in (400, 401):
        words, kind = _error_words(body, refreshing=True)
        if words in (SIGNED_OUT, REFUSED_CLIENT, OTHER_ACCOUNT):
            secrets.set_secret(HOW_ENV, HOW_RECONNECT)
            raise tier2.Refused(words, kind=kind)
        return
    if resp.status < 400 and isinstance(body.get("access_token"), str) and body["access_token"].strip():
        granted = scopes_of(body.get("scope")) or granted_scopes()
        try:
            assert_ingest_only(granted)
        except base.ConnectorError as exc:
            await _end(refresh)
            secrets.set_secret(HOW_ENV, HOW_RECONNECT)
            raise tier2.Refused(str(exc), kind="sign-in")
        _save_tokens(body, granted)


async def _end(token: str) -> None:
    """Ask Google to end a grant (best effort; never raises)."""
    try:
        await _send("POST", REVOKE_URL, data={"token": str(token)})
    except Exception as exc:  # noqa: BLE001
        logger.info(f"google: revoking at Google failed ({type(exc).__name__})")


async def revoke(service: str | None = None) -> None:
    """Disconnect's first half: end the grant at Google. With other services still connected (``service`` is the one
    leaving) nothing is ended, so their sign-in stands. Never raises; the local forget runs either way."""
    values = secrets.load_secrets()
    if service is not None and [s for s in services() if s != service]:
        return
    token = (values.get(REFRESH_ENV) or values.get(TOKEN_ENV) or "").strip()
    if (values.get(HOW_ENV) or "").strip() not in (HOW_APP, HOW_RECONNECT) or not token:
        return
    await _end(token)


def leave(service: str) -> bool:
    """Disconnect's second half for one service: take it off the list. Returns True when it was the last one, in which
    case every credential (the client file too) is forgotten, as Gmail alone always did."""
    rest = [s for s in services() if s != service]
    if rest:
        secrets.set_secret(SERVICES_ENV, " ".join(rest))
        return False
    base.forget(SECRET_NAMES)
    return True


def forget_service(adapter, service: str) -> None:
    """An adapter's Disconnect: the service leaves the sign-in (the last one takes every credential with it), and the
    adapter's cursors and choices in every bank go either way."""
    from api.services.auth import cicada_home
    from api.services.connectors import scope

    leave(service)
    scope.clear(adapter.CHANNEL_ID)
    for path in (cicada_home() / "connectors").glob(f"{adapter.CHANNEL_ID}-*.json"):
        try:
            path.unlink()
        except OSError:
            pass


RATE_REASONS = frozenset({"ratelimitexceeded", "userratelimitexceeded", "dailylimitexceeded", "quotaexceeded"})


def is_rate_limit_body(body) -> bool:
    """A 403 Google answers with a quota reason is a limit, not a refused account (``tier2._answer``'s hook)."""
    try:
        errors = (body or {}).get("error", {}).get("errors") or []
        return any(str(e.get("reason") or "").lower() in RATE_REASONS for e in errors if isinstance(e, dict))
    except AttributeError:
        return False
