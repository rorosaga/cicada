"""G98 — a value question raised before #1256 closes the same way through the vetted apply, and undoes.

Synthetic names only; no model, no network.
"""
from __future__ import annotations

import asyncio

from api.services import inbox_tend, markdown_parser
from api.services.claims import Claim, Evidence, parse_claims, value_predicate, write_claims
from api.tests.test_inbox_tidy_trace import _Settings, _commit, memory  # noqa: F401 - the fixture

EP, DAY = "ep_2023-08-11_003", "2023-08-11"
PRED = value_predicate("shelf height")
SAID = "user: how high?\nassistant: Set it to 72 cm.\nuser: with the lamp make it 80 cm, not 1180 cm.\n"


def _seed(memory, text=SAID, *, held_kind="assistant"):
    markdown_parser.write(memory / "episodes" / f"{EP}.md", {"source": "claude-code", "processed": True}, text)
    body = markdown_parser.parse(memory / "episodes" / f"{EP}.md").body
    at = body.index("72 cm")   # the held value's first mention, in the assistant's turn
    held = Claim(id="clm_2023-08-11_72", text="Bench shelf height: 72 cm", subject="bench-example", predicate=PRED,
                 object="72 cm", object_kind="literal", valid_from=DAY, source_trust="agent_extracted",
                 origin="claude-code", source_episodes=[EP],
                 evidence=[Evidence(episode=EP, start=at, end=at + 5, kind=held_kind, hash="")])
    markdown_parser.write(memory / "entities" / "bench-example.md",
                          {"name": "Bench Example", "type": "concept", "status": "active", "version": 1},
                          write_claims("## Summary\nA bench.\n", [held]))
    options = [{"key": "a", "label": "72 cm", "claim_id": held.id, "observed_at": DAY},
               {"key": "b", "label": "80 cm", "claim_id": "clm_2023-08-11_80", "observed_at": DAY},
               {"key": "both", "label": "Both are true (different contexts)", "claim_id": None}]
    path = memory / "inbox" / "inbox-100.md"
    markdown_parser.write(path, {"kind": "conflict", "status": "pending", "created_date": DAY, "priority": 0.5,
                                 "entity_id": "bench-example", "entity_name": "Bench Example", "predicate": PRED,
                                 "source_episode": EP, "options": options, "claim_id": "clm_2023-08-11_80",
                                 "existing_claim_id": held.id}, "Context.")
    _commit(memory)
    return path


def _row(memory, path):
    fm = dict(markdown_parser.parse(path).frontmatter)
    d = inbox_tend.said_later_decision(memory, path.stem, fm)
    return d and inbox_tend.trace_row(memory, path.stem, fm, d, "", [], path.read_bytes())


def _claims(memory):
    return {c.id: c for c in parse_claims(markdown_parser.parse(memory / "entities" / "bench-example.md").body)}


def _apply(memory, row):
    return asyncio.run(inbox_tend.apply_vetted(memory, _Settings(memory), [row]))["results"][0]


def test_the_vetted_apply_closes_it_with_the_reconcilers_audit_and_undoes(memory):
    path = _seed(memory)
    assert _apply(memory, _row(memory, path))["outcome"] == "settled"
    claims = _claims(memory)
    held, kept = claims["clm_2023-08-11_72"], claims["clm_2023-08-11_80"]
    assert held.superseded_by == kept.id and held.valid_to == DAY and kept.valid_to is None
    assert (held.closed_why["rule"], held.closed_why["by"], held.closed_why["ref"]) == ("said_later", "cicada", EP)
    body = markdown_parser.parse(memory / "episodes" / f"{EP}.md").body
    assert [body[e.start:e.end] for e in kept.evidence] == ["80 cm"] and not kept.picked
    assert "confirmed by" not in markdown_parser.parse(memory / "entities" / "bench-example.md").body
    assert not path.exists()

    restored, _rec = inbox_tend.undo_committed(memory, "inbox-100")
    assert restored == "inbox-100" and path.exists()
    assert _claims(memory)["clm_2023-08-11_72"].valid_to is None and "clm_2023-08-11_80" not in _claims(memory)


def test_a_value_also_said_earlier_stays_a_question(memory):
    path = _seed(memory, "assistant: 80 cm is common.\n" + SAID)
    assert _row(memory, path) is None


def test_a_value_inside_a_longer_number_is_not_the_value(memory):
    path = _seed(memory, SAID.replace("make it 80 cm, not", "make it more, not"))
    assert _row(memory, path) is None


def test_a_later_value_in_an_assistant_turn_closes_nothing(memory):
    path = _seed(memory, "assistant: Set it to 72 cm.\nuser: and with the lamp?\nassistant: Then 80 cm.\n")
    assert _row(memory, path) is None


def test_an_agents_note_is_never_the_persons_word(memory):
    path = _seed(memory)
    page = memory / "episodes" / f"{EP}.md"
    markdown_parser.write(page, {"source": "claude-code", "evidence_kind": "agent"}, SAID)
    assert _row(memory, path) is None


def test_sleeps_own_policy_never_runs_it(memory):
    path = _seed(memory)
    decided, _why = inbox_tend.policy(memory, path, dict(markdown_parser.parse(path).frontmatter))
    assert decided is None or decided.rule != "said_later"


def test_a_row_is_refused_once_the_value_was_also_said_earlier(memory):
    path = _seed(memory)
    row = _row(memory, path)
    markdown_parser.write(memory / "episodes" / f"{EP}.md", {"source": "claude-code", "processed": True},
                          "assistant: 80 cm is common.\n" + SAID)
    assert _apply(memory, row)["outcome"] == "refused" and path.exists()


def test_a_value_said_before_the_held_one_is_written_as_history(memory):
    path = _seed(memory, "assistant: Try 80 cm.\nuser: lower\nassistant: 72 cm then.\nuser: yes, 72 cm.\n")
    assert _apply(memory, _row(memory, path))["outcome"] == "settled"
    claims = _claims(memory)
    held, old = claims["clm_2023-08-11_72"], claims["clm_2023-08-11_80"]
    assert held.valid_to is None and old.superseded_by == held.id and old.valid_to == DAY
    assert old.closed_why["rule"] == "said_later"
    body = markdown_parser.parse(memory / "episodes" / f"{EP}.md").body
    assert [body[e.start:e.end] for e in old.evidence] == ["80 cm"]
    assert [body[e.start:e.end] for e in held.evidence] == ["72 cm"]


def test_a_held_value_said_again_afterwards_stays_a_question(memory):
    path = _seed(memory, SAID + "assistant: Back to 72 cm.\n")
    assert _row(memory, path) is None


def test_a_span_the_rewritten_conversation_no_longer_holds_orders_nothing(memory):
    path = _seed(memory)
    page = memory / "entities" / "bench-example.md"
    doc = markdown_parser.parse(page)
    held = parse_claims(doc.body)[0]
    held.evidence = [Evidence(episode=EP, start=0, end=5, kind="assistant", hash="000000000000")]
    markdown_parser.write(page, doc.frontmatter, write_claims(doc.body, [held]))
    assert _row(memory, path) is None
