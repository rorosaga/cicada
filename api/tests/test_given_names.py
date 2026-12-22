"""Two people who share a surname are never one person, whatever a model says (G209, 2026-12-22). All names invented."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.services import entity_resolver as er
from api.services.given_names import apart, could_be

CASES = json.loads((Path(__file__).resolve().parents[2] / "benchmarks/consolidation/two_people_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("a,b", [tuple(c["names"]) for c in CASES["two"]])
def test_two_people_are_told_apart_by_their_names_either_way_round(a, b):
    assert apart(a, b) and apart(b, a)


@pytest.mark.parametrize("a,b", [tuple(c["names"]) for c in CASES["ask"]])
def test_what_could_be_one_person_still_reaches_the_judge(a, b):
    assert not apart(a, b) and not apart(b, a)


def test_a_name_someone_also_goes_by_keeps_the_question_open():
    assert apart("Sofia Lind", "Bruno Lind")
    assert not apart("Sofia Lind", "Bruno Lind", [], ["Sofia"]) and not apart("Sofia Lind", "Bruno Lind", ["Bruno Lind"])
    assert apart("Sofia Lind", "Bruno Lind", [], ["Lind"])      # a bare surname says nothing


def test_the_table_of_forms_opens_a_question_and_never_crosses_two_lines():
    assert could_be("bill", "william") and could_be("paco", "francisco") and could_be("jose", "giuseppe")
    assert not could_be("vera", "teodor") and not could_be("bill", "francisco")


def _page(pid, name, kind="person", **fm):
    return {"source": "existing", "id": pid, "data": {"id": pid, "frontmatter": {"name": name, "type": kind, **fm}, "body": ""}}


def _judge(monkeypatch, says="same"):
    asked = []

    async def one(**kw):
        asked.append(kw["existing_name"])
        return says

    async def many(new_name, new_type, new_description, entries, settings, **kw):
        asked.extend(e["name"] for e in entries)
        return [says] * len(entries)
    monkeypatch.setattr(er, "_llm_judge_same_entity", one)
    monkeypatch.setattr(er, "_llm_judge_batch", many)
    monkeypatch.setattr(er, "_with_said_together", lambda c, *_a: c)
    return asked


def _run(entity, pages):
    return asyncio.run(er._judge_candidates(entity, pages, {}, SimpleNamespace(memory_path=None)))


def test_a_judge_that_always_says_same_never_joins_two_relatives(monkeypatch):
    asked = _judge(monkeypatch)
    judged = _run({"name": "Vera Alsen", "type": "person"},
                  [_page("teodor-alsen", "Teodor Alsen", owner=True), _page("olaf-alsen", "Olaf Alsen"), _page("v", "V. Alsen")])
    assert [d for _c, d in judged] == ["different", "different", "same"] and asked == ["V. Alsen"]
    assert er._pick_match("Vera Alsen", judged)["candidate"]["id"] == "v"


def test_a_thing_named_after_a_person_is_not_this_rules(monkeypatch):
    asked = _judge(monkeypatch, "different")
    _run({"name": "Alsen Optics", "type": "company"}, [_page("teodor-alsen-optics", "Teodor Alsen Optics", "company")])
    assert asked == ["Teodor Alsen Optics"]
