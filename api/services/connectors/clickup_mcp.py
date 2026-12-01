"""Connect ClickUp by signing in, never by pasting a token (owner 2026-11-05: no source ever asks for a token).

**ClickUp's hosted MCP server.** ``https://mcp.clickup.com`` publishes ``/.well-known/oauth-authorization-server``
(probed 2026-12-01): PKCE ``S256``, dynamic client registration (``registration_endpoint``), public clients
(``token_endpoint_auth_methods_supported`` has ``none``), resource indicators, and the scopes ``read`` and ``write``.
Connect registers a public client for this backend's callback, asks for ``scope=read`` on ``/mcp``, the person approves
on ClickUp in their own browser, and ClickUp redirects to ``/sources/connectors/clickup-api/callback``.

**Two differences from Linear and Notion**, both from ClickUp's own metadata: it lists no ``refresh_token`` grant, so
the client registers for ``authorization_code`` only and the token runs until ClickUp refuses it (then the Sources row
asks to connect again); and it lists no revocation endpoint, so Disconnect forgets the grant here and the person can
remove Cicada under ClickUp's own connected apps.

**Read-only twice over.** The grant is scope ``read``, and :class:`Session` calls only the tools in
:data:`ALLOWED_TOOLS` (all reads); any other tool is refused before a byte is sent (``hosted_mcp``).

What is read, and whose words it is, is in ``clickup.py``; this module is the sign-in and the read-only session.
"""

from __future__ import annotations

from api.services.connectors import hosted_mcp

ORIGIN = "https://mcp.clickup.com"
MCP_URL = ORIGIN + "/mcp"
METADATA_URL = ORIGIN + "/.well-known/oauth-authorization-server"
#: ClickUp publishes no revocation endpoint (2026-12-01).
REVOKE_FALLBACK = None
HOST = "mcp.clickup.com"
CHANNEL_ID = "clickup-api"
CALLBACK_PATH = "/sources/connectors/clickup-api/callback"
CLIENT_NAME = "Cicada"
PROTOCOL_VERSION = "2025-06-18"
LABEL = "ClickUp"

SCOPE = "read"
RESOURCE = True
#: ClickUp's metadata lists no refresh grant; registering for one it does not offer could be refused.
GRANT_TYPES = ("authorization_code",)
#: Every tool this module may ever call: reads only. The server's create/update/delete/send tools are not here.
ALLOWED_TOOLS = frozenset({"clickup_get_user", "clickup_filter_tasks", "clickup_get_task", "clickup_get_task_comments",
                           "clickup_get_threaded_comments", "clickup_get_workspace_hierarchy"})

TOKEN_ENV = "CICADA_CLICKUP_TOKEN"
REFRESH_ENV = "CICADA_CLICKUP_REFRESH_TOKEN"
EXPIRES_ENV = "CICADA_CLICKUP_TOKEN_EXPIRES"
CLIENT_ENV = "CICADA_CLICKUP_CLIENT_ID"
HOW_ENV = "CICADA_CLICKUP_AUTH"
HOW_APP, HOW_RECONNECT = hosted_mcp.HOW_APP, hosted_mcp.HOW_RECONNECT
SECRET_NAMES = (TOKEN_ENV, REFRESH_ENV, EXPIRES_ENV, CLIENT_ENV, HOW_ENV)

MAX_CALLS_PER_SYNC = 200

NOT_REACHED = "ClickUp did not answer the sign-in; try again in a moment."
BAD_ENDPOINT = "ClickUp's sign-in answered with an address Cicada does not trust, so nothing was started."
SIGNED_OUT = "ClickUp signed Cicada out. Connect ClickUp again."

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
    """One sync's read-only MCP conversation with ClickUp (``hosted_mcp.Session``)."""

    PROVIDER = __name__
