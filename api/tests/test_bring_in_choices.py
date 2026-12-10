"""G132 slice "bring-in" 6 (ruling 109): the second home's own things come in with its pages, each through its own
store's writer, and each goes again when the bring-in is undone. Every word is made up."""
from __future__ import annotations

import os
import struct
import subprocess
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

import pytest

from api.services import (backlog, bank_index, bring_in, bring_in_apply, bring_in_choices, delete_tombstone, design_refs,
                          entity_merge, entity_picture, home_move, markdown_parser, media_ingestor, page_redirects, pending_store, reminders,
                          saved_groups, site_captures, site_map)
from api.tests.bring_in_pair import Spec, _git, _page, make_pair

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
CAP = "20261201T090000Z-abc123"


def png(width: int, height: int, colour: tuple[int, int, int]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + bytes(colour) * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _commit(bank: Path) -> None:
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "choices")


def _item(bank: Path, project: str, title: str, **kw) -> str:
    out = backlog.add_item(bank, project=project, title=title, author="user", now=NOW, **kw)
    assert out["action"] == "added", out
    return out["item"].id


def _look(bank: Path, title: str, shade: int, entity: str | None = None) -> str:
    out = design_refs.add_ref(bank, image=png(64, 48, (shade, 40, 90)), title=title, url=f"https://{title.lower()}.example",
                              note=f"I like the {title}", now=NOW)
    assert out["action"] == "added", out
    if entity:
        assert design_refs.attach(bank, out["ref"].id, entity)["action"] not in ("error", "not_found")
    return out["ref"].id


def _capture(bank: Path, page: str, cid: str, words: str) -> None:
    folder = bank / "captures" / page
    folder.mkdir(parents=True, exist_ok=True)
    thumb = "assets/captures/" + "ab" * 8 + ".jpg"
    (bank / "assets" / "captures").mkdir(parents=True, exist_ok=True)
    (bank / thumb).write_bytes(b"thumb")
    markdown_parser.write(folder / f"{cid}.md", {"entity": page, "captured_at": "2026-12-01T09:00:00Z", "title": words,
                                                 "thumb": {"file": thumb}}, f"# {words}\n")


def _question(bank: Path, n: int, **fm) -> None:
    (bank / "inbox").mkdir(exist_ok=True)
    markdown_parser.write(bank / "inbox" / f"inbox-{n:03d}.md",
                          {"kind": "clarification", "status": "pending", "priority": 0.5, **fm}, "A question.\n")


def _held(name: str, cid: str, ep: str) -> pending_store.PendingEntity:
    return pending_store.PendingEntity.from_dict({
        "name": name, "type": "event", "source_episodes": [ep],
        "held_claims": [{"id": cid, "text": f"{name} is on day 3", "subject": name.lower().replace(" ", "-"),
                         "predicate": "on", "object": "day 3", "object_kind": "literal", "source_episodes": [ep]}]})


@pytest.fixture
def homes(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    bank_index.invalidate()
    page_redirects.invalidate()
    a, b, _ = make_pair(tmp_path / "banks", Spec())
    for bank in (a, b):
        _page(bank, "alpha-project", {"name": "Alpha Project", "type": "project"}, [])
    _page(b, "beta-project", {"name": "Beta Project", "type": "project"}, [])
    _page(b, "saved-b", {"name": "Saved B", "type": "media"}, [])
    _page(a, "saved-a", {"name": "Saved A", "type": "media"}, [])
    ids = {"a_item": _item(a, "alpha-project", "Paint the fence"),
           "b_item": _item(b, "alpha-project", "Order the timber", description="See [[clash-0]].", first_note="Two metres."),
           "b_own": _item(b, "beta-project", "Draw the plan")}
    for bank, what in ((a, "call the plumber"), (b, "water the plants")):
        assert reminders.add(bank, what=what, quote=f"remind me to {what}", due=NOW, tz="UTC", made_by="user",
                             session=f"sess-{what[:5]}", now=NOW)["action"] == "added"
    entity_picture.write_upload(b, "b-page-0", png(64, 64, (9, 9, 9)), "png", today=NOW.date())
    ids["a_look"] = _look(a, "Lantern", 10)
    ids["b_look"] = _look(b, "Lantern", 200, "clash-0")
    _capture(b, "saved-b", CAP, "Kites for sale")
    visit = {"at": "2026-12-01T09:00:00Z", "capture": CAP, "entity": "saved-b",
             "landing": {"url": "https://kites.example/", "title": "Kites"}, "pages": [], "found": []}
    site_map.update(b, "kites.example", visit)
    site_map.update(a, "kites.example", {**visit, "at": "2026-11-01T09:00:00Z", "capture": "other", "entity": "saved-a",
                                         "landing": {"url": "https://kites.example/old", "title": "Old"}})
    saved_groups.create(a, "Food")
    for bank, names in ((a, []), (b, ["Food", "Toys"])):
        for name in names:
            g = saved_groups.create(bank, name)
            assert g
    toys = next(g.id for g in saved_groups.live_groups(b) if g.name == "Toys")
    saved_groups._append(b, [{"save": "saved-b", "group": toys, "by": "person", "at": "2026-12-01", "op": "op-x"}])
    media_ingestor.save_url_index(a, {"h-both": {"media_entity_id": "saved-a", "url": "https://both.example"}})
    media_ingestor.save_url_index(b, {"h-both": {"media_entity_id": "saved-b", "url": "https://both.example"},
                                      "h-b": {"media_entity_id": "saved-b", "url": "https://b.example"}})
    _question(a, 1, entity_id="a-page-0", title="A question here")
    _question(b, 1, entity_id="clash-0", title="Who is Clash?", claim_id="clm_2026-01-03_0")
    _question(b, 2, entity_id="alpha-project", merge_target_hint="alpha-project", title="Same?")
    (a / "_preferences.md").write_text("# Preferences\n\n- Short answers.\n", encoding="utf-8")
    (b / "_preferences.md").write_text("# Preferences\n\n- Short answers.\n- Metric units.\n", encoding="utf-8")
    for bank, other in ((a, "a-page-0"), (b, "b-page-1")):
        markdown_parser.write_yaml(bank / "graph_edges.yaml", {"edges": [
            {"source": "alpha-project", "target": other, "label": "uses"},
            {"source": "alpha-project", "target": "shared-page-0", "label": "near"}]})
    pending_store.save(a, [_held("Kite Fair", "clm_2026-01-05_1", "ep_2026-01-01_001")])
    pending_store.save(b, [_held("Kite Fair", "clm_2026-01-05_1", "ep_2026-01-01_001"),
                           _held("Moon Cafe", "clm_2026-01-05_2", "ep_2026-01-01_001")])
    _commit(a)
    _commit(b)
    plan = bring_in.plan(a, b, merge_id="bi_test")
    yield a, b, plan, ids
    bring_in_apply._close_window()


def _import(plan: dict, page: str) -> str:
    return next(r["import_id"] for r in plan["pages"]["rows"] if r["b"] == page)


def test_every_kind_comes_in_through_its_own_writer(homes):
    a, b, plan, ids = homes
    before = bring_in_apply.tree_hash(b)
    j = bring_in_apply.apply(a, "bi_test")
    carried = j["steps"]["choices"]["carried"]
    assert carried == {"design": 1, "pictures": 1, "backlog": 2, "reminders": 1, "captures": 1, "sources": 1, "inbox": 1,
                       "preferences": 1, "groups": 2, "relationships": 1, "held": 2}
    # Backlog: a ticked project's items are on the one page there is now, the taken id re-minted; its notes came along.
    alpha = {i.title: i for i in backlog.list_items(a, "alpha-project")}
    assert set(alpha) == {"Paint the fence", "Order the timber"} and alpha["Paint the fence"].id == ids["a_item"]
    came = backlog.get_item(a, "alpha-project", alpha["Order the timber"].id)
    assert came.id != ids["a_item"] and came.notes[0].text == "Two metres." and came.created == "2026-12-01"
    assert f"[[{_import(plan, 'clash-0')}]]" in came.description
    assert [i.title for i in backlog.list_items(a, "beta-project")] == ["Draw the plan"]
    assert [(r.id, r.what) for r in sorted(reminders.list_items(a), key=lambda r: r.id)] == [
        ("R1", "call the plumber"), ("R2", "water the plants")]
    assert entity_picture.picture_file(a, "b-page-0", markdown_parser.parse(a / "entities/b-page-0.md").frontmatter)
    # A look whose id is taken gets its own, its picture with it, on the page it was on.
    looks = {r.id: r for r in design_refs.list_refs(a)}
    new = looks[next(i for i in looks if i != ids["a_look"])]
    assert len(looks) == 2 and new.note == "I like the Lantern" and new.entity == _import(plan, "clash-0")
    assert design_refs.image_file(a, new)[0].read_bytes() == design_refs.image_file(b, design_refs.get_ref(b, ids["b_look"]))[0].read_bytes()
    assert new.id in (a / "entities" / f"{new.entity}.md").read_text(encoding="utf-8")
    assert site_captures.get_capture(a, "saved-b", CAP)["title"] == "Kites for sale"
    assert len(site_map.read(a, "kites.example")["pages"]) == 2 and len(site_map.read(a, "kites.example")["visits"]) == 2
    assert sorted(g.name for g in saved_groups.live_groups(a)) == ["Food", "Toys"]
    group = saved_groups.placements(a)["saved-b"]["group"]
    assert next(g.name for g in saved_groups.live_groups(a) if g.id == group) == "Toys"
    index = media_ingestor.load_url_index(a)
    assert index["h-both"]["media_entity_id"] == "saved-a" and index["h-b"]["media_entity_id"] == "saved-b"
    # The question about a page that came in under another name names that page; the one the tick answered is not asked.
    asked = [markdown_parser.parse(p).frontmatter for p in sorted((a / "inbox").glob("inbox-*.md"))]
    assert [q["title"] for q in asked] == ["A question here", "Who is Clash?"]
    assert asked[1]["entity_id"] == _import(plan, "clash-0") != "clash-0"
    assert asked[1]["claim_id"] == plan["claims"]["reminted"].get("clm_2026-01-03_0", "clm_2026-01-03_0")
    assert (a / "_preferences.md").read_text(encoding="utf-8").count("Short answers") == 1
    assert "Metric units" in (a / "_preferences.md").read_text(encoding="utf-8")
    edges = markdown_parser.load_yaml((a / "graph_edges.yaml").read_text(encoding="utf-8"))["edges"]
    assert [e["target"] for e in edges] == ["a-page-0", "shared-page-0", "b-page-1"]
    held = {e.name: e for e in pending_store.load(a)}
    assert set(held) == {"Kite Fair", "Moon Cafe"}
    ids_held = [c["id"] for e in held.values() for c in e.to_dict()["held_claims"]]
    assert len(set(ids_held)) == 3 and "clm_2026-01-05_1" in ids_held
    assert bring_in_apply.tree_hash(b) == before
    assert subprocess.run(["git", "-C", str(a), "status", "--porcelain"], capture_output=True, text=True).stdout == ""


def test_the_undo_takes_every_kind_back_exactly(homes):
    a, _, _, _ = homes
    pre = bring_in_apply.tree_hash(a)
    bring_in_apply.apply(a, "bi_test")
    assert bring_in_apply.undo(a, "bi_test")["state"] == "undone"
    assert bring_in_apply.tree_hash(a) == pre


def test_daily_use_never_blocks_the_undo_and_stays(homes):
    """The shared files change every day: what came after stays, only the bring-in's part goes."""
    a, _, _, ids = homes
    bring_in_apply.apply(a, "bi_test")
    index = media_ingestor.load_url_index(a)
    media_ingestor.save_url_index(a, {**index, "h-later": {"media_entity_id": "saved-a", "url": "https://later.example"}})
    saved_groups.create(a, "Music")
    site_map.update(a, "kites.example", {"at": "2026-12-05T09:00:00Z", "capture": "later", "entity": "saved-a",
                                         "landing": {"url": "https://kites.example/new", "title": "New"}})
    assert reminders.close(a, "R2", outcome="done", by="user", now=NOW)["action"] not in ("error", "not_found")
    came = next(r for r in design_refs.list_refs(a) if r.id != ids["a_look"])
    design_refs.set_reading(a, came.id, {"aim": "calm", "why": "one colour", "by": "sleep", "basis": "words"})
    with open(a / "_preferences.md", "a", encoding="utf-8") as fh:
        fh.write("- No emoji.\n")
    asked = sorted((a / "inbox").glob("inbox-*.md"))[-1]
    asked.write_text(asked.read_text(encoding="utf-8") + "Re-worded.\n", encoding="utf-8")
    entity_merge.carry_in_edges(a, [{"source": "a-page-0", "target": "a-page-1", "label": "later"}])
    pending_store.save(a, [*pending_store.load(a), _held("Sun Cafe", "clm_2026-12-05_1", "ep_2026-01-01_001")])
    _commit(a)
    assert bring_in_apply.undo(a, "bi_test")["state"] == "undone"
    assert [e["label"] for e in markdown_parser.load_yaml((a / "graph_edges.yaml").read_text())["edges"]] == [
        "uses", "near", "later"]
    assert sorted(e.name for e in pending_store.load(a)) == ["Kite Fair", "Sun Cafe"]
    assert set(media_ingestor.load_url_index(a)) == {"h-both", "h-later"}
    assert sorted(g.name for g in saved_groups.live_groups(a)) == ["Food", "Music"]
    assert "saved-b" not in saved_groups.placements(a)
    assert {p["url"] for p in site_map.read(a, "kites.example")["pages"]} == {"https://kites.example/old",
                                                                              "https://kites.example/new"}
    assert [r.what for r in reminders.list_items(a)] == ["call the plumber"]
    assert [r.id for r in design_refs.list_refs(a)] == [ids["a_look"]]
    assert (a / "_preferences.md").read_text(encoding="utf-8").split("\n\n", 1)[1].split("\n") == [
        "- Short answers.", "", "- No emoji.", ""]
    assert [p.name for p in (a / "inbox").glob("inbox-*.md")] == ["inbox-001.md"]


def test_work_the_person_did_since_stops_the_undo(homes):
    a, _, _, _ = homes
    bring_in_apply.apply(a, "bi_test")
    item = next(i for i in backlog.list_items(a, "beta-project"))
    backlog.add_note(a, project="beta-project", item=item.id, note="Started it.", author="user")
    _commit(a)
    head = subprocess.run(["git", "-C", str(a), "rev-parse", "HEAD"], capture_output=True).stdout
    with pytest.raises(bring_in_apply.ApplyRefused) as exc:
        bring_in_apply.undo(a, "bi_test")
    assert "You worked on something it brought in" in str(exc.value)
    assert subprocess.run(["git", "-C", str(a), "rev-parse", "HEAD"], capture_output=True).stdout == head


@pytest.mark.parametrize("point", ["choices:written", "choices:before", "choices:after"])
def test_a_crash_in_the_step_carries_each_thing_once(homes, point):
    """Killed with the files written and not committed: the next start puts them back and does the step again. What was
    uncommitted here before is kept."""
    a, _, _, _ = homes
    (a / "inbox" / "note.md").write_text("mine\n", encoding="utf-8")
    env = {**os.environ, "CICADA_BRING_IN_CRASH": point, "PYTHONPATH": str(Path(__file__).resolve().parents[2])}
    code = ("import sys; from pathlib import Path; from api.services import bring_in_apply as m; "
            f"m.apply(Path({str(a)!r}), 'bi_test')")
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=300)
    assert proc.returncode == 137, proc.stderr[-800:]
    assert home_move.sleep_closed()
    bring_in_apply._WCACHE.clear()
    assert bring_in_apply.resume_at_start() == "finished"
    assert len(backlog.list_items(a, "alpha-project")) == 2 and len(backlog.list_items(a, "beta-project")) == 1
    assert len(reminders.list_items(a)) == 2 and len(design_refs.list_refs(a)) == 2
    assert len(list((a / "inbox").glob("inbox-*.md"))) == 2
    assert (a / "inbox" / "note.md").read_text(encoding="utf-8") == "mine\n"
    assert bring_in_apply.undo(a, "bi_test")["state"] == "undone"


def test_a_topic_deleted_here_is_masked_in_what_comes_in(homes, monkeypatch):
    a, b, _, _ = homes
    delete_tombstone.add(a, "t1", names=["Order the timber"])
    plan = bring_in.plan(a, b, merge_id="bi_mask")
    assert plan
    bring_in_apply.apply(a, "bi_mask")
    assert not any("timber" in i.title for i in backlog.list_items(a, "alpha-project"))


def test_a_shared_file_is_taken_back_by_meaning():
    before, after = b'{"a": 1}', b'{"a": 1, "b": 2}'
    assert bring_in_choices.take_back("sources/url_index.json", b'{"a": 1, "b": 2, "c": 3}', after, before) == b'{\n  "a": 1,\n  "c": 3\n}'
    assert bring_in_choices.take_back("groups/placements.jsonl", b"x\ny\nz\n", b"x\ny\n", b"x\n") == b"x\nz\n"


def test_the_review_says_what_comes_and_what_stays(homes):
    _, b, _, _ = homes
    for rel in ("sources/chat-follow.json", "inbox/settled/inbox-009.md", "inbox/.deduped", "something.txt"):
        (b / rel).parent.mkdir(parents=True, exist_ok=True)
        (b / rel).write_text("{}", encoding="utf-8")
    _commit(b)
    inv = bring_in._inventory(b)
    assert inv["choices"] == {"inbox": 2, "backlog": 2, "reminders": 1, "pictures": 1, "design": 1, "captures": 1}
    assert inv["left"] == {"sources": 1, "settled": 1, "other": 1}


def test_a_line_is_taken_back_whatever_ends_it():
    before, after = b"# Preferences\r\n- Short.\r\n", b"# Preferences\r\n- Short.\r\n- Metric.\r\n"
    now = after + b"- Later.\r\n"
    assert bring_in_choices.take_back("_preferences.md", now, after, before) == before + b"- Later.\r\n"
