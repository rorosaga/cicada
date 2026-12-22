"""Ruling 86 (e): a fading question comes up only by meaning, rarely and last; two offers over 14+ days with no answer
park its page (archived by Sleep, undoable). Synthetic banks, invented names, no network."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from api.services import fading_offers, inbox_ask_gate, mcp_tools, question_meaning
from api.tests import test_inbox_tend as ti
from api.tests.test_inbox_tend import memory  # noqa: F401 - the shared fixture
from api.tests.test_question_meaning import _fake_embed

pytestmark = pytest.mark.usefixtures("pinned_clock")   # `RAISED` is fewer than 30 days before that day

#: Raised before the first offer, and fewer than 30 days before the pinned day (ruling 105's close waits 30).
RAISED = "2026-11-30"
DECAY = {"kind": "decay", "status": "pending", "entity_id": "tool-a", "entity_name": "Tool A"}


def test_a_fading_question_comes_up_by_meaning_alone():
    assert inbox_ask_gate.relevant(DECAY, "Tool A again") == (False, "never_asked:decay")      # never by words
    assert inbox_ask_gate.relevant(DECAY, "anything", margin=0.16) == (True, "fading")
    assert inbox_ask_gate.relevant(DECAY, "anything", margin=0.14) == (False, "not_by_meaning")


@pytest.fixture
def offers(memory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(fading_offers, "_bank_id", lambda _m: "bank-x")
    return memory


def test_two_offers_two_weeks_apart_is_unanswered(offers):
    d0 = date(2026, 12, 1)
    fading_offers.offered(offers, "inbox-001", today=d0.isoformat())
    fading_offers.offered(offers, "inbox-001", today=d0.isoformat())          # once a day
    assert fading_offers.days(offers, "inbox-001") == ["2026-12-01"]
    fading_offers.offered(offers, "inbox-001", today=(d0 + timedelta(days=13)).isoformat())
    assert not fading_offers.unanswered(offers, "inbox-001")                  # 13 days: not yet
    fading_offers.offered(offers, "inbox-001", today=(d0 + timedelta(days=14)).isoformat())
    assert fading_offers.unanswered(offers, "inbox-001")
    assert not fading_offers.unanswered(offers, "inbox-001", since="2026-12-10")   # a reused id starts over


def test_deleting_the_bank_deletes_its_offers(offers):
    fading_offers.offered(offers, "inbox-001")
    assert fading_offers._file(offers).exists()
    fading_offers.forget_bank("bank-x")
    assert not fading_offers._file(offers).exists() and fading_offers.days(offers, "inbox-001") == []


def test_nothing_is_counted_for_cicadas_own_spawns(offers, monkeypatch):
    monkeypatch.setenv("CICADA_RECALL", "off")
    fading_offers.offered(offers, "inbox-001")
    assert fading_offers.days(offers, "inbox-001") == []


def _offered_twice(memory, item_id):  # noqa: F811
    fading_offers.offered(memory, item_id, today="2026-12-01")
    fading_offers.offered(memory, item_id, today="2026-12-20")


def test_sleep_parks_an_unanswered_page_it_archives_and_closes_a_persons_with_the_page_kept(offers):
    """Ruling 86 (e) as amended by ruling 105 (1): two offers with no answer park a page of the kinds Sleep archives;
    a person's, project's, skill's or place's check closes and the page stays as it is."""
    from api.services import markdown_parser

    ti._entity(offers, "bob-example", type="person", source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    ti._entity(offers, "tool-a", type="tool", kept_on=["2026-08-01"], source_episodes=["ep_2026-05-01_001"])
    ti._item(offers, "inbox-001", kind="decay", entity_id="bob-example", entity_name="Bob Example", created_date=RAISED)
    ti._item(offers, "inbox-002", kind="decay", entity_id="tool-a", entity_name="Tool A", created_date=RAISED)
    assert ti._decide(offers, "inbox-001") == (None, "needs_person")           # not offered, not 30 days: theirs
    _offered_twice(offers, "inbox-001")
    _offered_twice(offers, "inbox-002")
    d, _ = ti._decide(offers, "inbox-001")
    assert d.rule == "fading_closed" and d.request is None
    d, _ = ti._decide(offers, "inbox-002")
    assert d.rule == "fading_closed", "a page the person kept is never archived by a rule"
    assert markdown_parser.parse(offers / "entities" / "bob-example.md").frontmatter["status"] == "decaying"


def test_parking_is_sleeps_commit_and_undoable(offers):
    from api.services import inbox_tend, markdown_parser, web_settle

    ti._entity(offers, "tool-a", type="tool", source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    ti._item(offers, "inbox-001", kind="decay", entity_id="tool-a", entity_name="Tool A", created_date=RAISED)
    ti._commit(offers)
    _offered_twice(offers, "inbox-001")
    d, _ = ti._decide(offers, "inbox-001")
    assert ti._settle(offers, d)
    assert markdown_parser.parse(offers / "entities" / "tool-a.md").frontmatter["status"] == "archived"
    assert [r["rule"] for r in web_settle.list_settled(offers)] == ["unanswered"]
    restored, paths, lines, _rec = inbox_tend.undo(offers, "inbox-001")
    assert restored == "inbox-001"
    assert markdown_parser.parse(offers / "entities" / "tool-a.md").frontmatter["status"] != "archived"


def test_ask_mode_puts_the_fading_question_last_and_counts_the_offer(offers, monkeypatch):
    from api.services import providers

    question_meaning._WORKER.submit(lambda: None).result(timeout=30)
    question_meaning.reset()
    monkeypatch.setattr(question_meaning, "_model", lambda _m: "stand-in")
    monkeypatch.setattr(providers, "warm_local_embed_fn", lambda _m: _fake_embed)
    monkeypatch.setattr(providers, "cached_embed_fn_for_model", lambda _m, *a, **k: (_fake_embed, "stand-in"))
    ti._entity(offers, "strict-rules", type="concept", status="decaying", confidence=0.3,
               summary="The strict policy rules", source_episodes=["ep_2026-05-01_001"])
    ti._item(offers, "inbox-001", kind="decay", entity_id="strict-rules", entity_name="Strict Rules")
    ti._entity(offers, "tool-b", type="tool")
    ti._item(offers, "inbox-002", kind="conflict", entity_id="tool-b", entity_name="Tool B",
             question="Which policy does Tool B follow, strict or lenient?",
             options=[{"key": "a", "label": "strict"}, {"key": "b", "label": "lenient"}])
    for n in range(3, 8):
        ti._item(offers, f"inbox-00{n}", kind="clarification", entity_id="tool-b", entity_name="Tool B",
                 question="Who made it?", options=[{"key": "a", "label": "a designer"}])
    question_meaning.warm(offers)
    question_meaning._WORKER.submit(lambda: None).result(timeout=30)
    ctx = mcp_tools.ToolContext(memory_path=lambda: offers, session_id="s", harness="unknown")
    said = str(mcp_tools.check_nudges(ctx, "Should the policy rules be strict?", mode="ask"))
    assert "`inbox-002`" in said and "`inbox-001`" in said
    assert said.index("`inbox-002`") < said.index("`inbox-001`")
    assert fading_offers.days(offers, "inbox-001") == [date.today().isoformat()]
    assert fading_offers.days(offers, "inbox-002") == []
    question_meaning._WORKER.submit(lambda: None).result(timeout=30)
    question_meaning.reset()
