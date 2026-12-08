"""G235: a value in a conversation's title never leaves through any door (owner 2026-11-04, "hold back secrets").

A capture's title is its first line, so it can be the line that holds a password. The engines never read it (ruling 60);
these tests hold that no list, search, notch, phone, MCP or CLI answer shows it either. The planted values stand in the
titles alone, never in a body, so any answer that holds one leaked a title. Made-up values only."""
from __future__ import annotations

import re
import threading

import pytest
from fastapi.routing import APIRoute

from api.services import bank_index, markdown_parser

#: episode -> (its new title, the value in it). The four kinds a list shows: a harness session, an export's
#: conversation, a note, a session's transcript, and one waiting whose title its length cut inside the value.
PLANTED = {
    "ep_2026-08-27_001": ("my wifi password is Qx7-tidal-88", "Qx7-tidal-88"),
    "ep_2026-09-14_001": ("mi contraseña del banco es Lm4-river-21", "Lm4-river-21"),
    "ep_2026-11-02_003": ("Router login: password: Pt9-stone-55", "Pt9-stone-55"),
    "ep_2026-11-05_013": ("my ssh password is Hk2-maple-73 for the lab box", "Hk2-maple-73"),
    "ep_2026-11-01_002": ("the router password is Vb4-gl…", "Vb4-gl"),
}
VALUES = tuple(v for _t, v in PLANTED.values())
#: Streams never end; the rest are swept.
_SKIP = re.compile(r"^/sync/events$|/stream")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    """The synthetic demo bank (every kind of record a list draws), with the planted titles. Its bodies never hold a
    planted value."""
    from datetime import date

    from api.services import bank_registry, demo_bank

    bank = tmp_path_factory.mktemp("titles") / "demo"
    bank_registry.scaffold_bank(bank)
    demo_bank.populate(bank, today=date(2026, 11, 5))
    for ep, (title, value) in PLANTED.items():
        path = bank / "episodes" / f"{ep}.md"
        parsed = markdown_parser.parse(path)
        assert value not in parsed.body
        markdown_parser.write(path, {**parsed.frontmatter, "title": title}, parsed.body)
    page_path = next(p for p in sorted((bank / "entities").glob("*.md"))
                     if set(PLANTED) & set(markdown_parser.parse(p).frontmatter.get("source_episodes") or []))
    parsed = markdown_parser.parse(page_path)
    cited = list(dict.fromkeys([*(parsed.frontmatter.get("source_episodes") or []), *PLANTED]))
    markdown_parser.write(page_path, {**parsed.frontmatter, "source_episodes": cited}, parsed.body)
    page = page_path.stem
    return bank, page


@pytest.fixture
def client(demo, monkeypatch):
    from fastapi.testclient import TestClient

    from api import config, main
    from api.services import search_index

    bank, page = demo
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    bank_index.invalidate()
    search_index.reset(bank)
    yield TestClient(main.app, raise_server_exceptions=False), bank, page
    bank_index.invalidate()


def _leaks(text: str) -> list[str]:
    return [v for v in VALUES if v in text]


def _fill(route: APIRoute, episode: str, page: str) -> tuple[str, dict]:
    def value(name: str) -> str:
        if "entity" in name or name in ("ref_id",):
            return page
        if name in ("n", "index", "ms"):
            return "1"
        return episode

    path = re.sub(r"{(\w+)(?::\w+)?}", lambda m: value(m.group(1)), route.path)
    query = {p.name: ("wifi" if p.name in ("q", "query", "text", "term") else value(p.name))
             for p in route.dependant.query_params if p.field_info.is_required()}
    return path, query


def _get(client, path: str, query: dict, seconds: float = 20.0):
    box: dict = {}

    def run():
        try:
            box["r"] = client.get(path, params=query)
        except Exception as exc:  # noqa: BLE001 - a route that fails says nothing about a title
            box["e"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    return box.get("r")


def test_no_get_route_answers_with_a_value_from_a_title(client):
    c, _bank, page = client
    routes = [r for r in c.app.routes if isinstance(r, APIRoute) and "GET" in r.methods and not _SKIP.search(r.path)]
    leaked: dict[str, list[str]] = {}
    channels = [s["id"] for s in c.get("/sources/overview").json()["sources"]] + [
        ch.get("id") for ch in (c.get("/sources/channels").json() or {}).get("channels", []) if isinstance(ch, dict)]
    assert channels
    for route in routes:
        for episode in (PLANTED if "{" in route.path else list(PLANTED)[:1]):
            for channel in (channels if re.search(r"{(channel_id|feed_id|source_id)}", route.path) else [None]):
                path, query = _fill(route, episode, page)
                if channel:
                    path = re.sub(r"(/sources/)[^/]+", lambda m: m.group(1) + channel, path, count=1) \
                        if route.path.startswith("/sources/{") else path.replace(episode, channel, 1)
                r = _get(c, path, query)
                if r is not None and (found := _leaks(r.text)):
                    leaked[route.path] = found
    assert leaked == {}, "\n".join(f"{k}: {v}" for k, v in sorted(leaked.items()))


@pytest.mark.parametrize("q", ["wifi password", "router", "contraseña banco", "ssh lab box", "Router login"])
@pytest.mark.parametrize("mode", ["hybrid", "prefix"])
def test_find_matches_a_conversation_by_its_title_and_shows_no_value(client, q, mode):
    c, _bank, _page = client
    r = c.get("/search", params={"q": q, "mode": mode, "kinds": "episode"})
    assert r.status_code == 200 and not _leaks(r.text), r.text[:400]


def _args(schema: dict, episode: str, page: str) -> dict:
    """Every required argument, and the ones that point at a record, filled the way a caller would."""
    out = {}
    props = schema.get("properties") or {}
    for name, spec in props.items():
        kind = spec.get("type")
        if name in ("query", "q", "topic", "text", "question"):
            out[name] = "router password wifi ssh contraseña"
        elif "entity" in name or name in ("page", "subject"):
            out[name] = page
        elif "episode" in name or name in ("source", "conversation", "id"):
            out[name] = episode
        elif name in (schema.get("required") or []):
            out[name] = (spec.get("enum") or [None])[0] or ({"integer": 5, "number": 5, "boolean": False,
                                                              "array": [], "object": {}}.get(kind, "x"))
    return out


def test_no_mcp_read_answers_with_a_value_from_a_title(client, monkeypatch):
    """The stdio door; the remote door and the CLI run the same bodies (`tool_door`, "one tool-call contract")."""
    from _stdio_server import stdio_server
    from api.remote.catalog import READ_TOOLS

    _c, bank, page = client
    server = stdio_server()
    monkeypatch.setattr(server, "get_memory_path", lambda: bank)
    monkeypatch.setattr(server, "_STATE_HINT_SENT", False)
    monkeypatch.setattr(server, "_backend_post", lambda path, payload: {"status": "resolved"})
    reads = (set(READ_TOOLS) | set(server._STDIO_READS) | {"cicada_handshake"}) - {"cicada_ask"}
    leaked: dict[str, list[str]] = {}
    for tool in sorted(reads & set(server._SCHEMAS)):
        for episode in PLANTED:
            text = server.call_tool(tool, _args(server._SCHEMAS[tool], episode, page))["content"][0]["text"]
            if found := _leaks(text):
                leaked.setdefault(tool, sorted(set(found)))
    for episode in PLANTED:                      # a conversation read by its id: the record whole, its title shown
        for args in ({"entity_id": episode}, {"entity_id": episode, "from_turn": 1, "to_turn": 5}):
            text = server.call_tool("cicada_sources", args)["content"][0]["text"]
            assert "Conversation" in text and not _leaks(text), text[:300]
    assert leaked == {}, "\n".join(f"{k}: {v}" for k, v in sorted(leaked.items()))


@pytest.fixture
def phone(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from _synthetic_bank import _bank
    from api import config
    from api.main import app
    from api.services.auth import get_token

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    config.get_settings.cache_clear()
    master = {"Authorization": f"Bearer {get_token()}"}
    with TestClient(app) as client:
        code = client.post("/devices/pairing", json={}, headers=master).json()["code"]
        token = client.post("/pair", json={"code": code, "name": "Phone"}).json()["token"]
        yield client, {"Authorization": f"Bearer {token}"}
    config.get_settings.cache_clear()


def test_the_phone_lists_its_own_capture_without_the_value_its_title_holds(phone):
    client, auth = phone
    r = client.post("/capture/note", json={"text": "About the house.", "title": "my wifi password is Zt5-pier-31",
                                           "id": "n1"}, headers=auth)
    assert r.status_code == 200, r.text
    episode = r.json()["episodeId"]
    listed = client.get("/capture/mine", headers=auth)
    detail = client.get(f"/capture/mine/{episode}", headers=auth)
    assert listed.status_code == detail.status_code == 200
    assert "Zt5-pier-31" not in listed.text + detail.text
    assert "my wifi password is •••" in listed.text and detail.json()["title"] == "my wifi password is •••"


# ---- the helper ------------------------------------------------------------------------------------------------------

from api.services import sensitive_titles as stt  # noqa: E402


@pytest.mark.parametrize("title,fm,shown", [
    ("my wifi password is Qx7-tidal-88", {}, "my wifi password is •••"),
    ("the router password is Vb4-gl…", {}, "the router password is •••…"),          # cut by the title's length
    ("the router password is Vb…", {}, "the router password is •••…"),
    ("the password is req…", {}, "the password is req…"),                      # a word the cut began ("required")
    ("my password is expi…", {}, "my password is expi…"),
    ("my card 4539 1488 03…", {}, "my card •••…"),                               # half a number: nothing checks it
    ("DB_PASSWORD=Kp92m…", {"harness": "claude-code"}, "DB_PASSWORD=•••…"),     # a session's env line
    ("my ssh password is Hk2-maple-73 and more", {"harness": "claude-code"}, "my ssh password is ••• and more"),
    ("Password reset flow…", {}, "Password reset flow…"),                            # speaks of one, holds none
    ("the password is strong and…", {}, "the password is strong and…"),
    ("Starting the rover arm", {}, "Starting the rover arm"),
    ("my card 4539 1488 0343 6467", {}, "my card •••"),
    ("my wifi password is Qx7-tidal-88", {"evidence_kind": "save"}, "my wifi password is Qx7-tidal-88"),  # a page's words
    ("my wifi password is Qx7-tidal-88", {"sensitive": {"kept": {"password": 1}}}, "my wifi password is Qx7-tidal-88"),
    ("password: Qx7-tidal-88", {}, "password: •••"),
])
def test_a_title_shows_no_value_and_nothing_else_changes(title, fm, shown):
    assert stt.title_shown(title, fm) == shown


def test_a_title_that_was_only_a_value_gets_the_stand_in_and_odd_inputs_come_back():
    assert stt.title_shown("Qx7-tidal-88", {}) == "Qx7-tidal-88"                  # nothing says it is one
    assert stt.title_shown("pw: Kp92mQzx", {}) == "pw: •••"
    assert stt.title_shown(None, {}) is None and stt.title_shown("", {}) == "" and stt.title_shown(5, {}) == 5


def test_a_recovery_phrase_in_a_title_is_dotted_out():
    from api.tests.fixtures.sensitive_corpus import _phrase

    phrase = _phrase("title")
    assert stt.title_shown(f"my seed: {phrase}", {}) == "my seed: •••"
    assert stt.title_shown(phrase, {}) == stt.STAND_IN                          # nothing else to tell it apart by


def test_list_previews_show_no_value(tmp_path, monkeypatch):
    """A list's preview line is drawn where a title is: the Sleep queue's first characters and a chat's last line."""
    from fastapi.testclient import TestClient

    from api import config, main

    memory = tmp_path / "memory"
    for d in ("episodes", "entities", "inbox"):
        (memory / d).mkdir(parents=True)
    markdown_parser.write(memory / "episodes" / "ep_2026-11-01_001.md", {
        "id": "ep_2026-11-01_001", "title": "Plans", "timestamp": "2026-11-01T10:00:00Z", "source": "chatgpt",
        "source_id": "chatgpt:abc", "processed": False},
        "user: my wifi password is Qx7-tidal-88\nassistant: Got it, your password is Qx7-tidal-88.\n")
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    bank_index.invalidate()
    c = TestClient(main.app)
    sleep, chats = c.get("/sleep/episodes"), c.get("/chats")
    assert sleep.status_code == chats.status_code == 200
    assert "Plans" in sleep.text and "ep_2026-11-01_001" in chats.text
    assert "Qx7-tidal-88" not in sleep.text + chats.text
    assert "Qx7-tidal-88" in c.get("/episodes/ep_2026-11-01_001/text").text      # opened, the record is whole
