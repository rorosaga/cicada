"""Connect Otter by signing in, never by pasting a key (owner 2026-11-05).

**Otter's hosted MCP server.** ``https://mcp.otter.ai/mcp`` names ``https://otter.ai`` as its one authorization server
(``/.well-known/oauth-protected-resource``, probed 2026-12-01), which publishes PKCE ``S256``, public clients
(``none``), dynamic client registration, the ``authorization_code`` and ``refresh_token`` grants and a revocation
endpoint. Connect registers a public client for this backend's callback and the person approves on Otter in their own
browser (https://claude.com/connectors/otter-ai).

**What the sign-in asks for: ``conversations:read profile:read``,** the only two scopes Otter publishes, both reads.
Read-only is also Cicada's own: :class:`Session` calls only ``otter_search`` and ``otter_fetch``.

**Written from the tools Otter advertises, never against a live account.** ``otter_search`` (``created_after`` /
``created_before`` as ``YYYY/MM/DD``, ``cursor``, ``page_size`` ≤ 25) and ``otter_fetch`` (``id``), as the server's
``tools/list`` names them (mirrored at https://docs.composio.dev/toolkits/otter_ai_mcp.md); checked against the live
``tools/list`` before a first read.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://mcp.otter.ai"
MCP_URL = ORIGIN + "/mcp"
#: The MCP host names otter.ai as its authorization server (``/.well-known/oauth-protected-resource``).
METADATA_URL = "https://otter.ai/.well-known/oauth-authorization-server"
HOST = "mcp.otter.ai"
#: Otter's sign-in server is its main site.
AUTH_HOSTS = ("otter.ai",)
REVOKE_FALLBACK = "https://otter.ai/oauth/revoke_token"
CHANNEL_ID = "otter-api"
CALLBACK_PATH = "/sources/connectors/otter-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "Otter"

#: Otter's two scopes, both reads: the person's conversations and their profile.
SCOPE = "conversations:read profile:read"
RESOURCE = True
#: The person's meetings are read whole: there is no container to pick.
CHOOSES = False
#: Every tool this module may ever call: reads only.
ALLOWED_TOOLS = frozenset({"otter_search", "otter_fetch"})
#: Every tool this adapter calls and the argument names it sends, checked against ``tools/list`` before a first read.
REQUIRED_TOOLS = {
    "otter_search": ("created_after", "created_before", "cursor", "page_size"),
    "otter_fetch": ("id",),
}

TOKEN_ENV = "CICADA_OTTER_TOKEN"
REFRESH_ENV = "CICADA_OTTER_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_OTTER_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_OTTER_CLIENT_ID"
HOW_ENV = "CICADA_OTTER_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

MAX_CALLS_PER_SYNC = 120

NOT_REACHED = "Otter did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Otter's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Otter signed Cicada out. Connect Otter again."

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
    """One sync's read-only MCP conversation with Otter (``hosted_mcp.Session``)."""

    PROVIDER = __name__
