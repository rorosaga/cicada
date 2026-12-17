"""Connect Read AI by signing in, never by pasting a key (owner 2026-11-05).

**Read AI's hosted MCP server.** ``https://api.read.ai/mcp`` names ``https://authn.read.ai/`` as its one authorization
server (``/.well-known/oauth-protected-resource/mcp``, probed 2026-12-01), which publishes PKCE ``S256``, public
clients (``none``), the ``authorization_code`` and ``refresh_token`` grants and a registration endpoint on the MCP host
itself. Connect registers a public client for this backend's callback and the person approves on Read AI in their own
browser; the server is on every Read AI plan, Free included (https://support.read.ai/hc/en-us/articles/49381158409491-MCP-Server).

**What the sign-in asks for:** ``meeting:read`` (Read AI's read scope for meetings), ``mcp:execute`` (the scope its MCP
server runs under) and ``offline_access`` for a refresh token. Read-only is also Cicada's own: :class:`Session` calls
only ``list_meetings``; sharing, folders and meeting agents are refused before a byte is sent (``hosted_mcp``).

**Written from the tools Read AI advertises, never against a live account.** ``list_meetings`` (``limit`` ≤ 10,
``cursor`` = the last id of the page before, ``start_datetime_gte``, ``expand``), as the server's ``tools/list`` names
it (mirrored at https://docs.composio.dev/toolkits/read_ai_mcp.md); checked against the live ``tools/list`` before a
first read.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://api.read.ai"
MCP_URL = ORIGIN + "/mcp"
#: The MCP host names this server in its protected-resource document (registration lives on the MCP host).
METADATA_URL = "https://authn.read.ai/.well-known/oauth-authorization-server"
HOST = "api.read.ai"
#: Read AI's sign-in server is a second host of its own (named by the MCP host's protected-resource metadata).
AUTH_HOSTS = ("authn.read.ai",)
#: Read AI publishes no revocation endpoint: Disconnect forgets here, and the person may remove Cicada in Read AI.
REVOKE_FALLBACK = None
CHANNEL_ID = "read-ai-api"
CALLBACK_PATH = "/sources/connectors/read-ai-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "Read AI"

#: Read AI's read scope for meetings, the scope its MCP server runs under, and a refresh token.
SCOPE = "meeting:read mcp:execute offline_access"
RESOURCE = True
#: The person's meetings are read whole: there is no container to pick.
CHOOSES = False
#: Every tool this module may ever call: reads only.
ALLOWED_TOOLS = frozenset({"list_meetings"})
#: Every tool this adapter calls and the argument names it sends, checked against ``tools/list`` before a first read.
REQUIRED_TOOLS = {
    "list_meetings": ("limit", "cursor", "start_datetime_gte", "expand"),
}

TOKEN_ENV = "CICADA_READ_AI_TOKEN"
REFRESH_ENV = "CICADA_READ_AI_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_READ_AI_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_READ_AI_CLIENT_ID"
HOW_ENV = "CICADA_READ_AI_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

MAX_CALLS_PER_SYNC = 120

NOT_REACHED = "Read AI did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Read AI's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Read AI signed Cicada out. Connect Read AI again."

RequestLimit = hosted_mcp.RequestLimit
WriteToolRefused = hosted_mcp.WriteToolRefused
ProviderChanged = hosted_mcp.ProviderChanged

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
    """One sync's read-only MCP conversation with Read AI (``hosted_mcp.Session``)."""

    PROVIDER = __name__
