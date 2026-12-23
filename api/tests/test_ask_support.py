"""The words under an answer support that answer (owner 2026-12-21, ruling 116, G136).

"When is it due?", answered "2 January 2027", must never show "assembled by 2026-11-09" because it was the page's nearest
claim. The model is injected; names are made up."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from api.models.schemas import AskCitation
from api.services import ask_loop, ask_service, ask_support, evidence, markdown_parser
from api.services.claims import Claim, Evidence, write_claims

EP = "ep_2026-10-19_001"
ARM = "we want the arm assembled by 2026-11-09"
DUE = "the whole thing is due 2027-01-02"
TRAY = "the trays are 30 cm wide"
BODY = f"user: {ARM}\nuser: {DUE}\nuser: {TRAY}\nuser: anyway, lunch was good"


def _claim(cid: str, text: str, obj: str, quote: str, page: str = "alpha-project") -> Claim:
    s = BODY.index(quote)
    ev = Evidence(episode=EP, start=s, end=s + len(quote), kind="user", hash=evidence.body_hash(BODY))
    return Claim(id=cid, text=text, subject=page, predicate="states", object=obj, source_episodes=[EP], evidence=[ev])


@pytest.fixture
def bank(tmp_path: Path) -> Path:
    (tmp_path / "episodes").mkdir()
    (tmp_path / "entities").mkdir()
    markdown_parser.write(tmp_path / "episodes" / f"{EP}.md", {"id": EP}, BODY)
    claims = [_claim("clm_arm", "Arm assembled due 2026-11-09", "2026-11-09", ARM),
              _claim("clm_due", "Alpha Project due 2027-01-02", "2027-01-02", DUE),
              _claim("clm_tray", "Alpha Project uses 30 cm trays", "30 cm trays", TRAY),
              _claim("clm_far", "Alpha Project partner is Umbrella Example", "Umbrella Example", "lunch was good")]
    markdown_parser.write(tmp_path / "entities" / "alpha-project.md",
                          {"name": "Alpha Project", "type": "project", "source_episodes": [EP]},
                          write_claims("# Alpha Project\nA project.", claims))
    return tmp_path


def _quotes(bank: Path, answer: str, nearest: str = "clm_arm") -> list[str]:
    hit = {"score": 0.9, "text": "", "metadata": {"entity_id": "alpha-project", "entity_name": "Alpha Project",
                                                  "claim_id": nearest}}
    result = ask_service.answer_query(
        bank, "when is it due?", retrieve_fn=lambda q, k: [hit], search_fn=lambda *a, **k: None,
        llm_fn=lambda p: json.dumps({"answer": answer, "confidence": 0.9, "used_entities": ["alpha-project"], "gaps": []}))
    [c] = result["citations"]
    assert [e.start for e in AskCitation(**c).support] == [s["start"] for s in c["support"]]
    return [BODY[s["start"]:s["end"]] for s in c["support"]]


def test_the_quote_is_the_one_the_answer_states_not_the_nearest_to_the_question(bank):
    assert _quotes(bank, "Alpha Project is due on 2 January 2027.") == [DUE]
    assert _quotes(bank, "It is due on January 2nd.") == [DUE], "the only page: the sentence need not name it"


def test_each_fact_brings_its_own_words(bank):
    assert _quotes(bank, "It is due on 2 January 2027. The trays are 30 cm.") == [DUE, TRAY]


def test_an_answer_no_quote_supports_shows_none(bank):
    assert _quotes(bank, "Nobody has said when it starts.") == []
    assert _quotes(bank, "Alpha Project is due on 5 March 2027.") == [], "another day is not this day"


def test_a_claim_the_answer_states_whose_words_do_not_say_it_is_not_quoted(bank):
    assert _quotes(bank, "Its partner is Umbrella Example.") == []


def test_words_that_moved_or_are_gone_are_never_offered(bank):
    path = bank / "episodes" / f"{EP}.md"
    markdown_parser.write(path, {"id": EP}, "user: something else entirely, " + BODY)
    assert _quotes(bank, "It is due on 2 January 2027.") == []
    path.unlink()
    assert _quotes(bank, "It is due on 2 January 2027.") == []


def test_the_loop_quotes_only_what_a_tool_showed(bank):
    parsed = {"answer": "Alpha Project is due on 2 January 2027.", "confidence": 0.9, "used_entities": ["alpha-project"]}
    def shape(text: str) -> list[dict]:
        call = ask_loop.Call(tool="cicada_recall_detail", args={"entity_id": "alpha-project"}, text=text)
        return ask_loop._shape(bank, parsed, [call], "when is it due?")["citations"][0]["support"]
    [span] = shape("alpha-project: Alpha Project due 2027-01-02")
    assert BODY[span["start"]:span["end"]] == DUE
    assert shape("alpha-project: a project") == []


def _talk(bank: Path, answer: str, question: str, seen: str = BODY) -> list[str]:
    return [BODY[s["start"]:s["end"]] for s in ask_support.in_conversation(bank, EP, answer, question, seen)]


def test_a_conversation_is_quoted_by_the_sentence_that_carries_the_answer(bank):
    assert _talk(bank, "2027-01-02. That is the date in the plan.", "When is the whole thing due?") == [DUE]
    assert _talk(bank, "The trays are 30 cm wide.", "How big are the trays?") == [TRAY]


def test_sharing_only_the_questions_words_is_not_support(bank):
    assert _talk(bank, "Nobody has said.", "When is the arm assembled?") == []
    assert _talk(bank, "On 5 March 2027.", "When is the whole thing due?") == []


def test_the_day_it_was_said_can_be_the_answer(bank):
    assert ARM in _talk(bank, "It came up on 19 October 2026.", "When did we first want the arm assembled?")


def test_a_sentence_the_model_was_not_shown_is_never_quoted(bank):
    assert _talk(bank, "The trays are 30 cm wide.", "How big are the trays?", seen=DUE) == []


def test_a_deleted_conversation_gives_no_words(bank):
    (bank / "episodes" / f"{EP}.md").unlink()
    assert _talk(bank, "The trays are 30 cm wide.", "How big are the trays?") == []


def test_a_short_lead_is_read_with_the_sentence_after_it(tmp_path):
    (tmp_path / "episodes").mkdir()
    says = "Hana said the new key lives in the onboarding guide."
    body = f"Lab cluster: the login node asks for a key now. {says}"
    markdown_parser.write(tmp_path / "episodes" / f"{EP}.md", {"id": EP}, body)
    [first, *_] = ask_support.in_conversation(
        tmp_path, EP, "Hana Example. They pointed you to it for the new login key.",
        "Who gave me the lab cluster onboarding guide?", body)
    assert body[first["start"]:first["end"]] == says


def test_the_days_beside_a_page_are_the_ones_the_answer_counts(bank, monkeypatch):
    """2026-12-22: 21:00 in Caracas is the next day in UTC, which is the day in this conversation's id."""
    ep = "ep_2026-12-23_001"
    markdown_parser.write(bank / "episodes" / f"{ep}.md", {"id": ep, "timestamp": "2026-12-23T01:00:00+00:00"}, "user: hi")
    page = bank / "entities" / "alpha-project.md"
    held = markdown_parser.parse(page)
    markdown_parser.write(page, {**held.frontmatter, "source_episodes": [EP, ep]}, held.body)
    hit = {"score": 0.9, "text": "", "metadata": {"entity_id": "alpha-project", "entity_name": "Alpha Project"}}
    monkeypatch.setenv("TZ", "America/Caracas")
    time.tzset()
    try:
        [c] = ask_service.answer_query(
            bank, "when is it due?", retrieve_fn=lambda q, k: [hit], search_fn=lambda *a, **k: None,
            llm_fn=lambda p: json.dumps({"answer": "On 2 January 2027.", "confidence": 0.9,
                                         "used_entities": ["alpha-project"], "gaps": []}))["citations"]
    finally:
        monkeypatch.undo()
        time.tzset()
    assert c["episode_days"][ep] == "2026-12-22"
    assert set(c["source_episodes"]) <= set(c["episode_days"]) and AskCitation(**c).episode_days == c["episode_days"]
