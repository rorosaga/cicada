"""G118 slice 4: why Sleep decided, and which model — kept beside what it explains (``decision_why``)."""
from __future__ import annotations

from pathlib import Path

from api.services import decision_why, fact_fold, inbox_actor, markdown_parser, page_sources
from api.services.claims import Claim, Evidence, parse_claims, write_claims


def _why(text="the newer line says it moved", by="model-x"):
    return decision_why.make(text, by=by, at="2026-12-01T10:00:00Z", rule="judged_conflict")


def test_the_shape_is_one_scrubbed_line_with_who_decided():
    row = decision_why.make("  two\nlines  " + "x" * 400, by=None, at="2026-12-01T10:00:00Z", what="fold", ref="a b")
    assert row["by"] == decision_why.RULE and row["at"] == "2026-12-01" and row["what"] == "fold"
    assert "\n" not in row["why"] and len(row["why"]) <= decision_why.MAX_CHARS
    secret = decision_why.make("the key was sk-ant-api03-" + "a" * 40, by="m", at="2026-12-01")
    assert "a" * 40 not in secret["why"]
    assert decision_why.make("   ", by="m", at="2026-12-01") is None
    assert decision_why.read({"why": "x", "by": "m", "junk": 1}) == {"why": "x", "by": "m"}
    assert decision_why.read({"by": "m"}) is None and decision_why.read("text") is None


def test_a_page_keeps_its_newest_decisions_only():
    fm: dict = {}
    for i in range(decision_why.PAGE_LIMIT + 3):
        decision_why.add_to_page(fm, decision_why.make(f"why {i}", by="m", at=f"2026-11-{i + 1:02d}", what="archive"))
    decision_why.add_to_page(fm, fm[decision_why.PAGE_KEY][-1])          # the same row twice is one
    rows = fm[decision_why.PAGE_KEY]
    assert len(rows) == decision_why.PAGE_LIMIT and rows[-1]["why"] == f"why {decision_why.PAGE_LIMIT + 2}"


def test_a_claim_keeps_its_close_why_and_a_later_close_write_drops_it():
    c = Claim(id="c1", text="Tool A runs on alpha-os", valid_from="2026-05-01")
    assert "closed_why" not in c.to_dict()                                  # R7: absent unless written
    c.valid_to, c.superseded_by = "2026-12-01", "c2"
    c.closed_why = _why()
    back = Claim.from_dict(c.to_dict())
    assert back.closed_why == c.closed_why
    back.valid_to = None                                                    # a reopen: the why named THAT close
    assert back.closed_why is None
    opened = c.to_dict()
    opened["valid_to"] = opened["superseded_by"] = None                     # a hand edit reopened it
    assert Claim.from_dict(opened).closed_why is None


def test_only_sleeps_settle_stamps_and_never_the_evidence():
    c = Claim(id="c1", text="t", valid_from="2026-05-01", evidence=[Evidence(episode="ep_2026-05-01_001", kind="user")])
    c.valid_to = "2026-12-01"
    inbox_actor.stamp_close(c)                                              # the person answered: nothing to say
    assert c.closed_why is None
    token = inbox_actor.set_actor(inbox_actor.Actor(rule="judged_conflict", authors=["model-x"], why=_why()))
    try:
        inbox_actor.stamp_close(c)
        fm: dict = {}
        inbox_actor.stamp_page(fm, "merge", ref="Alpha Person")
    finally:
        inbox_actor.reset(token)
    assert c.closed_why["by"] == "model-x" and [e.kind for e in c.evidence] == ["user"]
    assert fm[decision_why.PAGE_KEY][0]["what"] == "merge" and fm[decision_why.PAGE_KEY][0]["ref"] == "Alpha Person"


def test_a_fold_keeps_a_row_only_for_a_bullet_that_left_the_page():
    change = {"entity": {"key_facts": ["Runs on beta-os since May, at the lab"]}, "learned_on": "2026-12-01"}
    decided = {"Runs on beta-os": "Runs on beta-os since May, at the lab"}      # an existing bullet, healed
    fact_fold.apply(change, decided, "small-model")
    before = "## Key Facts\n- Runs on beta-os\n- Lives in the lab\n"
    after = "## Key Facts\n- Runs on beta-os since May, at the lab\n- Lives in the lab\n"
    rows = fact_fold.page_rows(change, before, after)
    assert len(rows) == 1 and rows[0]["what"] == "fold" and rows[0]["by"] == "small-model"
    assert rows[0]["ref"] == "Runs on beta-os" and "since May" in rows[0]["why"]
    assert fact_fold.page_rows(change, before, before) == []                # the writer kept it: nothing recorded


def test_the_decay_rule_says_its_numbers():
    row = decision_why.archive_rule(last_said="2026-03-02", confidence=0.123, threshold=0.2, at="2026-12-01")
    assert row["by"] == decision_why.RULE and row["what"] == "archive"
    assert "2026-03-02" in row["why"] and "0.12" in row["why"] and "0.20" in row["why"]


def test_the_cards_overview_lists_what_sleep_decided_newest_first(tmp_path: Path):
    entities = tmp_path / "entities"
    entities.mkdir()
    closed = Claim(id="c_old", text="Tool A runs on alpha-os", valid_from="2026-05-01", valid_to="2026-12-02",
                   superseded_by="c_new", closed_why=_why())
    closed.closed_why["at"] = "2026-12-02"
    current = Claim(id="c_new", text="Tool A runs on beta-os", valid_from="2026-08-01")
    fm = {"name": "Tool A", "type": "tool",
          decision_why.PAGE_KEY: [decision_why.make("said in full by: x", by="small", at="2026-12-01", what="fold",
                                                    ref="Runs on alpha")]}
    page = entities / "tool-a.md"
    markdown_parser.write(page, fm, write_claims("## Summary\nA tool.\n", [closed, current]))
    assert parse_claims(page.read_text())[0].closed_why["by"] == "model-x"
    out = page_sources.overview(tmp_path, page)
    assert [(d.what, d.by_kind) for d in out.decisions] == [("close", "model"), ("fold", "model")]
    assert out.decisions[0].claim == "c_old" and out.decisions[0].text == "Tool A runs on alpha-os"
    wire = out.model_dump(by_alias=True)
    assert wire["decisions"][0]["byKind"] == "model"
    assert decision_why.line(decision_why.for_page(fm, [closed])[0]).startswith("- Closed “Tool A runs on alpha-os”")
