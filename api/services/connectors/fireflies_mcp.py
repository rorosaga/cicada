"""Connect Fireflies by signing in, never by pasting a key (owner 2026-11-05: no source ever asks for a token).

**Fireflies' hosted MCP server.** ``https://mcp.fireflies.ai/mcp`` publishes ``/.well-known/oauth-authorization-server``
(probed 2026-12-01): PKCE ``S256``, dynamic client registration (``registration_endpoint``), public clients
(``token_endpoint_auth_methods_supported`` has ``none``) and the ``authorization_code`` and ``refresh_token`` grants. Its
protected-resource metadata names ``https://mcp.fireflies.ai/mcp`` as the resource and itself as the one authorization
server, so a single host is trusted. Connect registers a public client for this backend's callback, the person approves
on Fireflies in their own browser, and Fireflies redirects to ``/sources/connectors/fireflies-api/callback``.

**What the sign-in asks for.** Fireflies' metadata lists only ``profile``, ``email``, ``meetings.upload`` and
``askfred.*`` and no scope for reading transcripts (reading is what a connection can do by default), so no ``scope`` is
sent at all; the grant is wider than Cicada uses, and **read-only is Cicada's own**: :class:`Session` calls only the
tools in :data:`ALLOWED_TOOLS` (all reads), and any other tool is refused before a byte is sent (``hosted_mcp``). The
server's share, move, rename, soundbite and upload tools are not on that list. Fireflies' revocation endpoint accepts
a confidential client only, so Disconnect forgets the grant here and the person can remove Cicada under Fireflies'
own integrations.

**Written from the public documentation, never against a live account (no sign-in was available).** The tools and
their arguments below are the ones https://docs.fireflies.ai/mcp-tools/overview.md lists: ``fireflies_get_transcripts``
(``mine``, ``fromDate``, ``limit``, ``skip``, ``format``: "Meeting IDs, titles, dates, participants, summaries"),
``fireflies_get_transcript`` (``transcriptId``: sentences, each prefixed ``[start - end] Speaker: text``) and
``fireflies_get_summary`` (``transcriptId``: keywords, action items, overview). Because nothing here has met the real
server, :data:`REQUIRED_TOOLS` is checked against the server's own ``tools/list`` before a first read
(``hosted_mcp.Session.require_tools``): a missing tool or argument is a sentence in words, never a wrong read.

What is read, and whose words it is, is in ``fireflies.py``; this module is the sign-in and the read-only session.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://mcp.fireflies.ai"
MCP_URL = ORIGIN + "/mcp"
METADATA_URL = ORIGIN + "/.well-known/oauth-authorization-server"
#: Fireflies' revocation endpoint takes ``client_secret_post`` only (2026-12-01); a public client has no secret.
REVOKE_FALLBACK = None
HOST = "mcp.fireflies.ai"
CHANNEL_ID = "fireflies-api"
CALLBACK_PATH = "/sources/connectors/fireflies-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "Fireflies"

#: No scope: Fireflies lists none for reading (see the module docstring).
SCOPE = None
RESOURCE = True
#: Meetings are the person's own and read whole: there is no container to pick (unlike a workspace's teams).
CHOOSES = False
#: Every tool this module may ever call: reads only.
ALLOWED_TOOLS = frozenset({"fireflies_get_transcripts", "fireflies_get_transcript", "fireflies_get_summary"})
#: Every tool this adapter calls and the argument names it sends, checked against ``tools/list`` before a first read.
REQUIRED_TOOLS = {
    "fireflies_get_transcripts": ("mine", "fromDate", "limit", "skip", "format"),
    "fireflies_get_transcript": ("transcriptId",),
    "fireflies_get_summary": ("transcriptId",),
}

TOKEN_ENV = "CICADA_FIREFLIES_TOKEN"
REFRESH_ENV = "CICADA_FIREFLIES_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_FIREFLIES_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_FIREFLIES_CLIENT_ID"
HOW_ENV = "CICADA_FIREFLIES_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

MAX_CALLS_PER_SYNC = 120

NOT_REACHED = "Fireflies did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "Fireflies' sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "Fireflies signed Cicada out. Connect Fireflies again."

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
    """One sync's read-only MCP conversation with Fireflies (``hosted_mcp.Session``)."""

    PROVIDER = __name__
