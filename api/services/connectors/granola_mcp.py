"""Connect Granola by signing in, never by pasting a key (owner 2026-11-05: no source ever asks for a token).

**Granola's hosted MCP server.** ``https://mcp.granola.ai/mcp`` names ``https://mcp-auth.granola.ai`` as its one
authorization server (``/.well-known/oauth-protected-resource``, probed 2026-12-01), and that server publishes PKCE
``S256``, dynamic client registration, public clients (``token_endpoint_auth_methods_supported`` has ``none``) and the
``authorization_code`` and ``refresh_token`` grants; the same metadata is served from the MCP host itself, which is
where it is read. Connect registers a public client for this backend's callback, the person approves on Granola in
their own browser, and Granola redirects to ``/sources/connectors/granola-api/callback``. API keys are Granola's REST
API and a Business plan, never this path (https://docs.granola.ai/help-center/sharing/integrations/mcp).

**What the sign-in asks for.** ``offline_access`` alone, so the grant carries a refresh token and a sync next week does
not need the person again; Granola has no read-only scope, so **read-only is Cicada's own**: :class:`Session` calls
only the tools in :data:`ALLOWED_TOOLS` (all reads), and every other tool — Granola's folder, title, notes and summary
edits, its feedback and workspace switch — is refused before a byte is sent (``hosted_mcp``). Disconnect revokes at
Granola's own revocation endpoint, which accepts a public client.

**Written from Granola's tool descriptions, never against a live account (no sign-in was available).** The tools and
argument names are the ones the server's ``tools/list`` advertises (mirrored at
https://docs.composio.dev/toolkits/granola_mcp.md, version 20261117): ``list_meetings`` (``updated_after``, ``cursor``,
``limit``), ``get_meetings`` (``meeting_ids``, up to 10), ``get_meeting_transcript`` (``meeting_id``, ``offset``,
``max_chars``; paid Granola plans only). :data:`REQUIRED_TOOLS` is checked against the live ``tools/list`` before a
first read, so a renamed tool or argument is a sentence in words, never a wrong read.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://mcp.granola.ai"
MCP_URL = ORIGIN + "/mcp"
METADATA_URL = ORIGIN + "/.well-known/oauth-authorization-server"
HOST = "mcp.granola.ai"
#: Granola's sign-in server is a second host of its own (named by the MCP host's protected-resource metadata).
AUTH_HOSTS = ("mcp-auth.granola.ai",)
REVOKE_FALLBACK = "https://mcp-auth.granola.ai/oauth2/revoke"
CHANNEL_ID = "granola-api"
CALLBACK_PATH = "/sources/connectors/granola-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "Granola"

#: A refresh token, nothing more: Granola publishes no narrower scope for reading (see the module docstring).
SCOPE = "offline_access"
RESOURCE = True
#: The person's meetings are read whole: there is no container to pick.
CHOOSES = False
#: Every tool this module may ever call: reads only.
ALLOWED_TOOLS = frozenset({"list_meetings", "get_meetings", "get_meeting_transcript"})
#: Every tool this adapter calls and the argument names it sends, checked against ``tools/list`` before a first read.
REQUIRED_TOOLS = {
    "list_meetings": ("updated_after", "cursor", "limit", "intent"),
    "get_meetings": ("meeting_ids", "intent"),
    "get_meeting_transcript": ("meeting_id", "offset", "intent"),
}

TOKEN_ENV = "CICADA_GRANOLA_TOKEN"
REFRESH_ENV = "CICADA_GRANOLA_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_GRANOLA_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_GRANOLA_CLIENT_ID"
HOW_ENV = "CICADA_GRANOLA_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

MAX_CALLS_PER_SYNC = 120

NOT_REACHED = "Granola did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Granola's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Granola signed Cicada out. Connect Granola again."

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
    """One sync's read-only MCP conversation with Granola (``hosted_mcp.Session``)."""

    PROVIDER = __name__
