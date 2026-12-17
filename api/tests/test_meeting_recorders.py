"""Circleback, Wispr Flow's Notetaker, Read AI and Otter as sources (2026-12-01): each a sign-in on the vendor's hosted MCP server, the
``tools/list`` check before a first read, the read-only session, whose words each part of a meeting is (G95), resends
that write nothing, and a walk longer than one sync. Granola and Fireflies have their own files.

Hermetic: fake vendors (discovery, registration, token, and MCP servers shaped like the tools each one advertises,
https://docs.composio.dev/toolkits/circleback_mcp.md, .../wispr_flow_mcp.md , .../read_ai_mcp.md and .../otter_ai_mcp.md) answer every request. No real sign-in
was ever tested; every id, name and text here is invented.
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
from api.services.connectors import (ADAPTERS, base, circleback, circleback_mcp, hosted_mcp, otter, otter_mcp, read_ai,
                                     read_ai_mcp, tier2, wispr_flow, wispr_flow_mcp)

REDIRECT_BASE = "http://127.0.0.1:8000"
pytestmark = pytest.mark.usefixtures("pinned_clock")

NOW = _clock.PINNED_NOW.replace(microsecond=0)


def _iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


def _meta(issuer: str, base_path: str) -> dict:
    return {"issuer": issuer, "authorization_endpoint": issuer + base_path + "/authorize",
            "token_endpoint": issuer + base_path + "/token", "registration_endpoint": issuer + base_path + "/register",
            "grant_types_supported": ["authorization_code", "refresh_token"], "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"]}


VENDORS = {
    "circleback": (circleback, circleback_mcp, _meta("https://circleback.ai", "/api/oauth")),
    "wispr": (wispr_flow, wispr_flow_mcp, _meta("https://mcp-auth.wisprflow.com", "/oauth2")),
    "readai": (read_ai, read_ai_mcp, {**_meta("https://authn.read.ai", "/oauth2"),
                                      "registration_endpoint": "https://api.read.ai/oauth/register"}),
    "otter": (otter, otter_mcp, {**_meta("https://otter.ai", "/oauth"), "authorization_endpoint": "https://otter.ai/oauth2/authorize"}),
}


class FakeAuth:
    def __init__(self, provider, meta):
        self.provider, self.meta, self.calls = provider, meta, []

    async def __call__(self, method, url, *, data=None, json=None):
        self.calls.append((method, url, data, json))
        if url == self.provider.METADATA_URL:
            return tier2.Response(200, self.meta)
        if url == self.meta["registration_endpoint"]:
            return tier2.Response(201, {"client_id": "client-placeholder"})
        if url == self.meta["token_endpoint"]:
            return tier2.Response(200, {"access_token": "access-1", "refresh_token": "refresh-1", "expires_in": 3600})
        return tier2.Response(200, {})


class FakeMcpBase:
    URL = ""
    TOOLS: list = []

    def __init__(self, tools=None):
        self.messages: list[dict] = []
        self.tools = self.TOOLS if tools is None else tools

    def tool_calls(self, name=None):
        return [m["params"] for m in self.messages if m["method"] == "tools/call"
                and (name is None or m["params"]["name"] == name)]

    def methods(self):
        return [m["method"] for m in self.messages]

    def _json(self, rpc_id, value):
        return tier2.Response(200, {"jsonrpc": "2.0", "id": rpc_id, "result": {
            "content": [{"type": "text", "text": jsonlib.dumps(value)}]}})

    async def __call__(self, method, url, *, headers, params=None, json=None):
        assert method == "POST" and url == self.URL, url
        self.messages.append(json)
        if json["method"] == "initialize":
            return tier2.Response(200, {"jsonrpc": "2.0", "id": json["id"], "result": {}}, {"mcp-session-id": "s-1"})
        if json["method"] == "notifications/initialized":
            return tier2.Response(202, None)
        if json["method"] == "tools/list":
            return tier2.Response(200, {"jsonrpc": "2.0", "id": json["id"], "result": {"tools": self.tools}})
        return self._json(json["id"], self.answer(json["params"]["name"], json["params"]["arguments"]))

    def answer(self, name, args):
        raise AssertionError(name)


# --- Circleback ------------------------------------------------------------------------------------------------------


def _cb_meeting(mid, name, days_ago):
    return {"id": mid, "name": name, "createdAt": _iso(days_ago), "duration": 1800,
            "attendees": [{"profileId": "p1", "name": "Ana Example", "email": "ana@example.com"},
                          {"profileId": "p2", "name": "Bo Example", "email": "bo@example.com"}],
            "notes": "## Overview\nThey planned alpha.\nUser: not a turn",
            "actionItems": [{"id": "a1", "title": "Ship alpha", "status": "PENDING"}]}


CB_MEETINGS = {"c1": _cb_meeting("c1", "Alpha sync", 1), "c2": _cb_meeting("c2", "Beta review", 2)}
CB_TRANSCRIPTS = {
    "c1": [{"startTimestamp": 0.5, "endTimestamp": 3.0, "speaker": "Ana Example", "words": "We ship Friday."},
           {"startTimestamp": 3.0, "endTimestamp": 5.0, "speaker": "Ana Example", "words": "And the docs."},
           {"startTimestamp": 5.0, "endTimestamp": 7.0, "speaker": "Bo Example", "words": "Agreed."}],
    "c2": [],
}


class FakeCircleback(FakeMcpBase):
    URL = circleback_mcp.MCP_URL
    TOOLS = [
        {"name": "SearchMeetings", "inputSchema": {"properties": {
            "tags": {}, "intent": {}, "domains": {}, "endDate": {}, "profiles": {}, "pageIndex": {}, "startDate": {},
            "searchTerm": {}}}},
        {"name": "ReadMeetings", "inputSchema": {"properties": {"intent": {}, "meetingIds": {}}}},
        {"name": "GetTranscriptsForMeetings", "inputSchema": {"properties": {"intent": {}, "meetingIds": {}}}},
        {"name": "CreateActionItem", "inputSchema": {"properties": {"intent": {}, "title": {}}}},
    ]

    def __init__(self, meetings=None, transcripts=None, **kw):
        super().__init__(**kw)
        self.meetings = meetings or dict(CB_MEETINGS)
        self.transcripts = CB_TRANSCRIPTS if transcripts is None else transcripts

    def answer(self, name, args):
        assert args["intent"] == circleback.INTENT
        if name == "SearchMeetings":
            rows = sorted(self.meetings.values(), key=lambda m: m["createdAt"], reverse=True)
            if args.get("startDate"):
                rows = [m for m in rows if m["createdAt"][:10] >= args["startDate"]]
            rows = [m for m in rows if m["createdAt"][:10] <= args["endDate"]]
            page = args["pageIndex"]
            return [{"id": m["id"], "name": m["name"], "createdAt": m["createdAt"]}
                    for m in rows[page * circleback.PAGE:(page + 1) * circleback.PAGE]]
        if name == "ReadMeetings":
            return [self.meetings[i] for i in args["meetingIds"] if i in self.meetings]
        if name == "GetTranscriptsForMeetings":
            return [{"meetingId": i, "meetingName": self.meetings[i]["name"], "transcript": self.transcripts.get(i, [])}
                    for i in args["meetingIds"] if i in self.meetings]
        raise AssertionError(name)


# --- Wispr Flow ------------------------------------------------------------------------------------------------------


def _wf_meeting(mid, title, days_ago):
    return {"id": mid, "title": title, "start_time": _iso(days_ago), "end_time": _iso(days_ago - 0.02),
            "attendees": [{"name": "Ana Example"}, {"name": "Cy Example"}], "has_transcript": True,
            "summary": "## Summary\nAlpha is on track.\n## Next steps\n- Ana: ship", "content": "- alpha\n- docs",
            "share_link": "https://wisprflow.ai/m/placeholder"}


WF_MEETINGS = {"w1": _wf_meeting("w1", "Alpha sync", 1), "w2": _wf_meeting("w2", "Beta review", 2)}
WF_TRANSCRIPTS = {"w1": "Ana Example: We ship Friday.\nMe: Sounds right.\nCy Example: Docs too.",
                  "w2": "Speaker 1: Beta looks good.\nYou: Thanks."}


class FakeWispr(FakeMcpBase):
    URL = wispr_flow_mcp.MCP_URL
    TOOLS = [
        {"name": "search_meetings", "inputSchema": {"properties": {
            "field": {}, "limit": {}, "query": {}, "since": {}, "until": {}, "cursor": {}, "attendee_match": {},
            "attendee_emails": {}}}},
        {"name": "get_meeting", "inputSchema": {"properties": {"meeting_id": {}, "view_content": {},
                                                               "view_transcript": {}}}},
        {"name": "get_scratchpad_note", "inputSchema": {"properties": {"note_id": {}}}},
    ]

    def __init__(self, meetings=None, transcripts=None, page_size=50, chunk=None, **kw):
        super().__init__(**kw)
        self.meetings = meetings or dict(WF_MEETINGS)
        self.transcripts = WF_TRANSCRIPTS if transcripts is None else transcripts
        self.page_size, self.chunk = page_size, chunk

    def answer(self, name, args):
        if name == "search_meetings":
            rows = sorted(self.meetings.values(), key=lambda m: m["start_time"], reverse=True)
            if args.get("since"):
                rows = [m for m in rows if m["start_time"] >= args["since"][:19]]
            start = int(args.get("cursor") or 0)
            chunk = rows[start:start + min(args["limit"], self.page_size)]
            more = start + len(chunk) < len(rows)
            return {"meetings": [{k: m[k] for k in ("id", "title", "start_time", "end_time", "has_transcript")}
                                 for m in chunk], "has_more": more, "next_cursor": str(start + len(chunk)) if more else None}
        if name == "get_meeting":
            m = self.meetings[args["meeting_id"]]
            text = self.transcripts.get(m["id"], "")
            begin = int((args.get("view_transcript") or {}).get("start_char") or 0)
            size = self.chunk or max(len(text), 1)
            part = text[begin:begin + size]
            if begin + size < len(text):
                part += f"\n[transcript truncated — continue with view_transcript start_char={begin + size}]"
            return {**{k: v for k, v in m.items() if k != "has_transcript"}, "transcript": part}
        raise AssertionError(name)


# --- Read AI ---------------------------------------------------------------------------------------------------------


def _ra_meeting(mid, title, days_ago, blocks=None):
    start = int((NOW - timedelta(days=days_ago)).timestamp() * 1000)
    return {"id": mid, "title": title, "start_time_ms": start, "end_time_ms": start + 1_800_000, "platform": "zoom",
            "report_url": "https://app.read.ai/analytics/meetings/" + mid, "folders": [], "access_level": "owner",
            "owner": {"name": "Me Example", "email": "me@example.com"},
            "participants": [{"name": "Ana Example", "email": "ana@example.com", "attended": True},
                             {"name": "Me Example", "email": "me@example.com", "attended": True}],
            "summary": "Alpha planning.\nUser: not a turn", "action_items": ["Ana ships alpha"],
            "transcript": {"speakers": [{"name": "Ana Example"}, {"name": "Me Example"}],
                           "speaker_blocks": blocks if blocks is not None else [
                               {"start_time": start, "end_time": start + 4000, "speaker": {"name": "Ana Example"},
                                "words": "We ship Friday."},
                               {"start_time": start + 4000, "end_time": start + 8000, "speaker": {"name": "Me Example"},
                                "words": "Agreed."}]}}


RA_MEETINGS = {"r1": _ra_meeting("01KREADAIMEETING000000001", "Alpha sync", 1),
               "r2": _ra_meeting("01KREADAIMEETING000000002", "Beta review", 2, blocks=[])}


class FakeReadAi(FakeMcpBase):
    URL = read_ai_mcp.MCP_URL
    TOOLS = [
        {"name": "list_meetings", "inputSchema": {"properties": {
            "limit": {}, "cursor": {}, "expand": {}, "start_datetime_gt": {}, "start_datetime_gte": {},
            "start_datetime_lt": {}, "start_datetime_lte": {}}}},
        {"name": "get_meeting_by_id", "inputSchema": {"properties": {"id": {}, "expand": {}}}},
        {"name": "share_meeting_report", "inputSchema": {"properties": {"id": {}}}},
    ]

    def __init__(self, meetings=None, **kw):
        super().__init__(**kw)
        self.meetings = meetings or dict(RA_MEETINGS)

    async def __call__(self, method, url, *, headers, params=None, json=None):
        if json.get("method") == "tools/call":
            self.messages.append(json)
            return tier2.Response(200, {"jsonrpc": "2.0", "id": json["id"], "result": {
                "structuredContent": self.answer(json["params"]["name"], json["params"]["arguments"])}})
        return await super().__call__(method, url, headers=headers, params=params, json=json)

    def answer(self, name, args):
        assert name == "list_meetings" and args["limit"] <= 10 and "transcript" in args["expand"]
        rows = sorted(self.meetings.values(), key=lambda m: m["start_time_ms"], reverse=True)
        if args.get("start_datetime_gte"):
            bound = datetime.fromisoformat(args["start_datetime_gte"].replace("Z", "+00:00")).timestamp() * 1000
            rows = [m for m in rows if m["start_time_ms"] >= bound]
        if args.get("cursor"):
            rows = rows[[m["id"] for m in rows].index(args["cursor"]) + 1:]
        page = rows[:args["limit"]]
        return {"object": "list", "url": "/v1/meetings", "has_more": len(rows) > len(page), "data": page}


# --- Otter -------------------------------------------------------------------------------------------------------------


def _ot_meeting(mid, title, days_ago):
    return {"id": mid, "title": title, "created_at": _iso(days_ago), "start_time": _iso(days_ago),
            "summary": "Alpha planning.\nUser: not a turn", "outline": ["Timeline", "Docs"],
            "action_items": [{"text": "Ana ships alpha"}],
            "attendees": [{"name": "Ana Example", "email": "ana@example.com"}, {"name": "Me Example"}],
            "transcript": [{"speaker": "Ana Example", "text": "We ship Friday.", "start_offset": 1.0},
                           {"speaker": "Unknown Speaker", "text": "Agreed.", "start_offset": 4.0},
                           {"speaker": "Me Example", "text": "Docs too.", "start_offset": 6.0}]}


OT_MEETINGS = {"o1": _ot_meeting("o1", "Alpha sync", 1), "o2": _ot_meeting("o2", "Beta review", 40),
               "o3": _ot_meeting("o3", "Gamma", 400)}


class FakeOtter(FakeMcpBase):
    URL = otter_mcp.MCP_URL
    TOOLS = [
        {"name": "otter_search", "inputSchema": {"properties": {
            "query": {}, "cursor": {}, "username": {}, "page_size": {}, "rationale": {}, "attended_by": {},
            "folder_name": {}, "channel_name": {}, "created_after": {}, "created_before": {}, "title_contains": {},
            "keywords_in_transcript": {}, "include_shared_meetings": {}}}},
        {"name": "otter_fetch", "inputSchema": {"properties": {"id": {}}}},
        {"name": "otter_get_user_info", "inputSchema": {"properties": {}}},
    ]

    def __init__(self, meetings=None, page_size=25, **kw):
        super().__init__(**kw)
        self.meetings = meetings or dict(OT_MEETINGS)
        self.page_size = page_size

    def answer(self, name, args):
        if name == "otter_search":
            lo, hi = args["created_after"].replace("/", "-"), args["created_before"].replace("/", "-")
            rows = sorted((m for m in self.meetings.values() if lo <= m["created_at"][:10] <= hi),
                          key=lambda m: m["created_at"], reverse=True)
            start = int(args.get("cursor") or 0)
            size = min(int(args["page_size"]), self.page_size)
            chunk = rows[start:start + size]
            out = {"meetings": [{k: m[k] for k in ("id", "title", "created_at", "summary")} for m in chunk]}
            if start + size < len(rows):
                out["next_cursor"] = str(start + size)
            else:
                out["pagination_completion_reason"] = "all_results_returned"
            return {"result": out}
        if name == "otter_fetch":
            return {"result": self.meetings[args["id"]]}
        raise AssertionError(name)


FAKES = {"circleback": FakeCircleback, "wispr": FakeWispr, "readai": FakeReadAi, "otter": FakeOtter}


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources"):
        (memory / sub).mkdir(parents=True)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: False)
    names = [n for _, p, _ in VENDORS.values() for n in p.SECRET_NAMES]
    for name in names:
        monkeypatch.delenv(name, raising=False)
    yield memory
    for name in names:
        os.environ.pop(name, None)


def _signed_in(provider):
    secrets.set_secret(provider.TOKEN_ENV, "access-1")
    secrets.set_secret(provider.CLIENT_ENV, "client-placeholder")
    secrets.set_secret(provider.EXPIRES_ENV, str(int(time.time()) + 3600))
    secrets.set_secret(provider.HOW_ENV, provider.HOW_APP)


def _stored(bank):
    out = {}
    for path in (bank / "episodes").glob("*.md"):
        parsed = markdown_parser.parse(path)
        out[str(parsed.frontmatter.get("source_id"))] = parsed
    return out


def _markers(body: str) -> list[str]:
    return [ln.split(": ")[0] for ln in body.splitlines() if ln.startswith(("user:", "assistant:", "speaker:"))]


# --- the sign-in, for both -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("vendor,scope", [("circleback", "user"), ("wispr", "offline_access"),
                                          ("readai", "meeting:read mcp:execute offline_access"),
                                          ("otter", "conversations:read profile:read")])
def test_connect_is_one_public_client_sign_in_with_the_narrowest_scope(bank, monkeypatch, vendor, scope):
    adapter, provider, meta = VENDORS[vendor]
    fake = FakeAuth(provider, meta)
    monkeypatch.setattr(provider, "TRANSPORT", fake)
    url = asyncio.run(adapter.authorize_url("state-1", base_url=REDIRECT_BASE))
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith(meta["authorization_endpoint"] + "?")
    assert q["scope"] == scope and q["resource"] == provider.MCP_URL and q["code_challenge_method"] == "S256"
    assert q["redirect_uri"] == REDIRECT_BASE + provider.CALLBACK_PATH
    assert next(c for c in fake.calls if c[1] == meta["registration_endpoint"])[3]["token_endpoint_auth_method"] == "none"
    asyncio.run(adapter.exchange_code("code-1", state="state-1", base_url=REDIRECT_BASE))
    assert adapter.is_connected() and adapter.how() == "app"
    assert auth._is_oauth_callback_path(provider.CALLBACK_PATH)
    assert base.signs_in(ADAPTERS[adapter.CHANNEL_ID]) and adapter.FIELDS == () and adapter.TOKEN_HELP is None
    adapter.forget()
    assert not adapter.is_connected()


@pytest.mark.parametrize("vendor", ["circleback", "wispr", "readai", "otter"])
def test_only_the_read_tools_can_be_called(bank, vendor):
    adapter, provider, _ = VENDORS[vendor]
    _signed_in(provider)
    server = FAKES[vendor]()
    session = provider.Session(tier2.Client(adapter, "access-1", server))
    assert set(provider.REQUIRED_TOOLS) == provider.ALLOWED_TOOLS
    for name in ("CreateActionItem", "UpdateMeeting", "ShareMeeting", "DeleteFolder", "SearchEmails",
                 "get_scratchpad_note", "search_scratchpad_notes", "get_account_info", "share_meeting_report",
                 "get_meeting_by_id" if vendor == "readai" else "create_meeting_agent"):
        with pytest.raises(provider.WriteToolRefused):
            asyncio.run(session.call(name, {}))
    assert server.messages == []


@pytest.mark.parametrize("vendor", ["circleback", "wispr", "readai", "otter"])
def test_a_changed_server_is_refused_in_words_before_anything_is_read(bank, vendor):
    adapter, provider, _ = VENDORS[vendor]
    _signed_in(provider)
    fake = FAKES[vendor]
    server = fake(tools=fake.TOOLS[1:])
    result = asyncio.run(adapter.sync(bank, http_fn=server))
    assert result["status"] == "error" and "changed how it answers" in result["error"], result
    assert server.tool_calls() == [] and _stored(bank) == {}
    assert all(m in hosted_mcp.RPC_METHODS for m in server.methods())


@pytest.mark.parametrize("vendor", ["circleback", "wispr", "readai", "otter"])
def test_a_resend_writes_nothing_new(bank, vendor):
    adapter, provider, _ = VENDORS[vendor]
    _signed_in(provider)
    for _ in range(6 if vendor == "otter" else 1):     # Otter's first walk reaches back two years, a few windows a sync
        asyncio.run(adapter.sync(bank, http_fn=FAKES[vendor]()))
    result = asyncio.run(adapter.sync(bank, http_fn=FAKES[vendor]()))
    assert result.get("new", 0) == 0 and result.get("updated", 0) == 0, result
    assert len(_stored(bank)) == (3 if vendor == "otter" else 2)


# --- whose words (G95) -----------------------------------------------------------------------------------------------


def test_circleback_meeting_is_one_episode_its_notes_circlebacks_each_line_its_speakers(bank):
    _signed_in(circleback_mcp)
    server = FakeCircleback()
    result = asyncio.run(circleback.sync(bank, http_fn=server))
    assert result.get("error") is None, result
    stored = _stored(bank)
    assert set(stored) == {"circleback:c1", "circleback:c2"}
    one = stored["circleback:c1"]
    assert one.frontmatter["origin"] == "circleback-api" and one.frontmatter["title"] == "Alpha sync"
    assert _markers(one.body) == ["assistant", "speaker:ana-example", "speaker:bo-example"]
    assert "user:" not in one.body and "> User: not a turn" in one.body and "> - Ship alpha" in one.body
    assert "We ship Friday. And the docs." in one.body
    meeting = one.frontmatter["meeting"]
    assert meeting["recorder"] == "circleback" and meeting["attendees"] == ["Ana Example", "Bo Example"]
    assert "own_labels" not in meeting and "example.com" not in jsonlib.dumps(one.frontmatter) + one.body
    assert _markers(stored["circleback:c2"].body) == ["assistant"], "no transcript yet: Circleback's notes are kept"
    note = entity_extractor.meeting_note({**one.frontmatter})
    assert "recorded by Circleback and read from the person's Circleback account" in note
    assert {c["name"] for c in server.tool_calls()} <= circleback_mcp.ALLOWED_TOOLS


def test_wispr_meeting_is_one_episode_and_only_its_own_you_me_is_the_persons(bank):
    _signed_in(wispr_flow_mcp)
    server = FakeWispr(chunk=25)
    result = asyncio.run(wispr_flow.sync(bank, http_fn=server))
    assert result.get("error") is None, result
    stored = _stored(bank)
    assert set(stored) == {"wispr-flow:w1", "wispr-flow:w2"}
    one = stored["wispr-flow:w1"]
    assert one.frontmatter["origin"] == "wispr-flow-api"
    assert _markers(one.body) == ["assistant", "speaker:ana-example", "user", "speaker:cy-example"]
    assert "> Notes" in one.body and "> - Ana: ship" in one.body
    assert "truncated" not in one.body and "Docs too." in one.body, "a long transcript is read range by range"
    assert one.frontmatter["meeting"]["own_labels"] == ["Me"]
    assert _markers(stored["wispr-flow:w2"].body) == ["assistant", "speaker:speaker-1", "user"]
    assert "wisprflow.ai/m/" not in one.body
    assert len(server.tool_calls("get_meeting")) > 2


# --- the walk --------------------------------------------------------------------------------------------------------


def test_circleback_walk_longer_than_one_sync_resumes_with_the_same_end_date(bank, monkeypatch):
    _signed_in(circleback_mcp)
    monkeypatch.setattr(circleback, "PAGE", 2)
    monkeypatch.setattr(circleback, "MAX_LIST_PAGES", 1)
    many = {f"c{n}": _cb_meeting(f"c{n}", f"Meeting {n}", n / 10) for n in range(1, 8)}
    servers = [FakeCircleback(meetings=many, transcripts={}) for _ in range(5)]
    for server in servers:
        asyncio.run(circleback.sync(bank, http_fn=server))
    assert set(_stored(bank)) == {f"circleback:c{n}" for n in range(1, 8)}
    ends = {c["arguments"]["endDate"] for s in servers[:4] for c in s.tool_calls("SearchMeetings")}
    assert len(ends) == 1


def test_wispr_walk_longer_than_one_sync_resumes_without_skipping(bank, monkeypatch):
    _signed_in(wispr_flow_mcp)
    monkeypatch.setattr(wispr_flow, "MAX_MEETINGS_PER_SYNC", 3)
    many = {f"w{n}": _wf_meeting(f"w{n}", f"Meeting {n}", n / 10) for n in range(1, 9)}
    texts = {k: f"Ana Example: Hello {k}." for k in many}
    for _ in range(4):
        asyncio.run(wispr_flow.sync(bank, http_fn=FakeWispr(meetings=many, transcripts=texts, page_size=5)))
    assert set(_stored(bank)) == {f"wispr-flow:w{n}" for n in range(1, 9)}


def test_wispr_a_complete_walk_asks_only_since_its_lower_bound(bank):
    _signed_in(wispr_flow_mcp)
    old = {**WF_MEETINGS, "w9": _wf_meeting("w9", "A month ago", 30)}
    asyncio.run(wispr_flow.sync(bank, http_fn=FakeWispr(meetings=old)))
    server = FakeWispr(meetings=old)
    asyncio.run(wispr_flow.sync(bank, http_fn=server))
    assert server.tool_calls("search_meetings")[0]["arguments"].get("since")
    assert {c["arguments"]["meeting_id"] for c in server.tool_calls("get_meeting")} == {"w1", "w2"}


@pytest.mark.parametrize("vendor", ["circleback", "wispr"])
def test_a_transcript_that_cannot_be_read_is_never_guessed_at(bank, vendor):
    adapter, provider, _ = VENDORS[vendor]
    _signed_in(provider)
    if vendor == "circleback":
        server = FakeCircleback(transcripts={k: "no speakers here at all" for k in CB_MEETINGS})
    else:
        server = FakeWispr(transcripts={k: "no speakers here at all" for k in WF_MEETINGS})
    result = asyncio.run(adapter.sync(bank, http_fn=server))
    assert result["status"] == "error" and "changed how it answers" in result["error"], result
    assert _stored(bank) == {}


def test_read_ai_meeting_is_one_episode_each_block_its_speakers(bank):
    _signed_in(read_ai_mcp)
    server = FakeReadAi()
    result = asyncio.run(read_ai.sync(bank, http_fn=server))
    assert result.get("error") is None, result
    stored = _stored(bank)
    one = stored["read-ai:01kreadaimeeting000000001"]
    assert one.frontmatter["origin"] == "read-ai-api" and one.frontmatter["title"] == "Alpha sync"
    # Read AI names everyone, the person included: no line is theirs unless Read AI labels it You/Me (ruling 52a)
    assert _markers(one.body) == ["assistant", "speaker:ana-example", "speaker:me-example"]
    assert "> User: not a turn" in one.body and "> - Ana ships alpha" in one.body
    assert one.frontmatter["meeting"]["attendees"] == ["Ana Example", "Me Example"]
    assert "example.com" not in jsonlib.dumps(one.frontmatter) + one.body
    assert one.frontmatter["timestamp"][:10] == (NOW - timedelta(days=1)).date().isoformat()
    assert _markers(stored["read-ai:01kreadaimeeting000000002"].body) == ["assistant"]
    assert len(server.tool_calls("list_meetings")) == 1, "ten meetings, read whole, in one call"


def test_read_ai_walk_longer_than_one_sync_resumes_after_the_last_id(bank, monkeypatch):
    _signed_in(read_ai_mcp)
    monkeypatch.setattr(read_ai, "PAGE", 2)
    monkeypatch.setattr(read_ai, "MAX_LIST_PAGES", 1)
    many = {f"r{n}": _ra_meeting(f"01KREADAIMEETING00000000{n}", f"Meeting {n}", n / 10) for n in range(1, 8)}
    for _ in range(5):
        asyncio.run(read_ai.sync(bank, http_fn=FakeReadAi(meetings=many)))
    assert len(_stored(bank)) == 7


def test_otter_meeting_is_one_episode_and_its_unknown_speaker_is_nobody(bank):
    _signed_in(otter_mcp)
    server = FakeOtter()
    result = asyncio.run(otter.sync(bank, http_fn=server))
    assert result.get("error") is None, result
    assert set(_stored(bank)) == {"otter:o1", "otter:o2"}, "a sync reads a few windows and carries on"
    for _ in range(5):
        asyncio.run(otter.sync(bank, http_fn=FakeOtter()))
    stored = _stored(bank)
    assert set(stored) == {"otter:o1", "otter:o2", "otter:o3"}, "the first walk reaches back over many windows"
    one = stored["otter:o1"]
    assert _markers(one.body) == ["assistant", "speaker:ana-example", "speaker:unknown-speaker", "speaker:me-example"]
    assert "> - Timeline" in one.body and "> - Ana ships alpha" in one.body and "> User: not a turn" in one.body
    assert one.frontmatter["meeting"]["attendees"] == ["Ana Example", "Me Example"]
    assert "example.com" not in jsonlib.dumps(one.frontmatter) + one.body
    searches = server.tool_calls("otter_search")
    assert all(len(c["arguments"]["created_after"]) == 10 and "/" in c["arguments"]["created_after"] for c in searches)


def test_otter_walk_longer_than_one_sync_resumes_inside_its_window(bank, monkeypatch):
    _signed_in(otter_mcp)
    monkeypatch.setattr(otter, "MAX_MEETINGS_PER_SYNC", 2)
    many = {f"o{n}": _ot_meeting(f"o{n}", f"Meeting {n}", n / 10) for n in range(1, 8)}
    for _ in range(5):
        asyncio.run(otter.sync(bank, http_fn=FakeOtter(meetings=many, page_size=3)))
    assert set(_stored(bank)) == {f"otter:o{n}" for n in range(1, 8)}
