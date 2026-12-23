"""The open question under an answer in Cicada's own Ask (ruling 120, owner 2026-12-22; `ask_question`).

The backend chooses it with the check agents use; the app only draws it. Synthetic bank only, no model, no network."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import config
from api.main import app
from api.routers import ask as ask_router
from api.services import (ask_question, bank_index, catchup_queue, fading_offers, inbox_service, markdown_parser, mcp_tools,
                          question_meaning)
from api.tests.test_natural_questions import DECAY, POLICY, WHO, _ctx, bank  # noqa: F401 - the shared synthetic bank

CITED = [{"entity_id": "alpha-project", "entity_name": "Alpha Project", "file_path": "entities/alpha-project.md",
          "snippet": ""}]
SAME = "Which policy Alpha Project targets now, strict or lenient."
OTHER = "When Alpha Project started."
WENT = {"kind": "followup", "entity_id": "rover-arm-project", "entity_name": "Rover Arm Project",
        "question": "\"Bob started calibrating the gripper camera\" (last heard 3 weeks ago). How did it go?"}
TOOLS = {"kind": "merge_suggestion", "entity_id": "tern-cli", "entity_name": "Tern (CLI)",
         "question": "Are Tern (CLI) and Tern the same tool?"}


def _result(**kw):
    return {"answer": "Alpha Project targets a policy.", "confidence": 0.7, "citations": CITED, "gaps": [],
            "used_entities": ["alpha-project"], **kw}


def test_the_question_is_the_one_an_agent_would_be_given(bank):
    for asked in ("Which policy is alpha on now?", "Who helps on the Alpha Project?", "can Bob review the designs?"):
        agent = mcp_tools.check_nudges(_ctx(bank), asked, ["alpha-project"], "ask")
        got = ask_question.for_answer(bank, asked, _result())
        assert (got is None) == ("Ask nothing" in agent), asked
        if got:
            assert agent.index(f"`{got['id']}`") == agent.index("`inbox-"), "the first one it is handed"


def test_an_answer_about_something_else_has_no_question(bank):
    assert ask_question.for_answer(bank, "Who helps on the Alpha Project?", _result()) is None


@pytest.mark.parametrize("kind, predicate", [("conflict", "uses"), ("divergence", "targets-policy")])
def test_a_question_the_app_never_asks_gives_its_place_to_the_next(bank, monkeypatch, kind, predicate):
    """Two tools can both be true: such a conflict is shown and never asked, so naming it would draw nothing."""
    markdown_parser.write(bank / "inbox" / "inbox-000.md", {**POLICY, "kind": kind, "predicate": predicate}, "ctx")
    bank_index.invalidate()
    item = {i.id: i for i in inbox_service.load_inbox(bank)}["inbox-000"]
    assert not catchup_queue.askable(item)
    real = mcp_tools.questions_about

    def first(*args, **kw):
        rows = real(*args, **kw)
        assert {"inbox-000", "inbox-001"} <= {r[1] for r in rows}, "an agent's check lets both through"
        return sorted(rows, key=lambda r: r[1])

    monkeypatch.setattr(mcp_tools, "questions_about", first)
    assert ask_question.for_answer(bank, "Which policy is alpha on now?", _result())["id"] == "inbox-001"


def test_a_gap_is_read_against_the_question_as_it_is_shown(bank):
    """A stored "same as?" has a title and no question; the app shows the spoken one."""
    markdown_parser.write(bank / "inbox" / "inbox-009.md", {
        "kind": "merge_suggestion", "status": "pending", "entity_id": "tern-cli", "entity_name": "Tern (CLI)",
        "entity_mention": "Tern (CLI)", "merge_target_hint": "tern", "title": "Possible duplicate",
        "created_date": "2026-09-20"}, "ctx")
    for slug, name in (("tern", "Tern"), ("tern-cli", "Tern (CLI)")):
        markdown_parser.write(bank / "entities" / f"{slug}.md", {"name": name, "type": "tool", "status": "active"},
                              f"## Summary\n{name} is a synthetic tool.\n")
    bank_index.invalidate()
    gaps = ['No record of a "Tern (CLI)" tool or variant.', "Who first showed them Tern."]
    assert ask_question.for_answer(bank, "Is Tern (CLI) the same tool as Tern?", _result(gaps=gaps)) == {
        "id": "inbox-009", "gaps": gaps[:1]}


def test_only_the_line_that_says_the_same_goes(bank):
    got = ask_question.for_answer(bank, "Which policy is alpha on now?", _result(gaps=[SAME, OTHER]))
    assert got == {"id": "inbox-001", "gaps": [SAME]}


@pytest.mark.parametrize("fm, gap, same", [
    (POLICY, SAME, True),
    (POLICY, OTHER, False),
    (POLICY, "Which policy Beta Project targets, strict or lenient.", False),
    (POLICY, "Alpha Project's budget and who approves it.", False),
    (POLICY, "", False),
    ({**WHO, "kind": "merge_suggestion", "question": "Is Bob the same person as Bob Example?"},
     "Whether Bob and Bob Example are the same person.", True),
    ({**WHO, "kind": "merge_suggestion", "question": "Is Bob the same person as Bob Example?"},
     "Where Bob lives.", False),
    ({**WHO, "kind": "merge_suggestion", "question": "Is Bob the same person as Bob Example?"},
     "Where Bob Example lives.", False),
    (TOOLS, "The memory does not say whether \"Tern\" is a CLI tool", True),
    (TOOLS, "Who first showed them Tern.", False),
    ({**TOOLS, "entity_id": "tool-example-a-cli"}, "Nothing says whether Tern (CLI) and Tern are the same tool.", True),
    (WENT, "No record of whether the gripper camera calibration finished.", True),
    (WENT, "Who else is on the Rover Arm Project.", False),
    (WENT, "Whether the gripper can lift a tray.", False),
])
def test_a_gap_says_the_same_only_about_the_same_fact(fm, gap, same):
    assert ask_question.says_the_same(fm, fm["question"], gap) is same


def test_a_question_this_conversation_showed_is_not_shown_again(bank):
    assert ask_question.for_answer(bank, "Which policy is alpha on now?", _result(), skip=["inbox-001"]) is None


def test_no_question_when_nothing_was_answered_and_a_fault_never_costs_the_answer(bank, monkeypatch):
    asked = "Which policy is alpha on now?"
    assert ask_question.for_answer(bank, asked, _result(failure="timeout")) is None
    assert ask_question.for_answer(bank, "  ", _result()) is None

    def boom(*_a, **_k):
        raise RuntimeError("no")

    monkeypatch.setattr(mcp_tools, "questions_about", boom)
    assert ask_question.for_answer(bank, asked, _result()) is None


def test_a_fading_question_shown_here_never_counts_toward_parking_its_page(bank, monkeypatch):
    """Ask is not captured, so an offer counted here would archive a page because the person asked about it."""
    offered = []
    monkeypatch.setattr(fading_offers, "offered", lambda *a: offered.append(a))
    monkeypatch.setattr(question_meaning, "margins", lambda *_a, **_k: {"inbox-003": 0.3})
    got = ask_question.for_answer(bank, "is Alpha Project still on?", _result())
    assert got and got["id"] == "inbox-003" and offered == []


def test_the_route_answers_it_only_when_asked_to(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    monkeypatch.setattr(ask_router.ask_loop, "ask", lambda *_a, **_k: _result(gaps=[SAME, OTHER]))
    body = {"query": "Which policy is alpha on now?"}
    try:
        with TestClient(app) as client:
            plain = client.post("/ask", json=body).json()
            shown = client.post("/ask", json={**body, "withQuestion": True}).json()
            again = client.post("/ask", json={**body, "withQuestion": True, "skipQuestions": ["inbox-001"]}).json()
    finally:
        config.get_settings.cache_clear()
    assert plain["question"] is None and again["question"] is None
    assert shown["question"] == {"id": "inbox-001", "gaps": [SAME]}
    assert shown["gaps"] == plain["gaps"] == [SAME, OTHER], "the answer itself is the same either way"
    bank_index.invalidate()
