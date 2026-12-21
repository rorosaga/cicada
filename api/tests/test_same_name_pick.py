"""G227 follow-up (owner 2026-10-29): pick the page — a mention said as a title several pages share is asked ONE
question, one option per page plus "Another one" (owner, #546 review: "none should probably just mean another
one"); a pick merges the held mention into that page by id, "another"
keeps it apart from every one so Sleep makes a page of its own (a clean title, a distinct id).

Synthetic banks only (the `test_held_release` fixture: alex, alex-kim, alex-lee, mira-quell, plus a second "Alex",
``alex-2``); git is real; nothing reaches a network or an engine.
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from api.services import bank_index, markdown_parser, merge_rejections, same_name, same_name_pick
from api.tests.test_held_release import (  # noqa: F401 — `bank` is a fixture
    EP1, _answer, _claims, _commit, _line_claims, _page, bank,
)


def _pick_question(root, item_id: str = "inbox-002", ids=("alex", "alex-2")) -> None:
    markdown_parser.write(root / "inbox" / f"{item_id}.md", {
        "held_mention": True, "kind": "merge_suggestion", "required_input": "merge", "status": "pending",
        "priority": 0.7, "entity_id": "alex", "entity_name": "Alex", "title": "Which Alex is this?",
        "uncertainty_type": "Possible duplicate of Alex", "suggested_classification": "person — x",
        "suggested_confidence": 0.7, "created_date": "2026-10-02", "source_episode": EP1,
        "merge_target_hint": ids[0], "same_title": list(ids)}, "Could not safely decide.")


@pytest.fixture
def picked_bank(bank):
    (bank / "inbox" / "inbox-001.md").unlink()   # the fixture's own pair question is another test's
    _page(bank, "alex-2", "Alex", "person")
    _pick_question(bank)
    _commit(bank, "a second Alex and a pick question")
    same_name.invalidate()
    return bank


def _served(bank, item_id="inbox-002"):
    from api.services import inbox_service

    return next(i for i in inbox_service.load_inbox(bank) if i.id == item_id)


def test_the_question_is_served_with_one_option_per_page_and_another(picked_bank):
    item = _served(picked_bank)
    assert [o.key for o in item.options] == ["page:alex", "page:alex-2", "another"]
    assert [o.page_id for o in item.options[:2]] == ["alex", "alex-2"]
    assert all(o.page_name == "Alex" and o.qualifier for o in item.options[:2])
    assert item.options[0].qualifier != item.options[1].qualifier, "the qualifier tells them apart"
    assert item.options[0].label == f"Alex ({item.options[0].qualifier})", "the label keeps it in text for agents"
    assert item.options[2].label == "Someone else", "over people the answer is said as a person says it (ruling 83)"
    assert item.question.startswith("Were you talking about Alex (")
    assert item.spoken_question.startswith("Were you talking about Alex (")


def test_picking_a_page_merges_the_held_mention_into_that_page_by_id(picked_bank):
    _answer(picked_bank, "inbox-002", action="resolve", option_key="page:alex-2")
    assert ("alex-2", "mentors", "mira-quell") in _claims(picked_bank, "alex-2")
    assert _claims(picked_bank, "alex") == [], "never the other page that shares the name"
    assert _line_claims(picked_bank, "Alex") == []
    assert not (picked_bank / "inbox" / "inbox-002.md").exists()


def _line(bank):
    from api.services import pending_store

    return next(e for e in pending_store.load(bank) if e.name == "Alex")


@pytest.mark.parametrize("key", ["another", "none"], ids=["another", "the-first-key-still-accepted"])
def test_another_keeps_this_mention_apart_never_the_name(picked_bank, key):
    _answer(picked_bank, "inbox-002", action="resolve", option_key=key)
    line = _line(picked_bank)
    assert line.apart_pages() == {"alex", "alex-2"} and EP1 in line.apart_episodes()
    # #546 review: no name→page pair — the mention's slug is the first page's own id, and such a pair kept every later
    # mention of that page from joining it.
    assert not merge_rejections.is_rejected(picked_bank, "alex", "alex")
    assert not merge_rejections.is_rejected(picked_bank, "alex", "alex-2")
    assert _claims(picked_bank, "alex-2") == [] and _line_claims(picked_bank, "Alex"), "held for Sleep to place"


def test_after_another_a_later_mention_of_an_existing_page_still_joins_it_and_the_held_claims_stay(picked_bank):
    from api.services import entity_resolver as er
    from api.services import pending_store

    _answer(picked_bank, "inbox-002", action="resolve", option_key="another")

    class _Indexer:
        def pending_by_name(self, name):
            return next((e for e in pending_store.load(picked_bank) if e.name.lower() == name.lower()), None)

    later = er._apart_here(_Indexer(), "Alex", {"ep_2026-10-20_001"})          # a new conversation
    assert later == frozenset()
    tool = {"name": "Alex", "type": "tool"}
    tool_page = {"id": "alex", "frontmatter": {"name": "Alex", "type": "tool"}, "body": ""}
    hit = er._find_direct_candidate_match(tool, {"alex": tool_page}, {}, same_title={"alex": [tool_page]},
                                          rejected=later)
    assert hit is not None and hit["candidate"]["id"] == "alex", "a later mention still joins the page"
    reread = er._apart_here(_Indexer(), "Alex", {EP1})                        # the same conversation read again
    assert reread == frozenset({("alex", "alex"), ("alex", "alex-2")})
    assert er._find_direct_candidate_match(tool, {"alex": tool_page}, {}, same_title={"alex": [tool_page]},
                                           rejected=reread) is None
    # The later mention joining "alex" never carries the held mention's claims there.
    assert pending_store.ready(picked_bank, lambda _n, _s: "alex", decided=["alex"]) == []


def test_a_later_join_lifts_the_apart_record_for_that_page(picked_bank):
    """Every join and split stays reversible (owner): the person joining the mention to a page after all clears their
    own "apart" for that page, and its held claims land there."""
    from api.services import pending_store

    _answer(picked_bank, "inbox-002", action="resolve", option_key="another")
    assert pending_store.clear_apart(picked_bank, "Alex", "alex-2")
    assert _line(picked_bank).apart_pages() == {"alex"}
    assert not pending_store.clear_apart(picked_bank, "Alex", "alex-2"), "nothing left to lift"


def test_a_key_that_is_not_one_of_its_pages_is_refused(picked_bank):
    for key in ("page:alex-kim", "page:nowhere", "same"):
        with pytest.raises(HTTPException) as err:
            _answer(picked_bank, "inbox-002", action="resolve", option_key=key)
        assert err.value.status_code == 400
    assert (picked_bank / "inbox" / "inbox-002.md").exists(), "nothing written"


def test_the_catch_up_and_the_agent_doors_offer_the_same_keys(picked_bank):
    from api.services import catchup_chat, mcp_tools

    item = _served(picked_bank)
    assert [k["key"] for k in catchup_chat.answer_keys(item)] == ["page:alex", "page:alex-2", "another"]
    fm = markdown_parser.parse(picked_bank / "inbox" / "inbox-002.md").frontmatter
    asked, _cause, _rec = mcp_tools._agent_question(picked_bank, fm, "2026-10-29")
    assert asked["question"].startswith("Were you talking about Alex (")
    assert [o["key"] for o in asked["options"]] == ["page:alex", "page:alex-2", "another"]
    assert "page:<id>" in mcp_tools._format_inbox_blurb(fm, "")


def test_one_question_per_mention_never_one_per_pair(picked_bank):
    from api.services.clarification_manager import ClarificationManager

    bank_index.invalidate()
    again = ClarificationManager(picked_bank).create(
        entity_name="Alex", source_episode=EP1, uncertainty_type="Possible duplicate of Alex",
        suggested_classification="person — x", suggested_confidence=0.6, source_context="",
        same_title=["alex", "alex-2"], target_id="alex-2")
    assert again is None, "the open question about this mention is the same question"
    assert len(list((picked_bank / "inbox").glob("inbox-*.md"))) == 1


def test_a_re_read_of_the_answered_conversation_never_brings_back_a_page_it_is_not():
    from api.services import entity_resolver as er

    ide = {"id": "alpha", "frontmatter": {"name": "Alpha", "type": "tool"}, "body": ""}
    prog = {"id": "alpha-program", "frontmatter": {"name": "Alpha", "type": "project"}, "body": ""}
    same = {"alpha": [ide, prog]}
    rejected = frozenset({("alpha", "alpha"), ("alpha", "alpha-program")})
    tool = {"name": "Alpha", "type": "tool"}
    assert er._find_direct_candidate_match(tool, {"alpha": ide}, {}, same_title=same)["candidate"]["id"] == "alpha"
    assert er._find_direct_candidate_match(tool, {"alpha": ide}, {}, same_title=same, rejected=rejected) is None
    calls = []

    async def judge(**kwargs):
        calls.append(kwargs)
        return "unsure"

    er_judge = er._llm_judge_same_entity
    er._llm_judge_same_entity = judge
    try:
        concept = {"name": "Alpha", "type": "company", "description": "x"}
        assert asyncio.run(er._same_title_match(concept, same, {}, settings=None, rejected=rejected)) is None
        assert calls == [], "never judged, never asked again"
        one_left = frozenset({("alpha", "alpha")})
        match = asyncio.run(er._same_title_match(concept, same, {}, settings=None, rejected=one_left))
        assert match["same_title"] == ["alpha-program"]
    finally:
        er._llm_judge_same_entity = er_judge


def test_a_page_of_its_own_keeps_the_clean_title_under_a_distinct_id():
    from api.services import entity_resolver as er

    assert er._another_id("Alpha", {"alpha"}, {}) == "alpha-2"
    assert er._another_id("Alpha", {"alpha", "alpha-2"}, {"alpha-3": {}}) == "alpha-4"
    assert not hasattr(er, "_another_title")


# --------------------------------------------------------------------------- a page that has faded is never offered

def _fade(bank, *ids):
    for pid in ids:
        path = bank / "entities" / f"{pid}.md"
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, {**parsed.frontmatter, "status": "archived"}, parsed.body)
    bank_index.invalidate()
    same_name.invalidate()


def test_an_open_question_stops_offering_a_page_archived_since(picked_bank):
    _page(picked_bank, "alex-3", "Alex", "person")
    _pick_question(picked_bank, ids=("alex", "alex-2", "alex-3"))
    _fade(picked_bank, "alex-2")
    item = _served(picked_bank)
    assert [o.key for o in item.options] == ["page:alex", "page:alex-3", "another"]
    assert item.same_title == ["alex", "alex-3"]
    lookup = same_name_pick.bank_lookup(picked_bank)
    fm = markdown_parser.parse(picked_bank / "inbox" / "inbox-002.md").frontmatter
    assert same_name_pick.picked(fm, "page:alex-2", lookup) is None, "a page it does not offer cannot be picked"
    from api.services import mcp_tools

    asked, _cause, _rec = mcp_tools._agent_question(picked_bank, fm, "2026-10-29")
    assert "alex-2" not in mcp_tools._format_inbox_blurb(asked, ""), "nor is it named to an agent"
    assert "alex-2" in same_name_pick.rejected_ids(fm), "Another one still keeps the mention apart from every page"


def _ask(bank, ids, target):
    from api.services.clarification_manager import ClarificationManager

    item = ClarificationManager(bank).create(
        entity_name="Orbit", source_episode=EP1, uncertainty_type="Possible duplicate of Orbit",
        suggested_classification="project — x", suggested_confidence=0.6, source_context="", same_title=ids, target_id=target)
    return markdown_parser.parse(bank / "inbox" / f"{item}.md").frontmatter if item else None


def test_a_new_which_one_question_is_born_without_archived_pages(bank):
    for pid, kind in (("orbit", "company"), ("orbit-2", "person"), ("orbit-3", "tool")):
        _page(bank, pid, "Orbit", kind)
    _fade(bank, "orbit-2")
    fm = _ask(bank, ["orbit-2", "orbit", "orbit-3"], "orbit-2")
    assert fm["same_title"] == ["orbit", "orbit-3"] and fm["merge_target_hint"] == "orbit"
    assert fm["title"] == "Which Orbit is this?"


def test_one_live_page_left_is_a_yes_or_no_about_that_page(bank):
    _page(bank, "orbit", "Orbit", "company")
    _page(bank, "orbit-2", "Orbit", "person")
    _fade(bank, "orbit-2")
    fm = _ask(bank, ["orbit-2", "orbit"], "orbit-2")
    assert fm["same_title"] == ["orbit"] and fm["merge_target_hint"] == "orbit"
    assert fm["title"].startswith("Is this ")


def test_a_name_only_archived_pages_hold_is_asked_about_one_page_never_as_which_one(bank):
    _page(bank, "orbit", "Orbit", "company")
    _page(bank, "orbit-2", "Orbit", "tool")
    _fade(bank, "orbit", "orbit-2")
    fm = _ask(bank, ["orbit", "orbit-2"], "orbit-2")
    assert fm["same_title"] == ["orbit-2"] and fm["merge_target_hint"] == "orbit-2"
