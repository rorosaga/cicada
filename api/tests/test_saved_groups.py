"""G260 S5 — his groups of saves: the `saved_groups` store, its routes, and the group filter on the saves routes.

Every test builds a synthetic bank under tmp_path; nothing real is read. No model is called anywhere.
"""

from __future__ import annotations

import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, design_refs, markdown_parser, saved_groups, saved_items
from api.services.saved_items import SavedFilter


def _write(path, fm: dict, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["---", *(f"{k}: {json.dumps(v)}" for k, v in fm.items()), "---", "", body]
    path.write_text("\n".join(lines), encoding="utf-8")


def _page(bank, entity_id, **fm):
    _write(bank / "entities" / f"{entity_id}.md", {"id": entity_id, "status": "active", "type": "media", **fm}, "Body.")


@pytest.fixture(autouse=True)
def _no_words_index(monkeypatch):
    from api.services import search_index

    monkeypatch.setattr(search_index, "episodes_with_words", lambda memory_path, q: None)


@pytest.fixture
def bank(tmp_path):
    b = tmp_path / "memory"
    b.mkdir()
    _page(b, "ig-calm", name="A calm dashboard", origin="instagram-saved", folder="Saved", created="2026-11-28")
    _page(b, "ig-riso", name="Riso poster", origin="instagram-saved", folder="Saved", created="2026-11-27")
    _page(b, "ig-soup", name="Lentil soup", origin="instagram-saved", folder="Saved", created="2026-11-26")
    _page(b, "x-thread", name="A thread on type", origin="x-bookmarks", folder="Bookmarks", created="2026-11-20")
    _page(b, "bm-one", name="Bauhaus chair", origin="chrome-bookmark", created="2026-11-10")
    _page(b, "link-one", name="Bread recipe", origin="saved-link", created="2026-11-05")
    bank_index.invalidate()
    return b


def _ledger(bank) -> list[dict]:
    return [json.loads(line) for line in (bank / "groups" / "placements.jsonl").read_text().splitlines()]


def _technique(bank, key, name, looks=(), **extra):
    folder = bank / "design" / "techniques"
    folder.mkdir(parents=True, exist_ok=True)
    markdown_parser.write(folder / f"{key}.md", {"name": name, "looks": list(looks), **extra}, f"# {name}\n")


# --------------------------------------------------------------------------- the store


def test_create_rename_and_the_files_are_his(bank):
    made = saved_groups.create(bank, "Food")
    gid = made["group"]["id"]
    assert gid.startswith("g-food-") and made["group"]["named_by"] == "person"
    saved_groups.rename(bank, gid, "Recipes")
    groups = saved_groups.listing(bank)["groups"]
    assert [(g["id"], g["name"]) for g in groups] == [(gid, "Recipes")]
    text = (bank / "groups" / "groups.yaml").read_text()
    assert "One writer" in text and "was:" in text and "- Food" in text
    assert not (bank / "entities" / f"{gid}.md").exists()          # never an entity page
    assert not list((bank / "entities").glob("g-*"))


def test_a_name_another_group_holds_is_refused_with_the_existing_id(bank):
    gid = saved_groups.create(bank, "Food")["group"]["id"]
    with pytest.raises(saved_groups.GroupError) as err:
        saved_groups.create(bank, "  food ")
    assert err.value.status == 409 and err.value.existing == gid
    with pytest.raises(saved_groups.GroupError):
        saved_groups.create(bank, "Other")
    with pytest.raises(saved_groups.GroupError):
        saved_groups.create(bank, "  ")


def test_move_pins_and_a_sleep_line_never_moves_his_save(bank):
    food = saved_groups.create(bank, "Food")["group"]["id"]
    talks = saved_groups.create(bank, "Talks")["group"]["id"]
    saved_groups.move(bank, ["ig-soup", "link-one"], food)
    # Sleep (S7) writing later never beats his line; it may place what he never placed.
    saved_groups._append(bank, [{"save": "ig-soup", "group": talks, "by": "sleep", "at": "x", "op": "s"},
                                {"save": "bm-one", "group": talks, "by": "sleep", "at": "x", "op": "s"}])
    placed = saved_groups.placements(bank)
    assert placed["ig-soup"] == {"group": food, "by": "person"}
    assert placed["bm-one"] == {"group": talks, "by": "sleep"}
    assert "x-thread" not in placed
    saved_groups.move(bank, ["bm-one"], saved_groups.OTHER)
    assert saved_groups.group_of(bank, "bm-one") == saved_groups.OTHER
    saved_groups.move(bank, ["bm-one"], None)
    assert saved_groups.group_of(bank, "bm-one") is None


def test_merge_follows_ids_and_delete_leaves_saves_unsorted(bank):
    a = saved_groups.create(bank, "Soups")["group"]["id"]
    b = saved_groups.create(bank, "Food")["group"]["id"]
    saved_groups.move(bank, ["ig-soup"], a)
    saved_groups.merge(bank, a, b)
    assert saved_groups.group_of(bank, "ig-soup") == b
    assert [g["id"] for g in saved_groups.listing(bank)["groups"]] == [b]
    saved_groups.delete(bank, b)
    assert saved_groups.group_of(bank, "ig-soup") is None
    with pytest.raises(saved_groups.GroupError) as err:
        saved_groups.rename(bank, b, "Again")
    assert err.value.status == 404
    with pytest.raises(saved_groups.GroupError):
        saved_groups.delete(bank, saved_groups.OTHER)


def test_split_takes_only_saves_in_the_group(bank):
    food = saved_groups.create(bank, "Food")["group"]["id"]
    saved_groups.move(bank, ["ig-soup", "link-one"], food)
    with pytest.raises(saved_groups.GroupError):
        saved_groups.split(bank, food, "Bread", ["link-one", "bm-one"])
    bread = saved_groups.split(bank, food, "Bread", ["link-one"])["group"]
    assert bread["split_from"] == food
    assert saved_groups.group_of(bank, "link-one") == bread["id"]
    assert saved_groups.group_of(bank, "ig-soup") == food


def test_undo_walks_back_one_action_at_a_time_and_drops_no_line(bank):
    food = saved_groups.create(bank, "Food")["group"]["id"]
    saved_groups.move(bank, ["ig-soup"], food)
    saved_groups.rename(bank, food, "Recipes")
    saved_groups.delete(bank, food)
    lines = len(_ledger(bank))

    assert saved_groups.last_op(bank)["action"] == "delete"
    saved_groups.undo(bank)
    assert saved_groups.group_of(bank, "ig-soup") == food
    assert saved_groups.listing(bank)["groups"][0]["name"] == "Recipes"
    saved_groups.undo(bank)
    assert saved_groups.listing(bank)["groups"][0]["name"] == "Food"
    saved_groups.undo(bank)
    assert saved_groups.group_of(bank, "ig-soup") is None
    saved_groups.undo(bank)
    assert saved_groups.listing(bank)["groups"] == []
    with pytest.raises(saved_groups.GroupError):
        saved_groups.undo(bank)
    assert len(_ledger(bank)) > lines   # undo appends; nothing was dropped
    assert all(row in _ledger(bank) for row in _ledger(bank)[:lines])


def test_undo_restores_a_sleep_placement_under_his_move(bank):
    a = saved_groups.create(bank, "A")["group"]["id"]
    b = saved_groups.create(bank, "B")["group"]["id"]
    saved_groups._append(bank, [{"save": "bm-one", "group": a, "by": "sleep", "at": "x", "op": "s"}])
    saved_groups.move(bank, ["bm-one"], b)
    saved_groups.undo(bank)
    assert saved_groups.placements(bank)["bm-one"] == {"group": a, "by": "sleep"}


def test_undo_refuses_a_stale_op(bank):
    saved_groups.create(bank, "Food")
    first = saved_groups.last_op(bank)["op"]
    saved_groups.create(bank, "Talks")
    with pytest.raises(saved_groups.GroupError) as err:
        saved_groups.undo(bank, first)
    assert err.value.status == 409


# --------------------------------------------------------------------------- one vocabulary with the ingredients


def test_a_group_named_like_an_ingredient_points_at_it_and_takes_its_looks(bank):
    _page(bank, "look-page", name="Flash portrait", origin="saved-link", created="2026-11-04")
    ref = design_refs.Reference(id="dr-flash", title="Flash portrait", captured="2026-11-04T00:00:00+00:00",
                                entity="look-page")
    _technique(bank, "flash-lighting", "Flash lighting", looks=["dr-flash", "dr-gone"], aliases=["harsh flash"])
    bank_index.invalidate()
    real_get = design_refs.get_ref
    design_refs.get_ref = lambda mp, rid: ref if rid == "dr-flash" else None
    try:
        made = saved_groups.create(bank, "harsh FLASH")
    finally:
        design_refs.get_ref = real_get
    assert made["group"]["technique"] == "flash-lighting" and made["group"]["name"] == "Flash lighting"
    assert made["seeded"] == 1
    assert saved_groups.placements(bank)["look-page"]["by"] == "sleep"        # his to move, never pinned
    assert saved_groups.resolve(bank, "flash lighting")["kind"] == "group"
    with pytest.raises(saved_groups.GroupError):
        saved_groups.create(bank, "Flash lighting")
    with pytest.raises(saved_groups.GroupError):
        saved_groups.create(bank, "x", technique="flash-lighting")


def test_no_group_takes_an_ingredients_name_by_rename_or_split(bank):
    _technique(bank, "odd-one-out", "Odd one out")
    food = saved_groups.create(bank, "Food")["group"]["id"]
    with pytest.raises(saved_groups.GroupError) as err:
        saved_groups.rename(bank, food, "odd one out")
    assert err.value.status == 409
    saved_groups.move(bank, ["ig-soup"], food)
    with pytest.raises(saved_groups.GroupError):
        saved_groups.split(bank, food, "Odd-one-out", ["ig-soup"])
    assert saved_groups.resolve(bank, "the odd one out") == {"kind": "technique", "key": "odd-one-out",
                                                              "name": "Odd one out", "group": None}
    assert saved_groups.resolve(bank, "unknown words") is None


def test_an_ingredient_chip_takes_a_groups_spelling(bank):
    saved_groups.create(bank, "Riso Posters")
    assert saved_groups.spelling(bank, "riso posters") == "Riso Posters"
    assert saved_groups.spelling(bank, "brand new") == "brand new"


# --------------------------------------------------------------------------- the saves routes


def test_group_filter_facets_and_rows(bank):
    food = saved_groups.create(bank, "Food")["group"]["id"]
    saved_groups.move(bank, ["ig-soup", "link-one"], food)
    saved_groups.move(bank, ["bm-one"], saved_groups.OTHER)
    out = saved_items.read(bank, SavedFilter())
    facets = {g["id"]: g["count"] for g in out["groups"]}
    assert facets == {food: 2, "other": 1, "none": 3}
    rows = {r["id"]: r.get("group") for r in out["items"]}
    assert rows["ig-soup"] == food and rows["bm-one"] == "other" and rows["x-thread"] is None
    assert [r["id"] for r in saved_items.read(bank, SavedFilter(group=food))["items"]] == ["ig-soup", "link-one"]
    assert [r["id"] for r in saved_items.read(bank, SavedFilter(group="none"))["items"]] == \
        ["ig-calm", "ig-riso", "x-thread"]
    ig = saved_items.read(bank, SavedFilter(source="instagram"))
    assert {g["id"]: g["count"] for g in ig["groups"]}[food] == 1
    grouped = saved_items.read(bank, SavedFilter(group=food))
    assert [(r["id"], r["group"]) for r in grouped["items"]] == [("ig-soup", food), ("link-one", food)]
    with pytest.raises(saved_items.UnknownFilter):
        saved_items.read(bank, SavedFilter(group="g-nope"))


@pytest.fixture
def client(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_HOME", str(bank.parent / "home"))
    config.get_settings.cache_clear()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_routes_round_trip_and_move_the_saves_etags(client, bank):
    items = client.get("/saved/items")
    etag = items.headers["etag"]
    groups = client.get("/saved/groups")
    assert groups.status_code == 200 and groups.json()["groups"] == [] and groups.json()["undo"] is None
    made = client.post("/saved/groups", json={"name": "Food"})
    assert made.status_code == 200 and made.json()["undo"]["action"] == "create"
    gid = made.json()["group"]["id"]
    assert client.post("/saved/groups", json={"name": "food"}).json()["detail"]["existing"] == gid
    assert client.put("/saved/groups/placements", json={"saves": ["ig-soup"], "group": gid}).json()["moved"] == 1
    assert client.get("/saved/groups/of/ig-soup").json() == {"group": gid, "by": "person"}
    assert client.get("/saved/groups/of/x-thread").json() == {"group": None, "by": None}
    assert client.get("/saved/items", headers={"If-None-Match": etag}).status_code == 200
    assert [r["id"] for r in client.get("/saved/items", params={"group": gid}).json()["items"]] == ["ig-soup"]
    assert client.get("/saved/items", params={"group": "g-nope"}).status_code == 404
    assert client.patch(f"/saved/groups/{gid}", json={"name": "Recipes"}).status_code == 200
    split = client.post(f"/saved/groups/{gid}/split", json={"name": "Soups", "saves": ["ig-soup"]})
    assert split.status_code == 200
    assert client.post(f"/saved/groups/{split.json()['group']['id']}/merge", json={"into": gid}).status_code == 200
    undo = client.post("/saved/groups/undo", json={})
    assert undo.status_code == 200 and undo.json()["undid"]
    assert client.delete(f"/saved/groups/{gid}").status_code == 200
    assert client.delete("/saved/groups/g-nope").status_code == 404
    assert client.put("/saved/groups/placements", json={"saves": [], "group": None}).status_code == 422


def test_a_write_commits_groups_alone_as_the_person(bank):
    subprocess.run(["git", "init", "-q"], cwd=bank, check=True)
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty",
                    "-m", "init"], cwd=bank, check=True)
    (bank / "stray.md").write_text("someone else's change")
    saved_groups.create(bank, "Food")
    log = subprocess.run(["git", "log", "-1", "--name-only", "--format=%B"], cwd=bank, capture_output=True,
                         text=True, check=True).stdout
    assert "Groups: made Food" in log and "Cicada-Author: user" in log
    assert "groups/groups.yaml" in log and "groups/placements.jsonl" in log and "stray.md" not in log
