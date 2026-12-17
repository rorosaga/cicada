"""Connect Wispr Flow's Notetaker by signing in, never by pasting a key (owner 2026-11-05).

**Wispr Flow's hosted MCP server.** ``https://api.wisprflow.ai/connect/mcp`` names ``https://mcp-auth.wisprflow.com``
as its one authorization server (``/.well-known/oauth-protected-resource/connect/mcp``, probed 2026-12-01), and that
server publishes PKCE ``S256``, dynamic client registration, public clients and the ``authorization_code`` and
``refresh_token`` grants. Connect registers a public client for this backend's callback, the person approves on Wispr
Flow in their own browser (https://docs.wisprflow.ai/articles/9551372685-connect-an-mcp-client-to-wispr-flow-remote-mcp-server),
and Wispr Flow redirects to ``/sources/connectors/wispr-flow-api/callback``.

**Meetings only, never dictation.** Wispr Flow's server serves Notetaker meetings and Scratchpad notes and never the
person's dictations; Cicada reads only the meetings. This is not the app-side Wispr Flow reader (the local database,
off the offer since 2026-11-04): it reads no file on this Mac and is its own source.

**What the sign-in asks for.** ``offline_access``, for a refresh token. The server has no write tool at all; read-only
is still Cicada's own: :class:`Session` calls only :data:`ALLOWED_TOOLS`.

**Written from the tools Wispr Flow advertises, never against a live account.** ``search_meetings`` (``since``,
``cursor``, ``limit``) and ``get_meeting`` (``meeting_id``, ``view_transcript``, ``view_content``), as the server's
``tools/list`` names them (mirrored at https://docs.composio.dev/toolkits/wispr_flow_mcp.md). :data:`REQUIRED_TOOLS` is
checked against the live ``tools/list`` before a first read.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://api.wisprflow.ai"
MCP_URL = ORIGIN + "/connect/mcp"
#: The MCP host serves no authorization metadata; its protected-resource document names this server.
METADATA_URL = "https://mcp-auth.wisprflow.com/.well-known/oauth-authorization-server"
HOST = "api.wisprflow.ai"
#: Wispr Flow's sign-in server is a second host of its own (named by the MCP host's protected-resource metadata).
AUTH_HOSTS = ("mcp-auth.wisprflow.com",)
REVOKE_FALLBACK = "https://mcp-auth.wisprflow.com/oauth2/revoke"
CHANNEL_ID = "wispr-flow-api"
CALLBACK_PATH = "/sources/connectors/wispr-flow-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "Wispr Flow"

#: A refresh token, nothing more: the server is read-only and names no narrower scope (see the module docstring).
SCOPE = "offline_access"
RESOURCE = True
#: The person's meetings are read whole: there is no container to pick.
CHOOSES = False
#: Every tool this module may ever call: reads only.
ALLOWED_TOOLS = frozenset({"search_meetings", "get_meeting"})
#: Every tool this adapter calls and the argument names it sends, checked against ``tools/list`` before a first read.
REQUIRED_TOOLS = {
    "search_meetings": ("since", "cursor", "limit"),
    "get_meeting": ("meeting_id", "view_transcript"),
}

TOKEN_ENV = "CICADA_WISPR_FLOW_TOKEN"
REFRESH_ENV = "CICADA_WISPR_FLOW_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_WISPR_FLOW_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_WISPR_FLOW_CLIENT_ID"
HOW_ENV = "CICADA_WISPR_FLOW_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

MAX_CALLS_PER_SYNC = 120

NOT_REACHED = "Wispr Flow did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Wispr Flow's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Wispr Flow signed Cicada out. Connect Wispr Flow again."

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
    """One sync's read-only MCP conversation with Wispr Flow (``hosted_mcp.Session``)."""

    PROVIDER = __name__
