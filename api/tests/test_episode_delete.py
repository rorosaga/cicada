"""Ruling 97 (owner 2026-12-03): the person's Delete of a conversation, from Chats, Sleep's waiting queue and the phone.
Invented values only."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import (bank_index, chat_list, episode_delete, episode_ids, episode_staging, markdown_parser,
                          page_citations, source_spans, turn_capture)

WORDS = "Plan the alpha-project garden beds"
SID = "11111111-1111-4111-8111-111111111111"


def _git(bank: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=bank, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def bank(tmp_path) -> Path:
    b = tmp_path / "bank"
    for d in ("episodes", "entities", "inbox"):
        (b / d).mkdir(parents=True)
    _git(b, "init", "-q")
    (b / ".gitkeep").write_text("")
    _git(b, "add", "-A")
    _git(b, "commit", "-qm", "start")
    bank_index.invalidate()
    yield b
    bank_index.invalidate()


def _ep(bank: Path, eid: str, *, processed: bool, sid: str = SID, **fm) -> Path:
    body = f"user: {WORDS}\n\nassistant: Three raised beds by the path.\n"
    path = bank / "episodes" / f"{eid}.md"
    markdown_parser.write(path, {"id": eid, "timestamp": "2026-12-01T09:00:00Z", "last_turn_at": "2026-12-01T09:00:00Z",
                                 "source": "claude-code", "origin": "claude-code", "harness": "claude-code",
                                 "session_id": sid, "capture_kind": "transcript", "title": WORDS,
                                 "processed": processed, "content_hash": episode_staging.content_hash(body), **fm}, body)
    bank_index.invalidate()
    return path


def test_an_unread_conversation_loses_its_words_is_never_read_and_git_keeps_the_older_version(bank):
    path = _ep(bank, "ep_2026-12-01_001", processed=False)
    (bank / ".awake").mkdir()
    (bank / ".awake" / "ep_2026-12-01_001.json").write_text("{}")
    out = episode_delete.delete(bank, ["ep_2026-12-01_001"])
    assert out == {"deleted": 1, "read": 0, "unread": 1, "committed": True}
    parsed = markdown_parser.parse(path)
    assert parsed.body == "" and WORDS not in path.read_text()
    fm = parsed.frontmatter
    assert fm["processed"] is True and fm["processed_by"] == "deleted" and "title" not in fm
    assert fm["deleted"]["read"] is False and fm["deleted"]["by"] == "person"
    assert not (bank / ".awake" / "ep_2026-12-01_001.json").exists()
    assert WORDS in _git(bank, "show", "HEAD~1:episodes/ep_2026-12-01_001.md")   # the older version, kept in history
    assert WORDS not in _git(bank, "show", "HEAD:episodes/ep_2026-12-01_001.md")
    assert _git(bank, "status", "--porcelain").strip() == ""
    assert episode_delete.delete(bank, ["ep_2026-12-01_001"])["deleted"] == 0   # once is enough


@pytest.fixture
def half_past_midnight_in_madrid(monkeypatch):
    """23:30 UTC on the 2nd is 00:30 on the 3rd for the person: the two calendars disagree, on every run."""
    monkeypatch.setenv("TZ", "Europe/Madrid")
    time.tzset()
    monkeypatch.setattr(episode_ids, "utc_now_iso", lambda: "2026-12-02T23:30:00+00:00")
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_read_conversation_keeps_what_it_taught_and_says_it_was_deleted(bank, half_past_midnight_in_madrid):
    _ep(bank, "ep_2026-12-01_001", processed=True, processed_by="sleep")
    episode_delete.delete(bank, ["ep_2026-12-01_001"])
    fm = markdown_parser.parse(bank / "episodes" / "ep_2026-12-01_001.md").frontmatter
    assert fm["processed_by"] == "sleep" and "revised" not in fm   # never a revision that withdraws its facts
    assert fm["deleted"]["at"] == "2026-12-02T23:30:00+00:00"   # stored in UTC
    assert source_spans.deleted(fm) and source_spans.removed_at(fm) == "2026-12-03"   # said as their day (ruling 34)
    assert "its words are gone" in source_spans.removed_sentence("2026-12-03", deleted=True)
    ref = page_citations._Ref(n=1, key="k", kind="conversation", title="", origin=None, harness=None,
                              correspondent=None, conversation_id=SID, source_kind="conversation")
    ref.episodes, ref.removed, ref.deleted = ["ep_2026-12-01_001"], 1, 1
    wire = page_citations._ref_dict(ref)
    assert wire["sourceRemoved"] is True and wire["sourceDeleted"] is True
    assert "deleted by the person" in page_citations.ref_words(wire)


def test_an_unknown_or_odd_id_deletes_nothing(bank):
    assert episode_delete.delete(bank, ["ep_nope", "../x", ""])["deleted"] == 0


def test_no_history_refuses_before_a_word_changes(tmp_path):
    b = tmp_path / "bank"
    (b / "episodes").mkdir(parents=True)
    path = _ep(b, "ep_2026-12-01_001", processed=False)
    with pytest.raises(episode_delete.DeleteRefused):
        episode_delete.delete(b, ["ep_2026-12-01_001"])
    assert WORDS in path.read_text()


def test_a_session_that_goes_on_is_not_captured_into_a_deleted_conversation(bank):
    first = turn_capture.capture_turns(bank, harness="cursor", session_id="cursor-session-0001",
                                       turns=[turn_capture.Posted("user", WORDS),
                                              turn_capture.Posted("assistant", "Sure.")], turn_id="t1")
    assert first.status == "created"
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "capture")
    episode_delete.delete(bank, [first.episode_id])
    later = turn_capture.capture_turns(bank, harness="cursor", session_id="cursor-session-0001",
                                       turns=[turn_capture.Posted("user", "And the herb bed?")], turn_id="t2")
    assert later.status == "deleted"
    assert markdown_parser.parse(bank / "episodes" / f"{first.episode_id}.md").body == ""
    assert len(list((bank / "episodes").glob("*.md"))) == 1


def test_a_source_sending_it_again_never_brings_it_back(bank):
    draft = episode_staging.EpisodeDraft(title=WORDS, source_id="note-1", source="apple-notes", origin="apple-notes",
                                         body=f"{WORDS}\n", timestamp="2026-12-01T09:00:00Z")
    made = episode_staging.stage([draft], bank / "episodes")
    eid = made.episode_ids["note-1"]
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "capture")
    episode_delete.delete(bank, [eid])
    bank_index.invalidate()
    again = episode_staging.stage([draft], bank / "episodes")
    assert again.created == 0 and again.updated == 0 and again.skipped == 1
    assert markdown_parser.parse(bank / "episodes" / f"{eid}.md").body == ""


@pytest.fixture
def client(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    monkeypatch.setattr("api.routers.chats._backfill_once", lambda _m: None)
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_deleting_a_chat_deletes_every_conversation_under_it_and_its_marks(bank, client):
    _ep(bank, "ep_2026-12-01_001", processed=True)
    _ep(bank, "ep_2026-12-01_002", processed=False)
    _ep(bank, "ep_2026-12-01_003", processed=False, sid="22222222-2222-4222-8222-222222222222")
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "capture")
    assert client.post(f"/chats/{SID}", json={"title": "My garden"}).status_code == 200
    assert client.delete("/chats/nope").status_code == 404
    got = client.delete(f"/chats/{SID}")
    assert got.status_code == 200 and got.json()["deleted"] == 2 and got.json()["read"] == 1
    bank_index.invalidate()
    assert [c["id"] for c in client.get("/chats").json()["chats"]] == ["22222222-2222-4222-8222-222222222222"]
    assert "My garden" not in (bank / "_chats.yaml").read_text() if (bank / "_chats.yaml").exists() else True


def test_deleting_a_waiting_conversation_from_sleeps_queue(bank, client):
    _ep(bank, "ep_2026-12-01_001", processed=False)
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "capture")
    assert client.delete("/sleep/episodes/ep_nope").status_code == 404
    got = client.delete("/sleep/episodes/ep_2026-12-01_001")
    assert got.status_code == 200 and got.json()["unread"] == 1
    bank_index.invalidate()
    waiting = client.get("/sleep/episodes", params={"processed": "false"}).json()
    assert [w["id"] for w in waiting] == []
    # nor among the read ones, nor the whole list: a deleted conversation is no row anywhere on the Sleep page
    assert client.get("/sleep/episodes", params={"processed": "true"}).json() == []
    assert client.get("/sleep/episodes").json() == []


def test_a_phone_deletes_only_what_it_sent(tmp_path, monkeypatch):
    from _phone_key import PhoneClient
    from api.services.auth import capture_route, get_token

    memory = tmp_path / "memory"
    for d in ("episodes", "entities", "inbox"):
        (memory / d).mkdir(parents=True)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    config.get_settings.cache_clear()
    assert capture_route("DELETE", "/capture/mine/ep_2026-12-01_001")
    master = get_token()
    auth = lambda t: {"Authorization": f"Bearer {t}"}   # noqa: E731
    with PhoneClient(main.app) as client:
        def pair(name):
            made = client.post("/devices/pairing", json={}, headers=auth(master)).json()
            paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
            return paired["device"], paired["token"]

        mine, token = pair("Phone A")
        other, _ = pair("Phone B")
        _ep(memory, "ep_2026-12-01_001", processed=False, device=mine["id"], origin="phone")
        _ep(memory, "ep_2026-12-01_002", processed=False, device=other["id"], origin="phone")
        _git(memory, "init", "-q")
        _git(memory, "add", "-A")
        _git(memory, "commit", "-qm", "start")
        bank_index.invalidate()
        assert client.delete("/capture/mine/ep_2026-12-01_002", headers=auth(token)).status_code == 404
        got = client.delete("/capture/mine/ep_2026-12-01_001", headers=auth(token))
        assert got.status_code == 200 and got.json()["deleted"] == 1
        bank_index.invalidate()
        assert client.get("/capture/mine/ep_2026-12-01_001", headers=auth(token)).status_code == 404
        assert WORDS in (memory / "episodes" / "ep_2026-12-01_002.md").read_text()
    config.get_settings.cache_clear()
