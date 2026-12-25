"""G98 (2026-12-25): a question opened in the app, or carried into a conversation, leaves its id and the day."""
from __future__ import annotations

import os
import stat

import pytest

from api import main
from api.services import fading_offers, mcp_tools, question_seen as qs
from api.tests import test_inbox_tend as ti
from api.tests.test_inbox_tend import memory  # noqa: F401 - the shared fixture


@pytest.fixture
def counted(memory, monkeypatch, tmp_path):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(fading_offers, "_bank_id", lambda _m: "bank-x")
    return memory


def test_a_day_is_noted_once_opened_and_carried_apart_and_goes_with_its_bank(counted):
    qs.note(counted, ["inbox-001", "inbox-002"], qs.CARRIED, today="2026-12-01")
    qs.note(counted, ["inbox-001"], qs.OPENED, today="2026-12-02")
    qs.note(counted, ["inbox-001"], qs.OPENED, today="2026-12-02")
    qs.note(counted, ["../x", None, "a name"], qs.OPENED, today="2026-12-02")
    assert qs.days(counted, "inbox-001") == {"opened": ["2026-12-02"], "carried": ["2026-12-01"]}
    path = fading_offers.file_in(qs.AREA, counted)
    assert set(qs._read(path)) == {"inbox-001", "inbox-002"}
    if os.name != "nt":   # Windows keeps no such mode bits
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert fading_offers.days(counted, "inbox-001") == [], "never an offer: a fading page is not parked by it"
    qs.forget_bank("bank-x")
    assert not path.exists() and qs.days(counted, "inbox-001") == {"opened": [], "carried": []}


def test_nothing_is_counted_for_cicadas_own_spawns(counted, monkeypatch):
    monkeypatch.setenv("CICADA_CAPTURE", "off")
    qs.note(counted, ["inbox-001"], qs.OPENED)
    monkeypatch.delenv("CICADA_CAPTURE")
    assert qs.days(counted, "inbox-001")["opened"] == []


def test_the_app_says_a_card_was_opened(counted, monkeypatch):
    from fastapi.testclient import TestClient

    from api.config import get_settings
    from api.services import auth

    ti._item(counted, "inbox-001", kind="clarification", entity_id="alpha-project", title="Who is Bob Example?")
    monkeypatch.setitem(main.app.dependency_overrides, get_settings, lambda: ti._Settings(counted))
    client = TestClient(main.app, headers={"Authorization": f"Bearer {auth.get_token()}"})
    assert client.post("/inbox/inbox-001/opened").status_code == 204
    assert client.post("/inbox/inbox-999/opened").status_code == 204, "a question gone meanwhile is no error"
    assert len(qs.days(counted, "inbox-001")["opened"]) == 1 and qs.days(counted, "inbox-999")["opened"] == []


def test_a_question_handed_to_an_agent_is_noted_as_carried(counted, monkeypatch):
    row = (1.0, "inbox-001", {"kind": "conflict", "title": "Which day?"}, None, None, "")
    monkeypatch.setattr(mcp_tools, "questions_about", lambda *a, **k: [row])
    seen = []
    monkeypatch.setattr(qs, "note", lambda _m, ids, how, **_k: seen.append((list(ids), how)))
    from api.services import nudge_card

    monkeypatch.setattr(nudge_card, "build", lambda *a, **k: None)
    monkeypatch.setattr(nudge_card, "lines", lambda *a, **k: ["Which day?"])

    class Ctx:
        is_remote = raw_excerpts = False
        skipped_inbox_ids = frozenset()
        memory_path = staticmethod(lambda: counted)

    mcp_tools.ask_nudges(Ctx(), topic="the launch day", entity_ids=[])
    assert seen == [(["inbox-001"], "carried")]


def test_the_note_of_a_prompt_says_which_question_it_carried(tmp_path, monkeypatch):
    """Through the route the hook calls: only a note that went out counts, and only the question it held."""
    from fastapi.testclient import TestClient

    from api.routers import capture
    from api.services import bank_registry, hook_recall

    seen = []
    monkeypatch.setattr(qs, "note", lambda _m, ids, how, **_k: seen.append((list(ids), how)))
    monkeypatch.setattr(bank_registry, "bank_dir", lambda *_a: tmp_path)
    sent = {"text": "From Cicada"}

    async def held(note, *_a, **_k):
        return sent["text"] and note

    monkeypatch.setattr(capture, "_held_note", held)
    answer = hook_recall.Injection.none("injected")
    import dataclasses

    answer = dataclasses.replace(answer, text="From Cicada: a question", inbox_id="inbox-001")
    monkeypatch.setattr(hook_recall, "respond", lambda *_a, **_k: (answer, "main"))
    client = TestClient(main.app)
    body = {"event": "user_prompt_submit", "harness": "claude-code", "session_id": "s-1", "cwd": None,
            "prompt": "Is the beta still on?", "model": None}
    assert client.post("/capture/hook-context", json=body).status_code == 200
    assert seen == [(["inbox-001"], "carried")]
    sent["text"] = ""   # dropped: nobody could check it in time
    client.post("/capture/hook-context", json=body)
    assert len(seen) == 1
