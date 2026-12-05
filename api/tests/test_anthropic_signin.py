"""The Anthropic API on the person's own `ant` sign-in, and a refused key told as a refused key (2026-12-05, G237).

No network and no real sign-in: a made-up profile in a scratch ``ANTHROPIC_CONFIG_DIR`` (fake tokens), the SDK's real
credential path over ``anthropic_stub``'s HTTP transport, and a fake ``ant`` runner for its status text.
"""
from __future__ import annotations

import asyncio
import json
import time

import pytest

pytest.importorskip("anthropic")

import httpx2

from api.config import Settings
from api.services import (agent_engine, anthropic_credential, anthropic_engine, ask_failure, engine_errors,
                          engine_readiness)
from api.services.connections import anthropic_signin
from api.services.connections.base import CliResult
from api.tests.anthropic_stub import StubAnthropic, error_body
from api.tests.test_anthropic_engine import MODEL, SCOPE, _fn, _msgs

FAKE_ACCESS = "fake-access-not-a-token"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "anthropic"))
    for name in ("ANTHROPIC_PROFILE", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    anthropic_credential.reset()
    agent_engine.reset_breaker(scope=SCOPE)
    anthropic_engine.reset_clients()
    anthropic_engine.reset_prefixes()
    yield
    agent_engine.reset_breaker(scope=SCOPE)
    anthropic_engine.reset_clients()
    anthropic_credential.reset()


def _choose(tmp_path, value: str | None) -> None:
    path = tmp_path / "home" / "connections.json"
    prefs = {"byok-anthropic": {"credential": value}} if value else {}
    path.write_text(json.dumps(prefs), encoding="utf-8")


def _profile(tmp_path, *, expires_in: float = 3000.0, renews: bool = True) -> None:
    root = tmp_path / "anthropic"
    (root / "configs").mkdir(parents=True, exist_ok=True)
    (root / "credentials").mkdir(parents=True, exist_ok=True)
    auth = {"type": "user_oauth", **({"client_id": "fake-client"} if renews else {})}
    (root / "configs" / "default.json").write_text(json.dumps({"authentication": auth}), encoding="utf-8")
    creds = root / "credentials" / "default.json"
    creds.write_text(json.dumps({"type": "oauth_token", "access_token": FAKE_ACCESS, "refresh_token": "fake-refresh",
                                 "expires_at": int(time.time() + expires_in)}), encoding="utf-8")
    creds.chmod(0o600)


def _install_signin(monkeypatch, stub: StubAnthropic, token_answer: tuple[int, dict] | None = None) -> list[str]:
    """The real sign-in client over the stub; ``/v1/oauth/token`` answers ``token_answer``. Returns the paths seen."""
    paths: list[str] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        paths.append(request.url.path)
        if request.url.path == "/v1/oauth/token":
            status, body = token_answer or (500, {})
            return httpx2.Response(status, json=body)
        return stub.handle(request)

    transport = httpx2.MockTransport(handle)
    real = anthropic_engine._build_signin_client
    monkeypatch.setattr(anthropic_engine, "_build_signin_client",
                        lambda: real(http_client=httpx2.Client(transport=transport)).with_options(max_retries=0))
    monkeypatch.setattr(anthropic_engine, "MAX_RETRIES", 0)
    return paths


# ---- the sign-in path ---------------------------------------------------------------------------------------------


def test_a_chosen_sign_in_is_used_even_with_a_key_stored_and_the_host_stays_fixed(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "stub-key-not-real")   # a stored key would shadow the profile in the SDK
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    _choose(tmp_path, "signin")
    _profile(tmp_path)
    stub = StubAnthropic()
    _install_signin(monkeypatch, stub)
    assert _fn()(messages=_msgs()).choices[0].message.content
    sent = stub.headers_seen[-1]
    assert sent.get("authorization") == f"Bearer {FAKE_ACCESS}"
    assert "stub-key-not-real" not in json.dumps(sent), "a stored key never rides a call the person chose to sign in for"
    assert "oauth-2025-04-20" in sent.get("anthropic-beta", "")
    assert str(anthropic_engine.make_client().base_url).startswith("https://api.anthropic.com")


def test_the_key_stays_the_default_and_a_profile_on_disk_is_never_used_unchosen(tmp_path, monkeypatch):
    _profile(tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(engine_errors.EngineKeyRefused, match="refused the API key"):
        anthropic_engine.make_client()
    stub = StubAnthropic()
    stub.install(monkeypatch)
    _fn()(messages=_msgs())
    # SDK 2.1.0 sends a key as a bearer too: what matters is which credential went out.
    assert stub.headers_seen[-1].get("authorization") == "Bearer stub-key-not-real"


def test_a_chosen_sign_in_with_no_profile_says_so_in_words(tmp_path, monkeypatch):
    _choose(tmp_path, "signin")
    with pytest.raises(engine_errors.EngineSignedOut) as caught:
        anthropic_engine.make_client()
    assert "isn't signed in" in str(caught.value) and "Settings" in str(caught.value)
    assert ask_failure.classify(caught.value) == "signin_expired"


def test_a_sign_in_the_api_refuses_is_an_expired_sign_in(tmp_path, monkeypatch):
    _choose(tmp_path, "signin")
    _profile(tmp_path)
    stub = StubAnthropic(fail=[(401, error_body("authentication_error", "invalid bearer token"), {})] * 3)
    _install_signin(monkeypatch, stub, token_answer=(400, {"error": "invalid_grant"}))
    with pytest.raises(engine_errors.EngineSignInExpired) as caught:
        _fn()(messages=_msgs())
    assert ask_failure.classify(caught.value) == "signin_expired"
    assert ask_failure.sentence("signin_expired") == anthropic_engine.SIGNIN_EXPIRED
    assert "expired" in str(caught.value) and "invalid bearer" not in str(caught.value)


def test_a_sign_in_that_cannot_renew_is_expired_and_an_unreachable_renewal_is_the_network(tmp_path, monkeypatch):
    _choose(tmp_path, "signin")
    _profile(tmp_path, expires_in=-600)
    paths = _install_signin(monkeypatch, StubAnthropic(), token_answer=(400, {"error": "invalid_grant"}))
    with pytest.raises(engine_errors.EngineSignInExpired):
        _fn()(messages=_msgs())
    assert "/v1/oauth/token" in paths, "the SDK renews an expired token itself before saying anything"

    anthropic_engine.reset_clients()
    agent_engine.reset_breaker(scope=SCOPE)

    def unreachable(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    monkeypatch.setattr(anthropic_engine, "_build_signin_client", lambda: _real_signin_client(
        httpx2.Client(transport=httpx2.MockTransport(unreachable))))
    with pytest.raises(engine_errors.EngineConnectionLost):
        _fn()(messages=_msgs())


def _real_signin_client(http_client):
    import anthropic
    from anthropic.lib.credentials import CredentialsFile

    return anthropic.Anthropic(credentials=CredentialsFile(http_client=http_client), base_url=anthropic_engine.BASE_URL,
                               max_retries=0, http_client=http_client)


# ---- the overnight regression: a refused key is a refused key -------------------------------------------------------


def test_a_refused_key_is_told_as_a_refused_key_never_as_a_sign_out(monkeypatch):
    stub = StubAnthropic(fail=[(401, error_body("authentication_error", "invalid x-api-key"), {})])
    stub.install(monkeypatch)
    with pytest.raises(engine_errors.EngineKeyRefused) as caught:
        _fn()(messages=_msgs())
    assert isinstance(caught.value, engine_errors.EngineUnavailable)   # every layer that branched on it still does
    failure = ask_failure.failure_for(caught.value)
    assert failure is not None and failure.code == "key_refused"
    assert "refused the API key" in failure.sentence and "isn't signed in" not in failure.sentence


# ---- readiness: the engine has the credential the person chose ------------------------------------------------------


def test_readiness_follows_the_chosen_credential(tmp_path, monkeypatch):
    settings = Settings(llm_mode="byok", litellm_model=MODEL)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _profile(tmp_path)
    assert engine_readiness.key_missing(settings), "a profile on disk is not a choice"
    _choose(tmp_path, "signin")
    assert not engine_readiness.key_missing(settings)
    anthropic_credential.note_status(False)   # `ant auth status` said signed out
    assert engine_readiness.key_missing(settings)
    _choose(tmp_path, None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "stub-key-not-real")
    assert not engine_readiness.key_missing(settings)


# ---- the row: `ant auth status` read, never a token -----------------------------------------------------------------

SIGNED_OUT_TEXT = """Credentials
  (profile "default" not configured — run `ant auth login` to set it up)
"""
SIGNED_IN_TEXT = """Credentials
  (active) * Profile (user_oauth) [via active_config]       (set, 11 chars)
               expires:        2026-12-05T03:15:41+01:00 (in 49m59s)
               client_id:      fake-client
"""
EXPIRED_RENEWS = SIGNED_IN_TEXT.replace("(in 49m59s)", "(expired 50m1s ago)")
EXPIRED_FINAL = EXPIRED_RENEWS.replace("               client_id:      fake-client\n", "")
ENV_KEY_TEXT = """Credentials
  (active) * ANTHROPIC_API_KEY                              (set, 7 chars)
"""


@pytest.mark.parametrize("text, signed_in, expired, readable", [
    (SIGNED_OUT_TEXT, False, False, True),
    (SIGNED_IN_TEXT, True, False, True),
    (EXPIRED_RENEWS, True, False, True),
    (EXPIRED_FINAL, False, True, True),
    (ENV_KEY_TEXT, False, False, True),
    ("something else entirely", False, False, False),
])
def test_ant_status_is_read_from_its_text(text, signed_in, expired, readable):
    state = anthropic_signin.parse_status(text)
    assert (state.signed_in, state.expired, state.readable) == (signed_in, expired, readable)


def _runner(text: str, calls: list | None = None, rc: int = 0):
    async def run(argv):
        if calls is not None:
            calls.append(list(argv))
        return CliResult(rc, text, "")
    return run


def test_the_row_says_signed_in_and_never_holds_a_token(tmp_path, monkeypatch):
    monkeypatch.setattr(anthropic_signin, "resolve_binary", lambda name: "/fake/ant")
    _profile(tmp_path)
    calls: list = []
    row = asyncio.run(anthropic_signin.AnthropicSignInAdapter(runner=_runner(SIGNED_IN_TEXT, calls)).status())
    assert row.connected and row.login.mode == "ant" and row.login.command == "ant auth login"
    assert row.credential == "key"
    assert calls == [["ant", "auth", "status"]]
    assert FAKE_ACCESS not in row.model_dump_json()
    assert anthropic_credential.signed_in()


@pytest.mark.parametrize("text, words", [(SIGNED_OUT_TEXT, anthropic_signin.SIGNED_OUT),
                                         (EXPIRED_FINAL, anthropic_signin.EXPIRED),
                                         ("??", anthropic_signin.UNREADABLE)])
def test_a_signed_out_row_says_what_to_do(monkeypatch, text, words):
    monkeypatch.setattr(anthropic_signin, "resolve_binary", lambda name: "/fake/ant")
    row = asyncio.run(anthropic_signin.AnthropicSignInAdapter(runner=_runner(text)).status())
    assert not row.connected and row.detail == words and row.available


def test_a_missing_tool_is_installed_by_the_sign_in_click_not_a_pasted_line(monkeypatch):
    monkeypatch.setattr(anthropic_signin, "resolve_binary", lambda name: None)
    row = asyncio.run(anthropic_signin.AnthropicSignInAdapter(runner=_runner("")).status())
    assert row.available and not row.connected and row.next_command is None
    assert row.detail == anthropic_signin.MISSING


def test_sign_out_runs_the_tools_own_logout(monkeypatch):
    monkeypatch.setattr(anthropic_signin, "resolve_binary", lambda name: "/fake/ant")
    calls: list = []
    asyncio.run(anthropic_signin.AnthropicSignInAdapter(runner=_runner("", calls)).logout())
    assert calls == [["ant", "auth", "logout"]]
