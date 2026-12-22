"""G141 capture-side track (R-CS15, R-CS16): with the demo bank open, every
HTTP capture route answers 409 and writes nothing; the intake checks the bank
it writes INTO, so importing into your own memory still works; Sleep's tail on
a demo bank takes nothing in from outside. Synthetic banks only."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from _intake_fixtures import claude_conversations
from api import config, main
from api.routers.capture import refuse_capture_into_demo
from api.services import bank_registry, demo_guard, sleep_cycle

#: Every POST/PUT under /capture/ and /sources/ that the one dependency gates,
#: with a concrete path to call (R-CS15).
GATED = {
    ("POST", "/sources/save"): "/sources/save",
    ("POST", "/capture/isbn"): "/capture/isbn",                                  # G233: a scanned book
    ("POST", "/capture/source-edit"): "/capture/source-edit",                    # G244: an agent's edit of a source file
    ("POST", "/sources/apple-books/sync"): "/sources/apple-books/sync",          # G39
    ("PUT", "/sources/apple-books/settings"): "/sources/apple-books/settings",
    ("POST", "/sources/apple-books/covers"): "/sources/apple-books/covers",      # ruling 61
    ("POST", "/sources/goodreads/preview"): "/sources/goodreads/preview",        # G233
    ("POST", "/sources/goodreads/import"): "/sources/goodreads/import",
    ("POST", "/sources/goodreads/waiting/choose"): "/sources/goodreads/waiting/choose",   # ROR-128
    ("POST", "/sources/github/repos/project"): "/sources/github/repos/project",   # G230: a repository's project link
    ("POST", "/sources/github/connect"): "/sources/github/connect",               # G230: connecting by a code
    ("POST", "/sources/github/connect/poll"): "/sources/github/connect/poll",
    ("POST", "/sources/github/connect/installation"): "/sources/github/connect/installation",
    ("POST", "/sources/saved-why"): "/sources/saved-why",
    ("POST", "/sources/saved/tiles"): "/sources/saved/tiles",   # G260 S1: a walled list's tiles
    ("POST", "/sources/keep-as-page"): "/sources/keep-as-page",   # G246: a saved post kept as a page
    ("POST", "/sources/site-save"): "/sources/site-save",         # G221: a save noticed inside a site
    ("POST", "/sources/site-unsave"): "/sources/site-unsave",     # G221: taken off the list on the site
    ("POST", "/sources/site-change"): "/sources/site-change",     # G221: a click the record decides the direction of
    ("POST", "/sources/site-words"): "/sources/site-words",       # G221: a save on a page that names no post
    ("PUT", "/sources/saved-why"): "/sources/saved-why",          # G191 v3: the person's edit of one answer
    ("POST", "/sources/save-folder-reason"): "/sources/save-folder-reason",   # G221: a folder's reason
    ("PUT", "/sources/save-folder-reason"): "/sources/save-folder-reason",
    ("POST", "/sources/bookmarks/remove"): "/sources/bookmarks/remove",   # G191 v3: Remove on a bookmark's page
    ("POST", "/sources/saves/remove"): "/sources/saves/remove",           # G245: many at once
    ("POST", "/sources/saves/restore"): "/sources/saves/restore",         # G245: its Undo
    ("POST", "/sources/upload"): "/sources/upload",
    ("POST", "/sources/rss"): "/sources/rss",
    ("POST", "/sources/streams/check"): "/sources/streams/check",     # G245: a connector's sync, a list's check stamp
    ("POST", "/sources/sync-bookmarks"): "/sources/sync-bookmarks",
    # G191 live: the early look writes nothing, but asking why about a bookmark a demo bank will not capture is
    # pointless — gated like the sync it precedes.
    ("POST", "/sources/sync-bookmarks/fresh"): "/sources/sync-bookmarks/fresh",
    ("POST", "/sources/sync-safari-tabs"): "/sources/sync-safari-tabs",
    ("POST", "/sources/feeds"): "/sources/feeds",
    ("POST", "/sources/poll-feeds"): "/sources/poll-feeds",
    ("POST", "/sources/calendars"): "/sources/calendars",
    ("POST", "/sources/poll-calendars"): "/sources/poll-calendars",
    ("POST", "/sources/sync-notes"): "/sources/sync-notes",
    ("POST", "/sources/folders"): "/sources/folders",
    ("PUT", "/sources/folders/{folder_id}"): "/sources/folders/f1",
    ("POST", "/sources/folders/{folder_id}/sync"): "/sources/folders/f1/sync",
    ("POST", "/sources/calendar-local/sync"): "/sources/calendar-local/sync",
    ("POST", "/sources/tab-groups/sync"): "/sources/tab-groups/sync",
    # G71 (2026-10-16): the YouTube videos watched in Chrome — day episodes.
    ("POST", "/sources/watch-history/sync"): "/sources/watch-history/sync",
    # G32 (2026-12-09): what played in Spotify's Mac app — listening day episodes.
    ("POST", "/sources/spotify/listening/sync"): "/sources/spotify/listening/sync",
    ("POST", "/sources/contacts-local/sync"): "/sources/contacts-local/sync",
    # G154: the Contacts page's faces, outside the bank, but a demo bank takes in no address book.
    ("PUT", "/sources/contacts-local/book"): "/sources/contacts-local/book",
    # G219: Apple Reminders — the ticked lists, episodes only.
    ("POST", "/sources/reminders-local/sync"): "/sources/reminders-local/sync",
    # G155: Apple Mail — the headers pass (computes only) and the words pass; a demo bank reads no mailbox.
    ("POST", "/sources/apple-mail/screen"): "/sources/apple-mail/screen",
    ("POST", "/sources/apple-mail/sync"): "/sources/apple-mail/sync",
    # 2026-10-16: LinkedIn connections — the import writes person pages; the preview is pointless into a demo bank.
    ("POST", "/sources/linkedin-connections/preview"): "/sources/linkedin-connections/preview",
    ("POST", "/sources/linkedin-connections/import"): "/sources/linkedin-connections/import",
    # G179: the Messages conversations the person ticked — the rows, the settings, and the list (computes only, but
    # a demo bank takes no conversation in, so offering to pick one is pointless).
    ("POST", "/sources/messages/sync"): "/sources/messages/sync",
    ("PUT", "/sources/messages/settings"): "/sources/messages/settings",
    ("POST", "/sources/messages/conversations"): "/sources/messages/conversations",
    # 2026-10-16: a ticked chat's shared photo — outside the bank, but a demo bank ticks no chat.
    ("PUT", "/sources/messages/photos"): "/sources/messages/photos",
    # G179 (2026-10-28): WhatsApp's ticked chats and Telegram's (ruling 47a) — rows, ticks and the sign-in itself.
    ("POST", "/sources/whatsapp/sync"): "/sources/whatsapp/sync",
    ("PUT", "/sources/whatsapp/settings"): "/sources/whatsapp/settings",
    ("POST", "/sources/whatsapp/conversations"): "/sources/whatsapp/conversations",
    ("PUT", "/sources/telegram/settings"): "/sources/telegram/settings",
    # G251 (2026-11-30): the chats Cicada follows on the person's yes — ticks and the follow state.
    ("POST", "/sources/chat-follow/{key}/chat"): "/sources/chat-follow/whatsapp:zed/chat",
    ("POST", "/sources/chat-follow/{key}/unmatched"): "/sources/chat-follow/whatsapp:zed/unmatched",
    ("POST", "/sources/chat-follow/{key}/stop"): "/sources/chat-follow/whatsapp:zed/stop",
    ("POST", "/sources/chat-follow/{key}/earlier"): "/sources/chat-follow/whatsapp:zed/earlier",
    ("POST", "/sources/chat-follow/{key}/extend"): "/sources/chat-follow/whatsapp:zed/extend",
    ("POST", "/sources/chat-follow/{key}/live"): "/sources/chat-follow/whatsapp:zed/live",
    ("PUT", "/sources/chat-follow/allow-all"): "/sources/chat-follow/allow-all",
    ("POST", "/sources/telegram/qr"): "/sources/telegram/qr",
    ("POST", "/sources/telegram/connect"): "/sources/telegram/connect",
    ("POST", "/sources/telegram/code"): "/sources/telegram/code",
    ("POST", "/sources/telegram/password"): "/sources/telegram/password",
    # A connector id no adapter has: were the gate missing, the handler 404s
    # before any adapter could reach the network (sync_now passes allow_fetch=True).
    ("POST", "/sources/connectors/{connector_id}/sync"): "/sources/connectors/no-such-connector/sync",
    ("POST", "/capture/local-source/wispr-flow"): "/capture/local-source/wispr-flow",
    ("PUT", "/capture/local-source/wispr-flow/settings"): "/capture/local-source/wispr-flow/settings",
    # G166: "Ask an agent" can save a page (without a fetch), so it is gated like a save.
    ("POST", "/reading/asks"): "/reading/asks",
    # G212: a note a paired device sends, staged into the active bank.
    ("POST", "/capture/note"): "/capture/note",
    # G91 (ruling 38): a photo or file a paired device sends — its episode into the active bank.
    ("POST", "/capture/file"): "/capture/file",
    # G132 phase 2: an episode an old home offers back after a take-over — never into a demo bank.
    ("POST", "/capture/offered"): "/capture/offered",
    # Ruling 43: an agent's own memory notes, posted by its hook, and their switch.
    ("POST", "/capture/agent-memory"): "/capture/agent-memory",
    ("PUT", "/capture/agent-memory/settings"): "/capture/agent-memory/settings",
    # G229: the app's readers' catch-up — in memory, but no reader reads into a demo bank, so none catches up there.
    ("PUT", "/sources/catch-up"): "/sources/catch-up",
    # G166: "Add to your graph" writes a skill page into the bank.
    ("POST", "/agent-methods/skills/{skill}/page"): "/agent-methods/skills/browser-harness/page",
}
#: The rest of the prefixes, each with the reason it is not the dependency's.
HANDLED_ELSEWHERE = {
    ("POST", "/capture/pages/check"): "reads only: which kept pages changed (test_capture_detail.py)",
    ("POST", "/capture/ask"): "a phone's question: reads only, in a demo bank too (test_phone_memory.py)",
    ("POST", "/capture/find"): "a phone's search: reads only, in a demo bank too (test_phone_memory.py)",
    ("POST", "/capture/transcript"): "redirects to the real bank left last (test_demo_capture.py)",
    ("POST", "/capture/turn"): "redirects to the real bank left last, like the Stop hook (test_turn_capture.py)",
    ("POST", "/capture/session"):
        "redirects to the real bank left last, like the Stop hook (test_headless_clients.py)",
    ("POST", "/capture/telegram"): "answers 200 with a reply so Telegram never retries (test_demo_capture.py)",
    ("POST", "/capture/hook-context"):
        "reads only, from bank_registry.capture_bank — the real bank left last while the demo is open "
        "(test_hook_context_route.py)",
    ("POST", "/capture/hook-embed"):
        "reads and writes nothing: vectors from the search model this backend already holds (test_hook_server.py)",
    ("POST", "/intake/import"): "checks its TARGET bank in intake.resolve_target",
    ("POST", "/intake/sniff"): "stages nothing; a chat export's TARGET bank is checked in intake.resolve_target",
    ("PUT", "/sources/connectors/{connector_id}/credentials"):
        "stores the secret in ~/.cicada/secrets.env; only restamps the bank's sync_state.json, no content",
    ("PUT", "/sources/connectors/{connector_id}/scope"):
        "the person's choice of what a sign-in may read, in ~/.cicada/connectors; touches no bank (the sync it precedes is gated)",
    ("POST", "/sources/connectors/{connector_id}/authorize"): "returns a sign-in link, takes nothing in",
    ("POST", "/sources/connectors/{connector_id}/finish"): "a phone's end of a sign-in, as the GET callback: the "
                                                         "token goes to secrets.env, nothing into a bank",
    ("POST", "/sources/connectors/{connector_id}/client"):
        "G155: stores the downloaded Google client file in ~/.cicada/secrets.env; only restamps the bank's sync_state.json, no content",
    ("POST", "/sources/telegram/disconnect"):
        "ruling 47a: logs the Telegram session out and deletes its file outside every bank; takes nothing in",
    ("PUT", "/reading/settings"): "a machine-wide setting (~/.cicada/reading.json); writes no bank",
    ("PUT", "/sources/google-books"):
        "2026-11-08: the person's own Google Books key goes to ~/.cicada/secrets.env and a state file in $CICADA_HOME; "
        "writes no bank (test_google_books_key.py)",
    ("POST", "/sources/saved-why/suggest"):
        "G191 v7: scores the reason bank against a link with the installed search model; reads no bank, writes nothing",
    **{(method, f"/sources/traces/{path}"):
       "G218: activity traces live in $CICADA_HOME/traces, outside every bank; trace_memory.promote writes nothing "
       "into a demo bank (test_trace_routes.py)"
       for method, path in [("PUT", "settings"), ("POST", "on"), ("POST", "off"), ("POST", "pause"),
                            ("POST", "sync"), ("POST", "frames"), ("POST", "search"), ("POST", "forget"),
                            ("POST", "wipe"), ("POST", "delete")]},
    **{("POST", f"/sources/traces/{path}"):
       "G218 (2026-10-28): closes or reopens only claims whose evidence is a traces-day digest, which a demo bank "
       "never receives; trace_memory.remove/undo write nothing in a demo bank (test_trace_routes.py)"
       for path in ("remove-from-memory", "remove-from-memory/undo")},
    ("PUT", "/sources/chat-window"):
        "ruling 96: a machine-wide switch ($CICADA_HOME/chat_window_switch.json), never a bank; the window's turns "
        "arrive on /capture/turn, which refuses a demo bank (test_window_capture.py)",
    ("PUT", "/agent-methods"):
        "a machine-wide choice (~/.cicada/agent_methods.json); the skill page beside it is guarded by "
        "demo_guard inside skill_pages.ensure and reports `demo` without writing (test_agent_methods_rest.py)",
}
PREFIXES = ("/capture/", "/sources/", "/intake/", "/reading/", "/agent-methods")


def _routes() -> dict[tuple[str, str], APIRoute]:
    return {(m, r.path): r for r in main.app.routes if isinstance(r, APIRoute) for m in r.methods}


def test_every_capture_route_is_gated_or_named():
    live = {k for k in _routes() if k[0] in ("POST", "PUT") and k[1].startswith(PREFIXES)}
    assert live == set(GATED) | set(HANDLED_ELSEWHERE)


def test_the_gated_routes_carry_the_one_dependency_and_the_others_do_not():
    routes = _routes()
    for key in GATED:
        assert refuse_capture_into_demo in {d.call for d in routes[key].dependant.dependencies}, key
    for key in HANDLED_ELSEWHERE:
        assert refuse_capture_into_demo not in {d.call for d in routes[key].dependant.dependencies}, key


@pytest.fixture
def demo_open(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    slug = bank_registry.create_bank(root, "demo")
    demo = bank_registry.bank_dir(root, slug)
    demo_guard.write_manifest(demo)
    bank_registry.activate_bank(root, slug)
    monkeypatch.delenv("CICADA_MEMORY_PATH", raising=False)
    monkeypatch.setenv("CICADA_MEMORY_ROOT", str(root))
    config.get_settings.cache_clear()
    yield SimpleNamespace(client=TestClient(main.app), root=root, demo=demo)
    config.get_settings.cache_clear()


def _files(path: Path) -> set[str]:
    return {p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file() and ".git" not in p.parts}


@pytest.mark.parametrize("key", sorted(GATED))
def test_a_gated_route_answers_409_and_writes_nothing(demo_open, key):
    before = _files(demo_open.demo)
    r = demo_open.client.request(key[0], GATED[key])
    assert r.status_code == 409, (key, r.text)
    assert r.json()["detail"] == demo_guard.REFUSAL
    assert _files(demo_open.demo) == before


def test_a_real_active_bank_is_not_refused(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.delenv("CICADA_MEMORY_PATH", raising=False)
    monkeypatch.setenv("CICADA_MEMORY_ROOT", str(root))
    config.get_settings.cache_clear()
    try:
        assert TestClient(main.app).post("/sources/poll-feeds").status_code == 200
    finally:
        config.get_settings.cache_clear()


def _export() -> bytes:
    return json.dumps(claude_conversations(1)).encode()


def test_importing_into_the_open_demo_is_refused_and_writes_nothing(demo_open):
    for route in ("/intake/import", "/intake/sniff", "/conversations/upload",
                  f"/banks/{demo_open.demo.name}/import"):
        r = demo_open.client.post(route, files={"file": ("conversations.json", _export(), "application/json")})
        assert r.status_code == 409 and r.json()["detail"] == demo_guard.REFUSAL, (route, r.text)
    assert list((demo_open.demo / "episodes").glob("*.md")) == []


def test_importing_into_your_own_memory_still_works_while_the_demo_is_open(demo_open):
    r = demo_open.client.post("/intake/import", params={"bank": "default"},
                              files={"file": ("conversations.json", _export(), "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()["bank"] == "default" and r.json()["episodesStaged"] >= 1
    assert list((demo_open.root / "episodes").glob("ep_*.md"))
    assert list((demo_open.demo / "episodes").glob("*.md")) == []


# --- Sleep's tail (R-CS16) ---------------------------------------------------------

TAIL_STEPS = ("_refresh_state_safely", "_expire_claims_safely", "_poll_connectors_safely",
              "_poll_feeds_and_calendars_safely", "_backfill_links_safely", "_resolve_papers_safely",
              "_resolve_books_safely", "_replay_wispr_todos_safely", "_warm_logos_safely", "_refresh_questions_safely")


def _tail_order(monkeypatch, bank: Path) -> list[str]:
    order: list[str] = []

    def fake(name):
        async def _f(*a, **k):
            order.append(name)
        return _f

    for name in TAIL_STEPS:
        monkeypatch.setattr(sleep_cycle, name, fake(name))
    asyncio.run(sleep_cycle._run_engine_independent_tail(
        bank, SimpleNamespace(), sleep_cycle._StageOutcome(committed=True)))
    return order


def test_a_demo_banks_sleep_takes_nothing_in_from_outside(tmp_path, monkeypatch):
    demo = tmp_path / "demo"
    bank_registry.scaffold_bank(demo, git_init=False)
    demo_guard.write_manifest(demo)
    assert _tail_order(monkeypatch, demo) == ["_refresh_state_safely", "_expire_claims_safely",
                                              "_warm_logos_safely", "_refresh_questions_safely"]


def test_a_real_banks_tail_is_unchanged(tmp_path, monkeypatch):
    real = tmp_path / "real"
    bank_registry.scaffold_bank(real, git_init=False)
    assert _tail_order(monkeypatch, real) == list(TAIL_STEPS)
