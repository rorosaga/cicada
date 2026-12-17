"""Ruling 86 (d): an open question bears on what the person said by MEANING when the search model can answer, by words
otherwise. A deterministic stand-in embedder (three topics) stands in for the bank's model; invented values only."""
from __future__ import annotations

import numpy as np
import pytest

from api.services import inbox_ask_gate, mcp_tools, providers, question_meaning
from api.tests.test_natural_questions import POLICY, WHO, _ctx, bank  # noqa: F401 - the shared fixture

TOPICS = (("policy", "strict", "lenient", "rules"), ("bob", "designer"), ())


def _fake_embed(texts, *, is_query=False):
    out = []
    for t in texts:
        low = t.lower()
        v = [1.0 if any(w in low for w in words) else 0.0 for words in TOPICS[:2]]
        v.append(0.0 if any(v) else 1.0)
        out.append(v)
    return np.asarray(out, dtype=np.float32)


def _drain():
    question_meaning._WORKER.submit(lambda: None).result(timeout=30)


@pytest.fixture
def meaning(monkeypatch):
    _drain()
    question_meaning.reset()
    monkeypatch.setattr(question_meaning, "_model", lambda _m: "stand-in")
    monkeypatch.setattr(providers, "warm_local_embed_fn", lambda _m: _fake_embed)
    monkeypatch.setattr(providers, "cached_embed_fn_for_model", lambda _m, *a, **k: (_fake_embed, "stand-in"))
    yield
    _drain()
    question_meaning.reset()


def _ready(memory):
    question_meaning.warm(memory)
    question_meaning._WORKER.submit(lambda: None).result(timeout=30)


def test_no_vectors_yet_means_the_words_decide(bank, meaning):  # noqa: F811
    assert question_meaning.margins(bank, "Should we be strict about the rules?") is None   # building in the background
    _ready(bank)
    m = question_meaning.margins(bank, "Should we be strict about the rules?")
    assert m["inbox-001"] >= question_meaning.MARGIN > m["inbox-002"]


def test_the_gate_takes_the_margin_and_an_identity_question_still_needs_its_name():
    assert inbox_ask_gate.relevant(POLICY, "anything", margin=0.3) == (True, "by_meaning")
    assert inbox_ask_gate.relevant(POLICY, "anything", margin=0.05) == (False, "not_by_meaning")
    assert inbox_ask_gate.relevant(WHO, "a designer joined", margin=0.9) == (False, "not_named")


def test_ask_mode_finds_the_question_the_words_miss(bank, meaning):  # noqa: F811
    """The page is never named and no subject word is shared with the stored question's own name; by meaning it is the
    policy question."""
    prompt = "Should we be strict about the rules here?"
    assert "`inbox-001`" not in str(mcp_tools.check_nudges(_ctx(bank), prompt, mode="ask"))   # words: page not named
    _ready(bank)
    said = str(mcp_tools.check_nudges(_ctx(bank), prompt, mode="ask"))
    assert "`inbox-001`" in said and "`inbox-002`" not in said


def test_without_a_search_model_nothing_changes(bank, monkeypatch):  # noqa: F811
    _drain()
    question_meaning.reset()
    monkeypatch.setattr(question_meaning, "_model", lambda _m: None)
    assert question_meaning.margins(bank, "Should we be strict about the rules?") is None


def test_a_named_page_passes_at_the_lower_margin_and_a_same_as_question_needs_both():
    named = "Which policy is Alpha Project actually targeting?"
    assert inbox_ask_gate.relevant(POLICY, named, margin=0.15) == (True, "by_meaning")          # named, >= 0.14
    assert inbox_ask_gate.relevant(POLICY, "anything else", margin=0.15) == (False, "not_by_meaning")
    assert inbox_ask_gate.relevant(WHO, "Bob is in town", margin=0.05) == (False, "not_by_meaning")
    assert inbox_ask_gate.relevant(WHO, "Bob is in town", margin=0.2) == (True, "named")
