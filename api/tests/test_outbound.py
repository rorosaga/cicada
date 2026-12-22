"""Settings → Privacy & data: each thing Cicada asks a public service for on its own has an Off, held at the gate.

Every ``off means no request`` test opens the gate's variable, turns the person's switch off, and hands the code a
transport that records what it is asked: with the switch on it is asked, with it off never. No test reaches a network.
"""
from __future__ import annotations

import asyncio
import json
import os
import types

import pytest
from fastapi.testclient import TestClient

from api.services import (
    book_lookup, calendar_registry, feed_registry, harness_questions, logo_service, media_preview, outbound,
    person_photo, skill_inventory, skill_store, telemetry, web_context, web_lookup,
)
from api.services.connectors import base

ENV = {name for names in outbound._ENV.values() for name in names} | {outbound.FEED_ENV}


@pytest.fixture
def open_env(monkeypatch):
    """A fresh install's environment: nothing set, so only the person's choice decides."""
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def client():
    from api.main import app

    return TestClient(app)


def _state(switch):
    return {s.id: s for s in outbound.states()}[switch]


# --- the store -------------------------------------------------------------------------------------------------


def test_a_fresh_install_has_everything_on_but_feeds(open_env):
    assert {s.id: s.on for s in outbound.states()} == {**dict.fromkeys(outbound.IDS, True), "feeds": False}
    assert not any(s.fixed for s in outbound.states())
    assert not outbound.path().exists(), "reading writes nothing"


def test_a_choice_is_kept_privately_and_read_fresh(open_env):
    outbound.update({"logos": False})
    assert not logo_service.fetch_allowed()
    if os.name != "nt":
        assert outbound.path().stat().st_mode & 0o777 == 0o600
    # Another process of Cicada's (the MCP server, the CLI) wrote it: the next check sees it.
    other = outbound.path().with_name("other")
    other.write_text(json.dumps({"switches": {"logos": True, "lookups": False}}))
    os.replace(other, outbound.path())
    assert logo_service.fetch_allowed() and not base.lookups_allowed()


@pytest.mark.parametrize("text", ["", "{", "[]", '{"switches": 3}', "\udcff"])
def test_a_file_that_cannot_be_read_is_every_switch_off(open_env, text):
    outbound.path().parent.mkdir(parents=True, exist_ok=True)
    outbound.path().write_bytes(text.encode("utf-8", "surrogateescape"))
    assert not any(s.on for s in outbound.states())
    outbound.update({"logos": True})
    assert [s.id for s in outbound.states() if s.on] == ["logos"], "the others stay off, never back to their default"


def test_a_value_that_is_not_a_yes_is_off(open_env):
    outbound.path().parent.mkdir(parents=True, exist_ok=True)
    outbound.path().write_text(json.dumps({"switches": {"logos": "yes", "people": 1}}))
    assert not outbound.allowed("logos") and not outbound.allowed("people")


@pytest.mark.parametrize("switch, name", [(s, n) for s, names in outbound._ENV.items() for n in names])
def test_the_environments_off_fixes_the_switch(open_env, monkeypatch, switch, name):
    monkeypatch.setenv(name, "off")
    outbound.update({switch: True})
    assert _state(switch) == outbound.State(switch, False, fixed=True)
    monkeypatch.setenv(name, "on")
    assert _state(switch).on and not _state(switch).fixed
    outbound.update({switch: False})
    assert not _state(switch).on, "a variable that says on never outranks the person's off"


def test_feeds_follow_the_installed_service_until_the_person_chooses(open_env, monkeypatch):
    outbound.update({"feeds": True})
    assert feed_registry.fetch_allowed(), "the person's own opt-in, with no background service installed"
    outbound.path().unlink()
    monkeypatch.setenv(outbound.FEED_ENV, "1")
    assert feed_registry.fetch_allowed()
    outbound.update({"feeds": False})
    assert not feed_registry.fetch_allowed()
    monkeypatch.setenv(outbound.FEED_ENV, "off")
    outbound.update({"feeds": True})
    assert _state("feeds") == outbound.State("feeds", False, fixed=True)


def test_a_profile_photo_is_off_with_photos_of_people_and_logos_stand_apart(open_env):
    outbound.update({"people": False})
    assert _state("profiles") == outbound.State("profiles", False, off_with="people")
    outbound.update({"people": True, "logos": False})
    assert _state("profiles").on and person_photo.fetch_allowed() and not logo_service.fetch_allowed()


# --- off means no request, at each gate --------------------------------------------------------------------------


class Asked(list):
    """A transport that records what it was asked and answers nothing useful."""

    def __call__(self, *args, **kwargs):
        self.append(args)
        raise RuntimeError("asked")

    async def later(self, *args, **kwargs):
        self(*args)


def _ask_twice(switch, ask, asked):
    """``ask`` reaches the transport with the switch on, and with it off reaches nothing."""
    outbound.update({switch: True})
    ask()
    assert asked, f"{switch}: the test must reach the transport while the switch is on"
    asked.clear()
    outbound.update({switch: False})
    ask()
    assert asked == [], switch


def test_lookups_off_asks_no_book_source(open_env, monkeypatch, tmp_path):
    from api.services import book_jobs, books

    asked = Asked()
    monkeypatch.setattr(books, "waiting_isbns", lambda memory_path: ["9780000000002"])
    monkeypatch.setattr(books, "title_candidates", lambda memory_path: [])

    async def resolve(isbns, *, fetch=None):
        asked.append(isbns)
        return {}

    monkeypatch.setattr(book_lookup, "resolve", resolve)

    def ask():
        try:
            asyncio.run(book_jobs.lookup_waiting(tmp_path))
        except Exception:  # noqa: BLE001 - what follows the request is not this test's
            pass

    _ask_twice("lookups", ask, asked)


def test_lookups_off_stops_every_step_sleep_starts(open_env, monkeypatch, tmp_path):
    """Page reads, the web check and light context: each stops before it picks an engine."""
    from api.services import sleep_cycle

    asked = Asked()
    monkeypatch.setattr(web_lookup, "engine_for", asked.later)
    monkeypatch.setattr(web_context, "engine_for", asked.later)
    (tmp_path / "entities").mkdir()
    outbound.update({"lookups": False})
    assert sleep_cycle._link_summarizer() is None
    settings = types.SimpleNamespace(web_check_per_run=5, web_context_per_run=5)
    assert asyncio.run(web_lookup._run_tail(tmp_path, settings, user_triggered=False)).reason == "gate"
    assert asyncio.run(web_context.run_tail(tmp_path, settings, user_triggered=False)).reason == "gate"
    assert asked == []
    outbound.update({"lookups": True})
    assert sleep_cycle._link_summarizer() is not None


@pytest.mark.parametrize("step, modules", [
    ("_site_sources_safely", [("org_sites", "run"), ("site_sources", "verify")]),
    ("_source_refresh_safely", [("source_refresh", "run_tail")]),
    ("_resolve_papers_safely", [("paper_metadata", "run_locked")]),
])
def test_lookups_off_stops_the_site_check_the_refresh_and_paper_details(open_env, monkeypatch, tmp_path, step, modules):
    """Sleep's own step is run, with only the part that asks the network replaced: off never reaches it, on does."""
    import importlib

    from api.services import paper_metadata, sleep_cycle

    (tmp_path / "entities").mkdir()
    monkeypatch.setattr(paper_metadata, "has_pending", lambda _path: True)
    asked = Asked()
    for module, name in modules:
        monkeypatch.setattr(importlib.import_module(f"api.services.{module}"), name, asked.later)
    _ask_twice("lookups", lambda: asyncio.run(getattr(sleep_cycle, step)(tmp_path)), asked)


def test_lookups_off_leaves_the_accounts_the_person_connected(open_env):
    outbound.update({"lookups": False})
    assert base.network_allowed() and not base.lookups_allowed()


def test_the_agent_off_starts_no_session(open_env, monkeypatch, tmp_path):
    asked = Asked()
    monkeypatch.setattr(harness_questions, "candidates", lambda *a, **k: ["a question"])
    monkeypatch.setattr(harness_questions, "session_engine", asked.later)
    settings = types.SimpleNamespace(harness_agent=True)
    _ask_twice("agent", lambda: asyncio.run(harness_questions.run_tail(tmp_path, settings, user_triggered=True)), asked)
    (tmp_path / ".git").mkdir()
    assert not harness_questions.start_run(tmp_path, settings, user_triggered=True)


def test_feeds_off_asks_no_feed_and_no_calendar(open_env, monkeypatch, tmp_path):
    asked = Asked()
    monkeypatch.setattr(feed_registry, "list_feeds", lambda memory_path: [{"url": "https://example.com/feed"}])
    monkeypatch.setattr(calendar_registry, "list_calendars", lambda memory_path: [{"url": "https://example.com/c.ics"}])
    monkeypatch.setattr(feed_registry, "_default_fetch", asked.later)
    monkeypatch.setattr(calendar_registry, "_default_fetch", asked.later)

    def ask():
        for poll in (feed_registry.poll_feeds, calendar_registry.poll_calendars):
            try:
                asyncio.run(poll(tmp_path))
            except Exception:  # noqa: BLE001 - the recorded refusal is the answer here
                pass

    _ask_twice("feeds", ask, asked)


def test_logos_off_asks_no_site_and_no_preview(open_env, monkeypatch):
    asked = Asked()
    monkeypatch.setattr(logo_service, "_http_get", asked.later)
    public = lambda host: ["93.184.216.34"]  # noqa: E731
    _ask_twice("logos", lambda: asyncio.run(logo_service.fetch_via_icon_service("example.com", resolver=public)), asked)
    assert not media_preview.fetch_allowed() and not media_preview.fetch_allowed(unattended=True)
    outbound.update({"logos": True, "lookups": False})
    assert media_preview.fetch_allowed() and not media_preview.fetch_allowed(unattended=True)


def _photo_of(tmp_path, sources):
    """Ask for one made-up person's photo; the hosts it reached."""
    page = tmp_path / "entities" / "bob-example.md"
    page.parent.mkdir(exist_ok=True)
    front = {"name": "Bob Example", "type": "person", "status": "active", "sources": sources}
    page.write_text(f"---\n{json.dumps(front)}\n---\n\nA made-up person.\n", encoding="utf-8")
    asked = []

    async def http(url):
        asked.append(url)
        return logo_service.FetchResult(500, b"", "text/plain")

    asyncio.run(person_photo.ensure_photo(tmp_path, "bob-example", fetcher=http))
    return asked


def test_photos_of_people_off_asks_nobody(open_env, tmp_path):
    link = [{"ref": "https://github.com/bob-example", "kind": "url", "added_by": "user"}]
    outbound.update({"people": False})
    assert _photo_of(tmp_path, link) == []
    outbound.update({"people": True})
    assert any("github.com" in url for url in _photo_of(tmp_path, link))


def test_profile_photos_off_never_reaches_the_proxy(open_env, tmp_path):
    link = [{"ref": "https://x.com/bob_example", "kind": "url", "added_by": "user"}]
    outbound.update({"profiles": False})
    assert not any("unavatar.io" in url for url in _photo_of(tmp_path, link))
    outbound.update({"profiles": True})
    assert any("unavatar.io" in url for url in _photo_of(tmp_path, link))


def test_skills_off_asks_nothing_when_the_page_opens_and_the_click_still_asks(open_env, monkeypatch, tmp_path):
    from api.services import skill_folders, skill_sources

    asked = Asked()
    monkeypatch.setattr(skill_folders, "scan", lambda base: [types.SimpleNamespace(name="example")])
    monkeypatch.setattr(skill_store, "library", lambda: {})
    monkeypatch.setattr(skill_inventory, "_source", lambda *a: {"repo": "example/skills", "ref": "main"})
    monkeypatch.setattr(skill_inventory, "checkable", lambda src: True)

    async def github(src):
        asked.append(src)
        return {"state": "current"}

    monkeypatch.setattr(skill_sources, "check_github", github)
    _ask_twice("skills", lambda: asyncio.run(skill_inventory.check_updates(base=tmp_path, auto=True)), asked)
    asyncio.run(skill_inventory.check_updates(base=tmp_path))
    assert asked, "Check for updates is the person's own ask"


def test_the_ledger_off_records_nothing(open_env):
    outbound.update({"usage": False})
    assert not telemetry.enabled()
    outbound.update({"usage": True})
    assert telemetry.enabled()


# --- the route ---------------------------------------------------------------------------------------------------


def test_the_route_reads_and_writes_what_the_gates_read(open_env, client):
    got = client.get("/settings/outbound").json()["switches"]
    assert [s["id"] for s in got] == list(outbound.IDS)
    assert got[0] == {"id": "lookups", "on": True, "fixed": False, "offWith": None}
    everything = {switch: False for switch in outbound.IDS}
    put = client.put("/settings/outbound", json={"switches": everything})
    assert put.status_code == 200 and not any(s["on"] for s in put.json()["switches"])
    assert not any(outbound.allowed(switch) for switch in outbound.IDS)
    assert client.get("/status").json()["gates"]["logoFetch"] is False


@pytest.mark.parametrize("body, code", [({"switches": {"nope": True}}, 400), ({"switches": {"logos": "no"}}, 422),
                                        ({"switches": {}}, 422)])
def test_the_route_refuses_what_is_not_a_switch(open_env, client, body, code):
    assert client.put("/settings/outbound", json=body).status_code == code
    assert not outbound.path().exists()
