"""Granola as a source (2026-12-01): the sign-in on Granola's hosted MCP server (its sign-in a second host of its own),
the ``tools/list`` check before a first read, the read-only session, whose words each part of a meeting is (G95), a
free plan with no transcripts, and a walk longer than one sync.

Hermetic: a fake Granola (discovery, registration, token, and an MCP server shaped like the tools Granola advertises,
https://docs.composio.dev/toolkits/granola_mcp.md) answers every request and records it. Its meeting replies are the
XML-like text Granola's tool descriptions name (``<meeting>``, ``<known_participants>``, ``meeting_at``). No real
sign-in was ever tested; every id, name and text here is invented.
"""

from __future__ import annotations

import asyncio
import json as jsonlib
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from api.tests import _clock
from api.services import auth, entity_extractor, markdown_parser, sleep_cycle
from api.services.connections import secrets
from api.services.connectors import ADAPTERS, base, granola, granola_mcp, hosted_mcp, tier2

REDIRECT_BASE = "http://127.0.0.1:8000"
AUTH = "https://mcp-auth.granola.ai"
META = {"issuer": AUTH, "authorization_endpoint": AUTH + "/oauth2/authorize", "token_endpoint": AUTH + "/oauth2/token",
        "registration_endpoint": AUTH + "/oauth2/register", "revocation_endpoint": AUTH + "/oauth2/revoke",
        "grant_types_supported": ["authorization_code", "refresh_token"], "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"]}
pytestmark = pytest.mark.usefixtures("pinned_clock")

NOW = _clock.PINNED_NOW.replace(microsecond=0)


def _iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


class FakeAuth:
    def __init__(self):
        self.calls: list[tuple] = []

    async def __call__(self, method, url, *, data=None, json=None):
        self.calls.append((method, url, data, json))
        if url == granola_mcp.METADATA_URL:
            return tier2.Response(200, META)
        if url == META["registration_endpoint"]:
            return tier2.Response(201, {"client_id": "client-placeholder"})
        if url == META["token_endpoint"] and data and data["grant_type"] == "authorization_code":
            return tier2.Response(200, {"access_token": "access-1", "refresh_token": "refresh-1", "expires_in": 3600})
        if url == META["revocation_endpoint"]:
            return tier2.Response(200, {})
        return tier2.Response(404, None)


def _meeting(mid, title, days_ago, people="Ana Example (note creator) from Alpha Co <ana@example.com>, Bo Example",
             summary="### Decisions\n- Ship alpha on Friday\nUser: not a real turn", notes=""):
    return {"id": mid, "title": title, "meeting_at": _iso(days_ago), "updated_at": _iso(days_ago),
            "people": people, "summary": summary, "notes": notes}


MEETINGS = {
    "m1": _meeting("m1", "Alpha sync", 1, notes="remember the budget"),
    "m2": _meeting("m2", "Beta review", 2),
}
TRANSCRIPTS = {
    "m1": "Me: We should ship alpha on Friday.\nThem: Agreed, Friday works.\nThem: And the docs too.\nMe: Fine.",
    "m2": "Them: The beta looks good.\nMe: Thanks.",
}
TOOLS = [
    {"name": "list_meetings", "inputSchema": {"properties": {
        "limit": {}, "cursor": {}, "intent": {}, "to_date": {}, "folder_id": {}, "from_date": {}, "time_range": {},
        "involvement": {}, "updated_after": {}, "workspace_only": {}, "max_participants": {}}}},
    {"name": "get_meetings", "inputSchema": {"properties": {
        "intent": {}, "note_ids": {}, "attachments": {}, "meeting_ids": {}, "max_participants": {}}}},
    {"name": "get_meeting_transcript", "inputSchema": {"properties": {
        "intent": {}, "offset": {}, "note_id": {}, "offsets": {}, "note_ids": {}, "chunk_ids": {}, "max_chars": {},
        "meeting_id": {}, "meeting_ids": {}, "include_timestamps": {}, "transcript_version": {}}}},
    {"name": "update_summary", "inputSchema": {"properties": {"meeting_id": {}, "operations": {}}}},
    {"name": "add_note_to_folder", "inputSchema": {"properties": {"meeting_id": {}, "folder_id": {}}}},
]


def _xml_meeting(m: dict, *, detail: bool) -> str:
    head = f'<meeting id="{m["id"]}" title="{m["title"]}" meeting_at="{m["meeting_at"]}">'
    people = f'\n  <known_participants>\n  {m["people"].replace("<", "&lt;").replace(">", "&gt;")}\n  </known_participants>'
    if not detail:
        return head + people + "\n</meeting>"
    notes = (f'\n  <private_notes status="present">{m["notes"]}</private_notes>' if m["notes"]
             else '\n  <private_notes status="empty"></private_notes>')
    return head + people + f'\n  <summary>\n{m["summary"]}\n  </summary>' + notes + "\n</meeting>"


class FakeMcp:
    """Granola's MCP endpoint: records every JSON-RPC message; answers the read tools from invented data."""

    def __init__(self, meetings=None, transcripts=None, tools=None, page_size=50, paid=True, chunk=None, shape="xml"):
        self.messages: list[dict] = []
        self.meetings = meetings or dict(MEETINGS)
        self.transcripts = TRANSCRIPTS if transcripts is None else transcripts
        self.tools = TOOLS if tools is None else tools
        self.page_size = page_size
        self.paid = paid
        self.chunk = chunk
        self.shape = shape

    def tool_calls(self, name=None):
        return [m["params"] for m in self.messages if m["method"] == "tools/call"
                and (name is None or m["params"]["name"] == name)]

    def methods(self):
        return [m["method"] for m in self.messages]

    def _ok(self, rpc_id, result):
        return tier2.Response(200, {"jsonrpc": "2.0", "id": rpc_id, "result": result})

    def _text(self, rpc_id, text):
        return self._ok(rpc_id, {"content": [{"type": "text", "text": text}]})

    async def __call__(self, method, url, *, headers, params=None, json=None):
        assert method == "POST" and url == granola_mcp.MCP_URL, url
        self.messages.append(json)
        if json["method"] == "initialize":
            return tier2.Response(200, {"jsonrpc": "2.0", "id": json["id"], "result": {}}, {"mcp-session-id": "s-1"})
        if json["method"] == "notifications/initialized":
            return tier2.Response(202, None)
        if json["method"] == "tools/list":
            return self._ok(json["id"], {"tools": self.tools})
        name, args = json["params"]["name"], json["params"]["arguments"]
        assert args.get("intent") == granola.INTENT
        if name == "list_meetings":
            rows = sorted(self.meetings.values(), key=lambda m: m["meeting_at"], reverse=True)
            rows = [m for m in rows if m["updated_at"] >= args["updated_after"].replace("+00:00", "Z")[:19]]
            start = int(args.get("cursor") or 0)
            chunk = rows[start:start + min(args["limit"], self.page_size)]
            more = start + len(chunk) < len(rows)
            if self.shape == "json":
                return self._text(json["id"], jsonlib.dumps({
                    "meetings": [{"id": m["id"], "title": m["title"], "meeting_at": m["meeting_at"]} for m in chunk],
                    "pagination": {"has_more": more, "next_cursor": str(start + len(chunk)) if more else None}}))
            body = "\n".join(_xml_meeting(m, detail=False) for m in chunk)
            pag = (f'<pagination has_more="{"true" if more else "false"}"'
                   + (f' next_cursor="{start + len(chunk)}"' if more else "") + "/>")
            return self._text(json["id"], f'<meetings_data count="{len(chunk)}">\n{body}\n{pag}\n</meetings_data>')
        if name == "get_meetings":
            assert len(args["meeting_ids"]) <= 10
            found = [self.meetings[i] for i in args["meeting_ids"] if i in self.meetings]
            if self.shape == "json":
                return self._text(json["id"], jsonlib.dumps({"meetings": [
                    {"id": m["id"], "title": m["title"], "meeting_at": m["meeting_at"], "known_participants": m["people"],
                     "summary": m["summary"], "private_notes": m["notes"]} for m in found]}))
            return self._text(json["id"], "\n".join(_xml_meeting(m, detail=True) for m in found))
        if name == "get_meeting_transcript":
            if not self.paid:
                return self._ok(json["id"], {"isError": True, "content": [
                    {"type": "text", "text": "Transcripts need a paid Granola plan."}]})
            text = self.transcripts.get(args["meeting_id"])
            if text is None:
                return self._text(json["id"], jsonlib.dumps({"transcript": None,
                                                             "transcript_unavailable": "transcript_pending"}))
            offset = int(args.get("offset") or 0)
            size = self.chunk or len(text) or 1
            page = text[offset:offset + size]
            more = offset + size < len(text)
            return self._text(json["id"], jsonlib.dumps({"transcript": page, "total_chars": len(text),
                                                         "truncated": more,
                                                         "next_offset": offset + size if more else None}))
        raise AssertionError(name)


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources"):
        (memory / sub).mkdir(parents=True)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: False)
    for name in granola_mcp.SECRET_NAMES:
        monkeypatch.delenv(name, raising=False)
    yield memory
    for name in granola_mcp.SECRET_NAMES:
        os.environ.pop(name, None)


def _signed_in():
    secrets.set_secret(granola_mcp.TOKEN_ENV, "access-1")
    secrets.set_secret(granola_mcp.REFRESH_ENV, "refresh-1")
    secrets.set_secret(granola_mcp.CLIENT_ENV, "client-placeholder")
    secrets.set_secret(granola_mcp.EXPIRES_ENV, str(int(time.time()) + 3600))
    secrets.set_secret(granola_mcp.HOW_ENV, granola_mcp.HOW_APP)


def _stored(bank):
    out = {}
    for path in (bank / "episodes").glob("*.md"):
        parsed = markdown_parser.parse(path)
        out[str(parsed.frontmatter.get("source_id"))] = parsed
    return out


def _markers(body: str) -> list[str]:
    return [ln.split(": ")[0] for ln in body.splitlines() if ln.startswith(("user:", "assistant:", "speaker:"))]


# --- the sign-in -----------------------------------------------------------------------------------------------------


def test_connect_registers_a_public_client_on_granolas_own_sign_in_host(bank, monkeypatch):
    fake = FakeAuth()
    monkeypatch.setattr(granola_mcp, "TRANSPORT", fake)
    url = asyncio.run(granola.authorize_url("state-1", base_url=REDIRECT_BASE))
    assert url.startswith(META["authorization_endpoint"] + "?")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert q["scope"] == "offline_access" and q["resource"] == "https://mcp.granola.ai/mcp"
    assert q["code_challenge_method"] == "S256" and q["redirect_uri"] == REDIRECT_BASE + granola_mcp.CALLBACK_PATH
    register = next(c for c in fake.calls if c[1] == META["registration_endpoint"])
    assert register[3]["token_endpoint_auth_method"] == "none"
    assert not granola.is_connected()


def test_a_sign_in_answer_naming_another_host_is_refused(bank, monkeypatch):
    fake = FakeAuth()
    monkeypatch.setitem(META, "authorization_endpoint", "https://login.example.net/authorize")
    monkeypatch.setattr(granola_mcp, "TRANSPORT", fake)
    with pytest.raises(base.ConnectorError):
        asyncio.run(granola.authorize_url("state-x", base_url=REDIRECT_BASE))


def test_the_callback_stores_the_grant_and_reads_start_without_a_picker(bank, monkeypatch):
    monkeypatch.setattr(granola_mcp, "TRANSPORT", FakeAuth())
    asyncio.run(granola.authorize_url("state-2", base_url=REDIRECT_BASE))
    asyncio.run(granola.exchange_code("code-1", state="state-2", base_url=REDIRECT_BASE))
    assert granola.is_connected() and granola.how() == "app"
    from api.services.connectors import scope

    assert not scope.is_pending(granola.CHANNEL_ID)
    assert auth._is_oauth_callback_path("/sources/connectors/granola-api/callback")
    assert base.signs_in(ADAPTERS["granola-api"])
    assert granola.FIELDS == () and granola.credential_fields() == [] and granola.TOKEN_HELP is None


def test_disconnect_revokes_at_granola_and_forgets(bank, monkeypatch):
    fake = FakeAuth()
    monkeypatch.setattr(granola_mcp, "TRANSPORT", fake)
    _signed_in()
    asyncio.run(granola.revoke())
    assert [c[1] for c in fake.calls] == [META["revocation_endpoint"]]
    granola.forget()
    assert not granola.is_connected() and all(not secrets.has_secret(n) for n in granola_mcp.SECRET_NAMES)


# --- the read-only session and the tools check -----------------------------------------------------------------------


def test_no_write_tool_can_be_called_and_nothing_is_sent_for_one(bank):
    _signed_in()
    server = FakeMcp()
    session = granola_mcp.Session(tier2.Client(granola, "access-1", server))
    for name in ("update_summary", "update_private_notes", "update_meeting_title", "add_note_to_folder",
                 "create_folder", "generate_summary", "give_feedback", "switch_workspace", "sign_out",
                 "create_meeting_note_from_transcript"):
        with pytest.raises(granola_mcp.WriteToolRefused):
            asyncio.run(session.call(name, {}))
    assert server.messages == []


def test_the_allowed_tools_are_reads_only():
    assert set(granola_mcp.REQUIRED_TOOLS) == granola_mcp.ALLOWED_TOOLS
    assert not any(w in name for name in granola_mcp.ALLOWED_TOOLS
                   for w in ("update", "create", "add_", "remove", "generate", "feedback", "switch", "sign"))


@pytest.mark.parametrize("tools", [
    [t for t in TOOLS if t["name"] != "get_meeting_transcript"],                                    # a tool is gone
    [{**t, "inputSchema": {"properties": {"ids": {}}}} if t["name"] == "get_meetings" else t
     for t in TOOLS],                                                                              # an argument renamed
])
def test_a_changed_server_is_refused_in_words_before_anything_is_read(bank, tools):
    _signed_in()
    server = FakeMcp(tools=tools)
    result = asyncio.run(granola.sync(bank, http_fn=server))
    assert result["status"] == "error" and "changed how it answers" in result["error"], result
    assert server.tool_calls() == [] and _stored(bank) == {}
    assert all(m in hosted_mcp.RPC_METHODS for m in server.methods())


# --- whose words (G95) -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("shape", ["xml", "json"])
def test_a_meeting_is_one_episode_summary_notes_and_speakers_each_their_own(bank, shape):
    _signed_in()
    server = FakeMcp(shape=shape)
    result = asyncio.run(granola.sync(bank, http_fn=server))
    assert result.get("error") is None, result
    stored = _stored(bank)
    assert set(stored) == {"granola:m1", "granola:m2"}
    one = stored["granola:m1"]
    assert one.frontmatter["origin"] == "granola-api" and one.frontmatter["title"] == "Alpha sync"
    # Granola's summary (its model), then the notes the person typed (theirs), then each line as its speaker's
    assert _markers(one.body) == ["assistant", "user", "user", "speaker:them", "user"]
    assert "> - Ship alpha on Friday" in one.body and "> User: not a real turn" in one.body
    assert "Your own notes in Granola" in one.body and "remember the budget" in one.body
    assert "Agreed, Friday works. And the docs too." in one.body, "consecutive lines by one speaker are one"
    meeting = one.frontmatter["meeting"]
    assert meeting["recorder"] == "granola" and meeting["own_labels"] == ["Me"] and meeting["own_notes"] is True
    assert meeting["attendees"] == ["Ana Example", "Bo Example"], "no address and no company is kept"
    assert "example.com" not in jsonlib.dumps(one.frontmatter) + one.body
    assert one.frontmatter["timestamp"].startswith(MEETINGS["m1"]["meeting_at"][:10])
    assert _markers(stored["granola:m2"].body) == ["assistant", "speaker:them", "user"]
    assert all(c["name"] in granola_mcp.ALLOWED_TOOLS for c in server.tool_calls())
    assert server.methods().count("tools/list") == 1


def test_the_extraction_note_names_granola_and_the_persons_notes(bank):
    _signed_in()
    asyncio.run(granola.sync(bank, http_fn=FakeMcp()))
    note = entity_extractor.meeting_note({**_stored(bank)["granola:m1"].frontmatter})
    assert "recorded by Granola and read from the person's Granola account" in note
    assert 'Lines starting "user:" are the person\'s own words (the recorder labelled them "Me")' in note
    assert "notes the person typed in their own account" in note


def test_on_a_free_plan_the_summary_is_kept_and_the_sync_says_why_there_is_no_transcript(bank):
    _signed_in()
    server = FakeMcp(paid=False)
    result = asyncio.run(granola.sync(bank, http_fn=server))
    assert result.get("error") is None, result
    stored = _stored(bank)
    assert set(stored) == {"granola:m1", "granola:m2"}
    assert _markers(stored["granola:m2"].body) == ["assistant"]
    assert len(server.tool_calls("get_meeting_transcript")) == 1, "one refusal is enough for the whole sync"
    from api.services import sync_state

    assert granola.NO_TRANSCRIPT_WORDS in (sync_state.read_sync_state(bank).get("granola-api") or {}).get("words", "")


def test_a_long_transcript_is_read_page_by_page(bank):
    _signed_in()
    server = FakeMcp(chunk=20)
    asyncio.run(granola.sync(bank, http_fn=server))
    assert "We should ship alpha on Friday." in _stored(bank)["granola:m1"].body
    offsets = [c["arguments"].get("offset") for c in server.tool_calls("get_meeting_transcript")
               if c["arguments"]["meeting_id"] == "m1"]
    assert offsets[0] is None and offsets[1:] == [20, 40, 60, 80][:len(offsets) - 1]


def test_a_transcript_not_ready_keeps_the_summary_and_is_never_a_failure(bank):
    _signed_in()
    result = asyncio.run(granola.sync(bank, http_fn=FakeMcp(transcripts={"m1": TRANSCRIPTS["m1"]})))
    assert result.get("error") is None and set(_stored(bank)) == {"granola:m1", "granola:m2"}


# --- the walk --------------------------------------------------------------------------------------------------------


def test_a_second_sync_writes_nothing_new(bank):
    _signed_in()
    asyncio.run(granola.sync(bank, http_fn=FakeMcp()))
    result = asyncio.run(granola.sync(bank, http_fn=FakeMcp()))
    assert result.get("new", 0) == 0 and result.get("updated", 0) == 0, result
    assert len(_stored(bank)) == 2


def test_a_walk_longer_than_one_sync_resumes_without_skipping(bank, monkeypatch):
    _signed_in()
    monkeypatch.setattr(granola, "MAX_MEETINGS_PER_SYNC", 3)
    monkeypatch.setattr(granola, "BATCH", 2)
    many = {f"m{n}": _meeting(f"m{n}", f"Meeting {n}", n / 10) for n in range(1, 9)}
    texts = {k: f"Them: Hello {k}." for k in many}
    for _ in range(4):
        asyncio.run(granola.sync(bank, http_fn=FakeMcp(meetings=many, transcripts=texts, page_size=5)))
    assert set(_stored(bank)) == {f"granola:m{n}" for n in range(1, 9)}


def test_a_complete_walk_asks_only_for_what_changed_since(bank):
    _signed_in()
    old = {**MEETINGS, "m9": _meeting("m9", "A month ago", 30)}
    asyncio.run(granola.sync(bank, http_fn=FakeMcp(meetings=old)))
    assert "granola:m9" in _stored(bank)
    server = FakeMcp(meetings=old)
    asyncio.run(granola.sync(bank, http_fn=server))
    first = server.tool_calls("list_meetings")[0]["arguments"]
    assert first["updated_after"] > granola.FIRST_WALK_FROM
    read = {c["arguments"]["meeting_id"] for c in server.tool_calls("get_meeting_transcript")}
    assert read == {"m1", "m2"}, "a meeting unchanged since before the re-read window is not read again"


def test_a_reply_that_cannot_be_read_is_never_guessed_at(bank):
    _signed_in()

    class Garbled(FakeMcp):
        async def __call__(self, method, url, *, headers, params=None, json=None):
            if json.get("method") == "tools/call" and json["params"]["name"] == "get_meetings":
                self.messages.append(json)
                return self._text(json["id"], "Something went sideways.")
            return await super().__call__(method, url, headers=headers, params=params, json=json)

    result = asyncio.run(granola.sync(bank, http_fn=Garbled()))
    assert result["status"] == "error" and "changed how it answers" in result["error"], result
    assert _stored(bank) == {}


def test_the_listing_reader_refuses_a_reply_that_is_no_listing():
    assert granola.listing({"text": "No idea what you mean."}) is None
    rows, cursor = granola.listing({"text": '<meetings_data count="0"></meetings_data>'})
    assert rows == [] and cursor is None


def test_the_granola_row_counts_its_meetings_as_episodes():
    """#1058: a connector that stages one episode per item counts its live episodes, never media pages."""
    from api.services import source_streams

    spec = source_streams._static_specs()["granola"][0]
    assert spec.counts == "episodes" and spec.connector == "granola-api"
