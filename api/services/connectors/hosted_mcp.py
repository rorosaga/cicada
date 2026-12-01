"""A vendor's own hosted MCP server, signed in on the vendor's page: the one sign-in and read-only session every such
connector shares (Notion, Linear, ClickUp; the pattern gbrain.io's catalogue is built on, 2026-12-01).

**Why this works with nothing registered.** A vendor that publishes ``/.well-known/oauth-authorization-server`` with a
``registration_endpoint`` (RFC 7591), ``S256`` PKCE and public clients (``token_endpoint_auth_methods_supported`` has
``none``) lets Connect register a public client for this backend's own callback on the spot. There is no client id or
secret to ship in a public repository, nothing for the person to set up, and no middleware between them and the
vendor: the person approves on the vendor's page in their own browser and the vendor redirects to
``/sources/connectors/<channel>/callback`` (the nonce-gated route every sign-in shares).

**One module, one provider module per vendor.** A provider module (``linear_mcp``, ``notion_mcp``, ``clickup_mcp``)
holds only its constants — the vendor's host, endpoint, scope, the tools it may call, the names its tokens are saved
under and the sentences the person reads — and binds this module's functions with :class:`SignIn`. The constants are
read from the provider module **at call time**, so a test that replaces ``linear_mcp.TRANSPORT`` or
``linear_mcp.MAX_CALLS_PER_SYNC`` changes what this module does, exactly as before the split.

**Read-only is ours.** :class:`Session` speaks only ``initialize``, ``notifications/initialized``, ``tools/list`` (a
read of metadata) and ``tools/call``, and calls only a tool in the provider's ``ALLOWED_TOOLS``; anything else is
refused before a byte is sent (:class:`WriteToolRefused`). Every URL the sign-in touches must be ``https`` on the
provider's own ``HOST`` (or one of its ``AUTH_HOSTS``, for a vendor whose sign-in server is a second host of its own).

**A vendor that changes its tools is never read wrongly (2026-12-01).** A provider written from the vendor's public
documentation, with no sign-in available to test against, lists its ``REQUIRED_TOOLS`` (``{tool: (argument names it
sends)}``); :meth:`Session.require_tools` asks the server for ``tools/list`` once, before a first read, and refuses in
words (:class:`ProviderChanged`) when a tool is gone or no longer takes an argument the adapter sends.

**Tokens.** Access and refresh tokens, the registered client id and the expiry live in ``secrets.env`` (0600) under the
provider's ``SECRET_NAMES``; Disconnect revokes at the vendor (RFC 7009, best effort) and then forgets everything.
"""

from __future__ import annotations

import base64
import hashlib
import json as _json
import secrets as pysecrets
import sys
import time
from types import ModuleType
from urllib.parse import urlencode, urlparse

from loguru import logger

from api.services.connections import secrets
from api.services.connectors import base, scope, tier2

HOW_APP, HOW_RECONNECT = "app", "reconnect"
RPC_METHODS = frozenset({"initialize", "notifications/initialized", "tools/list", "tools/call"})
MAX_TOOL_PAGES = 5
REFRESH_MARGIN_S = 300
STATE_TTL_S = 600
DEFAULT_GRANT_TYPES = ("authorization_code", "refresh_token")


class RequestLimit(base.ConnectorError):
    """The sync's own budget, not a fault in what it was reading: stop and carry on next time, nothing is unreadable."""


class ProviderChanged(tier2.Refused):
    """The vendor's tools are not the ones this adapter was written for: said in words, nothing read."""

    def __init__(self, label: str):
        super().__init__(f"{label} changed how it answers, so Cicada can't read it safely until it is updated. "
                         "Nothing was saved this time.", kind="other")


class WriteToolRefused(base.ConnectorError):
    """A tool outside the provider's ``ALLOWED_TOOLS`` (or an MCP method outside :data:`RPC_METHODS`) was asked for;
    nothing was sent."""


class SignIn:
    """The browser sign-in for one provider module. Every constant is looked up on that module when it is needed."""

    def __init__(self, module_name: str):
        self._name = module_name
        #: ``state -> {"verifier", "client_id", "redirect", "token_url", "expires"}``: one sign-in per state, in-process.
        self.pending: dict[str, dict] = {}

    @property
    def m(self) -> ModuleType:
        return sys.modules[self._name]

    # --- transport ----------------------------------------------------------------------------------------------

    async def transport(self, method: str, url: str, *, data: dict | None = None,
                        json: dict | None = None) -> tier2.Response:
        """The only live path of the sign-in: the vendor's own host, no redirect, no cookie, 15 s (tests replace this)."""
        import httpx

        if urlparse(url).hostname not in self._hosts():
            raise base.ConnectorError(self.m.BAD_ENDPOINT)
        async with httpx.AsyncClient(follow_redirects=False, timeout=tier2.TIMEOUT_SECONDS) as client:
            resp = await client.request(method, url, data=data, json=json, headers={"Accept": "application/json"})
        try:
            body = resp.json() if resp.content else None
        except ValueError:
            body = None
        return tier2.Response(resp.status_code, body, {k.lower(): v for k, v in resp.headers.items()})

    async def _send(self, method: str, url: str, *, data: dict | None = None, json: dict | None = None):
        out = self.m.TRANSPORT(method, url, data=data, json=json)
        if hasattr(out, "__await__"):
            out = await out
        return out

    def _hosts(self) -> tuple[str, ...]:
        return (self.m.HOST, *getattr(self.m, "AUTH_HOSTS", ()))

    def _trusted(self, url) -> str:
        parsed = urlparse(str(url or ""))
        if parsed.scheme != "https" or parsed.hostname not in self._hosts():
            raise base.ConnectorError(self.m.BAD_ENDPOINT)
        return str(url)

    async def _discover(self) -> dict:
        resp = await self._send("GET", self.m.METADATA_URL)
        meta = resp.body if resp.status == 200 and isinstance(resp.body, dict) else None
        if not meta or "S256" not in (meta.get("code_challenge_methods_supported") or []):
            raise base.ConnectorError(self.m.NOT_REACHED)
        out = {k: self._trusted(meta[k]) for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint")
               if meta.get(k)}
        if meta.get("revocation_endpoint"):
            out["revocation_endpoint"] = self._trusted(meta["revocation_endpoint"])
        return out

    async def _register(self, endpoint: str, redirect: str) -> str:
        """Dynamic client registration (RFC 7591): a public client, no secret, for this backend's own callback."""
        resp = await self._send("POST", endpoint, json={
            "client_name": self.m.CLIENT_NAME, "redirect_uris": [redirect],
            "grant_types": list(getattr(self.m, "GRANT_TYPES", DEFAULT_GRANT_TYPES)),
            "response_types": ["code"], "token_endpoint_auth_method": "none"})
        client_id = (resp.body or {}).get("client_id") if isinstance(resp.body, dict) else None
        if resp.status >= 400 or not isinstance(client_id, str) or not client_id.strip():
            raise base.ConnectorError(self.m.NOT_REACHED)
        return client_id.strip()

    # --- the sign-in --------------------------------------------------------------------------------------------

    def app_available(self) -> bool:
        return True

    async def authorize_url(self, state: str, *, base_url: str = "http://127.0.0.1:8000") -> str:
        """The vendor's consent page for a client registered for this backend's callback (PKCE S256)."""
        m = self.m
        redirect = base_url.rstrip("/") + m.CALLBACK_PATH
        meta = await self._discover()
        for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
            if key not in meta:
                raise base.ConnectorError(m.NOT_REACHED)
        client_id = await self._register(meta["registration_endpoint"], redirect)
        now = time.time()
        for key in [k for k, v in self.pending.items() if v["expires"] < now]:
            self.pending.pop(key, None)
        verifier = pysecrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.pending[state] = {"verifier": verifier, "client_id": client_id, "redirect": redirect,
                               "token_url": meta["token_endpoint"], "expires": now + STATE_TTL_S}
        params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "state": state,
                  "code_challenge": challenge, "code_challenge_method": "S256"}
        if getattr(m, "SCOPE", None):
            params["scope"] = m.SCOPE
        if getattr(m, "RESOURCE", False):
            params["resource"] = m.MCP_URL          # RFC 8707: the token is for this endpoint only
        params["prompt"] = "consent"
        return meta["authorization_endpoint"] + "?" + urlencode(params)

    def save_grant(self, payload: dict, client_id: str) -> None:
        m = self.m
        token = (payload or {}).get("access_token")
        if not isinstance(token, str) or not token.strip() or (payload or {}).get("error"):
            raise base.ConnectorError(m.NOT_REACHED)
        try:
            lifetime = max(60, int(payload.get("expires_in") or 3600))
        except (TypeError, ValueError):
            lifetime = 3600
        secrets.set_secret(m.TOKEN_ENV, token.strip())
        if isinstance(payload.get("refresh_token"), str) and payload["refresh_token"].strip():
            secrets.set_secret(m.REFRESH_ENV, payload["refresh_token"].strip())
        secrets.set_secret(m.EXPIRES_ENV, str(int(time.time()) + lifetime))
        secrets.set_secret(m.CLIENT_ENV, client_id)
        secrets.set_secret(m.HOW_ENV, HOW_APP)

    async def exchange_code(self, code: str, *, state: str = "", http_fn=None, base_url: str = "") -> None:
        m = self.m
        pending = self.pending.pop(state, None)
        fresh = not (secrets.load_secrets().get(m.TOKEN_ENV) or "").strip()
        if pending is None or pending["expires"] < time.time():
            raise base.ConnectorError(f"The {m.LABEL} sign-in expired. Start again.")
        resp = await self._send("POST", pending["token_url"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": pending["redirect"],
            "client_id": pending["client_id"], "code_verifier": pending["verifier"]})
        if resp.status >= 400 or not isinstance(resp.body, dict):
            raise base.ConnectorError(m.NOT_REACHED)
        self.save_grant(resp.body, pending["client_id"])
        if fresh and getattr(m, "CHOOSES", True):
            scope.mark_pending(m.CHANNEL_ID)        # a new connection reads nothing until the person chooses (`scope.py`)

    def how(self) -> str | None:
        """``app`` (signed in), ``reconnect`` (the sign-in lapsed), ``token`` (a token pasted before sign-in existed)."""
        m = self.m
        values = secrets.load_secrets()
        signed = (values.get(m.HOW_ENV) or "").strip()
        if signed == HOW_RECONNECT:
            return HOW_RECONNECT
        if signed == HOW_APP and (values.get(m.TOKEN_ENV) or "").strip():
            return HOW_APP
        return "token" if (values.get(m.TOKEN_ENV) or "").strip() else None

    def is_app_token(self) -> bool:
        return self.how() == HOW_APP

    def needs_reconnect(self) -> bool:
        return self.how() == HOW_RECONNECT

    async def prepare(self) -> None:
        """Before a sync: renew an access token that is about to lapse. A refusal marks the sign-in lapsed."""
        m = self.m
        values = secrets.load_secrets()
        if (values.get(m.HOW_ENV) or "").strip() != HOW_APP:
            return
        try:
            due = float(values.get(m.EXPIRES_ENV) or 0) - time.time() < REFRESH_MARGIN_S
        except ValueError:
            due = True
        if not due:
            return
        refresh, client_id = (values.get(m.REFRESH_ENV) or "").strip(), (values.get(m.CLIENT_ENV) or "").strip()
        if not refresh or not client_id:
            return      # no refresh grant: the token runs until the vendor refuses it
        try:
            token_url = (await self._discover())["token_endpoint"]
            resp = await self._send("POST", token_url, data={"grant_type": "refresh_token", "refresh_token": refresh,
                                                             "client_id": client_id})
        except Exception as exc:  # noqa: BLE001 — a network miss keeps the token; the sync says what failed
            logger.info(f"{m.CHANNEL_ID}: token renewal not reached ({type(exc).__name__})")
            return
        if resp.status in (400, 401) and isinstance(resp.body, dict) and resp.body.get("error") == "invalid_grant":
            secrets.set_secret(m.HOW_ENV, HOW_RECONNECT)
            raise tier2.Refused(m.SIGNED_OUT, kind="sign-in")
        if resp.status < 400 and isinstance(resp.body, dict):
            self.save_grant({**resp.body, "refresh_token": resp.body.get("refresh_token") or refresh}, client_id)

    async def revoke(self) -> None:
        """Disconnect's first half: end the grant at the vendor (RFC 7009). Never raises; the local forget runs anyway."""
        m = self.m
        values = secrets.load_secrets()
        token = (values.get(m.REFRESH_ENV) or values.get(m.TOKEN_ENV) or "").strip()
        client_id = (values.get(m.CLIENT_ENV) or "").strip()
        if (values.get(m.HOW_ENV) or "").strip() not in (HOW_APP, HOW_RECONNECT) or not token or not client_id:
            return
        url = getattr(m, "REVOKE_FALLBACK", None)
        if not url:
            return      # the vendor publishes no revocation endpoint: forgotten here, and the person may revoke there
        try:
            await self._send("POST", url, data={"token": token, "client_id": client_id})
        except Exception as exc:  # noqa: BLE001
            logger.info(f"{m.CHANNEL_ID}: revoking at the vendor failed ({type(exc).__name__}); forgotten here anyway")


# --- the read-only MCP session ---------------------------------------------------------------------------------------


class Session:
    """One sync's MCP conversation: initialize once, then ``tools/call`` on the allow-list only. A provider module
    subclasses it with ``PROVIDER = __name__``."""

    PROVIDER: str = ""

    def __init__(self, client: tier2.Client):
        self.client = client
        self._id: str | None = None
        self._n = 0
        self.calls = 0
        self.started = False
        self._tools: dict[str, dict] | None = None

    @property
    def m(self) -> ModuleType:
        return sys.modules[self.PROVIDER]

    async def _rpc(self, method: str, params: dict | None = None, *, notify: bool = False):
        if method not in RPC_METHODS:
            raise WriteToolRefused("an MCP method outside the read-only list was refused")
        body: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notify:
            self._n += 1
            body["id"] = self._n
        headers = {"MCP-Protocol-Version": self.m.PROTOCOL_VERSION}
        if self._id:
            headers["Mcp-Session-Id"] = self._id
        out = await self.client.request("POST", self.m.MCP_URL, json=body, headers=headers)
        self._id = self._id or self.client.last_headers.get("mcp-session-id")
        return out

    async def start(self) -> None:
        if self.started:
            return
        await self._rpc("initialize", {"protocolVersion": self.m.PROTOCOL_VERSION, "capabilities": {},
                                       "clientInfo": {"name": self.m.CLIENT_NAME, "version": "1"}})
        await self._rpc("notifications/initialized", notify=True)
        self.started = True

    async def list_tools(self) -> dict[str, dict]:
        """``{tool name: its inputSchema}`` as the server advertises it now (``tools/list``, paged, once per session)."""
        if self._tools is not None:
            return self._tools
        await self.start()
        found: dict[str, dict] = {}
        cursor = None
        for _ in range(MAX_TOOL_PAGES):
            rpc = await self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            result = rpc.get("result") if isinstance(rpc, dict) else None
            if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
                raise ProviderChanged(self.m.LABEL)
            for tool in result["tools"]:
                if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                    schema = tool.get("inputSchema")
                    found[tool["name"]] = schema if isinstance(schema, dict) else {}
            cursor = result.get("nextCursor")
            if not cursor:
                break
        self._tools = found
        return found

    async def require_tools(self, required: dict[str, tuple[str, ...]] | None = None) -> None:
        """Refuse (:class:`ProviderChanged`) unless every tool in ``required`` (default: the provider's own
        ``REQUIRED_TOOLS``) exists and lists each argument name the adapter sends in its ``inputSchema.properties``.
        A schema that lists no properties is not trusted to accept an argument: the server must say it takes it."""
        need = required if required is not None else getattr(self.m, "REQUIRED_TOOLS", {})
        have = await self.list_tools()
        for name, args in need.items():
            if name not in self.m.ALLOWED_TOOLS:
                raise WriteToolRefused(f"{self.m.LABEL} tool {name!r} is not on the read-only list")
            schema = have.get(name)
            if schema is None:
                raise ProviderChanged(self.m.LABEL)
            props = schema.get("properties")
            if args and (not isinstance(props, dict) or any(a not in props for a in args)):
                raise ProviderChanged(self.m.LABEL)

    async def call(self, name: str, arguments: dict) -> dict:
        m = self.m
        if name not in m.ALLOWED_TOOLS:
            raise WriteToolRefused(f"{m.LABEL} tool {name!r} is not on the read-only list")
        if self.calls >= m.MAX_CALLS_PER_SYNC:
            raise RequestLimit(f"{m.LABEL}: this sync reached its request limit; the next one carries on")
        await self.start()
        self.calls += 1
        rpc = await self._rpc("tools/call", {"name": name, "arguments": arguments})
        return unwrap(rpc, m.LABEL)


def unwrap(rpc, label: str) -> dict:
    """A ``tools/call`` reply as a dict: its ``structuredContent``, else its text parsed as JSON (a list becomes
    ``{"results": [...]}``, plain text ``{"text": ...}``). An error reply raises, naming only its code."""
    if not isinstance(rpc, dict):
        return {}
    if rpc.get("error"):
        raise base.ConnectorError(f"{label} answered an error ({(rpc['error'] or {}).get('code')})")
    result = rpc.get("result") or {}
    if result.get("isError"):
        raise base.ConnectorError(f"{label} could not run that read")
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    text = "".join(str(c.get("text") or "") for c in (result.get("content") or [])
                   if isinstance(c, dict) and c.get("type") == "text")
    try:
        data = _json.loads(text)
    except ValueError:
        return {"text": text}
    return data if isinstance(data, dict) else {"results": data}
