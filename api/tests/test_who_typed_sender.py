"""Who sent a turn another agent typed, for the Reader (`who_typed.sent_from`, G253). Synthetic banks only."""
from __future__ import annotations

from api.services import bank_index, chat_marks, provenance, who_typed
from api.tests.test_inbox_tend import memory  # noqa: F401
from api.tests.test_who_typed import BRIEF, WORKER, salt  # noqa: F401 (`salt` is autouse)
from api.tests.test_who_typed_sleep import PLAIN_BRIEF, _mark, _sender, _session

RECEIVER = "ep_2026-10-01_002"
OWN = "Thanks. I prefer Tool A for the alpha-project, please go on with it."


def _turns(memory):
    bank_index.invalidate()
    return provenance.episode_document(memory, RECEIVER).turns


def test_the_reader_is_told_who_sent_a_turn_and_never_that_the_receiver_did(memory, salt):
    _sender(memory, salt, PLAIN_BRIEF)
    _session(memory, RECEIVER, [("user", PLAIN_BRIEF), ("assistant", "Noted."), ("user", OWN)], sid=WORKER, harness="cursor")
    _mark(memory)
    assert [(t.role, t.typed_by_agent, t.sender) for t in _turns(memory)] == [
        ("assistant", True, "claude-code"), ("assistant", False, None), ("user", False, None)]


def test_a_sender_no_record_names_is_left_unsaid(memory, salt):
    _session(memory, RECEIVER, [("user", BRIEF), ("assistant", "Noted.")], sid=WORKER, harness="cursor")
    _mark(memory)
    assert [(t.typed_by_agent, t.sender) for t in _turns(memory)] == [(True, None), (False, None)]


def test_two_harnesses_that_sent_the_same_text_name_neither(memory, salt):
    _sender(memory, salt, PLAIN_BRIEF)
    other = "33333333-3333-4333-8333-333333333333"
    _session(memory, "ep_2026-10-01_003", [("user", "ask around")], sid=other, harness="codex",
             start="2026-10-01T08:00:00+00:00", sent_whole=[chat_marks.whole(PLAIN_BRIEF, salt)])
    _session(memory, RECEIVER, [("user", PLAIN_BRIEF)], sid=WORKER)
    _mark(memory)
    assert [(t.typed_by_agent, t.sender) for t in _turns(memory)] == [(True, None)]


def test_a_session_that_sent_the_text_only_later_is_not_its_sender(memory, salt):
    _session(memory, RECEIVER, [("user", PLAIN_BRIEF)], sid=WORKER, **{who_typed.KEY: [{"offset": 0}]})
    _sender(memory, salt, PLAIN_BRIEF, eid="ep_2026-10-09_001", start="2026-10-09T08:00:00+00:00")
    assert [(t.typed_by_agent, t.sender) for t in _turns(memory)] == [(True, None)]
