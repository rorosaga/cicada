"""Connect Circleback by signing in, never by pasting a key (owner 2026-11-05: no source ever asks for a token).

**Circleback's hosted MCP server.** ``https://circleback.ai/api/mcp`` names ``https://circleback.ai`` as its one
authorization server (probed 2026-12-01): PKCE ``S256``, dynamic client registration, public clients only
(``token_endpoint_auth_methods_supported`` is ``["none"]``) and the ``authorization_code`` and ``refresh_token``
grants (https://circleback.ai/docs/support/platform/circleback-mcp). Connect registers a public client for this
backend's callback, the person approves on Circleback in their own browser, and Circleback redirects to
``/sources/connectors/circleback-api/callback``. Circleback's REST API takes a pasted key; this path never does.

**What the sign-in asks for: ``user``, Circleback's read-only scope** (its default is ``user user:write``; with
``user`` alone every write tool answers an error). Read-only is also Cicada's own: :class:`Session` calls only the
three read tools in :data:`ALLOWED_TOOLS`, and every other tool — action items, tags, folders, sharing, calendar edits,
emails and profiles — is refused before a byte is sent (``hosted_mcp``).

**Written from the tools Circleback advertises, never against a live account.** ``SearchMeetings`` (``intent``,
``pageIndex``, ``startDate``, ``endDate``; 20 a page), ``ReadMeetings`` and ``GetTranscriptsForMeetings`` (``intent``,
``meetingIds``), as the server's ``tools/list`` names them (mirrored at
https://docs.composio.dev/toolkits/circleback_mcp.md). :data:`REQUIRED_TOOLS` is checked against the live
``tools/list`` before a first read.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://circleback.ai"
MCP_URL = ORIGIN + "/api/mcp"
METADATA_URL = ORIGIN + "/.well-known/oauth-authorization-server"
HOST = "circleback.ai"
#: Circleback publishes no revocation endpoint: Disconnect forgets here, and the person may remove Cicada in Circleback.
REVOKE_FALLBACK = None
CHANNEL_ID = "circleback-api"
CALLBACK_PATH = "/sources/connectors/circleback-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "Circleback"

#: Circleback's read-only scope: with ``user`` alone its write tools refuse, whatever Cicada's own allow-list says.
SCOPE = "user"
RESOURCE = True
#: The person's meetings are read whole: there is no container to pick.
CHOOSES = False
#: Every tool this module may ever call: reads only.
ALLOWED_TOOLS = frozenset({"SearchMeetings", "ReadMeetings", "GetTranscriptsForMeetings"})
#: Every tool this adapter calls and the argument names it sends, checked against ``tools/list`` before a first read.
REQUIRED_TOOLS = {
    "SearchMeetings": ("intent", "pageIndex", "startDate", "endDate"),
    "ReadMeetings": ("intent", "meetingIds"),
    "GetTranscriptsForMeetings": ("intent", "meetingIds"),
}

TOKEN_ENV = "CICADA_CIRCLEBACK_TOKEN"
REFRESH_ENV = "CICADA_CIRCLEBACK_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_CIRCLEBACK_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_CIRCLEBACK_CLIENT_ID"
HOW_ENV = "CICADA_CIRCLEBACK_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

MAX_CALLS_PER_SYNC = 120

NOT_REACHED = "Circleback did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Circleback's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Circleback signed Cicada out. Connect Circleback again."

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
    """One sync's read-only MCP conversation with Circleback (``hosted_mcp.Session``)."""

    PROVIDER = __name__
