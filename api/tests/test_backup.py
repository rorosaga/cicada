"""G282: backup to one of the person's own computers. The far side keeps dated versions only it can change (the keep
rule, a hard delete's commit map); the home has no route that removes one; a hard delete reaches every version; a
restore is a new memory, checked twice. Synthetic banks only."""
from __future__ import annotations

import json
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from api.services import backup, backup_store, hard_delete, recently_deleted
from api.tests.test_episode_forget import GONE, bank  # noqa: F401 - the shared synthetic bank
from api.tests.test_hard_delete import WORD, long_bank  # noqa: F401

BANK_ID = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_LOG_DIR", str(tmp_path / "home" / "logs"))
    # A runner with no git identity makes no commit at all (the delete's commits included): every test here has one.
    for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(key, "Test Run")
    for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, "test@example.invalid")
    return tmp_path / "home"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, check=True).stdout.decode()


def _repo(tmp_path: Path) -> Path:
    r = tmp_path / "mem"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    _git(r, "config", "user.email", "t@example.invalid")
    _git(r, "config", "user.name", "t")
    for i in range(3):
        (r / f"page-{i}.md").write_text(f"page {i}\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "first")
    return r


def _commit(r: Path, name: str, text: str) -> None:
    (r / name).write_text(text)
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", f"edit {name}")


def _take(r: Path, when: datetime, *, generation: int = 0) -> dict:
    """What the backup computer does each night: fetch what is new, then record the home's refs."""
    refs, branch = backup.refs_of(r)
    have = backup_store.tips(BANK_ID)
    bundle = r.parent / "in.bundle"
    known = [s for s in have if subprocess.run(["git", "cat-file", "-e", f"{s}^{{commit}}"], cwd=str(r)).returncode == 0]
    new = _git(r, "rev-list", "-n", "1", *refs.values(), *(f"^{s}" for s in known)).strip()
    if new:
        _git(r, "bundle", "create", "-q", str(bundle), *refs, *(f"^{s}" for s in known))
        backup_store.fetch_bundle(BANK_ID, bundle)
        bundle.unlink()
    return backup_store.add_version(BANK_ID, refs, branch=branch, name="mem", generation=generation, now=when)


def _objects(store: Path) -> bytes:
    return subprocess.run(["git", "cat-file", "--batch-all-objects", "--batch"], cwd=str(store),
                          capture_output=True).stdout.lower()


T0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)


# --------------------------------------------------------------------------- the keep rule

def test_the_keep_rule_keeps_seven_days_four_weeks_six_months_and_counts_versions_not_the_clock():
    stamps = [backup_store.stamp(T0 - timedelta(days=d)) for d in range(400)]
    kept = backup_store.keep_set(stamps)
    days = {s[:8] for s in kept}
    assert {backup_store.stamp(T0 - timedelta(days=d))[:8] for d in range(7)} <= days
    assert len(kept) <= 7 + 4 + 6 and len(kept) >= 12
    months = {s[:6] for s in kept}
    assert len(months) >= 6
    # A home that stopped sending a year ago: its last versions are still all kept, never aged away.
    old = [backup_store.stamp(T0 - timedelta(days=365 + d)) for d in range(5)]
    assert backup_store.keep_set(old) == set(old)
    # Two versions the same day: the newer one stays.
    same = [backup_store.stamp(T0), backup_store.stamp(T0 + timedelta(hours=2))]
    assert backup_store.keep_set(same, {"daily": 1, "weekly": 0, "monthly": 0, "recent": False}) == {same[1]}
    # ... but within the newest 24 hours every version stays: Back up now never replaces that morning's version.
    assert backup_store.keep_set(same) == set(same)


def test_the_keep_rule_runs_on_the_backup_computer_and_prunes_what_no_version_holds(tmp_path):
    r = _repo(tmp_path)
    # The first version holds a branch the home later drops: only that version reaches its objects.
    _git(r, "checkout", "-q", "-b", "side")
    _commit(r, "side.md", "onlyhere\n")
    _git(r, "checkout", "-q", "main")
    _take(r, T0)
    _git(r, "branch", "-q", "-D", "side")
    for d in range(1, 10):
        _commit(r, "page-0.md", f"draft {d}\n")
        _take(r, T0 + timedelta(days=d))
    assert len(backup_store.versions(BANK_ID)) == 10
    store = backup_store.bank_dir(BANK_ID) / "history.git"
    assert b"onlyhere" in _objects(store)
    gone = backup_store.apply_keep(BANK_ID, {"daily": 3, "weekly": 0, "monthly": 0, "recent": False})
    assert gone == 7 and len(backup_store.versions(BANK_ID)) == 3
    assert b"onlyhere" not in _objects(store)
    assert b"draft 1" in _objects(store)            # a kept version's history stays whole
    assert len(_git(store, "for-each-ref", "refs/v/").splitlines()) == 3


# --------------------------------------------------------------------------- damage on the home cannot reach a version

def test_a_rewritten_or_emptied_home_arrives_as_one_more_version_and_old_ones_stay_whole(tmp_path):
    r = _repo(tmp_path)
    first = _take(r, T0)
    # Damage: the home's history is replaced by one that deleted every page.
    _git(r, "checkout", "-q", "--orphan", "wiped")
    _git(r, "rm", "-q", "-rf", ".")
    (r / "empty.md").write_text("nothing\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "wiped")
    _git(r, "branch", "-M", "main")
    second = _take(r, T0 + timedelta(days=1))
    assert second["files"] == 1 and first["files"] == 3
    rows = {v["stamp"]: v for v in backup_store.versions(BANK_ID)}
    assert rows[first["stamp"]]["head"] == first["head"]
    out = backup_store.export(BANK_ID, first["stamp"], tmp_path / "restored")
    assert out["files"] == 3 and (tmp_path / "restored" / "page-2.md").read_text() == "page 2\n"


def test_the_home_has_no_route_that_changes_or_removes_a_version():
    """The rail: every backup route the home serves reads, or writes only the home's own state."""
    from api.routers import backup as routes

    for route in routes.router.routes:
        if "DELETE" in route.methods:
            assert route.path == "/backup/restore/{rid}"     # the finished restore line on this computer
    import inspect

    src = inspect.getsource(backup)
    for call in ("apply_keep", "_remove(", "apply_purge", "prune("):
        # The far side's changes run only inside the backup computer's own pass (`run_once`), never in a route body.
        assert call not in inspect.getsource(routes)
    assert "KEEP" not in json.dumps(backup.plan.__code__.co_names)   # the plan never carries keep counts
    assert "def run_once" in src


# --------------------------------------------------------------------------- a hard delete reaches every version

def test_an_emptying_reaches_every_version_through_its_commit_map(long_bank, tmp_path, monkeypatch):  # noqa: F811
    b = long_bank
    first = _take(b, T0)
    assert WORD in _objects(backup_store.bank_dir(BANK_ID) / "history.git")
    out = recently_deleted.delete(b, [GONE], forget=True)
    second = _take(b, T0 + timedelta(days=1))                      # in Recently Deleted: still in history
    got = hard_delete.empty(b, [out["entry"]])
    assert got["emptied"] == 1 and hard_delete.generation(b) == 1
    monkeypatch.setattr(backup, "banks_offered", lambda root=None: [{"id": BANK_ID, "name": "mem", "path": b}])
    record = backup.purge_record(BANK_ID, 1)
    assert record and record["mapping"] and record["replaced"]
    assert all(len(k) == 40 for k in record["mapping"])            # ids only
    bundle, folder = backup.build_pack(BANK_ID, [])
    backup_store.fetch_bundle(BANK_ID, bundle)
    res = backup_store.apply_purge(BANK_ID, 1, record)
    store = backup_store.bank_dir(BANK_ID) / "history.git"
    assert res["moved"] == 2 and res["objectsLeft"] == 0
    assert WORD not in _objects(store)
    assert b"compost note 7" in _objects(store)                    # everything else kept
    rows = {v["stamp"]: v for v in backup_store.versions(BANK_ID)}
    assert set(rows) == {first["stamp"], second["stamp"]}
    assert rows[second["stamp"]]["head"] == record["mapping"].get(second["head"], second["head"])
    assert not backup_store.needs_purge(BANK_ID, 1)
    backup_store.export(BANK_ID, first["stamp"], tmp_path / "back")   # an old version still opens whole


def test_a_map_that_would_empty_a_version_is_held_and_nothing_changes(tmp_path):
    r = _repo(tmp_path)
    for i in range(60):
        (r / f"more-{i}.md").write_text(f"{i}\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "more")
    v = _take(r, T0)
    _git(r, "checkout", "-q", "--orphan", "wiped")
    _git(r, "rm", "-q", "-rf", ".")
    (r / "x.md").write_text("x\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "wiped")
    wiped = _git(r, "rev-parse", "HEAD").strip()
    bundle = tmp_path / "w.bundle"
    _git(r, "bundle", "create", "-q", str(bundle), "wiped")
    backup_store.fetch_bundle(BANK_ID, bundle)
    with pytest.raises(backup_store.PurgeHeld):
        backup_store.apply_purge(BANK_ID, 1, {"mapping": {v["head"]: wiped}, "replaced": []})
    assert backup_store.versions(BANK_ID)[0]["head"] == v["head"]
    assert backup_store.needs_purge(BANK_ID, 1)


def test_a_version_no_map_can_reach_is_dropped_never_kept_holding_what_was_deleted(tmp_path):
    r = _repo(tmp_path)
    old = _take(r, T0)
    _commit(r, "page-1.md", "later\n")
    new = _take(r, T0 + timedelta(days=1), generation=1)
    res = backup_store.apply_purge(BANK_ID, 1, None)
    assert res["dropped"] == 1
    assert [v["stamp"] for v in backup_store.versions(BANK_ID)] == [new["stamp"]]
    assert old["stamp"] not in json.dumps(backup_store.meta(BANK_ID))


# --------------------------------------------------------------------------- the whole loop, and restore

@dataclass
class _Device:
    id: str
    name: str = "backup-box"
    kind: str = "full"


class _Home:
    """The home's routes, called in process with the backup computer's device (no network)."""

    def __init__(self, device):
        self.device = device

    def __call__(self, method, path, *, body=None, headers=None, timeout=None, to_file=None):
        from urllib.parse import parse_qs, urlsplit

        url = urlsplit(path)
        q = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        p = url.path
        try:
            if p == "/backup/device/plan":
                return 200, {}, backup.plan(self.device)
            backup.check_device(self.device)
            if p == "/backup/device/pack":
                bundle, folder = backup.build_pack(q["bank"], [s for s in q.get("have", "").split(",") if s])
                if bundle is None:
                    return 204, {}, None
                Path(to_file).write_bytes(bundle.read_bytes())
                return 200, {}, to_file
            if p == "/backup/device/purge":
                rec = backup.purge_record(q["bank"], int(q["gen"]))
                return (200, {}, rec) if rec else (404, {}, {"code": "no_map"})
            if p == "/backup/device/report":
                backup.take_report(self.device, json.loads(body))
                return 200, {}, {"ok": True}
            parts = p.split("/")
            if p.startswith("/backup/device/restore/") and parts[-2] == "part":
                return 200, {}, backup.take_part(self.device, parts[4], int(parts[-1]), body)
            if p.endswith("/done"):
                d = json.loads(body)
                return 200, {}, backup.finish_restore(self.device, parts[4], d["sha256"], d["size"])
            if p.endswith("/failed"):
                return 200, {}, backup.fail_restore(self.device, parts[4], json.loads(body)["problem"])
        except backup.Refused as exc:
            return exc.status, {}, {"code": exc.code}
        raise AssertionError(p)


@pytest.fixture
def paired(tmp_path, monkeypatch):
    root = tmp_path / "root"
    (root / "banks").mkdir(parents=True)
    r = _repo(tmp_path)
    device = _Device("dev_backup")
    monkeypatch.setattr(backup, "banks_offered", lambda root_=None: [{"id": BANK_ID, "name": "mem", "path": r}])
    monkeypatch.setattr(backup, "candidates", lambda: [{"id": device.id, "name": device.name}])
    monkeypatch.setattr(backup, "_root", lambda: root)
    monkeypatch.setattr(backup, "_device_name", lambda _id: "backup-box")
    return r, root, device


def test_off_by_default_and_only_the_chosen_computer_is_answered(paired):
    r, _root, device = paired
    assert backup.status_body()["on"] is False
    assert backup.plan(device) == {"you": False, "now": None, "banks": [], "restores": []}
    backup.set_place(device.id)
    assert backup.plan(device)["you"] is True
    for other in (None, _Device("dev_other")):
        with pytest.raises(backup.Refused):
            backup.check_device(other)
    with pytest.raises(backup.Refused):
        backup.set_place("dev_not_a_computer")


def test_a_night_a_purge_and_a_restore_end_to_end(paired):
    r, root, device = paired
    home = _Home(device)
    backup.set_place(device.id)
    # A version is due after 05:00 on this computer's own clock, so "morning" is local, whatever the zone.
    morning = datetime(2026, 12, 1, 6, 0).astimezone()
    got = backup.run_once(now=morning, request=home)
    assert got["you"] and not got["problems"]
    assert len(backup_store.versions(BANK_ID)) == 1
    # Not due again the same day; due the next.
    backup.run_once(now=morning + timedelta(hours=1), request=home)
    assert len(backup_store.versions(BANK_ID)) == 1
    _commit(r, "page-1.md", "next day\n")
    backup.run_once(now=morning + timedelta(days=1), request=home)
    rows = backup_store.versions(BANK_ID)
    assert len(rows) == 2
    status = backup.status_body()
    assert status["on"] and status["deviceName"] == "backup-box" and status["lastGood"]
    assert [len(b["versions"]) for b in status["banks"]] == [2]
    # Back up now: asked here, taken there, then cleared.
    backup.request_now()
    _commit(r, "page-2.md", "asked\n")
    backup.run_once(now=datetime.now(timezone.utc), request=home)
    assert len(backup_store.versions(BANK_ID)) == 3 and backup.place().get("now") is None
    # Restore the first night's version: a new memory beside this one, never over it.
    first = rows[-1]["stamp"]
    asked = backup.ask_restore(BANK_ID, first)
    backup.run_once(now=datetime.now(timezone.utc), request=home)
    done = backup.place()["restores"][asked["id"]]
    assert done["state"] == "ready", done
    restored = root / "banks" / done["memory"]
    assert (restored / "page-1.md").read_text() == "page 1\n"
    assert (r / "page-1.md").read_text() == "next day\n"
    reg = (root / "banks.yaml").read_text()
    assert done["memory"] in reg and BANK_ID not in reg


def test_a_damaged_restore_is_refused_and_makes_no_memory(paired, monkeypatch):
    r, root, device = paired
    home = _Home(device)
    backup.set_place(device.id)
    backup.run_once(now=T0.replace(hour=6), request=home)
    stamp = backup_store.versions(BANK_ID)[0]["stamp"]
    asked = backup.ask_restore(BANK_ID, stamp)
    backup.take_part(device, asked["id"], 0, b"not a bundle")
    with pytest.raises(backup.Refused):
        backup.finish_restore(device, asked["id"], "0" * 64, 12)
    assert backup.place()["restores"][asked["id"]]["state"] == "failed"
    assert not any((root / "banks").iterdir())


def test_low_space_keeps_no_new_version_and_says_so(paired, monkeypatch):
    r, _root, device = paired
    backup.set_place(device.id)
    import shutil as _sh

    monkeypatch.setattr(_sh, "disk_usage", lambda p: _sh._ntuple_diskusage(10, 10, 1))
    got = backup.run_once(now=T0.replace(hour=6), request=_Home(device))
    assert got["problems"] and backup_store.versions(BANK_ID) == []
    assert "space" in backup.status_body()["problem"]


def test_import_folds_a_plain_copy_in_as_one_dated_version(tmp_path):
    r = _repo(tmp_path)
    when = datetime(2026, 12, 14, 21, 13, tzinfo=timezone.utc)
    row = backup_store.import_folder(BANK_ID, r, name="mem", when=when)
    assert row["stamp"] == "20261214T211300Z" and row["files"] == 3


def test_a_device_token_may_not_choose_the_backup_or_restore_but_the_backup_computer_may_report():
    from api.services import auth

    device = _Device("dev_backup")
    for method, path in (("PUT", "/backup/place"), ("POST", "/backup/now"), ("POST", "/backup/restore")):
        assert auth._refusal(device, method, path, proven=True)          # noqa: SLF001 - the person's acts only
    for method, path in (("GET", "/backup/device/plan"), ("GET", "/backup/device/pack"),
                         ("POST", "/backup/device/report"), ("PUT", "/backup/device/restore/ab/part/0"),
                         ("POST", "/backup/device/restore/ab/done")):
        assert auth._refusal(device, method, path, proven=True) is None  # noqa: SLF001
    phone = _Device("dev_phone", kind="capture")
    assert auth._refusal(phone, "GET", "/backup/device/plan", proven=True)  # noqa: SLF001


def test_the_schedule_stops_and_starts_again(monkeypatch):
    passes = []
    monkeypatch.setattr(backup, "FIRST_S", 0)
    monkeypatch.setattr(backup, "run_once", lambda: passes.append(threading.current_thread()))

    def ran(thread, n=1):
        end = time.monotonic() + 10
        while passes.count(thread) < n and time.monotonic() < end:
            time.sleep(0.01)
        return passes.count(thread) >= n

    try:
        backup.start()
        first = backup._THREAD
        backup.start()
        assert backup._THREAD is first and ran(first), "one schedule, however often it is started"
        backup.stop()
        done = len(passes)
        assert not first.is_alive()
        backup.wake()
        assert len(passes) == done, "nothing runs once it has stopped"
        backup.start()
        assert backup._THREAD is not first and ran(backup._THREAD)
    finally:
        backup.stop()

