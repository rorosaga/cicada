"""G118: a join Stage 2's judge makes keeps the judge's own why, and the model that gave it, on the page it joins.

The judge's prompts always asked for a one-sentence ``reason``; the parse dropped it, so a join ("these two names are
one thing") kept no why. The word stays a plain ``str`` to every caller (`entity_resolver.Verdict`); the join puts the
reason on its change (`decision_why.add_join`) and the page writer writes it as a ``merge`` row in the same write.
Synthetic data only.
"""
import asyncio
from types import SimpleNamespace

from api.services import conflict_resolver, decision_why, markdown_parser, providers
from api.services import entity_resolver as er
from api.tests.test_entity_resolver_alias import _Judge, _batch, _page, _resolve, bank  # noqa: F401 — the fixture
from api.tests.test_entity_resolver_held_join import _extracted

WHY = "Both describe the same synthetic datastore."


def _engine(monkeypatch, content: str, model: str | None = "synthetic-judge-1"):
    sent: list = []

    def resolve_llm_fn(settings, **kw):
        async def call(**kwargs):
            sent.append(kwargs["messages"][1]["content"])
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))], model=model)
        return call

    monkeypatch.setattr(providers, "resolve_llm_fn", resolve_llm_fn)
    return sent


def _settings():
    return SimpleNamespace(litellm_model="synthetic-model", litellm_disambiguation_model="")


def _pair():
    return asyncio.run(er._llm_judge_same_entity("CDS", "tool", "a datastore", "Cobalt Datastore", "tool",
                                                 "A datastore.", _settings()))


def test_the_prompts_already_ask_for_the_reason_so_keeping_it_costs_no_token():
    assert '"reason": "one short sentence"' in er._DISAMBIG_PROMPT
    assert '"reason": "one short sentence"' in er._DISAMBIG_BATCH_PROMPT


def test_a_same_keeps_the_judges_reason_and_the_model_that_answered(monkeypatch):
    _engine(monkeypatch, '{"decision": "same", "reason": "%s"}' % WHY)
    verdict = _pair()
    assert verdict == "same" and isinstance(verdict, str)
    assert (verdict.why, verdict.by) == (WHY, "synthetic-judge-1")
    # a reply that names no model: the model asked
    _engine(monkeypatch, '{"decision": "same", "reason": "%s"}' % WHY, model=None)
    assert _pair().by == "synthetic-model"


def test_any_other_word_or_a_same_with_no_reason_is_the_plain_word(monkeypatch):
    for content in ('{"decision": "different", "reason": "two things"}', '{"decision": "same"}'):
        _engine(monkeypatch, content)
        verdict = _pair()
        assert type(verdict) is str and er._why_of(verdict) == {}


def test_a_batch_keeps_each_entrys_own_reason(monkeypatch):
    _engine(monkeypatch, '{"decisions": [{"entry": 1, "decision": "different", "reason": "a"}, '
                         '{"entry": 2, "decision": "same", "reason": "%s"}]}' % WHY)
    entries = [{"name": n, "type": "tool", "body": "x", "alias": False} for n in ("Cobalt Desk", "Cobalt Datastore")]
    out = asyncio.run(er._llm_judge_batch("CDS", "tool", "a datastore", entries, _settings()))
    assert out == ["different", "same"] and type(out[0]) is str
    assert (out[1].why, out[1].by) == (WHY, "synthetic-judge-1")


def test_a_stage_2_join_writes_the_judges_why_on_the_page_it_joined(bank, monkeypatch):  # noqa: F811
    page = _page("Cobalt Datastore", "tool", aliases=["CDS"])
    markdown_parser.write(bank / "entities" / "cobalt-datastore.md", page["frontmatter"], page["body"])
    judge = _Judge({"Cobalt Datastore": er.Verdict("same", WHY, "synthetic-judge-1")})
    out = _resolve(bank, monkeypatch, [page], _batch("CDS", "tool", episodes=(1, 2)), judge)
    (change,) = out["changes"]
    assert change[decision_why.JOIN_KEY] == [{"why": WHY, "by": "synthetic-judge-1", "ref": "CDS"}]
    change["learned_on"] = "2026-10-02"
    conflict_resolver.apply_changes([change], bank)
    rows = markdown_parser.parse(bank / "entities" / "cobalt-datastore.md").frontmatter[decision_why.PAGE_KEY]
    assert rows == [{"why": WHY, "by": "synthetic-judge-1", "at": "2026-10-02", "rule": decision_why.JOIN_RULE,
                     "what": "merge", "ref": "CDS"}]
    # what the card and `cicada_sources` read
    assert decision_why.for_page(markdown_parser.parse(bank / "entities" / "cobalt-datastore.md").frontmatter, [])[0][
        "what"] == "merge"


def test_a_join_with_no_judges_reason_writes_no_row(bank, monkeypatch):  # noqa: F811
    page = _page("Cobalt Datastore", "tool", aliases=["CDS"])
    out = _resolve(bank, monkeypatch, [page], _batch("CDS", "tool", episodes=(1, 2)), _Judge({"Cobalt Datastore": "same"}))
    (change,) = out["changes"]
    assert decision_why.JOIN_KEY not in change


def test_a_held_name_joined_to_a_page_this_batch_creates_keeps_the_why(bank, monkeypatch):  # noqa: F811
    judge = _Judge({"Halvard": er.Verdict("same", "The short and long name of one synthetic firm.", "synthetic-judge-1")})
    out = _resolve(bank, monkeypatch, [], _extracted("Halvard Analytics", "Halvard", "company"), judge)
    (change,) = [c for c in out["changes"] if c["action"] == "create"]
    assert change[decision_why.JOIN_KEY] == [{"why": "The short and long name of one synthetic firm.",
                                              "by": "synthetic-judge-1", "ref": "Halvard Analytics"}]
    change["learned_on"] = "2026-10-02"
    conflict_resolver.apply_changes([change], bank)
    rows = markdown_parser.parse(bank / "entities" / "halvard.md").frontmatter[decision_why.PAGE_KEY]
    assert [(r["what"], r["ref"], r["by"]) for r in rows] == [("merge", "Halvard Analytics", "synthetic-judge-1")]


def test_two_spellings_of_one_project_joined_after_the_loop_keep_the_why(bank, monkeypatch):  # noqa: F811
    """`_settle_unborn`: a project name with no page meets another spelling of it; the judge's ``same`` joins them."""
    verdict = er.Verdict("same", "Two spellings of one synthetic boat build.", "synthetic-judge-1")
    judge = _Judge({"Cedar-strip canoe build": verdict})
    extracted = [
        {"episode_id": f"ep_2026-10-0{n}_001", "relationships": [],
         "entities": [{"name": name, "type": "project", "confidence": 0.7, "description": f"{name} came up.",
                       "source_episode": f"ep_2026-10-0{n}_001", "source_episode_timestamp": f"2026-10-0{n}T10:00:00Z"}]}
        for n, name in ((1, "Cedar Strip Canoe"), (2, "Cedar-strip canoe build"))]
    out = _resolve(bank, monkeypatch, [], extracted, judge)
    joined = [c for c in out["changes"] if c.get(decision_why.JOIN_KEY)]
    assert judge.pairs == [("Cedar Strip Canoe", "Cedar-strip canoe build")]
    # one page from the two spellings (two conversations clear the bar), carrying the judge's why
    assert [c["action"] for c in out["changes"]] == ["create"] and len(joined) == 1
    assert joined[0][decision_why.JOIN_KEY] == [{"why": "Two spellings of one synthetic boat build.",
                                                 "by": "synthetic-judge-1", "ref": "Cedar Strip Canoe"}]
