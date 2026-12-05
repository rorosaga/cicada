"""The Anthropic API through the person's own sign-in: Anthropic's ``ant`` CLI, no key stored (2026-12-05, G237).

Like the Claude plan's row (``claude_cli``), this adapter only *asks the vendor's tool* about its own state and never
touches a token: ``ant auth status`` says whether the active profile is signed in, ``ant auth logout`` signs out on the
person's click. Signing in opens their browser, so the **app** runs ``ant auth login`` on their click (the backend never
starts a browser), installing the CLI first from Anthropic's own signed release when it is missing.

``ant auth status`` (v2.16.0, read 2026-12-05 on a scratch home) prints text only and exits 0 signed in or not. Its
Credentials section names the active source: ``(profile "default" not configured — run `ant auth login` ...)`` when
signed out, ``(active) * Profile (user_oauth) ...`` with an ``expires:`` line when signed in; a ``client_id:`` line
means the SDK renews an expired access token itself. An environment key would outrank the profile there as in the SDK,
so the tool runs with every managed key stripped (``base.scrubbed_env``). Nothing it prints is logged.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from api.models.schemas import ConnectionKind, ConnectionStatus, LoginHint, LoginSession
from api.services import anthropic_credential
from api.services.connections.base import Runner, resolve_binary, run_cli

LOGIN_COMMAND = "ant auth login"
#: The app's mode for this row's Sign in: install `ant` if missing, then run ``LOGIN_COMMAND`` (``LoginHint.mode``).
LOGIN_MODE = "ant"

MISSING = "Sign in installs Anthropic's `ant` tool first, from Anthropic's own signed release."
SIGNED_OUT = "Sign in with your Anthropic account in the browser. No key is stored."
EXPIRED = "Your sign-in has expired. Sign in again."
UNREADABLE = "Cicada couldn't read `ant auth status`."
HOW = ("Signed in with Anthropic's `ant` tool on this Mac. Billed per token to your Anthropic account; Cicada never "
       "sees the sign-in.")

_ACTIVE_PROFILE = re.compile(r"^\s*\(active\)\s*\*\s*Profile\b", re.M)
_ACTIVE_ENV = re.compile(r"^\s*\(active\)\s*\*\s*ANTHROPIC_(?:API_KEY|AUTH_TOKEN)\b", re.M)
_NOT_CONFIGURED = re.compile(r"not configured", re.I)
_EXPIRED = re.compile(r"^\s*expires:.*\(expired\b", re.M)
_RENEWS = re.compile(r"^\s*client_id:\s*\S", re.M)


@dataclass(frozen=True)
class AntStatus:
    signed_in: bool
    expired: bool = False      # signed in once, and the sign-in can no longer renew itself
    readable: bool = True


def parse_status(stdout: str) -> AntStatus:
    """What ``ant auth status`` says, from its text alone. Unknown text is "not readable", never a sign-in."""
    text = stdout or ""
    if _NOT_CONFIGURED.search(text):
        return AntStatus(signed_in=False)
    if _ACTIVE_PROFILE.search(text):
        if _EXPIRED.search(text) and not _RENEWS.search(text):
            return AntStatus(signed_in=False, expired=True)
        return AntStatus(signed_in=True)
    if _ACTIVE_ENV.search(text):
        return AntStatus(signed_in=False)   # a variable outranks the profile: not this row's sign-in
    return AntStatus(signed_in=False, readable=False)


class AnthropicSignInAdapter:
    id = anthropic_credential.SIGNIN_CONNECTION
    label = "Anthropic sign-in"
    kind = ConnectionKind.usage

    def __init__(self, runner: Runner | None = None):
        self._run = runner or run_cli

    def available(self) -> bool:
        return resolve_binary("ant") is not None

    def _base(self, **kw) -> ConnectionStatus:
        kw.setdefault("engine_role", None)
        kw.setdefault("available", True)   # the app installs the tool on the Sign in click
        return ConnectionStatus(id=self.id, label=self.label, kind=self.kind, billing="usage",
                                login=LoginHint(mode=LOGIN_MODE, command=LOGIN_COMMAND),
                                credential=anthropic_credential.choice(), **kw)

    async def status(self) -> ConnectionStatus:
        if not self.available():
            anthropic_credential.note_status(False)
            return self._base(detail=MISSING)
        res = await self._run(["ant", "auth", "status"])
        if res.rc == 127:
            anthropic_credential.note_status(False)
            return self._base(detail=MISSING)
        if res.rc != 0:
            return self._base(detail=UNREADABLE)
        state = parse_status(res.stdout)
        anthropic_credential.note_status(state.signed_in)
        if not state.readable:
            return self._base(detail=UNREADABLE)
        if not state.signed_in:
            return self._base(detail=EXPIRED if state.expired else SIGNED_OUT)
        return self._base(connected=True, engine_role="byok", plan_label="usage-based", how=HOW)

    async def begin_login(self) -> LoginSession:
        return LoginSession(session_id=uuid.uuid4().hex, connection_id=self.id, mode=LOGIN_MODE,
                            command=LOGIN_COMMAND)

    async def logout(self) -> None:
        """``ant auth logout`` revokes and removes the profile's sign-in: only on the person's Sign out."""
        if self.available():
            await self._run(["ant", "auth", "logout"])
        anthropic_credential.note_status(False)
        from api.services import anthropic_engine

        anthropic_engine.reset_clients()   # a client holding the old sign-in's token never outlives it
