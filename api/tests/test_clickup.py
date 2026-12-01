"""ClickUp as a source (2026-12-01): the sign-in on ClickUp's hosted MCP server, the read-only session, whose words
each turn is, and a walk longer than one sync.

Hermetic: a fake ClickUp (discovery, registration, token, and an MCP server shaped like the hosted server's read tools)
answers every request and records it. Every id, name and text is invented.
"""

from __future__ import annotations

import asyncio
import json as jsonlib
import os
import time
from urllib.parse import parse_qs, urlparse

import pytest

from api.services import auth, markdown_parser, sleep_cycle
from api.services.connections import secrets
from api.services.connectors import ADAPTERS, base, clickup, clickup_mcp, scope, tier2

REDIRECT_BASE = "http://127.0.0.1:8000"
ME = {"id": 1001, "username": "Me Example", "email": "me@example.com"}
META = {"issuer": clickup_mcp.ORIGIN, "authorization_endpoint": clickup_mcp.ORIGIN + "/oauth/authorize",
        "token_endpoint": clickup_mcp.ORIGIN + "/oauth/token", "registration_endpoint": clickup_mcp.ORIGIN + "/oauth/register",
        "grant_types_supported": ["authorization_code"], "code_challenge_methods_supported": ["S256"]}
DAY = 86_400_000
NOW_MS = int(time.time() * 1000)


class FakeAuth:
    def __init__(self):
        self.calls: list[tuple] = []

    async def __call__(self, method, url, *, data=None, json=None):
        self.calls.append((method, url, data, json))
        if url == clickup_mcp.METADATA_URL:
            return tier2.Response(200, META)
        if url == META["registration_endpoint"]:
            return tier2.Response(201, {"client_id": "client-placeholder"})
        if url == META["token_endpoint"] and data and data["grant_type"] == "authorization_code":
            return tier2.Response(200, {"access_token": "access-1", "token_type": "Bearer"})
        return tier2.Response(404, None)


def _task(tid: str, name: str, updated_days_ago: float, creator=ME, desc="") -> dict:
    return {"id": tid, "name": name, "status": "to do", "url": f"https://app.clickup.com/t/{tid}",
            "date_created": str(NOW_MS - 30 * DAY), "date_updated": str(int(NOW_MS - updated_days_ago * DAY)),
            "creator": {"id": creator["id"], "username": creator["username"]}, "markdown_description": desc,
            "list": {"id": "l-1", "name": "Alpha list"}}


ANA = {"id": 2002, "username": "Ana Example"}
TASKS = {
    "t1": _task("t1", "Alpha plan", 1, desc="We should do alpha first."),
    "t2": _task("t2", "Beta from a colleague", 2, creator=ANA, desc="Beta needs a review."),
}
COMMENTS = {
    "t1": [  # newest first, as ClickUp lists them
        {"id": "c3", "comment_text": "A colleague agrees.", "user": ANA, "date": str(NOW_MS - 1 * DAY), "reply_count": 1},
        {"id": "c2", "comment_text": "Done.\n\n+++ Agent notes\n\ndetails\n\n+++", "user": ME,
         "date": str(NOW_MS - 2 * DAY), "reply_count": 0},
        {"id": "c1", "comment_text": "Typed under the account.", "user": ME, "date": str(NOW_MS - 3 * DAY),
         "reply_count": 0},
    ],
}
REPLIES = {"c3": [{"id": "r1", "comment_text": "A reply in the thread.", "user": ANA, "date": str(NOW_MS - DAY + 5)}]}


class FakeMcp:
    """ClickUp's MCP endpoint: records every JSON-RPC message; answers the read tools from invented data."""

    def __init__(self, tasks=None, comments=None, page_size=100, hierarchy=None):
        self.messages: list[dict] = []
        self.tasks = tasks or dict(TASKS)
        self.comments = COMMENTS if comments is None else comments
        self.page_size = page_size
        self.hierarchy = hierarchy

    def tool_calls(self, name=None):
        return [m["params"] for m in self.messages if m["method"] == "tools/call"
                and (name is None or m["params"]["name"] == name)]

    def _filter(self, args):
        assert args["assignees"] == ["me"] and args["order_by"] == "updated"
        rows = sorted(self.tasks.values(), key=lambda t: -int(t["date_updated"]))
        if "list_ids" in args:
            rows = [t for t in rows if t["list"]["id"] in args["list_ids"]]
        page = int(args.get("page") or 0)
        chunk = rows[page * self.page_size:(page + 1) * self.page_size]
        more = (page + 1) * self.page_size < len(rows)
        listed = [{k: t[k] for k in ("id", "name", "status", "url", "date_updated", "list")} for t in chunk]
        return {"tasks": listed, "page": page, "has_more": more, "next_page": page + 1 if more else None}

    async def __call__(self, method, url, *, headers, params=None, json=None):
        assert method == "POST" and url == clickup_mcp.MCP_URL, url
        self.messages.append(json)
        if json["method"] == "initialize":
            return tier2.Response(200, {"jsonrpc": "2.0", "id": json["id"], "result": {}}, {"mcp-session-id": "s-1"})
        if json["method"] == "notifications/initialized":
            return tier2.Response(202, None)
        name, args = json["params"]["name"], json["params"]["arguments"]
        if name == "clickup_get_user":
            result = ME
        elif name == "clickup_filter_tasks":
            result = self._filter(args)
        elif name == "clickup_get_task":
            assert args["include"] == ["description"]
            result = self.tasks[args["task_id"]]
        elif name == "clickup_get_task_comments":
            rows = self.comments.get(args["task_id"], [])
            result = {"comments": rows, "count": len(rows)}
        elif name == "clickup_get_threaded_comments":
            result = {"comments": REPLIES.get(args["comment_id"], [])}
        elif name == "clickup_get_workspace_hierarchy":
            result = self.hierarchy
        else:
            raise AssertionError(name)
        return tier2.Response(200, {"jsonrpc": "2.0", "id": json["id"], "result": {
            "content": [{"type": "text", "text": jsonlib.dumps(result)}]}})


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources"):
        (memory / sub).mkdir(parents=True)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: False)
    for name in clickup_mcp.SECRET_NAMES:
        monkeypatch.delenv(name, raising=False)
    yield memory
    for name in clickup_mcp.SECRET_NAMES:
        os.environ.pop(name, None)


def _signed_in():
    secrets.set_secret(clickup_mcp.TOKEN_ENV, "access-1")
    secrets.set_secret(clickup_mcp.CLIENT_ENV, "client-placeholder")
    secrets.set_secret(clickup_mcp.EXPIRES_ENV, str(int(time.time()) + 3600))
    secrets.set_secret(clickup_mcp.HOW_ENV, clickup_mcp.HOW_APP)
    scope.write(clickup.CHANNEL_ID, scope.EVERYTHING)


def _stored(bank):
    out = {}
    for path in (bank / "episodes").glob("*.md"):
        parsed = markdown_parser.parse(path)
        out[str(parsed.frontmatter.get("source_id"))] = parsed
    return out


def _markers(body: str) -> list[str]:
    lines = [ln for ln in body.splitlines() if ln.startswith(("user:", "assistant:", "speaker:"))]
    return [ln.split(":")[0] + (":" + ln.split(":")[1] if ln.startswith("speaker:") else "") for ln in lines]


# --- the sign-in -----------------------------------------------------------------------------------------------------


def test_connect_registers_a_public_client_for_the_code_grant_only_and_asks_for_read(bank, monkeypatch):
    fake = FakeAuth()
    monkeypatch.setattr(clickup_mcp, "TRANSPORT", fake)
    url = asyncio.run(clickup.authorize_url("state-1", base_url=REDIRECT_BASE))
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert q["scope"] == "read" and q["resource"] == "https://mcp.clickup.com/mcp"
    assert q["code_challenge_method"] == "S256" and q["redirect_uri"] == REDIRECT_BASE + clickup_mcp.CALLBACK_PATH
    register = next(c for c in fake.calls if c[1] == META["registration_endpoint"])
    assert register[3]["token_endpoint_auth_method"] == "none"
    assert register[3]["grant_types"] == ["authorization_code"], "ClickUp offers no refresh grant"
    assert not clickup.is_connected()


def test_the_callback_stores_the_token_and_a_new_connection_reads_nothing_until_chosen(bank, monkeypatch):
    monkeypatch.setattr(clickup_mcp, "TRANSPORT", FakeAuth())
    asyncio.run(clickup.authorize_url("state-2", base_url=REDIRECT_BASE))
    asyncio.run(clickup.exchange_code("code-1", state="state-2", base_url=REDIRECT_BASE))
    assert clickup.is_connected() and clickup.how() == "app" and clickup.can_choose()
    assert scope.is_pending(clickup.CHANNEL_ID)
    with pytest.raises(base.ConnectorError):
        asyncio.run(clickup.exchange_code("code-1", state="state-2", base_url=REDIRECT_BASE))
    assert auth._is_oauth_callback_path("/sources/connectors/clickup-api/callback")
    assert base.signs_in(ADAPTERS["clickup-api"])
    assert clickup.FIELDS == () and clickup.credential_fields() == [] and clickup.TOKEN_HELP is None


def test_with_no_refresh_token_prepare_keeps_the_token_and_disconnect_forgets_it_without_a_request(bank, monkeypatch):
    fake = FakeAuth()
    monkeypatch.setattr(clickup_mcp, "TRANSPORT", fake)
    _signed_in()
    secrets.set_secret(clickup_mcp.EXPIRES_ENV, str(int(time.time()) + 10))
    asyncio.run(clickup.prepare())
    assert clickup.is_connected() and fake.calls == []
    asyncio.run(clickup.revoke())
    assert fake.calls == [], "ClickUp publishes no revocation endpoint; nothing is posted to a guessed one"
    clickup.forget()
    assert not clickup.is_connected() and all(not secrets.has_secret(n) for n in clickup_mcp.SECRET_NAMES)


# --- the read-only session -------------------------------------------------------------------------------------------


def test_no_write_tool_can_be_called_and_nothing_is_sent_for_one(bank):
    _signed_in()
    server = FakeMcp()
    session = clickup_mcp.Session(tier2.Client(clickup, "access-1", server))
    for name in ("clickup_create_task", "clickup_update_task", "clickup_delete_task", "clickup_create_task_comment",
                 "clickup_send_chat_message", "clickup_move_task", "clickup_execute_operator", "clickup_search"):
        with pytest.raises(clickup_mcp.WriteToolRefused):
            asyncio.run(session.call(name, {}))
    assert server.messages == []


# --- whose words -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("author, text, marker, why", [
    ({"id": 1001, "username": "Me Example"}, "plain", "assistant", "account"),
    ({"id": 2002, "username": "Ana Example"}, "plain", "speaker:ana-example", "other"),
    ({"id": 2002, "username": "Ana Example"}, "🤖 Generated with [Claude Code](https://x)", "assistant", "agent-mark"),
    ({"username": "Me Example"}, "plain", "assistant", "account"),
    ({"id": 3003, "username": "Me Example"}, "plain", "speaker:me-example", "other"),      # ids decide when both exist
    (None, "plain", "assistant", "unknown"),
    ({"username": ""}, "plain", "assistant", "unknown"),
])
def test_attribute_never_credits_the_person(author, text, marker, why):
    assert clickup.attribute(author, me=clickup.me_of(ME), text=text) == (marker, why)


def test_a_sync_keeps_each_author_apart_and_marks_nothing_as_the_persons(bank):
    _signed_in()
    server = FakeMcp()
    result = asyncio.run(clickup.sync(bank, http_fn=server))
    assert result.get("error") is None, result
    stored = _stored(bank)
    assert set(stored) == {"clickup:t1", "clickup:t2"}
    one = stored["clickup:t1"]
    assert one.frontmatter["origin"] == "clickup-api"
    # description (account), then oldest comment first, a thread's reply right after its comment
    assert _markers(one.body) == ["assistant", "assistant", "assistant", "speaker:ana-example", "speaker:ana-example"]
    assert one.body.index("Typed under the account.") < one.body.index("A colleague agrees.") \
        < one.body.index("A reply in the thread.")
    assert "speaker:ana-example: Beta needs a review." in stored["clickup:t2"].body
    assert all(c["name"] in clickup_mcp.ALLOWED_TOOLS for c in server.tool_calls())


def test_a_second_sync_writes_nothing_new_for_an_unchanged_thread(bank):
    _signed_in()
    asyncio.run(clickup.sync(bank, http_fn=FakeMcp()))
    result = asyncio.run(clickup.sync(bank, http_fn=FakeMcp()))
    assert result.get("added", 0) == 0 and result.get("updated", 0) == 0, result


def test_a_walk_longer_than_one_sync_resumes_inside_a_page_without_skipping(bank, monkeypatch):
    _signed_in()
    monkeypatch.setattr(clickup, "MAX_TASKS_PER_SYNC", 2)
    many = {f"t{n}": _task(f"t{n}", f"Task {n}", n) for n in range(1, 8)}
    for _ in range(4):
        asyncio.run(clickup.sync(bank, http_fn=FakeMcp(tasks=many, comments={}, page_size=5)))
    assert set(_stored(bank)) == {f"clickup:t{n}" for n in range(1, 8)}


def test_a_complete_walk_stops_at_its_lower_bound_next_time(bank):
    _signed_in()
    old = dict(TASKS)
    old["t9"] = _task("t9", "Quiet for a month", 30)
    asyncio.run(clickup.sync(bank, http_fn=FakeMcp(tasks=old)))
    server = FakeMcp(tasks=old)
    asyncio.run(clickup.sync(bank, http_fn=server))
    read = {c["arguments"]["task_id"] for c in server.tool_calls("clickup_get_task")}
    assert read == {"t1", "t2"}, "a task older than the re-read window is not read again"


def test_the_picker_lists_spaces_folders_and_lists_and_a_choice_narrows_by_kind(bank):
    _signed_in()
    tree = {"hierarchy": {"root": {"id": "w", "name": "Workspace", "children": [
        {"id": "s1", "name": "Alpha space", "type": "space", "children": [
            {"id": "f1", "name": "Beta folder", "type": "folder", "children": [
                {"id": "l-1", "name": "Alpha list", "type": "list", "children": []}]}]}]}},
        "has_more": False}
    server = FakeMcp(hierarchy=tree)
    out = asyncio.run(clickup.containers(tier2.Client(clickup, "access-1", server), "alpha"))
    assert [(i["id"], i["kind"]) for i in out["items"]] == [("s1", "space"), ("f1", "folder"), ("l-1", "list")]
    assert out["items"][2]["title"] == "Alpha space / Beta folder / Alpha list"
    sel = {"mode": scope.CHOSEN, "items": [{"id": "s1", "kind": "space"}, {"id": "l-1", "kind": "list"},
                                           {"id": "l-2", "kind": "list"}]}
    flts = clickup.filters_for(sel)
    assert [sorted(k for k in f if k.endswith("_ids")) for f in flts] == [["list_ids"], ["space_ids"]]
    assert flts[0]["list_ids"] == ["l-1", "l-2"] and all(f["assignees"] == ["me"] for f in flts)
