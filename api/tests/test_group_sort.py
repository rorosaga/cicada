"""G260 S7 — Sleep sorts every save into the groups he accepted: the two votes, the placement rule, his hand always
winning, the nightly shape, the undo, and the one new-group question.

Every test builds a synthetic bank under tmp_path; the engine and the vectors are fakes; nothing real is read or sent.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import numpy as np
import pytest

from api.services import (bank_index, design_refs, engine_errors, group_sort, group_suggest, inbox_service, saved_groups)

TOPICS = {"food": ["Lentil soup recipe", "Sourdough starter", "Pasta night"],
          "design": ["Riso poster layout", "Bauhaus chair", "Type specimen"],
          "code": ["Rust ownership talk", "Tokio runtime notes", "Borrow checker"]}
ORIGINS = ["instagram-saved", "x-bookmarks", "chrome-bookmark", "saved-link"]


def _write(path, fm: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(["---", *(f"{k}: {json.dumps(v)}" for k, v in fm.items()), "---", "", "Body."]),
                    encoding="utf-8")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    from api.services import search_index

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(search_index, "episodes_with_words", lambda memory_path, q: None)
    monkeypatch.setattr(group_suggest, "strata", lambda mp, ids, source_of: {s: "n:x" for s in ids})


@pytest.fixture
def bank(tmp_path):
    """Thirty-six saves: twelve per topic, each topic's titles carrying its word."""
    b = tmp_path / "memory"
    b.mkdir()
    for t, (topic, titles) in enumerate(TOPICS.items()):
        for i in range(12):
            _write(b / "entities" / f"{topic}-{i:02d}.md",
                   {"id": f"{topic}-{i:02d}", "status": "active", "type": "media", "name": f"{titles[i % 3]} {i}",
                    "origin": ORIGINS[(t + i) % 4], "created": f"2026-11-{1 + i:02d}"})
    bank_index.invalidate()
    return b


def _ids(bank, topic):
    return [f"{topic}-{i:02d}" for i in range(12)]


def _groups(bank, *names):
    saved_groups.create_many(bank, [{"name": n, "description": f"things about {n.lower()}"} for n in names])
    return {g.name: g.id for g in saved_groups.live_groups(bank)}


def _fake(by_word: dict[str, str], *, unsure: tuple[str, ...] = (), seen: list | None = None):
    """An engine that sorts a save by the first word of ``by_word`` its line holds, ``unsure`` for those words."""
    def fn(messages, timeout=None, **_):
        text = messages[-1]["content"]
        text = text if isinstance(text, str) else text[-1]["text"]
        tags = {}
        for line in text.splitlines():
            if line.startswith("G") and ":" in line:
                tags[line.split(":", 1)[1].strip().split(":")[0].strip()] = line.split(":", 1)[0]
        out = {}
        for line in text.splitlines():
            if line[:1] in ("s", "L") and ":" in line and line.split(":", 1)[0][1:].isdigit():
                label, words = line.split(":", 1)
                if seen is not None:
                    seen.append(words)
                hit = next((g for w, g in by_word.items() if w in words.lower()), None)
                out[label] = "unsure" if any(u in words.lower() for u in unsure) else (hit or "other")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"placements": out})))],
                               model="fake-model")

    return fn


def _engine():
    return SimpleNamespace(llm_mode="byok", litellm_model="x/text-only"), "the plan", "ok"


def _night(bank, fn=None, *, no_model=False, **kw):
    report = group_sort.Report()
    asyncio.run(group_sort.run_tail(bank, SimpleNamespace(), user_triggered=True, no_model=no_model, llm_fn=fn,
                                    engine=_engine() if not no_model else None, report=report, **kw))
    return report


def _placed(bank):
    return saved_groups.placements(bank)


# --------------------------------------------------------------------------- nothing without his groups


def test_nothing_is_sorted_into_a_group_he_has_not_accepted(bank):
    seen: list = []
    report = _night(bank, _fake({"soup": "G1"}, seen=seen))
    assert report.reason == "no_groups" and not seen and _placed(bank) == {}
    assert not (bank / "groups").exists()


def test_a_suggestion_alone_places_nothing(bank, monkeypatch):
    group_suggest.ask(bank)
    assert saved_groups.live_groups(bank) == [] and _night(bank, _fake({})).placed == {}


# --------------------------------------------------------------------------- the engine vote and the rule


def test_the_engine_sorts_by_words_into_his_groups_as_sleep(bank):
    g = _groups(bank, "Food", "Design", "Code")
    seen: list = []
    report = _night(bank, _fake({"recipe": "G1", "soup": "G1", "sourdough": "G1", "pasta": "G1", "riso": "G2",
                                 "bauhaus": "G2", "type": "G2", "rust": "G3", "tokio": "G3", "borrow": "G3"}, seen=seen))
    placed = _placed(bank)
    assert len(placed) == 36 and report.batches == 1 and report.engine_read == 36
    assert {placed[s]["group"] for s in _ids(bank, "food")} == {g["Food"]}
    assert {placed[s]["group"] for s in _ids(bank, "code")} == {g["Code"]}
    assert all(p["by"] == "sleep" for p in placed.values())
    assert report.models == ["fake-model"]


def test_engine_other_and_unsure_without_a_local_vote_land_in_other(bank):
    _groups(bank, "Food")
    report = _night(bank, _fake({"soup": "G1"}, unsure=("riso",)))
    placed = _placed(bank)
    assert placed["design-00"] == {"group": "other", "by": "sleep"}   # unsure, no local vote: Other
    assert placed["code-00"] == {"group": "other", "by": "sleep"}     # fits none
    assert report.placed["other"] >= 24


def test_a_save_nobody_read_waits_unplaced_never_guessed_into_other(bank):
    _groups(bank, "Food")
    report = _night(bank, None, no_model=True)
    assert _placed(bank) == {} and report.reason == "no_model"


def test_a_plan_limit_pauses_the_engine_and_what_was_read_stands(bank, monkeypatch):
    _groups(bank, "Food", "Design", "Code")
    monkeypatch.setattr(group_sort, "BATCH", 12)
    calls = {"n": 0}
    good = _fake({"soup": "G1", "recipe": "G1", "sourdough": "G1", "pasta": "G1"})

    def fn(messages, timeout=None, **kw):
        calls["n"] += 1
        if calls["n"] == 2:
            raise engine_errors.EngineThrottled("limit")
        return good(messages, timeout=timeout, **kw)

    report = _night(bank, fn)
    assert report.reason == "plan_limit" and report.batches == 1
    assert len(_placed(bank)) == 12                      # the first batch stands; the rest wait
    again = _night(bank, good)                           # the next night reads the rest
    assert len(_placed(bank)) == 36 and again.engine_read == 24


def test_a_sensitive_save_never_reaches_the_engine(bank, monkeypatch):
    _groups(bank, "Food")
    monkeypatch.setattr(group_suggest, "_sensitive", lambda text: "soup" in text.lower())
    seen: list = []
    report = _night(bank, _fake({"soup": "G1"}, seen=seen))
    assert report.held_back > 0 and not any("soup" in w.lower() for w in seen)
    assert all(s not in _placed(bank) for s in _ids(bank, "food") if "Lentil" in
               (bank / "entities" / f"{s}.md").read_text())


def test_the_batch_is_capped_per_night_and_the_rest_comes_back(bank, monkeypatch):
    _groups(bank, "Food")
    monkeypatch.setattr(group_sort, "BATCH", 10)
    monkeypatch.setattr(group_sort, "MAX_BATCHES", 2)
    one = _night(bank, _fake({"soup": "G1"}))
    assert one.reason == "more_tomorrow" and len(_placed(bank)) == 20
    two = _night(bank, _fake({"soup": "G1"}))
    assert len(_placed(bank)) == 36 and two.engine_read == 16


# --------------------------------------------------------------------------- his hand always wins


def test_a_save_he_moved_is_never_moved_by_sleep(bank):
    g = _groups(bank, "Food", "Design")
    saved_groups.move(bank, ["food-00"], g["Design"])
    saved_groups.move(bank, ["food-01"], None)          # he took it out of every group: still his
    _night(bank, _fake({"soup": "G1", "recipe": "G1", "sourdough": "G1", "pasta": "G1"}))
    placed = _placed(bank)
    assert placed["food-00"] == {"group": g["Design"], "by": "person"}
    assert "food-01" not in placed
    assert placed["food-02"]["by"] == "sleep"


def test_a_move_that_lands_while_sleep_decides_still_wins(bank):
    g = _groups(bank, "Food", "Design")
    saved_groups.sort_saves(bank, [{"save": "food-00", "group": g["Food"], "by": "sleep"}])
    saved_groups.move(bank, ["food-00"], g["Design"])
    out = saved_groups.sort_saves(bank, [{"save": "food-00", "group": g["Food"], "by": "sleep"},
                                         {"save": "food-03", "group": g["Food"], "by": "sleep"}])
    assert out["placed"] == 1 and out["skipped"] == {"pinned": 1}
    assert _placed(bank)["food-00"]["by"] == "person"


def test_his_rename_and_a_group_he_made_survive_a_sort(bank):
    g = _groups(bank, "Food")
    saved_groups.rename(bank, g["Food"], "Cooking")
    _night(bank, _fake({"soup": "G1"}))
    [grp] = saved_groups.live_groups(bank)
    assert grp.name == "Cooking" and grp.named_by == "person"


def test_a_sort_is_refused_for_a_group_that_is_gone_and_for_a_bad_by(bank):
    g = _groups(bank, "Food")
    saved_groups.delete(bank, g["Food"])
    out = saved_groups.sort_saves(bank, [{"save": "food-00", "group": g["Food"], "by": "sleep"},
                                         {"save": "food-01", "group": "other", "by": "person"}])
    assert out["placed"] == 0 and out["skipped"] == {"gone": 1, "bad": 1}


# --------------------------------------------------------------------------- nightly and the groups changing


def test_a_second_night_reads_only_what_is_new(bank):
    _groups(bank, "Food")
    _night(bank, _fake({"soup": "G1"}))
    _write(bank / "entities" / "food-99.md", {"id": "food-99", "status": "active", "type": "media",
                                              "name": "Lentil soup again", "origin": "saved-link", "created": "2026-11-30"})
    bank_index.invalidate()
    seen: list = []
    report = _night(bank, _fake({"soup": "G1"}, seen=seen))
    assert report.engine_read == 1 and len(seen) == 1 and _placed(bank)["food-99"]["group"] != "other"


def test_other_is_read_again_only_when_his_groups_change(bank):
    _groups(bank, "Food")
    _night(bank, _fake({"soup": "G1", "recipe": "G1", "sourdough": "G1", "pasta": "G1"}))
    assert _placed(bank)["design-00"]["group"] == "other"
    seen: list = []
    _night(bank, _fake({}, seen=seen))
    assert seen == []                                    # nothing new, groups unchanged: no engine call
    g = _groups(bank, "Design")
    seen = []
    _night(bank, _fake({"riso": g["Design"] and "G2", "bauhaus": "G2", "type": "G2"}, seen=seen))
    assert len(seen) == 12 + 12                          # design's and code's Other, read again for the new group
    assert _placed(bank)["design-00"]["group"] == g["Design"]


# --------------------------------------------------------------------------- the local vote


def _vectors(bank, monkeypatch, *, noise=0.0):
    """Pictures: food saves near axis 0, design near axis 1, code near axis 2; one oddball between 0 and 1."""
    from api.services import image_index

    rng = np.random.default_rng(3)
    ids, rows = [], []
    for k, topic in enumerate(TOPICS):
        for sid in _ids(bank, topic):
            v = np.zeros(8)
            v[k] = 1.0
            v += rng.normal(0, 0.05 + noise, 8)
            ids.append(sid)
            rows.append(v / np.linalg.norm(v))
    x = np.vstack(rows)
    monkeypatch.setattr(image_index, "save_vectors", lambda mp: {"pictures": (ids, x)})
    return ids, x


def test_the_local_vote_sorts_by_picture_with_no_model(bank, monkeypatch):
    g = _groups(bank, "Food", "Design", "Code")
    _vectors(bank, monkeypatch)
    # He places a few of each; Sleep learns the groups' pictures from them.
    for topic, name in (("food", "Food"), ("design", "Design"), ("code", "Code")):
        saved_groups.move(bank, _ids(bank, topic)[:4], g[name])
    report = _night(bank, None, no_model=True)
    placed = _placed(bank)
    for topic, name in (("food", "Food"), ("design", "Design"), ("code", "Code")):
        for sid in _ids(bank, topic)[4:]:
            assert placed[sid] == {"group": g[name], "by": "look"}, sid
    assert report.placed == {"look": 24}


def test_the_local_vote_needs_a_clear_margin():
    e = np.eye(6)
    ids = [f"a{i}" for i in range(5)] + [f"b{i}" for i in range(5)] + ["near-a", "between", "far"]
    rows = [e[0]] * 5 + [e[1]] * 5 + [e[0] * 0.95 + e[2] * 0.1, (e[0] + e[1]) / np.sqrt(2), e[3]]
    x = np.vstack([r / np.linalg.norm(r) for r in rows]) + np.random.default_rng(1).normal(0, 0.01, (13, 6))
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    seeds = {"ga": ids[:4], "gb": ids[5:9]}
    got = group_sort.local_vote("unused", ["a4", "near-a", "between", "far"], seeds=seeds, spaces={"pictures": (ids, x)})
    assert got["a4"][0] == "ga" and got["near-a"][0] == "ga"
    assert "between" not in got            # as near one as the other: not sure of either
    assert "far" not in got                # near neither: below the floor


def test_a_group_with_too_few_seeds_has_no_centroid(bank, monkeypatch):
    g = _groups(bank, "Food", "Design")
    _vectors(bank, monkeypatch)
    saved_groups.move(bank, _ids(bank, "food")[:2], g["Food"])       # two seeds: below MIN_SEEDS
    saved_groups.move(bank, _ids(bank, "design")[:4], g["Design"])
    _night(bank, None, no_model=True)
    assert all(_placed(bank).get(s, {}).get("group") != g["Food"] for s in _ids(bank, "food")[2:])


def test_only_the_local_vote_sure_is_look_and_the_engine_gets_it_when_back(bank, monkeypatch):
    g = _groups(bank, "Food", "Design", "Code")
    _vectors(bank, monkeypatch)
    for topic, name in (("food", "Food"), ("design", "Design"), ("code", "Code")):
        saved_groups.move(bank, _ids(bank, topic)[:4], g[name])
    _night(bank, None, no_model=True)
    assert {p["by"] for s, p in _placed(bank).items() if s[-2:] > "03"} == {"look"}
    seen: list = []
    _night(bank, _fake({"soup": "G1", "recipe": "G1", "sourdough": "G1", "pasta": "G1", "riso": "G2", "bauhaus": "G2",
                        "type": "G2", "rust": "G3", "tokio": "G3", "borrow": "G3"}, seen=seen))
    assert len(seen) == 24 and {p["by"] for s, p in _placed(bank).items() if p["by"] != "person"} == {"sleep"}


# --------------------------------------------------------------------------- undo


def test_undo_takes_a_nights_sorting_back_but_never_his_moves(bank):
    g = _groups(bank, "Food", "Design")
    _night(bank, _fake({"soup": "G1", "recipe": "G1", "sourdough": "G1", "pasta": "G1"}))
    assert saved_groups.last_sort(bank)["placed"] == 36
    saved_groups.move(bank, ["food-02"], g["Design"])    # he moved one after
    assert saved_groups.last_op(bank)["action"] == "move"   # his Undo is still his: Sleep's sort is not in its way
    out = saved_groups.undo_sort(bank)
    assert out["back"] == 35
    placed = _placed(bank)
    assert placed == {"food-02": {"group": g["Design"], "by": "person"}}
    assert saved_groups.last_sort(bank) is None


def test_undo_sort_is_refused_when_sleep_sorted_again(bank):
    _groups(bank, "Food")
    _night(bank, _fake({"soup": "G1"}))
    first = saved_groups.last_sort(bank)["op"]
    _write(bank / "entities" / "food-98.md", {"id": "food-98", "status": "active", "type": "media", "name": "Soup two",
                                              "origin": "saved-link", "created": "2026-11-30"})
    bank_index.invalidate()
    _night(bank, _fake({"soup": "G1"}))
    with pytest.raises(saved_groups.GroupError):
        saved_groups.undo_sort(bank, first)


def test_a_sort_is_one_commit_with_the_engine_in_its_trailers(bank):
    import subprocess

    subprocess.run(["git", "init", "-q"], cwd=bank, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init"],
                   cwd=bank, check=True)
    _groups(bank, "Food")
    _night(bank, _fake({"soup": "G1"}))
    log = subprocess.run(["git", "log", "-1", "--format=%B"], cwd=bank, capture_output=True, text=True).stdout
    assert "Groups: sorted 36 saves" in log and "sleep/group-sort" in log and "Cicada-Author: fake-model" in log


# --------------------------------------------------------------------------- the one new-group question


def _other_heavy_bank(bank, monkeypatch):
    """Two groups he accepted that hold the food and design saves; the code saves fit none (a dense cluster)."""
    g = _groups(bank, "Food", "Design")
    ids, x = _vectors(bank, monkeypatch)
    saved_groups.move(bank, _ids(bank, "food"), g["Food"])
    saved_groups.move(bank, _ids(bank, "design"), g["Design"])
    saved_groups.sort_saves(bank, [{"save": s, "group": "other", "by": "sleep"} for s in _ids(bank, "code")])
    return g


def _namer(name="Programming talks", description="Talks and notes about programming", seen=None):
    def fn(messages, timeout=None, **_):
        if seen is not None:
            seen.append(messages)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({"name": name, "description": description})))], model="fake-model")

    return fn


def _ask(bank, fn, **kw):
    report = group_sort.Report()
    got = asyncio.run(group_sort.propose(bank, SimpleNamespace(), user_triggered=True, report=report, llm_fn=fn,
                                         engine=_engine(), **kw))
    return got, report


def test_a_dense_cluster_outside_every_group_makes_one_question(bank, monkeypatch):
    _other_heavy_bank(bank, monkeypatch)
    seen: list = []
    got, _ = _ask(bank, _namer(seen=seen))
    assert got is True
    q = group_sort.pending(bank)
    assert q["name"] == "Programming talks" and q["count"] == 12 and set(q["saves"]) == set(_ids(bank, "code"))
    [card] = inbox_service.group_question_items(bank)
    assert card.kind.value == "group_question" and [o.key for o in card.options] == ["make", "dismiss"]
    assert "programming talks" in card.question.lower() and card.allow_other
    again, _ = _ask(bank, _namer(name="Another"))                 # at most one at a time
    assert again is False and group_sort.pending(bank)["name"] == "Programming talks"


def test_no_question_when_nothing_clusters_or_the_name_is_barred_or_taken(bank, monkeypatch):
    g = _other_heavy_bank(bank, monkeypatch)
    assert _ask(bank, _namer(name=""))[0] is False
    assert _ask(bank, _namer(name="Her body and health"))[0] is False
    assert _ask(bank, _namer(name="Food"))[0] is False             # one of his groups already
    assert group_sort.pending(bank) is None


def test_no_question_without_an_engine_to_name_the_group(bank, monkeypatch):
    _other_heavy_bank(bank, monkeypatch)
    report = group_sort.Report()
    got = asyncio.run(group_sort.propose(bank, SimpleNamespace(), user_triggered=True, report=report,
                                         engine=(None, None, "no_engine")))
    assert got is False


def test_a_no_is_remembered_and_nothing_is_asked_again_for_two_weeks(bank, monkeypatch):
    from datetime import datetime, timedelta, timezone

    _other_heavy_bank(bank, monkeypatch)
    _ask(bank, _namer())
    qid = group_sort.pending(bank)["id"]
    assert group_sort.answer(bank, qid, "dismiss")["action"] == "dismiss"
    assert group_sort.pending(bank) is None and inbox_service.group_question_items(bank) == []
    assert _ask(bank, _namer(), now=datetime.now(timezone.utc) + timedelta(days=3))[0] is False
    later = datetime.now(timezone.utc) + timedelta(days=15)
    assert _ask(bank, _namer(), now=later)[0] is False             # the same name is never offered again
    assert _ask(bank, _namer(name="Rust notes"), now=later)[0] is True


def test_yes_makes_the_group_his_and_puts_the_saves_in_it_with_one_undo(bank, monkeypatch):
    g = _other_heavy_bank(bank, monkeypatch)
    _ask(bank, _namer())
    saved_groups.move(bank, ["code-00"], g["Food"])                  # he put one elsewhere meanwhile: it stays
    qid = group_sort.pending(bank)["id"]
    out = group_sort.answer(bank, qid, "make", "My code things")
    new = next(x for x in saved_groups.live_groups(bank) if x.name == "My code things")
    assert new.named_by == "person" and out["placed"] == 11
    placed = _placed(bank)
    assert placed["code-05"] == {"group": new.id, "by": "look"}
    assert placed["code-00"] == {"group": g["Food"], "by": "person"}
    assert group_sort.pending(bank) is None
    saved_groups.undo(bank)
    assert all(x.name != "My code things" for x in saved_groups.live_groups(bank))
    assert _placed(bank)["code-05"]["group"] == "other"


def test_yes_on_a_taken_name_is_refused_and_the_question_stays(bank, monkeypatch):
    _other_heavy_bank(bank, monkeypatch)
    _ask(bank, _namer())
    qid = group_sort.pending(bank)["id"]
    with pytest.raises(saved_groups.GroupError):
        group_sort.answer(bank, qid, "make", "Food")
    assert group_sort.pending(bank)["id"] == qid


def test_a_question_never_waits_beside_a_suggestion(bank, monkeypatch):
    _other_heavy_bank(bank, monkeypatch)
    state = group_suggest.load_state(bank)
    state["suggestion"] = {"id": "gs-1", "status": "pending", "groups": [], "made": "2026-12-05T00:00:00+00:00"}
    group_suggest.save_state(bank, state)
    assert _ask(bank, _namer())[0] is False


def test_the_whole_night_asks_its_one_question_after_sorting(bank, monkeypatch):
    g = _other_heavy_bank(bank, monkeypatch)
    # The code saves are Sleep's Other from a night with groups unchanged; a new night changes the set and reads them again.
    fn = _fake({"soup": "G1", "recipe": "G1", "sourdough": "G1", "pasta": "G1", "riso": "G2", "bauhaus": "G2", "type": "G2"})
    namer = _namer()

    def both(messages, timeout=None, **kw):
        sys_text = messages[0]["content"]
        return namer(messages, timeout=timeout) if "fit none of their groups" in sys_text else fn(messages, timeout=timeout)

    saved_groups.create(bank, "Travel")
    report = _night(bank, both)
    assert report.question is True and group_sort.pending(bank)["name"] == "Programming talks"


# --------------------------------------------------------------------------- routes and the tail


@pytest.fixture
def client(bank, monkeypatch):
    from fastapi.testclient import TestClient

    from api import config, main

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_the_card_is_served_and_answered_through_the_inbox_route(bank, client, monkeypatch):
    _other_heavy_bank(bank, monkeypatch)
    _ask(bank, _namer())
    items = client.get("/inbox").json()
    card = next(i for i in items if i["kind"] == "group_question")
    assert card["id"].startswith("groupq-")
    bad = client.post(f"/inbox/{card['id']}/resolve", json={"action": "x", "optionKey": "later"})
    assert bad.status_code == 400
    agent = client.post(f"/inbox/{card['id']}/resolve", json={"action": "make", "optionKey": "make", "via": "agent"})
    assert agent.status_code == 403 and group_sort.pending(bank) is not None
    typed = client.post(f"/inbox/{card['id']}/resolve", json={"action": "answer", "answer": "Things to code"})
    assert typed.status_code == 200 and group_sort.pending(bank) is None
    assert any(g.name == "Things to code" for g in saved_groups.live_groups(bank))
    assert client.post(f"/inbox/{card['id']}/resolve", json={"action": "x", "optionKey": "dismiss"}).status_code == 404


def test_undo_sort_route_and_listing(bank, client):
    _groups(bank, "Food")
    _night(bank, _fake({"soup": "G1"}))
    listed = client.get("/saved/groups").json()
    assert listed["sorted"]["placed"] == 36 and listed["undo"] is None or listed["undo"]["action"] == "create"
    out = client.post("/saved/groups/undo-sort", json={"op": listed["sorted"]["op"]})
    assert out.status_code == 200 and out.json()["back"] == 36
    assert client.get("/saved/groups").json()["sorted"] is None
    assert client.post("/saved/groups/undo-sort", json={}).status_code == 409


def test_the_tail_step_never_raises_and_runs_local_only_without_a_model(bank, monkeypatch):
    from api.services import sleep_cycle

    _groups(bank, "Food")
    asyncio.run(sleep_cycle._group_sort_safely(bank, SimpleNamespace(), user_triggered=False, no_model=True))
    assert _placed(bank) == {}
    monkeypatch.setattr(group_sort, "run_tail", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    asyncio.run(sleep_cycle._group_sort_safely(bank, SimpleNamespace(), user_triggered=False, no_model=True))
