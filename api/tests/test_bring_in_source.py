"""G132 slice "bring-in" 3 (ruling 109): the second home is sealed, read and handed over as data; what lives outside
its bank moves with it (the tombstone as a second key set, the vault re-tokened); the kept history rides in the
home's packs. Two computers are two ``CICADA_HOME`` folders here. Synthetic pair only (`bring_in_pair`)."""
import re
import subprocess
from pathlib import Path

import pytest

from api import config
from api.services import (bank_index, bank_registry, bring_in, bring_in_apply, bring_in_source, delete_tombstone,
                          episode_ids, git_service, home_move, markdown_parser, page_redirects, phone_numbers,
                          recently_deleted, replica_guard, runtime_layout, sync_pack, sync_publish)
from api.tests.bring_in_pair import make_pair

HOME_A = {"id": "aaaaaaaa", "name": "Desk", "address": "https://desk.example"}
NUMBER = "+34 611 222 333"
WORD = "zorblaxquintet"


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True).stdout.strip()


class _Computers:
    def __init__(self, tmp: Path, monkeypatch):
        self.tmp, self.mp = tmp, monkeypatch
        self.a, self.b, self.facts = make_pair(tmp / "banks")

    def be(self, which: str) -> Path:
        """Run as computer ``a`` or ``b``: its own CICADA_HOME and its own bank."""
        bank = self.a if which == "a" else self.b
        self.mp.setenv("CICADA_HOME", str(self.tmp / f"home-{which}"))
        self.mp.setenv("CICADA_MEMORY_PATH", str(bank))
        config.get_settings.cache_clear()
        home_move._CACHE.clear()   # noqa: SLF001
        bring_in_apply._WCACHE.clear()   # noqa: SLF001
        bank_index.invalidate()
        page_redirects.invalidate()
        return bank


@pytest.fixture
def two(tmp_path, monkeypatch):
    for var in ("CICADA_REPLICA_OF", "CICADA_API_BASE", "CICADA_SYNC_PUBLISH", "CICADA_DEVICE_URL"):
        monkeypatch.delenv(var, raising=False)
    replica_guard.thaw()
    c = _Computers(tmp_path, monkeypatch)
    yield c
    for which in ("a", "b"):
        c.be(which)
        home_move._clear_handoff()   # noqa: SLF001
        bring_in_apply._close_window()   # noqa: SLF001
    config.get_settings.cache_clear()


def _b_extras(b: Path) -> str:
    """On B: a conversation that names a phone number (tokened in B's vault) and a tombstoned thing."""
    tid = phone_numbers.mint_many(b, [NUMBER])[NUMBER]
    eid = episode_ids.create_episode(b / "episodes", {"id": "ep_2025-01-15_001", "timestamp": "2025-01-15T10:00:00+00:00", "source": "test",
                                                      "session_id": "s-number", "processed": False},
                                     f"Me: call me at [number:{tid}] tomorrow\n")
    delete_tombstone.add(b, "rd_one", names=[WORD])
    subprocess.run(["git", "-C", str(b), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(b), "commit", "-qm", "extras"], check=True)
    return eid


def _bring_in(c: _Computers, *, extras: bool = True) -> dict:
    """The whole exchange, with the paired transport as direct calls: B seals and sends; A plans and applies."""
    b = c.be("b")
    if extras:
        _b_extras(b)
    sealed = bring_in_source.seal(b, HOME_A, "bi_t3")
    out = c.tmp / "b.bundle"
    assert bring_in_source.bundle(b, out) == sealed["sha"]
    sent = bring_in_source.stores(b)
    a = c.be("a")
    p = bring_in.plan(a, out, expected_sha=sealed["sha"], merge_id="bi_t3")
    bring_in_apply.receive_stores("bi_t3", sent)
    j = bring_in_apply.apply(a, "bi_t3", name="Laptop")
    return {"sealed": sealed, "plan": p, "journal": j, "sent": sent}


def test_from_seal_on_every_writer_of_b_refuses_and_its_git_never_moves(two):
    """Test 1, B's half: from the seal, every bank writer on B raises ReplicaReadOnly (``home_merging``), and B's
    .git does not change through the whole bring-in; called off, B admits again."""
    b = two.be("b")
    (b / "entities" / "hand-edit.md").write_text("---\nname: hand edit\n---\nunsaved\n")   # uncommitted work
    sealed = bring_in_source.seal(b, HOME_A, "bi_t3")
    assert _git(b, "status", "--porcelain") == ""                     # carried into B's own history first
    assert sealed["sha"] == _git(b, "rev-parse", "HEAD")
    assert replica_guard.blocks() and home_move.writes_closed() and home_move.closed_code() == "home_merging"
    with pytest.raises(replica_guard.ReplicaReadOnly) as refused:
        markdown_parser.write(b / "entities" / "x.md", {"name": "x"}, "body")
    assert refused.value.code == "home_merging" and "Desk" in str(refused.value)
    refs = _git(b, "show-ref")
    bring_in_source.bundle(b, two.tmp / "b.bundle")
    bring_in_source.stores(b)
    assert _git(b, "show-ref") == refs and _git(b, "rev-parse", "HEAD") == sealed["sha"]
    with pytest.raises(bring_in_source.SourceRefused):
        bring_in_source.seal(b, {**HOME_A, "id": "cccccccc"}, "another")      # another home: refused
    bring_in_source.finish(b, "aborted")
    assert not replica_guard.blocks() and not home_move.writes_closed()
    markdown_parser.write(b / "entities" / "x.md", {"name": "x"}, "body")


def test_numbers_are_retokened_and_no_digits_enter_the_bank(two):
    """Test 8: no run of 9+ digits from B's vault in any file of A's bank; every imported token resolves in A's vault;
    the merge folder keeps no digit after the stores step."""
    r = _bring_in(two)
    a = two.a
    digits = re.sub(r"\D", "", NUMBER)
    files = [f for f in a.rglob("*") if f.is_file() and ".git" not in f.parts]
    assert files and not [f for f in files if digits in re.sub(r"[\s().+-]", "", f.read_text(errors="ignore"))]
    held = {t for f in (a / "episodes").glob("*.md") for t in phone_numbers.token_ids(f.read_text())}
    assert held and set(phone_numbers.reveal(a, held)) == held
    assert r["journal"]["steps"]["stores"]["tokens"] == 1
    folder = Path(r["journal"]["folder"])
    assert not any(digits in re.sub(r"[\s().+-]", "", f.read_text(errors="ignore")) for f in folder.glob("*.json"))


def test_a_thing_deleted_on_b_stays_masked_on_a_and_undo_takes_the_key_set_back(two):
    """Test 9: a turn naming a thing tombstoned on B, captured on A after the bring-in, is masked; B's Recently
    Deleted arrives with its days; the whole undo takes both back."""
    b = two.be("b")
    recently_deleted._save(b, [{"id": "rd_one", "kind": "delete", "state": "deleted",   # noqa: SLF001
                                "at": "2026-12-01T10:00:00+00:00", "expires": "2026-12-31", "episodes": [],
                                "commits": []}])
    r = _bring_in(two)
    a = two.a
    masked, spans = delete_tombstone.mask_text(f"Me: what about the {WORD} again\n", delete_tombstone.index(a))
    assert spans and WORD not in masked
    carried = [e for e in recently_deleted.load(a) if e.get("mergedFrom") == "bi_t3"]
    assert len(carried) == 1 and carried[0]["expires"] == "2026-12-31"
    with pytest.raises(recently_deleted.RestoreRefused):
        recently_deleted.restore(a, carried[0]["id"])
    bring_in_apply.undo(a, "bi_t3")
    assert not delete_tombstone.mask_text(f"Me: the {WORD}\n", delete_tombstone.index(a))[1]
    assert not [e for e in recently_deleted.load(a) if e.get("mergedFrom")]
    assert r["journal"]["state"] == "done"


def test_the_kept_history_rides_in_the_pack_that_closes_the_bring_in_and_never_again(two):
    """Test 12: a copy of A fast-forwards across the bring-in with no special case and holds
    ``refs/cicada/merged/<bank id>``; a first copy gets it too; a later pack does not carry it again. A home move's
    target is such a copy, so the next home holds it."""
    a = two.be("a")
    pre = _git(a, "rev-parse", "HEAD")
    copy = two.tmp / "copy"
    subprocess.run(["git", "clone", "-q", str(a), str(copy)], check=True)
    r = _bring_in(two, extras=False)
    ref = f"refs/cicada/merged/{r['journal']['bankId']}"
    with replica_guard.applying():
        pack = sync_pack.build(a, have=pre)
        try:
            git_service.fast_forward_sync(copy, pack.path, expect=pack.sha)
        finally:
            pack.cleanup()
    assert _git(copy, "rev-parse", "HEAD") == _git(a, "rev-parse", "HEAD")
    assert _git(copy, "rev-parse", ref) == r["sealed"]["sha"]
    first = sync_pack.build(a)
    try:
        assert ref in subprocess.run(["git", "bundle", "list-heads", str(first.path)], capture_output=True,
                                     text=True).stdout
    finally:
        first.cleanup()
    markdown_parser.write(a / "entities" / "later.md", {"name": "later"}, "body")
    subprocess.run(["git", "-C", str(a), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(a), "commit", "-qm", "later"], check=True)
    later = sync_pack.build(a, have=r["journal"]["postHead"])
    try:
        assert ref not in subprocess.run(["git", "bundle", "list-heads", str(later.path)], capture_output=True,
                                         text=True).stdout
    finally:
        later.cleanup()


def test_b_follows_the_home_when_done_and_is_a_home_again_after_the_undo(two):
    """Design 4 and 5: done, B's bank is kept (marked brought in, never written) and this computer follows A; a whole
    undo on A makes B a home again at its frozen sha, its tree unchanged."""
    b = two.be("b")
    bank_registry.ensure_bank_ids(b)
    sealed = bring_in_source.seal(b, HOME_A, "bi_t3")
    tree = _git(b, "rev-parse", "HEAD^{tree}")
    bring_in_source.finish(b, "done", into=HOME_A, token="cic_dev_bbbbbbbb_" + "s" * 43, restart=False)
    home = runtime_layout.cicada_home()
    assert (home / runtime_layout.REPLICA_FILE).read_text().strip() == HOME_A["address"]
    assert not sync_publish.enabled() and not home_move.writes_closed()
    reg = bank_registry.load_registry(b)
    rec = next(r for r in reg["banks"].values() if isinstance(r, dict) and r.get(bring_in_source.BROUGHT_IN_KEY))
    assert rec[bring_in_source.BROUGHT_IN_KEY]["sha"] == sealed["sha"]
    bring_in_source.restore_home(b, restart=False)
    assert not (home / runtime_layout.REPLICA_FILE).exists() and sync_publish.enabled()
    assert _git(b, "rev-parse", "HEAD") == sealed["sha"] and _git(b, "rev-parse", "HEAD^{tree}") == tree
