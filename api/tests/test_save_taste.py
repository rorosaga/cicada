"""The taste ladder on the save sheet (owner 2026-12-05, G191): like or "Not for me", Feels, Feels like, Ingredients.

The wire is additive (an answer without the ladder is stored byte for byte as before); the chips come from his own past
picks and words by code; a reject ranks below a like in Find unless the words ask for what he didn't like.
Synthetic banks under tmp_path and example links; nothing is fetched."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from _reading_fixtures import reading  # noqa: F401 — `reading` is a fixture
from api.services import (bank_index, markdown_parser, media_ingestor, save_taste, saved_lookup, saved_why,
                          search_index, search_service)
from api.services.media_ingestor import MediaMeta, PreparedItem, RawItem

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _fresh():
    bank_index.invalidate()
    yield
    bank_index.invalidate()


def _save(memory, url, title):
    idx = media_ingestor.load_url_index(memory)
    item = RawItem(url=url, title=title, origin="saved-link", defer_enrich=True)
    meta = MediaMeta(title=title, site=url.split("/")[2], media_type="url")
    res = media_ingestor.write_prepared(PreparedItem(item, meta), memory, idx, bulk=True)
    media_ingestor.save_url_index(memory, idx)
    bank_index.invalidate()
    return res.episode_id


def _answer(memory, url, at, **kw):
    answer = saved_why.validate(memory, reasons=kw.pop("reasons", None), project=None, text=kw.pop("text", None), **kw)
    out = saved_why.attach(memory, url=url, answer=answer, at=at)
    bank_index.invalidate()
    return out


def _doc(memory, ep):
    return markdown_parser.parse(memory / "episodes" / f"{ep}.md")


def test_validate_folds_caps_and_refuses(tmp_path):
    a = saved_why.validate(tmp_path, reasons=[], project=None, text=None,
                           feels=[" Calm ", "calm", "Tense"], ingredients=["Flash  lighting"])
    assert a.feels == ("Calm", "Tense") and a.ingredients == ("Flash lighting",) and a.stance == "like"
    # A reject alone is a reason (a save always has one); so is one chip.
    assert saved_why.validate(tmp_path, reasons=[], project=None, text=None, stance="reject").stance == "reject"
    for bad in ({"stance": "meh"}, {"feels": ["x" * 41]}, {"feels_like": [f"r{i}" for i in range(6)]}):
        with pytest.raises(saved_why.SavedWhyError) as e:
            saved_why.validate(tmp_path, reasons=["design"], project=None, text=None, **bad)
        assert e.value.status == 422
    with pytest.raises(saved_why.SavedWhyError):
        saved_why.validate(tmp_path, reasons=[], project=None, text=None)


def test_the_ladder_lands_as_his_lines_and_the_reason_line(reading):
    _, memory = reading
    url = "https://posters.example/flash"
    ep = _save(memory, url, "A poster")
    out = _answer(memory, url, "2026-12-05T10:00:00+00:00", reasons=["design"], stance="reject", feels=["Uncomfortable"],
                  feels_like=["An old zine"], ingredients=["Flash lighting"], text="too loud")
    body = _doc(memory, ep).body
    for line in ("- Not for me.", "- The design", "- Feels uncomfortable", "- Feels like an old zine",
                 "- Ingredient: flash lighting", "- too loud"):
        assert line in body
    assert body.index("- Not for me.") < body.index("- The design")
    rec = _doc(memory, ep).frontmatter["saved_why"]
    assert rec["stance"] == "reject" and rec["feels_like"] == ["An old zine"]
    assert out["saved_why"]["stance"] == "reject" and out["saved_why"]["ingredients"] == ["Flash lighting"]
    reason = saved_why.reason_of(memory, [ep])
    assert reason.text.startswith("Not for me.; The design; Feels uncomfortable")


def test_an_answer_without_the_ladder_is_stored_as_before(reading):
    _, memory = reading
    url = "https://plain.example/a"
    ep = _save(memory, url, "Plain")
    out = _answer(memory, url, "2026-12-05T10:00:00+00:00", reasons=["read_later"])
    rec = _doc(memory, ep).frontmatter["saved_why"]
    assert set(rec) == {"reasons", "project", "text", "at"}
    assert out["saved_why"]["stance"] == "like" and out["saved_why"]["feels"] == []


def test_an_edit_of_only_the_taste_is_a_change(reading):
    _, memory = reading
    url = "https://edit.example/a"
    ep = _save(memory, url, "Edit me")
    at = "2026-12-05T10:00:00+00:00"
    _answer(memory, url, at, reasons=["design"])
    answer = saved_why.validate(memory, reasons=["design"], project=None, text=None, feels=["Calm"])
    out = saved_why.edit(memory, url=url, at=at, answer=answer)
    assert out["changed"] and out["saved_why"]["feels"] == ["Calm"]
    assert "- Feels calm" in _doc(memory, ep).body


def test_phrases_follow_fixed_patterns_only():
    got = save_taste.phrases("It feels like an old zine and feels very tense, great grainy texture with flash lighting")
    assert got["feels_like"] == ["An old zine"]
    assert got["feels"] == ["Tense"]
    assert got["ingredients"] == ["Grainy texture", "Flash lighting"]
    assert save_taste.phrases("nice lighting, the type") == {"feels": [], "feels_like": [], "ingredients": []}


def test_options_cold_start_then_his_own_ranked(reading):
    _, memory = reading
    cold = save_taste.options(memory, now=NOW)
    assert [c["label"] for c in cold["feels"]] == list(save_taste.GENERIC_FEELS)
    assert cold["feels_like"] == [] and cold["ingredients"] == [] and cold["design_sites"] == []
    for i, (ing, at) in enumerate([("Flash lighting", "2026-12-01T10:00:00+00:00"),
                                   ("Flash lighting", "2026-12-02T10:00:00+00:00"),
                                   ("Risograph print", "2026-12-04T10:00:00+00:00")]):
        url = f"https://posters.example/{i}"
        _save(memory, url, f"Poster {i}")
        _answer(memory, url, at, reasons=["design"], ingredients=[ing], text="feels like a subway ad")
    got = save_taste.options(memory, now=NOW)
    assert [c["label"] for c in got["ingredients"]][:2] == ["Flash lighting", "Risograph print"]
    assert got["ingredients"][0]["uses"] == 2 and got["ingredients"][0]["sites"] == ["posters.example"]
    assert got["feels_like"][0]["label"] == "A subway ad"
    assert got["design_sites"] == ["posters.example"]
    # A technique file's name he gave joins Ingredients; one already his is not repeated.
    tech = memory / "design" / "techniques"
    tech.mkdir(parents=True)
    markdown_parser.write(tech / "halftone.md", {"name": "Halftone dots", "named_by": "person"}, "")
    markdown_parser.write(tech / "flash.md", {"name": "flash lighting"}, "")
    labels = [c["label"] for c in save_taste.options(memory, now=NOW)["ingredients"]]
    assert "Halftone dots" in labels and labels.count("Flash lighting") == 1
    # The options route carries it.
    assert saved_why.options(memory)["taste"]["design_sites"] == ["posters.example"]


def test_find_ranks_a_reject_below_a_like_unless_asked(reading):
    _, memory = reading
    like, nope = "https://posters.example/like", "https://posters.example/nope"
    ep_like = _save(memory, like, "Poster one")
    ep_nope = _save(memory, nope, "Poster two")
    _answer(memory, nope, "2026-12-05T10:00:00+00:00", stance="reject", ingredients=["Flash lighting"],
            text="flash lighting poster")
    _answer(memory, like, "2026-12-05T09:00:00+00:00", ingredients=["Flash lighting"])
    page = {ep: markdown_parser.parse(memory / "episodes" / f"{ep}.md").frontmatter["media_entity_id"]
            for ep in (ep_like, ep_nope)}
    search_index.ensure_fresh(memory, wait=True)

    def media(q):
        resp = search_service.search(memory, q, kinds=["media"], mode="hybrid", per_kind=8, vectors=False)
        return [h.id for h in resp.results if h.kind == "media"]

    assert media("flash lighting poster")[:2] == [page[ep_like], page[ep_nope]]
    assert media("the flash lighting poster that was not for me")[0] == page[ep_nope]
    hits = saved_lookup.find(memory, "flash lighting poster", k=2, min_shared=1)
    assert [h.page for h in hits] == [page[ep_like], page[ep_nope]]
