"""G204: an agent restating a fact the page already holds under another id.

The fold used to reply ``action=written`` with the id the write minted, which is on the page nowhere; the retract
then answered "no claim". The reply now names the claim the page holds, says the statement was added as support, and
says whether the caller may withdraw it (it may not: the earlier writer's author, origin and first session stay).
"""
from __future__ import annotations

from pathlib import Path

from api.services import agentic_write, markdown_parser, mcp_tools
from api.services.claims import Claim, parse_claims, write_claims

EP = "ep_2026-10-01_001"
BODY = "user: we picked rustfft for the fast transform\nassistant: noted"
SLEEP_ID = "clm_alpha-project_uses_aaaaaaaa"


def _seed(memory: Path, *, quote_span: bool = True) -> Path:
    (memory / "entities").mkdir(parents=True)
    (memory / "episodes").mkdir()
    markdown_parser.write(memory / "episodes" / f"{EP}.md", {"id": EP, "processed": True}, BODY)
    page = memory / "entities" / "alpha-project.md"
    markdown_parser.write(page, {"name": "Alpha Project", "type": "project", "status": "active"}, "Prose.")
    from api.services import evidence as evidence_mod

    span = evidence_mod.verify(memory, EP, "we picked rustfft")
    sleep = Claim(id=SLEEP_ID, text="alpha-project uses rustfft", subject="alpha-project", predicate="uses",
                  object="rustfft", observer="agent", context="general", epistemic="explicit",
                  source_trust="agent_extracted", confidence=0.8, origin="claude-code", authored_by="claude-sonnet-5",
                  source_episodes=[EP], valid_from="2026-10-01", evidence=[span])
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, parsed.frontmatter, write_claims(parsed.body, [sleep]))
    return page


def _claims(page: Path) -> list[Claim]:
    return parse_claims(markdown_parser.parse(page).body)


def _restate(memory: Path, **kw) -> dict:
    return agentic_write.write_claim(memory, "alpha-project", "uses", "rustfft", observer="agent",
                                     session_id="ses_agent", authored_by="claude-code", source_episode=EP,
                                     evidence=[{"episode": EP, "quote": "we picked rustfft"}], **kw)


def test_a_restatement_names_the_claim_the_page_holds(tmp_path):
    page = _seed(tmp_path)
    result = _restate(tmp_path)
    assert result["action"] == "reinforced"
    assert result["claim_id"] == SLEEP_ID and result["mine"] is False
    assert [c.id for c in _claims(page)] == [SLEEP_ID]          # no second claim, and the minted id is nowhere


def test_the_earlier_writer_keeps_the_claim_and_gains_the_session_and_one_copy_of_the_span(tmp_path):
    page = _seed(tmp_path)
    _restate(tmp_path)
    held = _claims(page)[0]
    assert held.authored_by == "claude-sonnet-5" and held.origin == "claude-code"
    assert held.session_id is None and held.all_session_ids() == ["ses_agent"]
    assert len(held.evidence) == 1          # the same quote of the same words is one span, not a shorter twin


def test_a_second_restatement_is_still_one_claim(tmp_path):
    page = _seed(tmp_path)
    _restate(tmp_path)
    again = _restate(tmp_path)
    assert again["action"] == "reinforced" and again["claim_id"] == SLEEP_ID
    assert len(_claims(page)) == 1


def test_withdrawing_the_surviving_claim_says_it_was_restated(tmp_path):
    page = _seed(tmp_path)
    _restate(tmp_path)
    out = agentic_write.retract_claim(tmp_path, "alpha-project", SLEEP_ID, reason="wrong", author="claude-code",
                                      session_id="ses_agent")
    assert out["action"] == "not_yours" and out["restated"] is True
    assert _claims(page)[0].valid_to is None          # nothing withdrawn: it is the earlier writer's
    other = agentic_write.retract_claim(tmp_path, "alpha-project", SLEEP_ID, reason="wrong", author="claude-code",
                                        session_id="ses_other")
    assert other["action"] == "not_yours" and other["restated"] is False


def test_a_claim_the_caller_wrote_is_still_written_and_withdrawable(tmp_path):
    result = agentic_write.write_claim(tmp_path, "Alpha Project", "uses", "rustfft", observer="agent",
                                       authored_by="claude-code", session_id="ses_agent")
    assert result["action"] == "written" and result["mine"] is True
    again = agentic_write.write_claim(tmp_path, "Alpha Project", "uses", "rustfft", observer="agent",
                                      authored_by="claude-code", session_id="ses_agent")
    assert again["action"] == "written" and again["claim_id"] == result["claim_id"]
    out = agentic_write.retract_claim(tmp_path, "alpha-project", result["claim_id"], reason="wrong",
                                      author="claude-code")
    assert out["action"] == "retracted"


def test_restating_ones_own_claim_in_other_words_names_it_and_stays_withdrawable(tmp_path):
    # The id hashes the object's spelling, the slot does not (`same_object` normalises case): one fact, two ids.
    first = agentic_write.write_claim(tmp_path, "Alpha Project", "uses", "rustfft", observer="agent",
                                      authored_by="claude-code", session_id="ses_one", origin="mcp")
    second = agentic_write.write_claim(tmp_path, "Alpha Project", "uses", "RustFFT", observer="agent",
                                       authored_by="claude-code", session_id="ses_two", origin="mcp")
    assert second["action"] == "reinforced" and second["claim_id"] == first["claim_id"] and second["mine"] is True
    out = agentic_write.retract_claim(tmp_path, "alpha-project", first["claim_id"], reason="wrong",
                                      author="claude-code", session_id="ses_two")
    assert out["action"] == "retracted"


def test_the_mcp_reply_names_the_held_claim_and_what_the_caller_may_do(tmp_path):
    _seed(tmp_path)
    ctx = _ctx(tmp_path)
    text = str(mcp_tools.write_claim(ctx, "alpha-project", "uses", "rustfft", "agent", None, None, EP,
                                     evidence=[{"episode": EP, "quote": "we picked rustfft"}]))
    assert f"claim `{SLEEP_ID}`" in text and "action=reinforced" in text
    assert "your claim id was not stored" in text and "can't be withdrawn here" in text
    gone = str(mcp_tools.retract_claim(ctx, "alpha-project", SLEEP_ID, "wrong"))
    assert "your statement of it was added as support" in gone


def _ctx(memory: Path) -> mcp_tools.ToolContext:
    return mcp_tools.ToolContext(memory_path=lambda: memory, session_id="ses_agent", harness="claude-code",
                                 post=lambda path, payload: {"running": False})
