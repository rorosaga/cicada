"""Design saves become looks, and his taste reaches Looks (G191, owner 2026-12-05 (b)).

His ingredients are moves he named: they count toward a technique's 2+ rule and his name stands over a reading's; a
reject's look is listed under *Against*; ``cicada_design_search`` leaves rejects out unless asked and filters by what he
said it feels like. At Sleep, a link saved for its design is offered to ``design_refs`` once, with the page's stored
preview as its picture. Synthetic banks under tmp_path, example links, made-up pictures; nothing is fetched."""
from __future__ import annotations

import asyncio
import subprocess
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from _reading_fixtures import reading  # noqa: F401 — `reading` is a fixture
from _synthetic_bank import _bank
from api.services import (bank_index, demo_pictures, design_refs, logo_service, markdown_parser, media_ingestor,
                          media_preview, mcp_tools, save_looks, saved_why, sleep_cycle)
from api.services.media_ingestor import MediaMeta, PreparedItem, RawItem

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
DARK = demo_pictures.website((20, 22, 28), (29, 32, 41), (226, 230, 240), (124, 156, 255))
LIGHT = demo_pictures.website((246, 244, 240), (255, 255, 255), (30, 30, 30), (220, 80, 60))
LOUD = demo_pictures.website((250, 30, 120), (255, 220, 0), (10, 10, 10), (0, 120, 255))


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    bank_index.invalidate()
    yield
    bank_index.invalidate()


def _look(bank, url, image=DARK, **taste):
    ref = design_refs.add_ref(bank, image=image, url=url, note="A look.", now=NOW)["ref"]
    if taste:
        design_refs.set_taste(bank, ref.id, taste)
    return ref.id


def _ctx(bank):
    return SimpleNamespace(memory_path=lambda: bank, is_remote=False, sleep_running=lambda: False)


def test_his_ingredients_make_a_technique_and_a_reject_is_against(tmp_path):
    bank = _bank(tmp_path, git=False)
    a = _look(bank, "https://a.example/one", ingredients=["Flash lighting"], felt=["Uncomfortable"])
    b = _look(bank, "https://b.example/two", image=LIGHT, ingredients=["flash lighting"])
    c = _look(bank, "https://c.example/three", image=LOUD, stance="reject", ingredients=["Flash lighting"], felt=["Cheap"])
    # A reading's name for the same move gives way to his.
    ref = design_refs.get_ref(bank, b)
    design_refs.set_reading(bank, b, {"aim": "A loud poster.", "moves": [{"name": "Hard flash", "how": "on-camera"}],
                                      "basis": "words", "at": "2026-12-05"})
    (t,) = [t for t in design_refs.techniques(design_refs.list_refs(bank)) if t.key == "flash-lighting"]
    assert t.name == "Flash lighting" and {r.id for r, _ in t.looks} == {a, b} and [r.id for r, _ in t.against] == [c]
    design_refs.sync_techniques(bank)
    doc = markdown_parser.parse(bank / "design" / "techniques" / "flash-lighting.md")
    assert doc.frontmatter["against"] == [c] and set(doc.frontmatter["looks"]) == {a, b}
    assert "## Against" in doc.body and "1 not for you." in doc.body
    assert ref is not None and design_refs.taste_of(design_refs.get_ref(bank, a))["felt"] == ["Uncomfortable"]
    # One look alone is no technique; a reject alone with one like is two looks (the 2+ rule counts both).
    assert design_refs.taste_of(design_refs.get_ref(bank, c))["stance"] == "reject"
    # Removing his look takes it out of the file.
    design_refs.remove_ref(bank, c)
    doc = markdown_parser.parse(bank / "design" / "techniques" / "flash-lighting.md")
    assert "against" not in doc.frontmatter


def test_design_search_leaves_rejects_out_unless_asked_and_filters_by_feel(tmp_path):
    bank = _bank(tmp_path, git=False)
    _look(bank, "https://a.example/calm", felt=["Calm"], ingredients=["Grain"])
    _look(bank, "https://b.example/nope", image=LOUD, stance="reject", felt=["Cheap"], ingredients=["Gradient text"])
    board = mcp_tools.design_search(_ctx(bank))
    assert "a.example" in board and "b.example" not in board and "he said: feels Calm; ingredient: Grain" in board
    avoid = mcp_tools.design_search(_ctx(bank), stance="reject")
    assert "not for them" in avoid and "b.example" in avoid and "a.example" not in avoid
    calm = mcp_tools.design_search(_ctx(bank), feels="calm")
    assert "a.example" in calm and "feel like that" in calm
    assert mcp_tools.design_search(_ctx(bank), feels="tense").startswith("No saved look")
    assert "a.example" in mcp_tools.design_search(_ctx(bank), technique="grain")


def _saved_link(memory, url, title, at, **answer):
    idx = media_ingestor.load_url_index(memory)
    item = RawItem(url=url, title=title, origin="saved-link", defer_enrich=True)
    meta = MediaMeta(title=title, site=url.split("/")[2], media_type="url")
    res = media_ingestor.write_prepared(PreparedItem(item, meta), memory, idx, bulk=True)
    media_ingestor.save_url_index(memory, idx)
    bank_index.invalidate()
    got = saved_why.validate(memory, reasons=answer.pop("reasons", None), project=None, text=answer.pop("text", None),
                             **answer)
    saved_why.attach(memory, url=url, answer=got, at=at)
    bank_index.invalidate()
    fm = markdown_parser.parse(memory / "episodes" / f"{res.episode_id}.md").frontmatter
    return res.episode_id, fm["media_entity_id"]


def _preview(memory, page, data=DARK):
    bank = logo_service.bank_name(memory)
    root = media_preview._root(bank)
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{page}.png").write_bytes(data)
    media_preview._write_meta(bank, page, {"hit": {"ext": "png"}})


def _offer(memory):
    from api.services import design_reading

    report = design_reading.Report()
    ledger = save_looks.offer(memory, report)
    if ledger is not None:
        save_looks.save_ledger(memory, ledger)
    bank_index.invalidate()
    return report


def test_a_design_save_becomes_a_look_once_with_his_taste(reading):
    _, memory = reading
    ep, page = _saved_link(memory, "https://posters.example/night", "Night poster", "2026-12-05T10:00:00+00:00",
                           reasons=["design"], feels=["Uncomfortable"], ingredients=["Flash lighting"],
                           text="the flash is harsh")
    plain, plain_page = _saved_link(memory, "https://news.example/a", "A story", "2026-12-05T09:00:00+00:00",
                                    reasons=["read_later"])
    _preview(memory, plain_page)
    # No stored preview yet: nothing made, nothing held.
    assert _offer(memory).written == 0 and save_looks.load_ledger(memory) == {}
    _preview(memory, page)
    report = _offer(memory)
    assert report.written == 1
    (ref,) = design_refs.list_refs(memory)
    assert ref.url == "https://posters.example/night" and ref.via == "save" and ref.note == "the flash is harsh"
    assert design_refs.taste_of(ref) == {"felt": ["Uncomfortable"], "felt_like": [], "ingredients": ["Flash lighting"],
                                         "stance": "like"}
    assert save_looks.load_ledger(memory) == {ep: ref.id}
    assert f"design/{ref.id}.md" in report.paths
    # Again: nothing new. A later answer's taste follows onto the look.
    assert _offer(memory).written == 0
    saved_why.edit(memory, url="https://posters.example/night", at="2026-12-05T10:00:00+00:00",
                   answer=saved_why.validate(memory, reasons=["design"], project=None, text="the flash is harsh",
                                             stance="reject", feels=["Uncomfortable"], ingredients=["Flash lighting"]))
    bank_index.invalidate()
    _offer(memory)
    assert design_refs.is_reject(design_refs.get_ref(memory, ref.id))
    # He removes the look: it is never made again.
    design_refs.remove_ref(memory, ref.id)
    bank_index.invalidate()
    assert _offer(memory).written == 0 and design_refs.list_refs(memory) == []


def test_a_saved_link_with_a_look_already_gets_his_taste_on_it(reading):
    _, memory = reading
    existing = _look(memory, "https://studio.example/work")
    ep, page = _saved_link(memory, "https://studio.example/work", "Studio", "2026-12-05T10:00:00+00:00",
                           feels_like=["An old zine"])
    _preview(memory, page)
    assert _offer(memory).written == 0
    assert design_refs.taste_of(design_refs.get_ref(memory, existing))["felt_like"] == ["An old zine"]
    assert save_looks.load_ledger(memory) == {ep: existing}


def test_sleep_commits_the_new_looks_as_the_person(tmp_path, reading):
    _, memory = reading
    if not (memory / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=memory, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q",
                        "--allow-empty", "-m", "start"], cwd=memory, check=True)
    _, page = _saved_link(memory, "https://posters.example/b", "Poster B", "2026-12-05T10:00:00+00:00",
                          reasons=["design"])
    _preview(memory, page)
    asyncio.run(sleep_cycle._save_looks_safely(memory))
    subject = subprocess.run(["git", "log", "-1", "--format=%s%n%b"], cwd=memory, capture_output=True,
                             text=True).stdout
    assert subject.startswith("Looks from your saves") and "sleep/save-looks" in subject
    assert len(design_refs.list_refs(memory)) == 1 and save_looks.load_ledger(memory)
