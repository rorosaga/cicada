"""Which pages a new name is worth asking about when all they share is a word (`candidate_filter`, G209, 2026-12-22).

Behind ``sleep_fewer_name_questions``. Everything here is invented: "Harbor" is a made-up project whose name is in many page
names."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.config import Settings
from api.services import candidate_filter as cf
from api.services import entity_resolver as er
from api.services import same_name_people as snp

PETS = json.loads((Path(__file__).resolve().parents[2] / "benchmarks/consolidation/one_pet_cases.json").read_text(encoding="utf-8"))
PEOPLE = json.loads((Path(__file__).resolve().parents[2] / "benchmarks/consolidation/same_name_cases.json").read_text(encoding="utf-8"))


def _page(name, etype="concept", aliases=(), **front):
    return {"id": name.lower().replace(" ", "-"), "body": f"## Summary\n{name}.",
            "frontmatter": {"name": name, "type": etype, **({"aliases": list(aliases)} if aliases else {}), **front}}


def _lists(name, pages, etype="concept", rejected=frozenset(), aliases=()):
    """(today's list, the narrowed one), as page ids."""
    by = er.existing_by_name(pages)
    entity = {"name": name, "type": etype, "aliases": list(aliases)}
    return tuple([c["id"] for c in er._existing_llm_candidates(entity, by, er._alias_index(by), rejected,
                                                               er.NameIndex(by, narrow=narrow))] for narrow in (False, True))


HARBOR = [_page(f"Harbor {word}") for word in
          ("onboarding", "pricing", "invoices", "staging", "retro", "metrics", "pilot", "support", "hiring", "logo", "backups",
           "roadmap", "newsletter", "webinar", "audit")]


def test_a_word_in_many_page_names_is_no_reason_to_ask():
    today, narrowed = _lists("Harbor city council minutes", HARBOR)
    assert len(today) == len(HARBOR) and narrowed == []


def test_a_word_few_pages_hold_still_is():
    pages = HARBOR[: cf.COMMON_WORD_PAGES]
    today, narrowed = _lists("Harbor city council minutes", pages)
    assert today == [p["id"] for p in pages] and sorted(narrowed) == sorted(today)


def test_the_page_whose_whole_name_is_inside_the_new_one_is_always_asked_about():
    _, narrowed = _lists("Harbor city council minutes", [*HARBOR, _page("Harbor")])
    assert narrowed == ["harbor"]


def test_a_second_shared_word_or_a_name_much_alike_keeps_the_page():
    pages = [*HARBOR, _page("Quarterly pricing review")]
    _, narrowed = _lists("Harbor pricing review", pages)
    assert set(narrowed) >= {"harbor-pricing", "quarterly-pricing-review"} and "harbor-logo" not in narrowed
    _, alike = _lists("Harbor invoicing", pages)
    assert "harbor-invoices" in alike


def test_a_lead_is_never_narrowed():
    pages = [*HARBOR, _page("Lighthouse", aliases=["Harbor city council minutes"]), _page("Harbour city council minute")]
    today, narrowed = _lists("Harbor city council minutes", pages, aliases=["Harbor logo"])
    assert narrowed[0] == "lighthouse" and "harbor-logo" in narrowed
    assert set(narrowed) <= set(today)


def test_people_are_asked_about_as_before():
    pages = [_page(f"Marta {surname}", "person") for surname in
             ("Alsen", "Brandt", "Costa", "Demir", "Ekholm", "Ferrer", "Gall", "Hult", "Ibsen", "Jansen", "Kovacs", "Lind", "Moss",
              "Novak", "Orlov")]
    today, narrowed = _lists("Marta", pages, "person")
    assert today == narrowed and len(today) == len(pages)


def test_the_list_is_cut_to_the_rarest_words_closest_name_first():
    pages = [_page(f"Harbor pricing {n}") for n in "abcdefghijklmnop"] + [_page("Tide pricing harbor")]
    today, narrowed = _lists("Tide harbor pricing plan", pages)
    assert len(today) == len(pages) and len(narrowed) == cf.MOST_PAGES
    assert narrowed[0] == "tide-pricing-harbor"


def test_the_thing_itself_is_asked_about_before_what_only_mentions_it():
    today, narrowed = _lists("Acme pump v2", [_page("Acme pump v2 noise follow-up"), _page("Acme invoices"), _page("Pump v2")])
    assert today[0] == "acme-pump-v2-noise-follow-up" and narrowed[0] == "pump-v2" and set(today) == set(narrowed)


def test_a_project_name_counts_the_fallback_pages_it_is_weighed_against():
    pages = [{**p, "frontmatter": {**p["frontmatter"], er.project_birth.PROPOSED_KEY: "project"}} for p in HARBOR]
    today, narrowed = _lists("Harbor city council minutes", pages, "project")
    assert len(today) == len(pages) and narrowed == []


def test_a_page_the_person_said_is_another_thing_is_not_asked_about_again():
    pages = [_page("Harbor pricing"), _page("Harbor logo")]
    pair = frozenset({tuple(sorted(("harbor-logotype-and-brand", "harbor-logo")))})
    today, narrowed = _lists("Harbor logotype and brand", pages, rejected=pair)
    assert "harbor-logo" in today and narrowed == ["harbor-pricing"]


def test_the_switch_is_off_by_default_and_reaches_stage_2(tmp_path, monkeypatch):
    assert Settings.model_fields["sleep_fewer_name_questions"].default is False
    asked: list[str] = []

    async def one(new_name, new_type, new_description, existing_name, *a, **k):
        asked.append(existing_name)
        return "different"

    async def many(new_name, new_type, new_description, entries, settings, **k):
        asked.extend(e["name"] for e in entries)
        return ["different"] * len(entries)

    monkeypatch.setattr(er, "_llm_judge_same_entity", one)
    monkeypatch.setattr(er, "_llm_judge_batch", many)
    batch = [{"episode_id": f"ep_2026-10-01_00{n}", "relationships": [], "entities": [
        {"name": "Harbor city council minutes", "type": "concept", "confidence": 0.6, "description": "What the council wrote down.",
         "source_episode": f"ep_2026-10-01_00{n}", "source_episode_timestamp": "2026-10-01T12:00:00Z"}]} for n in (1, 2)]
    counts = {}
    for on in (False, True):
        asked.clear()
        settings = SimpleNamespace(memory_path=tmp_path, litellm_model="synthetic-model", litellm_disambiguation_model="",
                                   sleep_promotion_threshold=2, sleep_resolve_concurrency=3, sleep_fewer_name_questions=on)
        out = asyncio.run(er.resolve(batch, [dict(p) for p in HARBOR], settings))
        counts[on] = len(asked)
        assert [c["id"] for c in out["changes"]] == ["harbor-city-council-minutes"]
    assert counts == {False: len(HARBOR), True: 0}


def _prompt(case, pets):
    mentions = [snp.Mention(f"ep_{n}", m["text"]) for n, m in enumerate(case["mentions"])]
    known = [snp.Identity("page", str(n), n == 0, i["text"]) for n, i in enumerate(case["identities"])]
    return snp.build_prompt(case["name"], snp.entries_for(mentions, known), known, case.get("speaker"), pets=pets)


@pytest.mark.parametrize("case", PETS, ids=[c["id"] for c in PETS])
def test_the_judge_is_told_what_a_pet_s_guessed_kind_is_worth(case):
    assert snp.PETS in _prompt(case, True) and snp.PETS not in _prompt(case, False)


def test_a_name_only_people_bear_is_read_word_for_word_as_before():
    told = [c for c in PEOPLE if _prompt(c, True) != _prompt(c, False)]
    assert len(told) < len(PEOPLE) / 10
    assert all(any(word in json.dumps(c).lower() for word in ("dog", "cat", "pet")) for c in told)   # someone who has one
    assert snp.animal_line(["Runs a pet project and chats in the canteen with the cane chair people"]) == ""
