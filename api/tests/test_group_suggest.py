"""G260 S6 — Sleep suggests groups for his saves: the sample, the words prompt, what the answer may not be, the stored
suggestion, the card, and "Make these mine" in one Undo.

Every test builds a synthetic bank under tmp_path; the engine is a fake function; nothing real is read or sent.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, design_refs, image_decode, engine_errors, group_suggest, inbox_service, markdown_parser, saved_groups

SOURCES = [("instagram-saved", "Saved"), ("x-bookmarks", "Bookmarks"), ("chrome-bookmark", None), ("saved-link", None)]
TOPICS = ["Lentil soup recipe", "Sourdough starter", "Riso poster layout", "Bauhaus chair", "Rust ownership talk",
          "Tokio runtime notes", "Trail map of the alps", "Cheap flights tip"]


def _write(path, fm: dict, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["---", *(f"{k}: {json.dumps(v)}" for k, v in fm.items()), "---", "", body]
    path.write_text("\n".join(lines), encoding="utf-8")


def _page(bank, entity_id, **fm):
    _write(bank / "entities" / f"{entity_id}.md", {"id": entity_id, "status": "active", "type": "media", **fm}, "Body.")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    from api.services import search_index

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(search_index, "episodes_with_words", lambda memory_path, q: None)
    monkeypatch.setattr(group_suggest, "strata", lambda mp, ids, source_of: {
        s: f"n:{source_of.get(s) or '?'}" for s in ids})   # no index here: a sample by source


@pytest.fixture
def bank(tmp_path):
    b = tmp_path / "memory"
    b.mkdir()
    n = 0
    for i in range(48):
        origin, folder = SOURCES[i % len(SOURCES)]
        n += 1
        fm = {"name": f"{TOPICS[i % len(TOPICS)]} {i}", "origin": origin, "created": f"2026-11-{1 + i % 28:02d}"}
        if folder:
            fm["folder"] = folder
        _page(b, f"save-{i:02d}", **fm)
    bank_index.invalidate()
    return b


def _engine(llm):
    """An engine as ``design_reading.engine_for`` hands one back, the fake call in place of the provider."""
    return (SimpleNamespace(llm_mode="byok", litellm_model="x/text-only"), "the plan", "ok"), llm


def _answer(groups: list[dict]):
    calls: list[list[dict]] = []

    def fn(messages, timeout=None, **_):
        calls.append(messages)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"groups": groups})))],
                               model="fake-model")

    fn.calls = calls
    return fn


def _run(bank, fn, **kw):
    engine, _ = _engine(fn)
    report = group_suggest.Report()
    asyncio.run(group_suggest.run_tail(bank, SimpleNamespace(), user_triggered=True, llm_fn=fn, engine=engine,
                                       report=report, **kw))
    return report


def _members(bank, words: list[str], limit=8):
    sample = group_suggest.build_sample(bank)
    return [f"s{i.n}" for i in sample.items if any(w in i.line.lower() for w in words)][:limit]


# --------------------------------------------------------------------------- the sample


def test_the_sample_covers_every_source_and_is_the_same_twice(bank):
    ids = [f"save-{i:02d}" for i in range(48)]
    source_of = {f"save-{i:02d}": SOURCES[i % len(SOURCES)][0] for i in range(48)}
    stratum = {s: f"n:{source_of[s]}" for s in ids}
    one = group_suggest.sample(ids, stratum, source_of, size=12)
    assert one == group_suggest.sample(ids, stratum, source_of, size=12)
    assert len(one) <= 12 and {source_of[s] for s in one} == set(source_of.values())
    assert group_suggest.sample(ids, stratum, source_of, size=100) == ids   # a small bank is read whole


def test_no_source_takes_more_than_its_share_of_the_sample():
    ids = [f"v{i}" for i in range(900)] + [f"b{i}" for i in range(60)] + [f"x{i}" for i in range(40)]
    source_of = {s: ("video" if s[0] == "v" else "bookmark" if s[0] == "b" else "post") for s in ids}
    stratum = {s: f"n:{source_of[s]}" if s[0] != "v" else f"p{int(s[1:]) % 6}" for s in ids}
    picked = group_suggest.sample(ids, stratum, source_of, size=100)
    assert len(picked) <= 100 and len(set(picked)) == len(picked)
    assert sum(1 for s in picked if source_of[s] == "video") <= int(100 * group_suggest.SOURCE_CAP)
    assert {source_of[s] for s in picked} == {"video", "bookmark", "post"}
    assert len({stratum[s] for s in picked if source_of[s] == "video"}) == 6   # every cluster still has its say


def test_the_sample_takes_from_every_cluster_and_the_clusters_are_stable():
    rng = np.random.default_rng(3)
    centres = np.eye(4, 8)
    x = np.vstack([c + rng.normal(0, 0.03, (30, 8)) for c in centres])
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    labels = group_suggest.kmeans(x, 4, seed=1)
    assert np.array_equal(labels, group_suggest.kmeans(x, 4, seed=1))
    assert len({tuple(sorted(set(labels[i * 30:(i + 1) * 30]))) for i in range(4)}) == 4   # each blob is its own cluster
    ids = [f"s{i}" for i in range(120)]
    stratum = {s: f"p{labels[i]}" for i, s in enumerate(ids)}
    picked = group_suggest.sample(ids, stratum, {s: "x" for s in ids}, size=20)
    assert {stratum[s] for s in picked} == set(stratum.values()) and len(picked) <= 20


def test_a_save_whose_words_may_be_sensitive_never_enters_the_sample(bank):
    _page(bank, "save-secret", name="my wifi password is hunter2horse", origin="saved-link", created="2026-11-30")
    bank_index.invalidate()
    sample = group_suggest.build_sample(bank)
    assert sample.held_back == 1
    assert "save-secret" not in {i.id for i in sample.items}
    assert all("hunter2" not in i.line for i in sample.items)


# --------------------------------------------------------------------------- what a group may not be about


@pytest.mark.parametrize("name", ["Body workouts", "Mental health", "Fitness", "Diet plans", "Gay culture",
                                  "Asian people", "Skin care", "Hot girls", "Medical notes", "Weight loss"])
def test_a_group_about_bodies_looks_health_sexuality_or_ethnicity_is_barred(name):
    assert group_suggest.barred(name)


@pytest.mark.parametrize("name", ["Recipes", "Design references", "Talks to watch", "Asian food", "Mental models",
                                  "Beautiful websites", "Race cars", "Tools"])
def test_a_group_about_what_things_are_is_not(name):
    assert not group_suggest.barred(name)


# --------------------------------------------------------------------------- the engine step


def _groups_for(bank):
    return [
        {"name": "Recipes", "description": "Food and cooking", "saves": _members(bank, ["soup", "sourdough"])},
        {"name": "Design", "description": "Posters and furniture", "saves": _members(bank, ["riso", "bauhaus"])},
        {"name": "Programming", "description": "Rust and async talks", "saves": _members(bank, ["rust", "tokio"])},
        {"name": "Travel", "description": "Trips and flights", "saves": _members(bank, ["alps", "flights"])},
    ]


def test_sleep_stores_a_suggestion_and_writes_nothing_to_his_groups(bank):
    group_suggest.ask(bank)
    fn = _answer(_groups_for(bank))
    report = _run(bank, fn)
    assert report.groups == 4 and report.basis == "words" and report.model == "fake-model"
    sug = group_suggest.pending(bank)
    assert sug and [g["name"] for g in sug["groups"]] == sorted([g["name"] for g in sug["groups"]],
                                                                 key=lambda n: (-next(g["count"] for g in sug["groups"] if g["name"] == n), n))
    assert all(g["count"] > 0 and 1 <= len(g["examples"]) <= 2 for g in sug["groups"])
    assert not (bank / "groups").exists()   # nothing is a group until he accepts it
    assert saved_groups.live_groups(bank) == [] and saved_groups.placements(bank) == {}
    # the prompt: clusters with their summaries, his saves as numbered lines, no provider named
    text = json.dumps(fn.calls[0])
    assert "Cluster:" in text and "s1:" in text and "Anthropic" not in text and "OpenAI" not in text


def test_the_engine_is_never_asked_when_nothing_is_due(bank):
    fn = _answer(_groups_for(bank))
    report = _run(bank, fn)   # 48 saves, below the 150 a first suggestion waits for, and he did not ask
    assert report.reason == "nothing" and not fn.calls and group_suggest.pending(bank) is None


def test_a_first_suggestion_waits_for_enough_saves_and_for_him_to_have_no_groups(bank, monkeypatch):
    monkeypatch.setattr(group_suggest, "MIN_SAVES", 20)
    fn = _answer(_groups_for(bank))
    saved_groups.create(bank, "Mine")
    assert _run(bank, fn).reason == "nothing"   # he already made a group
    assert not fn.calls


def test_a_dismissed_suggestion_is_not_made_again_until_he_asks(bank, monkeypatch):
    monkeypatch.setattr(group_suggest, "MIN_SAVES", 20)
    fn = _answer(_groups_for(bank))
    assert _run(bank, fn).groups == 4
    sid = group_suggest.pending(bank)["id"]
    assert _run(bank, fn).reason == "nothing"   # one waits: no second
    assert group_suggest.dismiss(bank, sid)
    assert _run(bank, fn).reason == "nothing"   # dismissed: it waits to be asked
    group_suggest.ask(bank)
    assert _run(bank, fn).groups == 4


def test_a_group_the_filter_or_the_resolver_refuses_is_dropped_and_its_saves_wait_for_other(bank):
    folder = bank / "design" / "techniques"
    folder.mkdir(parents=True)
    markdown_parser.write(folder / "flash-lighting.md", {"name": "Flash lighting", "looks": []}, "# Flash lighting\n")
    saved_groups.create(bank, "Reading")
    group_suggest.ask(bank)
    groups = _groups_for(bank) + [
        {"name": "Body workouts", "description": "Gym videos", "saves": _members(bank, ["soup"], 2)},
        {"name": "Flash lighting", "description": "A technique", "saves": _members(bank, ["riso"], 2)},
        {"name": "Reading", "description": "Already his", "saves": _members(bank, ["bauhaus"], 2)},
        {"name": "Other", "description": "Never proposed", "saves": _members(bank, ["flights"], 2)},
        {"name": "Travel", "description": "A repeat", "saves": _members(bank, ["alps"], 2)},
        {"name": "Healthy habits", "description": "About your health", "saves": _members(bank, ["sourdough"], 2)},
    ]
    report = _run(bank, _answer(groups))
    names = [g["name"] for g in group_suggest.pending(bank)["groups"]]
    assert sorted(names) == ["Design", "Programming", "Recipes", "Travel"]
    assert report.dropped == {"barred": 2, "ingredient": 1, "taken": 2, "repeat": 1}


def test_each_save_is_in_at_most_one_group_and_an_unknown_one_is_ignored(bank):
    group_suggest.ask(bank)
    first = _members(bank, ["soup"], 3)
    groups = [{"name": "Recipes", "description": "Food", "saves": first + ["s9999", "nonsense"]},
              {"name": "Design", "description": "Design", "saves": first[:1] + _members(bank, ["riso", "bauhaus"])},
              {"name": "Programming", "description": "Code", "saves": _members(bank, ["rust"])},
              {"name": "Travel", "description": "Trips", "saves": _members(bank, ["alps"])}]
    _run(bank, _answer(groups))
    sug = group_suggest.pending(bank)
    saves = [s for g in sug["groups"] for s in g["saves"]]
    assert len(saves) == len(set(saves))
    assert next(g for g in sug["groups"] if g["name"] == "Recipes")["saves"].__len__() == len(first)


def test_too_few_usable_groups_make_no_suggestion_and_count_a_failure(bank):
    group_suggest.ask(bank)
    report = _run(bank, _answer(_groups_for(bank)[:2]))
    assert report.reason == "too_few_groups" and group_suggest.pending(bank) is None
    assert load_fails(bank) == 1


def load_fails(bank) -> int:
    return int(group_suggest.load_state(bank).get("fails") or 0)


def test_a_plan_limit_is_a_pause_not_a_failure(bank):
    group_suggest.ask(bank)

    def fn(messages, timeout=None, **_):
        raise engine_errors.EngineThrottled("limit")

    report = _run(bank, fn)
    assert report.reason == "plan_limit" and group_suggest.pending(bank) is None and load_fails(bank) == 0
    assert group_suggest.load_state(bank).get("asked") is True   # tried again at the next run


def test_a_demo_bank_is_never_read(bank, monkeypatch):
    from api.services import demo_guard

    monkeypatch.setattr(demo_guard, "is_demo", lambda mp: True)
    group_suggest.ask(bank)
    fn = _answer(_groups_for(bank))
    assert _run(bank, fn).reason == "demo" and not fn.calls


# --------------------------------------------------------------------------- looks go as contact sheets

#: The picture decoder is the Mac's own (`sips`); a runner without it draws no sheet, and Sleep reads the looks by words.
needs_decoder = pytest.mark.skipif(not image_decode.available(), reason="no picture decoder on this machine")


def _png(color, side=64):
    px = np.zeros((side, side, 3), dtype=np.uint8)
    px[:] = color
    return group_suggest._png(px)


@needs_decoder
def test_looks_go_as_numbered_contact_sheets_to_an_engine_that_takes_pictures():
    sheet = group_suggest.contact_sheet([_png((200, 30, 30)), _png((30, 200, 30)), b"not an image"])
    assert sheet is not None and sheet[0] in ("image/jpeg", "image/png")
    looks = [group_suggest.LookCell("look-a", "A", "A | site"), group_suggest.LookCell("look-b", "B", "B | site")]
    sample = group_suggest.Sample(total=3)
    with_sheets = group_suggest.build_messages(sample, looks, ["flash lighting"], sheets=[sheet])
    parts = with_sheets[1]["content"]
    assert [p["type"] for p in parts][:2] == ["text", "image_url"] and parts[1]["image_url"]["url"].startswith("data:image/")
    assert "L1: A | site" in parts[-1]["text"] and "Technique names already in use" in parts[-1]["text"]
    words = group_suggest.build_messages(sample, looks, [], sheets=None)
    assert isinstance(words[1]["content"], str) and "cannot see the looks' pictures" in words[0]["content"]


@needs_decoder
def test_a_contact_sheet_is_at_most_1280_wide_and_holds_48_cells():
    import struct

    sheet = group_suggest.contact_sheet([_png((10 * (i % 20), 90, 160)) for i in range(60)])
    media, data = sheet
    if media == "image/png":
        assert struct.unpack(">II", data[16:24])[0] <= group_suggest.SHEET_SIDE
    assert len(data) > 1000
    assert group_suggest.SHEET_COLS * group_suggest.CELL <= group_suggest.SHEET_SIDE


# --------------------------------------------------------------------------- the routes, the card, "Make these mine"


@pytest.fixture
def client(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def _make_suggestion(bank):
    group_suggest.ask(bank)
    _run(bank, _answer(_groups_for(bank)))
    return group_suggest.pending(bank)


def test_the_card_stands_while_a_suggestion_waits_and_closes_with_it(bank):
    assert inbox_service.group_suggestion_items(bank) == []
    sug = _make_suggestion(bank)
    [card] = inbox_service.group_suggestion_items(bank)
    assert card.kind.value == "group_suggestion" and card.id == f"groupsuggest-{sug['id']}"
    assert card.title == "Sleep found 4 groups" and [o.key for o in card.options] == ["look", "dismiss"]
    assert "Anthropic" not in card.model_dump_json() and inbox_service.served_counts(bank)[1].get("group_suggestion") == 1
    group_suggest.dismiss(bank, sug["id"])
    assert inbox_service.group_suggestion_items(bank) == []


def test_accepting_makes_his_groups_in_one_action_and_one_undo_takes_them_back(bank):
    sug = _make_suggestion(bank)
    sheet = group_suggest.wire(bank)["suggestion"]
    assert sheet["id"] == sug["id"] and all(g["examples"] and g["examples"][0]["title"] for g in sheet["groups"])
    mine = [{"name": "Kitchen", "description": "Cooking"}, {"name": "Design", "description": "Posters"},
            {"name": "Reading", "description": "x"}, {"name": "Reading", "description": "twice"}]
    made = group_suggest.accept(bank, sug["id"], mine)
    assert [g["name"] for g in made["groups"]] == ["Kitchen", "Design", "Reading"]
    assert made["skipped"] == [{"name": "Reading", "why": "taken"}]
    assert all(g.named_by == "person" for g in saved_groups.live_groups(bank))
    assert saved_groups.placements(bank) == {}   # Sleep sorts later (S7); nothing is placed here
    assert group_suggest.pending(bank) is None and group_suggest.load_state(bank)["suggestion"]["status"] == "accepted"
    saved_groups.undo(bank)
    assert saved_groups.live_groups(bank) == []   # one Undo for the whole acceptance


def test_accepting_a_stale_suggestion_is_refused_and_an_ingredient_name_is_skipped(bank):
    sug = _make_suggestion(bank)
    with pytest.raises(saved_groups.GroupError) as stale:
        group_suggest.accept(bank, "gs-old", [{"name": "Kitchen"}])
    assert stale.value.status == 404
    folder = bank / "design" / "techniques"
    folder.mkdir(parents=True)
    markdown_parser.write(folder / "flash-lighting.md", {"name": "Flash lighting", "looks": []}, "# Flash lighting\n")
    made = group_suggest.accept(bank, sug["id"], [{"name": "Flash lighting"}, {"name": "Kitchen"}])
    assert [g["name"] for g in made["groups"]] == ["Kitchen"] and made["skipped"] == [{"name": "Flash lighting", "why": "ingredient"}]
    with pytest.raises(saved_groups.GroupError):   # nothing made: nothing closes
        group_suggest.accept(bank, sug["id"], [{"name": "Kitchen"}])


def test_the_routes_serve_ask_dismiss_and_accept(bank, client):
    assert client.get("/saved/groups/suggestion").json() == {"suggestion": None, "asked": False}
    assert client.post("/saved/groups/suggestion/ask").json()["asked"] is True
    assert client.get("/saved/groups/suggestion").json()["asked"] is True
    sug = _make_suggestion(bank)
    body = client.get("/saved/groups/suggestion").json()
    assert body["suggestion"]["id"] == sug["id"] and len(body["suggestion"]["groups"]) == 4
    tag = client.get("/saved/groups/suggestion").headers.get("etag")
    assert tag and client.get("/saved/groups/suggestion", headers={"If-None-Match": tag}).status_code == 304
    done = client.post("/saved/groups/suggestion/accept", json={"id": sug["id"], "groups": [{"name": "Kitchen"}]})
    assert done.status_code == 200 and done.json()["groups"][0]["name"] == "Kitchen" and done.json()["undo"]
    assert client.post("/saved/groups/suggestion/accept", json={"id": sug["id"], "groups": [{"name": "X"}]}).status_code == 404
    assert client.post("/saved/groups/suggestion/dismiss", json={"id": sug["id"]}).status_code == 404


def test_the_card_resolves_by_the_persons_tap_only(bank, client):
    sug = _make_suggestion(bank)
    item = f"groupsuggest-{sug['id']}"
    refused = client.post(f"/inbox/{item}/resolve", json={"action": "resolve", "optionKey": "dismiss", "via": "agent"})
    assert refused.status_code == 403 and group_suggest.pending(bank) is not None
    assert client.post(f"/inbox/{item}/resolve", json={"action": "resolve", "optionKey": "look"}).json()["status"] == "open"
    assert group_suggest.pending(bank) is not None
    assert client.post(f"/inbox/{item}/resolve", json={"action": "resolve", "optionKey": "dismiss"}).json()["status"] == "resolved"
    assert group_suggest.pending(bank) is None
    assert any(i["kind"] == "group_suggestion" for i in client.get("/inbox").json()) is False
