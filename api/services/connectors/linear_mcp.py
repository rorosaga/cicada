"""Connect Linear by signing in, never by pasting a token (ROR-115; owner 2026-11-05: no source ever asks for a token).

**Linear's hosted MCP server.** ``https://mcp.linear.app`` publishes ``/.well-known/oauth-authorization-server``:
OAuth 2.1 with PKCE (``S256``), dynamic client registration (``registration_endpoint``) and public clients
(``token_endpoint_auth_methods_supported`` has ``none``), a ``read`` scope, and a **read-only endpoint**,
``/mcp/readonly`` (its protected-resource document lists ``scopes_supported: ["read"]``). Connect registers a public
client for this backend's callback, asks for ``scope=read`` on that resource, the person approves on Linear in their own
browser, and Linear redirects to ``/sources/connectors/linear-api/callback`` (the nonce-gated route every sign-in shares).

**Read-only three times over.** The grant is scope ``read``; the only URL ever posted to is ``/mcp/readonly``; and
:class:`Session` calls only tools in :data:`ALLOWED_TOOLS` (``whoami``, ``list_issues``, ``list_comments``, and the picker's ``list_teams`` / ``list_projects``) and speaks
only ``initialize``, ``notifications/initialized`` and ``tools/call``: any other tool is refused before a byte is sent
(:class:`WriteToolRefused`, a test), so no write tool can be called even if the endpoint offered one.

**Tokens.** Access and refresh tokens, the registered client id and the expiry live in ``secrets.env`` (0600) under
:data:`SECRET_NAMES`. Disconnect revokes at Linear (RFC 7009, best effort) then forgets everything. No field accepts a
pasted token (``FIELDS`` is empty).

What is read, and whose words it is, is in ``linear.py``; this module is the sign-in and the read-only session.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://mcp.linear.app"
MCP_URL = ORIGIN + "/mcp/readonly"
METADATA_URL = ORIGIN + "/.well-known/oauth-authorization-server"
REVOKE_FALLBACK = ORIGIN + "/token"
HOST = "mcp.linear.app"
CHANNEL_ID = "linear-api"
CALLBACK_PATH = "/sources/connectors/linear-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "Linear"

SCOPE = "read"
#: The grant names the read-only endpoint as its resource (RFC 8707).
RESOURCE = True
#: Every tool this module may ever call: reads only. The hosted server's save_* / create_* / delete_* tools are not here.
ALLOWED_TOOLS = frozenset({"whoami", "list_issues", "list_comments", "list_teams", "list_projects"})

TOKEN_ENV = "CICADA_LINEAR_TOKEN"
REFRESH_ENV = "CICADA_LINEAR_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_LINEAR_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_LINEAR_CLIENT_ID"
HOW_ENV = "CICADA_LINEAR_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

REFRESH_MARGIN_S = hosted_mcp.REFRESH_MARGIN_S
STATE_TTL_S = hosted_mcp.STATE_TTL_S
MAX_CALLS_PER_SYNC = 150

NOT_REACHED = "Linear did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Linear's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Linear signed Cicada out. Connect Linear again."

RequestLimit = hosted_mcp.RequestLimit
WriteToolRefused = hosted_mcp.WriteToolRefused

_signin = hosted_mcp.SignIn(__name__)
oauth_transport = _signin.transport
#: The sign-in's transport (tests replace it).
TRANSPORT = oauth_transport
app_available = _signin.app_available
authorize_url = _signin.authorize_url
exchange_code = _signin.exchange_code
how = _signin.how
is_app_token = _signin.is_app_token
needs_reconnect = _signin.needs_reconnect
prepare = _signin.prepare
revoke = _signin.revoke


class Session(hosted_mcp.Session):
    """One sync's read-only MCP conversation with Linear (``hosted_mcp.Session``)."""

    PROVIDER = __name__


