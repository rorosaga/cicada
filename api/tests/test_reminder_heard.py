"""G272 slice d: a "remind me" said where no hook runs (a texted assistant over Messages, an AI app's window) is kept the
moment it is captured, by the same no-model rule. Held by a texted assistant (it brings it back itself), held by Cicada
for a window app (the phone alerts); the person's own lines only; a line from history files nothing; each line once.

Synthetic only: every phrasing and handle below is made up (real values redacted)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from _imessage_fixtures import ChatDB, conversation_id, payload, read_rows
from _synthetic_bank import _bank
from api import config, main
from api.models.schemas import MessagesSyncRequest
from api.routers import reminders as reminders_router
from api.services import (
    bank_index, handshake, mcp_tools, messages_source, reminder_heard, reminders, turn_capture, window_capture,
)
from api.tests import _clock

pytestmark = pytest.mark.usefixtures("pinned_clock")

TZ = "Europe/Madrid"
NOW = _clock.PINNED_NOW if _clock.PINNED_NOW.tzinfo else _clock.PINNED_NOW.replace(tzinfo=timezone.utc)
AGENT = "+15550000001"     # placeholder handles, never real numbers
HUMAN = "+15550000002"


@pytest.fixture(autouse=True)
def _tz(monkeypatch):
    monkeypatch.setattr(handshake, "local_timezone", lambda: TZ)


def _actor(kind="agent", label="Helper-bot"):
    return SimpleNamespace(kind=kind, label=label)


def _msg(key, text, *, ago=timedelta(minutes=5), from_me=True, unsent=False):
    return SimpleNamespace(key=key, ts=(NOW - ago).isoformat(), from_me=from_me, text=text, unsent=unsent)


# --- a texted assistant ----------------------------------------------------------------------------------------------


def test_a_texted_assistants_ask_is_kept_and_held_by_it(tmp_path):
    bank = _bank(tmp_path)
    paths = reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(), now=NOW, messages=[
        _msg("k1", "Can you remind me tomorrow at 9am to call the landlord?"),
        _msg("k2", "Sure, I'll remind you.", from_me=False),
    ])
    assert len(paths) == 1
    (item,) = reminders.list_items(bank)
    assert (item.via, item.holder, item.client, item.harness, item.made_by) == (
        "capture", "Helper-bot", "Helper-bot", "messages", reminders.CICADA)
    assert item.quote.startswith("Can you remind me tomorrow at 9am")
    assert reminders.parse_when(item.due).astimezone(reminders.zone(TZ)).hour == 9
    model = reminders_router._model(item, False)
    assert model.alerts is False and model.asked_in == "Helper-bot"     # it brings it back; the phone never alerts


def test_an_agents_own_words_and_a_chat_with_a_person_file_nothing(tmp_path):
    bank = _bank(tmp_path)
    said = [_msg("k1", "Remind me tomorrow at 9am to pay the bill.")]
    assert reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor("person", "Friend"),
                                        messages=said, now=NOW) == []
    assert reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(None, "Unsure"),
                                        messages=said, now=NOW) == []
    assert reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(), now=NOW, messages=[
        _msg("k2", "I'll remind you tomorrow at 9am to pay the bill.", from_me=False)]) == []
    assert reminders.list_items(bank) == []


def test_history_files_nothing_and_a_line_is_heard_once(tmp_path):
    bank = _bank(tmp_path)
    old = [_msg("k0", "remind me tomorrow at 10am to book the train", ago=timedelta(days=3))]
    assert reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(), messages=old, now=NOW) == []
    line = [_msg("k1", "remind me tomorrow at 10am to book the train")]
    assert reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(), messages=line, now=NOW)
    (item,) = reminders.list_items(bank)
    reminders.close(bank, item.id, outcome="dropped", by="user", now=NOW)
    # The next sync posts the same message again: closed or not, it was heard already.
    assert reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(), messages=line,
                                        now=NOW + timedelta(minutes=2)) == []
    assert len(reminders.list_items(bank)) == 1


def test_a_course_texted_to_an_assistant_reads_its_schedule(tmp_path):
    bank = _bank(tmp_path)
    reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(), now=NOW, messages=[
        _msg("k1", "I take a daily medicine every 8 hours for 7 days. Can you remind me every time?")])
    (item,) = reminders.list_items(bank)
    assert (item.repeat, item.every_minutes) == ("every", 480) and item.until


def test_a_held_one_leaves_the_lists_once_its_time_is_well_past(tmp_path):
    bank = _bank(tmp_path)
    reminder_heard.from_messages(bank, conversation="c" * 24, actor=_actor(), now=NOW, messages=[
        _msg("k1", "remind me in an hour to stretch")])
    (item,) = reminders.list_items(bank)
    assert [r.id for r in reminders.today(bank, now=NOW + timedelta(hours=2), tz=TZ)] == [item.id]
    later = NOW + timedelta(hours=1) + reminders.ELSEWHERE_GRACE + timedelta(minutes=1)
    assert reminders.lapsed_elsewhere(item, later)
    assert reminders.today(bank, now=later, tz=TZ) == []
    assert reminders.list_items(bank)[0].state == "open"          # a read never writes; the file stays


# --- the Messages sync route, end to end -----------------------------------------------------------------------------


@pytest.fixture
def chat(tmp_path):
    db = ChatDB(tmp_path / "chat.db")
    db.helper, db.friend = db.chat(AGENT), db.chat(HUMAN)
    for chat_id in (db.helper, db.friend):
        db.message(chat_id, NOW - timedelta(minutes=30), from_me=True,
                   text="Remind me tomorrow at 9am to send the form.")
        db.message(chat_id, NOW - timedelta(minutes=29), from_me=False, text="Will do.")
    db.db.commit()
    yield db
    db.close()


def _sync(bank, db, chat_id, name):
    messages_source.update_settings(bank, conversation={"id": conversation_id(db.chat_guid(chat_id)), "name": name,
                                                        "ticked": True, "actor": {"kind": "agent" if name == "Helper-bot"
                                                                           else "person"}})
    body = payload(db.chat_guid(chat_id), read_rows(db.path, chat_id), name=name)
    out = messages_source.ingest(bank, MessagesSyncRequest.model_validate(body).model_dump(by_alias=False),
                                 bank=bank.name)
    bank_index.invalidate()
    return out


def test_the_sync_files_the_assistants_chat_and_never_the_friends(tmp_path, chat):
    bank = _bank(tmp_path)
    out = _sync(bank, chat, chat.helper, "Helper-bot")
    assert len(out["reminder_paths"]) == 1
    assert _sync(bank, chat, chat.friend, "Friend")["reminder_paths"] == []
    assert _sync(bank, chat, chat.helper, "Helper-bot")["reminder_paths"] == []     # re-sent rows: heard once
    (item,) = reminders.list_items(bank)
    assert item.holder == "Helper-bot"


# --- an AI app's window ----------------------------------------------------------------------------------------------


@pytest.fixture
def window(tmp_path, monkeypatch):
    bank = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CICADA_CAPTURE", raising=False)
    config.get_settings.cache_clear()
    window_capture.set_enabled("claude", True)
    yield bank
    config.get_settings.cache_clear()


def _turn(speaker, text):
    return SimpleNamespace(speaker=speaker, text=text)


def test_a_window_ask_is_held_by_cicada_and_the_apps_tool_call_fills_it(window):
    bank = window
    paths = reminder_heard.from_window(bank, harness="claude-desktop", session_id="conv-1", turn_id="t1", now=NOW,
                                       turns=[_turn("user", "remind me tomorrow at 3pm to renew the parking permit"),
                                              _turn("assistant", "I'll remind you tomorrow at 3pm.")])
    assert len(paths) == 1
    (item,) = reminders.list_items(bank)
    assert (item.holder, item.via, item.harness) == (reminders.CICADA, "capture", "claude-desktop")
    assert reminders_router._model(item, False).alerts is True
    # The reply finishes: the reader posts the same turn again, heard once.
    assert reminder_heard.from_window(bank, harness="claude-desktop", session_id="conv-1", turn_id="t1", now=NOW,
                                      turns=[_turn("user", "remind me tomorrow at 3pm to renew the parking permit")]) == []
    # The same app's agent, through its connector (another conversation id), records the same words: one item.
    got = reminders.add(bank, what="renew the parking permit", due=reminders.parse_when(item.due), tz=TZ,
                        quote="remind me tomorrow at 3pm to renew the parking permit", made_by="claude-desktop",
                        via="tool", harness="claude-desktop", session="remote-xyz", now=NOW)
    assert got["action"] in ("filled", "unchanged") and len(reminders.list_items(bank)) == 1


def test_a_harness_with_its_own_hook_is_never_read_here(window):
    assert reminder_heard.from_window(window, harness="cursor", session_id="conv-1", now=NOW,
                                      turns=[_turn("user", "remind me tomorrow at 3pm to stretch")]) == []


def test_the_turn_route_files_a_window_ask(window):
    client = TestClient(main.app)
    r = client.post("/capture/turn", json={"harness": "claude-desktop", "session_id": "conv-route", "turn_id": "t9",
                                           "messages": [{"speaker": "user",
                                                         "text": "remind me tomorrow at 10am to water the plants"}]})
    assert r.status_code == 200, r.text
    (item,) = reminders.list_items(window)
    assert item.via == "capture" and item.harness == "claude-desktop"
