"""G255 (ruling 96; rulings 32, 57, 58): one chat that reaches Cicada through its window and through its app's model
relaying it, and later through an export, is ONE episode. The window wins (the person's own words, no model between);
what only the relay saw (the phone) is kept in the window's episode, marked relayed. Every conversation is synthetic."""
from __future__ import annotations

import pytest

from _synthetic_bank import _bank
from api import config
from api.services import (
    chat_list, conversation_search, episode_staging, evidence, markdown_parser, mcp_tools, relay_capture, turn_capture,
    window_capture, window_join,
)
from api.tests import _clock

pytestmark = pytest.mark.usefixtures("pinned_clock")

TODAY = _clock.PINNED_DAY.isoformat()
WINDOW_SID = "session_0123456789abcdefABCDEF01"
HANDLE = "ses_2026-11-04_abcd1234"
FIRST = "Help me plan the alpha-project launch for next week, starting with the checklist."
REPLY = "Here is a checklist for the alpha-project launch: scope, owners, dates."
SECOND = "Add a rollback step after the dates please, and name who owns it."
REPLY2 = "Added a rollback step after the dates."
THIRD = "Bob Example will own the rollback, and it ships on Friday afternoon."
REPLY3 = "Noted: Bob Example owns the rollback."


@pytest.fixture
def on(tmp_path, monkeypatch):
    bank = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CICADA_CAPTURE", raising=False)
    config.get_settings.cache_clear()
    window_capture.set_enabled("claude", True)
    yield bank
    config.get_settings.cache_clear()


def _window(memory, user, turn_id, reply=None):
    turns = [turn_capture.Posted("user", user)] + ([turn_capture.Posted("assistant", reply)] if reply else [])
    return turn_capture.capture_turns(memory, harness="claude-desktop", session_id=WINDOW_SID, turns=turns,
                                      turn_id=turn_id, bank=memory.name)


def _relay(memory, message, previous=None, *, handle=HANDLE):
    """The remote connector's door: claude.ai's (or the phone's) model relaying a turn under its handshake's handle."""
    ctx = mcp_tools.ToolContext(memory_path=lambda: memory, session_id=handle, harness="claude-web", project_dir=None,
                                client_name="claude-ai", client_version="1", skipped_inbox_ids=set(),
                                state_hint_sent=False, post=lambda p, d: {}, headers=dict, backend_url="",
                                connector_id="conn_test")
    return relay_capture.capture_turns(ctx, message, previous, app="claude", queue_index=False)


def _live(memory):
    """The episodes that hold words: what Sleep, search and Chats read."""
    out = []
    for p in sorted((memory / "episodes").glob("ep_*.md")):
        fm = markdown_parser.parse(p).frontmatter
        if (isinstance(fm.get("window"), dict) or isinstance(fm.get("relay"), dict)) and not window_join.kept_in(fm):
            out.append(p)
    return out


def _kind(path, text):
    body = markdown_parser.parse(path).body
    return evidence.verify(None, path.stem, text, text=body).kind


def _export(*turns, sid="conv-uuid-1"):
    stamp = f"{TODAY}T08:00:00+00:00"
    return episode_staging.EpisodeDraft(
        title="Launch plan", source="claude", source_id=sid, timestamp=stamp, original_date=stamp[:10],
        turns=[episode_staging.Turn(text=text, speaker=speaker, ts=stamp) for speaker, text in turns])


# ── window + relay ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_window_first_then_relay_keeps_one_episode_and_the_persons_own_words(on):
    _window(on, FIRST, "w1", REPLY)
    [path] = _live(on)
    reply = _relay(on, FIRST)
    assert reply.data["episode_id"] == path.stem and "Stop" not in str(reply)     # the model keeps calling (the phone)
    assert _live(on) == [path]
    stored = markdown_parser.parse(path)
    assert stored.body.count(FIRST) == 1 and "relayed [" not in stored.body
    assert stored.frontmatter["window"]["relays"] == [HANDLE]

    # The relay of the next turn lands a moment before the window reads it: the window's words take its place.
    _relay(on, SECOND, REPLY)
    assert "relayed [Claude]: " + SECOND in markdown_parser.parse(path).body
    assert _window(on, SECOND, "w2", REPLY2).episode_id == path.stem
    stored = markdown_parser.parse(path)
    assert stored.body.count(SECOND) == 1 and "relayed [" not in stored.body
    assert _kind(path, SECOND) == "user" and stored.body.count(REPLY) == 1
    assert _live(on) == [path]


def test_relay_first_then_window_folds_the_relay_episode_into_the_window_one(on):
    assert _relay(on, FIRST).data["status"] == "created"
    [relayed] = _live(on)
    before = markdown_parser.parse(relayed).frontmatter
    result = _window(on, FIRST, "w1", REPLY)
    [path] = _live(on)
    assert path != relayed and result.episode_id == path.stem
    stored = markdown_parser.parse(path)
    assert stored.body.count(FIRST) == 1 and _kind(path, FIRST) == "user"
    assert stored.frontmatter["window"]["relays"] == [HANDLE]
    # The relay episode is marked, never replaced or deleted: same file, same words and hash; it says where its words
    # went, and leaves every queue, so nothing reads it a second time.
    folded = markdown_parser.parse(relayed)
    assert FIRST in folded.body and folded.frontmatter["content_hash"] == before["content_hash"]
    assert folded.frontmatter["processed"] is True and folded.frontmatter["processed_by"] == "kept_in_window"
    assert folded.frontmatter["relay"]["kept_in"] == path.stem and folded.frontmatter["session_id"] == HANDLE
    assert conversation_search.excluded(folded.frontmatter) == "kept_in_window"
    # Later relayed turns of that handle go to the window's episode, never back to the folded one.
    assert _relay(on, SECOND, REPLY).data["episode_id"] == path.stem
    assert _live(on) == [path]


def test_turns_only_the_relay_saw_are_kept_in_the_window_episode_marked_relayed(on):
    """The person carries on on the phone: the window never sees those turns, the relay does."""
    _window(on, FIRST, "w1", REPLY)
    _relay(on, FIRST)
    _relay(on, THIRD, REPLY)        # said on the phone
    [path] = _live(on)
    body = markdown_parser.parse(path).body
    assert body.index("user: " + FIRST) < body.index("relayed [Claude]: " + THIRD)
    assert body.count(REPLY) == 1
    assert _kind(path, THIRD) != "user"      # a model's copy, never the person's own words


def test_a_chat_begun_on_the_phone_then_opened_on_the_mac_is_one_episode_in_order(on):
    _relay(on, FIRST)
    _relay(on, SECOND, REPLY)
    _relay(on, THIRD, REPLY2)        # typed on the Mac: relayed first, then read by the window
    _window(on, THIRD, "w3")
    [path] = _live(on)
    body = markdown_parser.parse(path).body
    assert body.index("relayed [Claude]: " + FIRST) < body.index(REPLY) < body.index("relayed [Claude]: " + SECOND) \
        < body.index(REPLY2) < body.index("user: " + THIRD)
    assert body.count(THIRD) == 1


def test_another_conversation_is_never_joined(on):
    _window(on, FIRST, "w1", REPLY)
    _relay(on, "A different conversation about the beta-project budget for the quarter.")
    assert len(_live(on)) == 2
    # A short message joins only as the other door's last turn, so a stray "yes" elsewhere stays its own.
    _relay(on, "yes", handle="ses_2026-11-04_ffff0000")
    assert len(_live(on)) == 3


# ── each door with an export ──────────────────────────────────────────────────────────────────────────────────────

def test_window_and_export_are_one_episode(on):
    _window(on, FIRST, "w1", REPLY)
    [path] = _live(on)
    result = episode_staging.stage([_export(("user", FIRST), ("assistant", REPLY))], on / "episodes")
    assert result.updated == 1 and result.created == 0 and _live(on) == [path]


def test_relay_and_export_are_one_episode(on):
    _relay(on, FIRST)
    [path] = _live(on)
    result = episode_staging.stage([_export(("user", FIRST), ("assistant", REPLY))], on / "episodes")
    assert result.updated == 1 and result.created == 0 and _live(on) == [path]
    assert _kind(path, FIRST) == "user"


def test_window_relay_and_export_are_one_episode_and_the_export_makes_the_phone_turns_the_persons(on):
    _relay(on, FIRST)
    _window(on, FIRST, "w1", REPLY)
    _relay(on, SECOND, REPLY)        # the phone
    [path] = _live(on)
    result = episode_staging.stage([_export(("user", FIRST), ("assistant", REPLY), ("user", SECOND),
                                            ("assistant", REPLY2))], on / "episodes")
    assert result.updated == 1 and result.created == 0 and _live(on) == [path]
    body = markdown_parser.parse(path).body
    assert body.count(SECOND) == 1 and "relayed [" not in body and _kind(path, SECOND) == "user"
    # After the export, a relayed turn still joins the same episode, after the imported part, marked relayed.
    _relay(on, THIRD, REPLY2)
    body = markdown_parser.parse(path).body
    assert body.rstrip().endswith("relayed [Claude]: " + THIRD) and _live(on) == [path]


def test_the_chats_list_shows_one_row(on):
    _relay(on, FIRST)
    _window(on, FIRST, "w1", REPLY)
    from api.services import bank_index

    chats = chat_list._build(bank_index.files(on, "episodes"))["chats"]
    assert WINDOW_SID in chats and HANDLE not in chats      # a chat row is keyed by its session
    assert len(_live(on)) == 1


def test_deleting_the_window_episode_takes_its_relayed_copy_as_unread(on):
    """Ruling 97: Delete is one confirm and unread is never read. The folded relay episode's words are a copy of the
    window episode's, so the person's Delete of the conversation takes both, and the copy counts as never read."""
    from api.services import episode_delete

    _relay(on, FIRST)
    [relayed] = _live(on)
    _window(on, FIRST, "w1", REPLY)
    [path] = _live(on)
    result = episode_delete.delete(on, [path.stem])
    assert result["deleted"] == 2 and result["unread"] == 2 and result["read"] == 0
    for p in (path, relayed):
        stored = markdown_parser.parse(p)
        assert stored.body == "" and episode_delete.is_deleted(stored.frontmatter)
        assert stored.frontmatter["deleted"]["read"] is False
    # Later turns of that chat on either door stay out.
    assert _relay(on, SECOND, REPLY).data["status"] == "deleted"
    assert _window(on, SECOND, "w2").status == "deleted"
