"""A person written with a word in front of their name ("Aunt Sara") is read as the name on a model's word (G148,
`titled_names`, `entity_resolver._read_titled_names`). The pure half uses fake reads; the resolver half drives
`entity_resolver.resolve` as `test_same_name_both_named` does. Every name is invented.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from api.services import entity_resolver as er
from api.services import markdown_parser
from api.services import titled_names as tn
from api.tests.test_same_name_people import _Spy, _bank, _run, _settings

AUNT_TURN = "my aunt Sara called about the garden, she wants to plant tomatoes again this spring"


def _x(name: str = "Aunt Sara", episode: str = "e1", **entity) -> dict:
    return {"episode_id": episode,
            "entities": [{"name": name, "type": "person", "summary": "the speaker's aunt, retired, keeps a garden", **entity}],
            "relationships": [{"source": name, "target": "Mira Kolar", "label": "aunt of"}],
            "values": [{"entity": name, "attribute": "age", "value": "71"}]}


def _cands(extracted, turns=(AUNT_TURN,), known=(), allowed=lambda _n, _e: True):
    return tn.candidates(extracted, set(known), lambda _ep: list(turns), allowed)


def _ask(*answers):
    calls = []

    async def ask(system, prompt):
        calls.append(prompt)
        answer = answers[min(len(calls), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    ask.calls = calls
    return ask


def _title(n=1, quote="my aunt Sara"):
    return {"items": [{"n": n, "first_word": "title", "quote": quote}]}


NAME = {"items": [{"n": 1, "first_word": "name", "quote": "aunt Sara"}]}


# ------------------------------------------------------------------ the shape (code)


def test_a_two_word_person_said_together_in_the_persons_own_turn_is_read():
    [c] = _cands([_x()])
    assert (c.front, c.stem, c.episode) == ("Aunt", "Sara", "e1")


@pytest.mark.parametrize("name", ["Sara", "Aunt Sara Lind", "Sara (aunt)", "Aunt S4ra", "A Sara", "aunt@x Sara"])
def test_only_two_words_the_second_a_bare_name_are_read(name):
    assert _cands([_x(name)], turns=[f"my {name} called"]) == []


def test_two_words_that_are_not_together_in_a_turn_of_the_person_are_left_as_written():
    # `turns_of` gives the person's own turns only: an agent's "your aunt Sara" is never in it.
    assert _cands([_x()], turns=["Sara called, my aunt is fine"]) == []
    assert _cands([_x()], turns=[]) == []


def test_a_name_on_record_or_a_known_first_name_in_front_is_never_read():
    assert _cands([_x()], known={"aunt sara"}) == []                         # a page or line already holds the name
    assert _cands([_x("Lena Brandt")], turns=["met lena Brandt today"], known={"lena"}) == []   # a full name (74b)
    lena = {"episode_id": "e2", "entities": [{"name": "Lena", "type": "person"}]}
    assert _cands([_x("Lena Brandt"), lena], turns=["met lena Brandt today"]) == []           # a bare name of the batch


def test_a_rewrite_the_same_name_step_would_refuse_is_not_read():
    assert _cands([_x()], allowed=lambda new, _e: new != "Sara (Aunt)") == []


def test_accents_case_a_full_stop_and_a_comma_are_found():
    assert _cands([_x("Tía Rosa")], turns=["mi tia rosa me mandó la receta"])
    assert _cands([_x("Dr Kim")], turns=["Dr. Kim moved my appointment"])
    assert _cands([_x("Grandma Ines")], turns=["my grandma, Ines, told me about the farm"])
    assert _cands([_x("Aunt Sara")], turns=["my aunty Sara"]) == []          # whole words only


def test_the_model_is_shown_the_turn_as_written():
    [c] = _cands([_x("Tía Rosa")], turns=["Mi tía Rosa me mandó la receta"])
    assert "Mi tía Rosa me mandó" in tn.build_prompt([c])


# ------------------------------------------------------------------ the read (model, twice)


def test_two_reads_that_say_title_with_located_words_rewrite():
    cands = _cands([_x()])
    small, main = _ask(_title()), _ask(_title())
    assert _run(tn.read(cands, small, main)) == cands
    assert len(small.calls) == 1 and len(main.calls) == 1 and "could" in main.calls[0]   # the second is the doubting one


@pytest.mark.parametrize("second", [NAME, {"items": [{"n": 1, "first_word": "unsure", "quote": "aunt Sara"}]},
                                    "not json", {"items": "x"}, RuntimeError("engine down")])
def test_a_second_read_that_does_not_say_title_or_fails_leaves_the_name(second):
    assert _run(tn.read(_cands([_x()]), _ask(_title()), _ask(second))) == []


@pytest.mark.parametrize("quote", ["my aunt Sarah", "aunt", "Sara called", "", None])
def test_words_the_code_cannot_find_holding_both_words_are_no_verdict(quote):
    assert _run(tn.read(_cands([_x()]), _ask(_title(quote=quote)), _ask(_title(quote=quote)))) == []


def test_a_first_read_with_no_title_asks_nothing_more():
    main = _ask(_title())
    assert _run(tn.read(_cands([_x()]), _ask(NAME), main)) == [] and main.calls == []


def test_the_second_read_sees_only_what_the_first_called_a_title_and_answers_in_its_numbering():
    two = [_x(), _x("Coach Teo", "e2")]
    cands = tn.candidates(two, set(), lambda ep: [AUNT_TURN] if ep == "e1" else ["Coach Teo made us run hills"])
    small = _ask({"items": [{"n": 1, "first_word": "name", "quote": "aunt Sara"},
                            {"n": 2, "first_word": "title", "quote": "Coach Teo"}]})
    main = _ask({"items": [{"n": 1, "first_word": "title", "quote": "Coach Teo"}]})
    got = _run(tn.read(cands, small, main))
    assert [c.stem for c in got] == ["Teo"] and "Aunt Sara" not in main.calls[0]


# ------------------------------------------------------------------ the rewrite and its undo


def test_the_rewrite_is_the_qualified_name_with_the_written_one_as_an_alias_and_its_edges_and_values_follow():
    x = _x()
    [c] = _cands([x])
    assert tn.rewrite(c) == "Sara (Aunt)"
    e = x["entities"][0]
    assert e["name"] == "Sara (Aunt)" and e["aliases"] == ["Aunt Sara"] and e[tn.MARK] == "Aunt Sara"
    assert x["relationships"][0]["source"] == "Sara (Aunt)" and x["values"][0]["entity"] == "Sara (Aunt)"
    tn.revert(e, x)
    assert e["name"] == "Aunt Sara" and e["aliases"] == [] and tn.MARK not in e
    assert x["relationships"][0]["source"] == "Aunt Sara" and x["values"][0]["entity"] == "Aunt Sara"


# ------------------------------------------------------------------ the resolver


def _episode(memory: Path, eid: str, user: str) -> None:
    meta = {"id": eid, "timestamp": f"{eid[3:13]}T09:00:00+00:00", "processed": True, "title": "chat", "source": "claude-code"}
    markdown_parser.write(memory / "episodes" / f"{eid}.md", meta, f"user: {user}\n\nassistant: That sounds lovely.\n")


EP = "ep_2026-10-02_001"


def _entity_x(name="Aunt Sara", episode=EP):
    return {"episode_id": episode, "origin": "claude-code",
            "entities": [{"name": name, "type": "person", "confidence": 0.8,
                          "summary": "the speaker's aunt, retired, who keeps a large vegetable garden in a small town and visits each spring",
                          "source_episode": episode, "source_episode_timestamp": "2026-10-02T00:00:00+00:00"}],
            "relationships": [], "values": []}


@pytest.fixture
def judged(monkeypatch):
    spy = _Spy()
    monkeypatch.setattr(er, "SqliteVecIndexer", lambda *a, **k: spy)
    box = SimpleNamespace(title=_title(), same=None, calls=[])

    async def ask(settings, system, prompt):
        box.calls.append(prompt)
        answer = box.title if system == tn.SYSTEM else box.same
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(er, "_same_name_ask", ask)
    monkeypatch.setattr("api.services.same_name_tend.main_tier", lambda s: s)
    box.spy = spy
    return box


def test_a_titled_person_nobody_else_bears_the_name_of_is_held_under_the_name(tmp_path, judged):
    memory = _bank(tmp_path)
    _episode(memory, EP, AUNT_TURN)
    _run(er.resolve([_entity_x()], [], _settings(memory)))
    assert set(judged.spy.parked) == {"sara"}
    assert "Aunt Sara" in judged.spy.parked["sara"].aliases and "Sara (Aunt)" not in judged.spy.parked["sara"].aliases


def test_a_read_that_says_name_leaves_it_as_stage_1_wrote_it(tmp_path, judged):
    memory = _bank(tmp_path)
    _episode(memory, EP, AUNT_TURN)
    judged.title = NAME
    _run(er.resolve([_entity_x()], [], _settings(memory)))
    assert set(judged.spy.parked) == {"aunt sara"}


def _sara_page():
    return {"id": "sara", "frontmatter": {"name": "Sara", "type": "person", "confidence": 0.8,
                                          "source_episodes": ["k1", "k2"]},
            "body": "## Summary\na climbing partner at the gym who is training for a bouldering competition in the spring\n"}


@pytest.mark.parametrize("same", ["unreadable", RuntimeError("engine down")])
def test_a_rewritten_name_no_reading_places_goes_back_as_written_never_onto_the_bare_names_person(tmp_path, judged, same):
    memory = _bank(tmp_path)
    _episode(memory, EP, AUNT_TURN)
    judged.same = same
    out = _run(er.resolve([_entity_x()], [_sara_page()], _settings(memory)))
    touched = [c for c in out["changes"] if c.get("id") == "sara" and EP in (c.get("source_episodes") or [])]
    assert touched == []
    assert "aunt sara" in judged.spy.parked and "sara" not in judged.spy.parked


def test_a_rewritten_name_the_judge_reads_as_another_person_waits_apart(tmp_path, judged):
    from api.tests.test_same_name_people import ans

    memory = _bank(tmp_path)
    _episode(memory, EP, AUNT_TURN)
    judged.same = ans("A", "B", pairs=[(1, 2, "different", "retired, who keeps a large vegetable garden",
                                         "training for a bouldering competition")])
    out = _run(er.resolve([_entity_x()], [_sara_page()], _settings(memory)))
    assert not [c for c in out["changes"] if c.get("id") == "sara" and EP in (c.get("source_episodes") or [])]
    held = [line for line in judged.spy.parked.values() if line.title == "Sara" or line.name.lower().startswith("sara")]
    assert held and "aunt sara" not in judged.spy.parked


def test_a_qualified_mention_that_promotes_the_plain_names_held_line_makes_a_page_under_an_id(tmp_path, judged):
    from api.services import pending_store
    from api.tests.test_same_name_people import ans

    memory = _bank(tmp_path)
    aunt = "the speaker's aunt, retired, who keeps a large vegetable garden in a small town and visits each spring"
    pending_store.save(memory, [pending_store.PendingEntity(
        name="Sara", type="person", description="", source_episode="ep_2026-09-01_001", confidence=0.8, tags=[],
        history_entries=[], summary=aunt, heard_in=[{"episode": "ep_2026-09-01_001"}])])
    judged.same = ans("AB")
    out = _run(er.resolve([_entity_x("Sara (aunt)")], [], _settings(memory)))
    creates = [c["id"] for c in out["changes"] if c["action"] == "create"]
    assert creates == ["sara"], creates
