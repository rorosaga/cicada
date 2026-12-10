"""G132 slice "bring-in" 4 and 5 (ruling 109): the routes. The home plans, applies and undoes over the paired path; the
second home answers only the device it sealed for. Two computers are two ``CICADA_HOME`` folders; the transport is
B's real routes called in process. Synthetic pair only (`bring_in_pair`)."""
import json
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers import bring_in as routes
from api.services import (auth, bank_registry, bring_in_apply, bring_in_remote, bring_in_source, home_move,
                          replica_guard, runtime_layout)
from api.tests.test_bring_in_source import HOME_A, _Computers, two  # noqa: F401 - the fixture

HOME_B = {"id": "bbbbbbbb", "name": "Laptop", "address": "https://laptop.example"}
GOOD = "good-token"


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True).stdout.strip()


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(routes.router)
    return app


@pytest.fixture
def wired(two, monkeypatch):  # noqa: F811
    """A and B, B's routes behind a client, A's requests to B carried to them (and back to A's own home)."""
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    monkeypatch.setattr(home_move, "peer_caller",
                        lambda _m, token, _r=None, _d=None: HOME_A["id"] if token == GOOD else None)
    monkeypatch.setattr(home_move, "registry_rows_for_door", lambda _m: [HOME_A, HOME_B])
    monkeypatch.setattr(home_move, "restart_in_place", lambda *a, **k: None)
    two.be("b")
    bank_registry.ensure_bank_ids(two.b)
    calls: list[str] = []

    def ask(r, method, path, body=None, *, to_file=None, timeout=0):
        assert r["id"] == HOME_B["id"]
        calls.append(path.split("?")[0].rsplit("/", 1)[-1])
        two.be("b")
        try:
            resp = client.request(method, path, json=body, headers={"Authorization": f"Bearer {GOOD}"})
        finally:
            two.be("a")
        if to_file is not None and resp.status_code == 200:
            Path(to_file).write_bytes(resp.content)
            return 200, to_file
        return resp.status_code, resp.json() if resp.content else None

    monkeypatch.setattr(bring_in_remote, "_ask", ask)
    monkeypatch.setattr(bring_in_remote, "_JOB", {})
    two.be("a")
    two.calls = calls
    two.client = client
    yield two


def test_b_answers_only_the_device_it_sealed_for(wired):
    """The source routes: an open path that checks its caller (no token: 401), seals for the caller, and serves the
    bundle and stores only to it, under that merge id."""
    c = wired
    assert "/sync/bring-in/source/seal" in auth._OPEN_PATHS   # noqa: SLF001
    assert "/sync/bring-in/plan" not in auth._OPEN_PATHS      # noqa: SLF001
    c.be("b")
    body = {"mergeId": "bi_20261210_0000abcd"}
    assert c.client.post("/sync/bring-in/source/seal", json=body).status_code == 401
    ok = c.client.post("/sync/bring-in/source/seal", json=body, headers={"Authorization": f"Bearer {GOOD}"})
    assert ok.status_code == 200 and ok.json()["sha"] == _git(c.b, "rev-parse", "HEAD")
    assert bring_in_source.sealed_for(c.b)["to"]["id"] == HOME_A["id"]
    other = c.client.get("/sync/bring-in/source/stores?mergeId=bi_20261210_ffffffff",
                         headers={"Authorization": f"Bearer {GOOD}"})
    assert other.status_code == 404
    got = c.client.get(f"/sync/bring-in/source/bundle?mergeId={body['mergeId']}",
                       headers={"Authorization": f"Bearer {GOOD}"})
    assert got.status_code == 200 and got.headers["X-Cicada-Head"] == ok.json()["sha"] and got.content
    done = c.client.post("/sync/bring-in/source/finish", json={**body, "outcome": "aborted"},
                         headers={"Authorization": f"Bearer {GOOD}"})
    assert done.json() == {"outcome": "aborted"} and bring_in_source.sealed_for(c.b) is None


def test_plan_apply_follow_then_undo_restores_both(wired):
    """The whole exchange through the routes: plan (B sealed, A unchanged), the review's counts and pairs, apply with
    the ticks (one pair unticked), B follows A with a token minted here; the whole undo puts A's tree back and B is a
    home again at its frozen sha."""
    c = wired
    a = c.a
    pre_tree = bring_in_apply.tree_hash(a)
    p = bring_in_remote.plan_from_device(a, HOME_B["id"])
    merge_id = p["mergeId"]
    assert c.calls == ["seal", "bundle", "stores"]
    assert bring_in_apply.tree_hash(a) == pre_tree                   # a plan writes nothing in A
    assert p["name"] == "Laptop" and p["conversations"]["new"] > 0 and p["journal"] is None
    assert not set(p["notCarried"]) & {"_merge_rejected.yaml", "_redirects.yaml"}
    ticked = [x for x in p["pairs"] if x["ticked"]]
    assert ticked and all(x["aName"] and x["bName"] for x in ticked)
    assert not (Path(bring_in_remote._folder(merge_id)) / bring_in_remote.BUNDLE_FILE).exists()   # noqa: SLF001
    left_out = ticked[-1]
    ticks = {x["b"]: x["a"] for x in ticked if x is not left_out}
    ticks[left_out["b"]] = None
    out = bring_in_remote.apply_remote(a, merge_id, ticks)
    assert out == {"state": "done", "followed": True}
    c.be("b")
    assert bring_in_source.sealed_for(c.b) is None
    assert (runtime_layout.cicada_home() / runtime_layout.REPLICA_FILE).read_text().strip() == HOME_A["address"]
    token = (runtime_layout.cicada_home() / runtime_layout.DEVICE_TOKEN_FILE).read_text().strip()
    c.be("a")
    assert token.startswith("cic_dev_")
    j = bring_in_apply.journal(merge_id)
    assert j["steps"]["joins"]["joined"] == len(ticked) - 1
    rows = bring_in_remote.history_rows()
    assert rows[0]["mergeId"] == merge_id and rows[0]["undoUntil"] and rows[0]["name"] == "Laptop"
    undone = bring_in_remote.undo_remote(a, merge_id)
    assert undone == {"state": "undone", "sourceRestored": True}
    assert bring_in_apply.tree_hash(a) == pre_tree
    c.be("b")
    assert not (runtime_layout.cicada_home() / runtime_layout.REPLICA_FILE).exists()
    assert not replica_guard.blocks()
    c.be("a")
    assert bring_in_remote.history_rows()[0]["state"] == "undone"


def test_logs_carry_ids_and_counts_never_a_title_or_words(wired):
    """Test 13: the whole exchange (plan, apply, follow, undo, restore) logs ids, enums and counts: no page name and
    no line of a conversation from either bank appears in any log line."""
    from loguru import logger

    from api.services import markdown_parser

    c = wired
    names, words = set(), set()
    for bank in (c.a, c.b):
        for f in (bank / "entities").glob("*.md"):
            names.add(str(markdown_parser.parse(f, ledger=False).frontmatter.get("name") or ""))
        for f in (bank / "episodes").glob("*.md"):
            words.update(ln.strip() for ln in markdown_parser.parse(f, ledger=False).body.splitlines() if len(ln) > 20)
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(str(m)), level="TRACE", format="{message}")
    try:
        p = bring_in_remote.plan_from_device(c.a, HOME_B["id"])
        bring_in_remote.apply_remote(c.a, p["mergeId"])
        bring_in_remote.undo_remote(c.a, p["mergeId"])
    finally:
        logger.remove(sink)
    text = "\n".join(lines)
    assert "planned" in text and "applied" in text
    assert not [n for n in names if n and " " in n and n in text]
    assert not [w for w in words if w in text]


def test_the_kept_memory_is_removed_only_after_the_undo_window(wired):
    """Design 4: after the bring-in, B's own bank is kept (the undo's source); Devices offers to remove it only once
    the 30 days are over, and it moves to the trash, never erased."""
    c = wired
    p = bring_in_remote.plan_from_device(c.a, HOME_B["id"])
    bring_in_remote.apply_remote(c.a, p["mergeId"])
    c.be("b")
    client = TestClient(_app())
    kept = client.get("/sync/bring-in/kept").json()["kept"]
    assert len(kept) == 1 and kept[0]["into"] == HOME_A["name"] and not kept[0]["removable"]
    name = kept[0]["bank"]
    early = client.post(f"/sync/bring-in/kept/{name}/remove")
    assert early.status_code == 409 and early.json()["code"] == "too_early"
    root = Path(home_move._settings().memory_root)   # noqa: SLF001
    reg = bank_registry.load_registry(root)
    reg["banks"][name][bring_in_source.BROUGHT_IN_KEY]["at"] = "2026-01-01T00:00:00+00:00"
    bank_registry.save_registry(root, reg)
    done = client.post(f"/sync/bring-in/kept/{name}/remove")
    if done.status_code == 409:     # the pair's bank is a legacy, in-place one: refused in words, nothing moved
        assert done.json()["code"] == "in_use" and c.b.exists()
    else:
        assert done.json() == {"removed": True} and not c.b.exists()
        assert client.get("/sync/bring-in/kept").json()["kept"] == []


def test_a_computer_that_already_copies_the_home_brings_in_its_own_inactive_memory(wired, monkeypatch, tmp_path):
    """The common case: B was paired long ago, keeps a copy of A and its own memory lies inactive. That memory is
    what is frozen and read (never the copy), B keeps following A throughout, no token is minted, and the undo leaves
    it inactive as before."""
    from api.services import device_tokens

    c = wired
    root = tmp_path / "root-b"
    (root / "banks" / "copy" / "episodes").mkdir(parents=True)
    _git(root / "banks" / "copy", "init", "-q")
    c.b.rename(root / "banks" / "own")
    c.b = root / "banks" / "own"
    (root / "banks.yaml").write_text(
        "active: copy\nbanks:\n  own: {legacy: false, id: own-id}\n"
        "  copy: {legacy: false, id: home-id, replica: true, previous: own}\n")
    monkeypatch.setattr(runtime_layout, "is_replica", lambda: "home-b" in str(runtime_layout.cicada_home()))
    real_be = c.be

    def be(which):
        out = real_be(which)
        if which == "b":
            monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
            from api import config

            config.get_settings.cache_clear()
        return out

    c.be = be
    before = len(device_tokens.store().list())
    p = bring_in_remote.plan_from_device(c.a, HOME_B["id"])
    assert p["conversations"]["new"] > 0
    c.be("b")
    assert home_move.handoff() is None and bring_in_source.sealed_for(c.b)["mode"] == "inactive"
    c.be("a")
    assert bring_in_remote.apply_remote(c.a, p["mergeId"]) == {"state": "done", "followed": True}
    assert len(device_tokens.store().list()) == before
    c.be("b")
    mark = bank_registry.load_registry(root)["banks"]["own"][bring_in_source.BROUGHT_IN_KEY]
    assert mark["mode"] == "inactive" and bring_in_source.sealed_for(c.b) is None
    c.be("a")
    assert bring_in_remote.undo_remote(c.a, p["mergeId"])["sourceRestored"] is True
    c.be("b")
    reg = bank_registry.load_registry(root)
    assert reg["active"] == "copy" and bring_in_source.BROUGHT_IN_KEY not in reg["banks"]["own"]


def test_b_out_of_reach_at_the_end_is_told_later(wired, monkeypatch):
    """B unreachable when the bring-in finishes stays sealed and is told by the home's minute watch; the token
    minted for the failed try is revoked."""
    from api.services import device_tokens

    c = wired
    p = bring_in_remote.plan_from_device(c.a, HOME_B["id"])
    ask = bring_in_remote._ask   # noqa: SLF001
    monkeypatch.setattr(bring_in_remote, "_ask", lambda *a, **k: (None, None))
    assert bring_in_remote.apply_remote(c.a, p["mergeId"])["followed"] is False
    assert not [d for d in device_tokens.store().list() if d.active and d.name == "Laptop"]
    c.be("b")
    assert bring_in_source.sealed_for(c.b) is not None        # still admits nothing
    c.be("a")
    monkeypatch.setattr(bring_in_remote, "_ask", ask)
    assert bring_in_remote.retry_pending(c.a) == 1 and bring_in_remote.retry_pending(c.a) == 0
    c.be("b")
    assert bring_in_source.sealed_for(c.b) is None


def test_a_failed_plan_unseals_b_and_leaves_no_folder(wired, monkeypatch):
    """B sends a bundle that is not its frozen head: refused, B told to unseal, the plan's folder gone."""
    c = wired
    from api.services import bring_in

    def bad_plan(*a, **k):
        raise bring_in.BringInRefused("sha_mismatch", "The other memory changed after it was sealed.")

    monkeypatch.setattr(bring_in, "plan", bad_plan)
    with pytest.raises(bring_in.BringInRefused):
        bring_in_remote.plan_from_device(c.a, HOME_B["id"])
    assert c.calls[-1] == "finish"
    c.be("b")
    assert bring_in_source.sealed_for(c.b) is None
    c.be("a")
    assert not [f for f in bring_in.root().glob("bi_*") if f.is_dir()]


def test_restore_only_for_the_home_it_was_brought_into(wired):
    c = wired
    c.be("b")
    with pytest.raises(bring_in_source.SourceRefused):
        bring_in_source.restore_for(c.b, "bi_20261210_0000abcd", HOME_A["id"], restart=False)


def test_the_routes_on_a_refuse_a_made_up_merge_id(wired):
    c = wired
    bring_in_remote._JOB.clear()   # noqa: SLF001
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    c.be("a")
    assert client.get("/sync/bring-in/..%2Fsecrets").status_code == 404
    assert client.post("/sync/bring-in/not-an-id/undo").status_code == 404
    assert client.get("/sync/bring-in/history").json() == {"rows": []}
    assert json.loads(client.get("/sync/bring-in").content) == {}
