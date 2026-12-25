"""A name question is answered by a person's name, never by a company's, a product's or a place's (2026-12-21).

"What's the client's name?" was settled with the name of the company the client works for, and the client's page took it
as a title. Synthetic banks only: ``Alpha Works`` and friends are made up; no engine and no network."""
from __future__ import annotations

import pytest

from api.services import inbox_tend, name_or_thing
from api.tests.test_inbox_tend import _Settings, _commit, _entity, _episode, _fake, _item, memory, run  # noqa: F401

EP = "ep_2026-10-01_001"


@pytest.mark.parametrize("name, quote, thing", [
    ("Alphaworks", "Context: Alphaworks (Alphaworks Suite, a construction-company SaaS with daily reports) wants a module",
     True),
    ("Alphaworks", "Alphaworks, a small startup in Lisbon, asked for it", True),
    ("Alphaworks", "Alphaworks is our payments platform", True),
    ("Alphaworks", "the contract is with Alphaworks Ltd. from now on", True),
    ("Alphaworks", "he runs a company called Alphaworks", True),
    ("Alphaworks", "la empresa Alphaworks quiere un módulo nuevo", True),
    ("Alphaworks", "Alphaworks es una empresa de construcción", True),
    ("Bob Example", "Bob Example, a company director I met, called", False),
    ("Bob Example", "Bob Example (Alpha Studio) sent the invoice", False),
    ("Bob Example", "Bob Example is the company contact", False),
    ("Bob Example", "the client is Bob Example, he runs a company", False),
    ("Marta", "my sister Marta works at a startup", False),
])
def test_what_the_words_say_the_name_is(name, quote, thing):
    assert name_or_thing.said_to_be_a_thing(name, quote) is thing


def _client(memory):
    _entity(memory, "client", type="person", name="Client", status="active", unnamed=True, source_episodes=[EP])
    _item(memory, "inbox-001", kind="clarification", asks="name", entity_id="client", entity_name="Client",
          title="What's Client's name?", question="What's Client's name?", suggested_classification="person")


def _tend(memory, line, answer):
    ep = _episode(memory, "ep_2026-10-05_001", f"user: {line}\nassistant: Noted.")
    _commit(memory)
    calls: list = []
    fn = _fake({"answered": True, "answer": answer, "quote": line, "same": True, "states": True}, calls)
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=False, llm_fn=fn))
    return report, calls


def test_a_company_never_becomes_a_persons_name(memory):
    _client(memory)
    report, _ = _tend(memory, "The client Alphaworks, a construction company, wants a new module", "Alphaworks")
    assert report.settled == 0 and (memory / "inbox" / "inbox-001.md").exists(), "the question stays open"
    assert (memory / "entities" / "client.md").exists() and not (memory / "entities" / "alphaworks.md").exists()
    assert report.by_kind["clarification"] == {"conversation:names_a_thing": 1}


def test_a_name_the_record_holds_as_a_company_is_not_taken_for_a_person(memory):
    _client(memory)
    _entity(memory, "alphaworks", type="company", name="Alphaworks", status="archived")
    report, _ = _tend(memory, "The client Alphaworks wants a new module", "Alphaworks")
    assert report.settled == 0 and (memory / "inbox" / "inbox-001.md").exists()


def test_a_person_who_shares_a_things_name_is_named_when_the_words_say_it_is_their_name(memory):
    _client(memory)
    _entity(memory, "sofia", type="project", name="Sofia", status="active")
    report, calls = _tend(memory, "The client called me, her name is Sofia", "Sofia")
    assert report.settled == 1 and not (memory / "inbox" / "inbox-001.md").exists()
    assert "a company, a product, a project or a place" in calls[-1], "the second read is told what does not answer"


def test_a_vetted_answer_is_held_to_the_same_rule(memory):
    _client(memory)
    fm = {"kind": "clarification", "asks": "name", "entity_id": "client"}
    request = {"action": "answer", "answer": "Alphaworks"}
    assert not inbox_tend.answer_supported(memory, fm, request, "Alphaworks, a construction company, wants it")
    assert inbox_tend.answer_supported(memory, fm, {**request, "answer": "Bob Example"}, "The client is Bob Example")
