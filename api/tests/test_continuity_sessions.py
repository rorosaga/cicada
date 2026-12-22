"""G110 slice 1a T1: the session registry outside every bank (plan C3).

Synthetic banks and ids only. The registry holds ids, a cwd hash and times;
merges are monotone so an out-of-order writer cannot move a time backwards;
nothing is ever written inside a configured bank."""
from __future__ import annotations

import json
import os
import stat
import time
from datetime import datetime, timedelta, timezone

import pytest

from api.services import oslock
from api.tests import _clock
from api.services import continuity_sessions as cs
from api.tests._modes import has_mode

SID = "11111111-2222-4333-8444-555555555555"
SID2 = "22222222-2222-4333-8444-555555555555"
EP = "ep_2026-10-06_001"
#: Relative to now, so no test here ever falls out of the 30-day window.
pytestmark = pytest.mark.usefixtures("pinned_clock")

T0 = _clock.PINNED_NOW.replace(microsecond=0) - timedelta(hours=2)


def _t(minutes: int) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat()


@pytest.fixture
def env(tmp_path, monkeypatch):
    root = tmp_path / "memory"
    bank = root / "banks" / "alpha"
    (bank / "episodes").mkdir(parents=True)
    home = tmp_path / "home"
    monkeypatch.setenv("CICADA_HOME", str(home))
    return {"root": root, "bank": bank, "home": home, "paths": (root, bank)}


def _apply(env, events, *, sid=SID, harness="claude-code", deadline=None):
    return cs.apply(env["bank"], bank_paths=env["paths"], harness=harness, session_id=sid, events=events,
                    deadline=deadline)


def _get(env, sid=SID, harness="claude-code"):
    return cs.get(env["bank"], harness, sid, bank_paths=env["paths"])


def _file(env):
    return cs.continuity_home(env["paths"]) / f"{cs.bank_file_id(env['bank'])}.json"


def test_round_trip_and_merge_rules(env):
    assert _apply(env, {"started_at": _t(5), "cwd_hash": cs.cwd_hash("/home/example/alpha")}) == "ok"
    assert _apply(env, {"started_at": _t(0)}) == "ok"          # earlier start wins
    assert _apply(env, {"last_prompt_at": _t(20)}) == "ok"
    assert _apply(env, {"last_prompt_at": _t(10)}) == "ok"      # a late, older prompt
    assert _apply(env, {"continues": EP}) == "ok"
    assert _apply(env, {"continues": "ep_2026-10-06_002", "cwd_hash": cs.cwd_hash("/elsewhere")}) == "ok"
    row = _get(env)
    assert row["started_at"] == _t(0)
    assert row["last_prompt_at"] == _t(20)
    assert row["continues"] == EP                                                      # first write wins
    assert row["cwd_hash"] == cs.cwd_hash("/home/example/alpha")
    assert row["harness"] == "claude-code"


def test_invalid_values_never_reach_the_file(env):
    sentinel = "/home/example/SENTINEL-ROOT-alpha"
    assert _apply(env, {"started_at": "yesterday", "continues": "../../etc", "cwd_hash": sentinel,
                        "last_prompt_at": _t(0).replace("+00:00", "")}) == "ok"   # naive time: dropped
    assert _apply(env, {"cwd_hash": cs.cwd_hash(sentinel), "extra": "x", "started_at": _t(1)}) == "ok"
    text = _file(env).read_text()
    assert "SENTINEL" not in text and "etc" not in text and "extra" not in text and "yesterday" not in text
    assert _get(env) == {"harness": "claude-code", "cwd_hash": cs.cwd_hash(sentinel), "started_at": _t(1)}
    assert _apply(env, {"started_at": _t(0)}, sid="../bad") == "error"
    assert _apply(env, {"started_at": _t(0)}, harness="unknown-harness") == "error"


def test_unknown_keys_in_a_stored_file_are_dropped_on_read(env):
    _apply(env, {"started_at": _t(0)})
    data = json.loads(_file(env).read_text())
    key = f"claude-code:{SID}"
    data["rows"][key]["path"] = "/home/example/alpha"
    data["rows"]["claude-code:../x"] = {"harness": "claude-code"}
    _file(env).write_text(json.dumps(data))
    assert "path" not in _get(env)
    _apply(env, {"last_prompt_at": _t(1)})
    assert "/home" not in _file(env).read_text() and "../x" not in _file(env).read_text()


@pytest.mark.parametrize("where", ["root", "bank", "other_bank", "alias"])
def test_a_home_inside_any_configured_bank_is_refused(env, monkeypatch, tmp_path, where):
    other = env["root"] / "banks" / "beta"
    other.mkdir(parents=True)
    paths = (env["root"], env["bank"], other)
    if where == "alias":
        link = tmp_path / "alias"
        link.symlink_to(other, target_is_directory=True)
        home = link / "home"
    else:
        home = {"root": env["root"] / "h", "bank": env["bank"] / "h", "other_bank": other / "h"}[where]
    monkeypatch.setenv("CICADA_HOME", str(home))
    assert cs.continuity_home(paths) is None
    assert cs.apply(env["bank"], bank_paths=paths, harness="claude-code", session_id=SID,
                    events={"started_at": _t(0)}, deadline=None) == "unavailable"
    assert not home.exists()


def test_a_held_lock_answers_busy_within_the_deadline(env):
    _apply(env, {"started_at": _t(0)})
    lock = cs.continuity_home(env["paths"]) / f"{cs.bank_file_id(env['bank'])}.lock"
    fd = os.open(lock, os.O_RDWR)
    oslock.flock(fd, oslock.LOCK_EX)
    try:
        started = time.monotonic()
        assert _apply(env, {"last_prompt_at": _t(1)}, deadline=time.monotonic() + 0.05) == "busy"
        assert time.monotonic() - started < 0.2
    finally:
        os.close(fd)
    assert _apply(env, {"last_prompt_at": _t(1)}, deadline=time.monotonic() - 1) == "skipped"


def test_same_name_banks_in_two_roots_get_two_files(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    a = tmp_path / "r1" / "banks" / "alpha"
    b = tmp_path / "r2" / "banks" / "alpha"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    assert cs.bank_file_id(a) != cs.bank_file_id(b)
    assert cs.bank_file_id(a).startswith("alpha-")


def test_file_modes(env):
    _apply(env, {"started_at": _t(0)})
    home = cs.continuity_home(env["paths"])
    assert has_mode(home, 0o700)
    for f in home.iterdir():
        assert has_mode(f, 0o600), f.name
    assert not list(home.glob("*.tmp"))


def test_expiry_bounds_and_oversize(env, monkeypatch):
    _apply(env, {"started_at": (T0 - timedelta(days=31)).isoformat()}, sid=SID2)
    _apply(env, {"started_at": _t(0)})
    assert _get(env, sid=SID2) is None                                                   # expired
    monkeypatch.setattr(cs, "MAX_ROWS", 3)
    for i in range(4):
        _apply(env, {"started_at": _t(60 + i)}, sid=f"3333333{i}-2222-4333-8444-555555555555")
    rows = json.loads(_file(env).read_text())["rows"]
    assert len(rows) == 3 and f"claude-code:{SID}" not in rows                           # oldest evicted
    _file(env).write_bytes(b"x" * (cs.MAX_BYTES + 1))
    assert _get(env) is None
    assert _apply(env, {"started_at": _t(0)}) == "ok"


def test_errors_are_class_names_and_never_raise(env, monkeypatch):
    def boom(*a, **k):
        raise OSError("/home/example/secret-path")
    monkeypatch.setattr(cs, "_write", boom)
    assert _apply(env, {"started_at": _t(0)}) == "error"


def test_rows_for_cwd(env):
    h = cs.cwd_hash("/home/example/alpha")
    _apply(env, {"started_at": _t(0), "cwd_hash": h})
    _apply(env, {"started_at": _t(0), "cwd_hash": cs.cwd_hash("/x")}, sid=SID2)
    rows = cs.rows_for_cwd(env["bank"], h, bank_paths=env["paths"])
    assert [r["session_id"] for r in rows] == [SID] and rows[0]["harness"] == "claude-code"


def test_bank_paths_for_lists_the_root_and_every_bank(tmp_path):
    from api.services import bank_registry

    root = tmp_path / "memory"
    root.mkdir()
    bank_registry.create_bank(root, "beta", seed_owner=False)
    paths = cs.bank_paths_for(root)
    assert root in paths and bank_registry.bank_dir(root, "beta") in paths


# --- fix round 1, finding 3: a symlinked final component is never followed ------


@pytest.mark.parametrize("which", ["json", "lock"])
def test_a_symlinked_registry_file_is_never_followed(env, which):
    _apply(env, {"started_at": _t(0)})
    home = cs.continuity_home(env["paths"])
    victim = env["bank"] / "victim.md"
    victim.write_text("bank page")
    os.chmod(victim, 0o644)
    name = f"{cs.bank_file_id(env['bank'])}.{'json' if which == 'json' else 'lock'}"
    (home / name).unlink()
    (home / name).symlink_to(victim)
    status = _apply(env, {"last_prompt_at": _t(5)})
    # Refused, never followed: the bank file keeps its bytes and its mode, and the link stays as planted.
    assert status == "error"
    assert has_mode(victim, 0o644) and victim.read_text() == "bank page"
    assert (home / name).is_symlink()


def test_a_symlinked_registry_json_is_never_read(env):
    home = cs.continuity_home(env["paths"])
    outside = env["root"].parent / "outside.json"
    outside.write_text(json.dumps({"schema": 1, "rows": {f"claude-code:{SID}": {"started_at": _t(0)}}}))
    (home / f"{cs.bank_file_id(env['bank'])}.json").symlink_to(outside)
    assert _get(env) is None


@pytest.mark.skipif(os.name == "nt", reason="Windows has no FIFOs")
def test_a_fifo_in_place_of_the_registry_is_refused_without_blocking(env):
    home = cs.continuity_home(env["paths"])
    os.mkfifo(home / f"{cs.bank_file_id(env['bank'])}.json")
    started = time.monotonic()
    assert _get(env) is None
    assert time.monotonic() - started < 1


# --- working now (ruling 119, slice 2) ---------------------------------------


def _working(env, minutes: int):
    return [(r["session_id"], r["since"]) for r in cs.working(env["bank"], now=T0 + timedelta(minutes=minutes))]


def test_a_session_works_from_a_prompt_to_the_end_of_its_turn(env):
    assert _working(env, 0) == [] and cs.working_stamp(env["bank"]) == "0"
    assert not env["home"].exists(), "asking creates nothing"
    _apply(env, {"started_at": _t(0)})
    assert _working(env, 1) == [], "a session nobody has asked anything is not at work"
    _apply(env, {"last_prompt_at": _t(1)})
    assert _working(env, 2) == [(SID, _t(1))]
    cs.apply(env["bank"], bank_paths=env["paths"], harness="claude-code", session_id=SID, events={"ended_at": _t(5)}, deadline=None)
    assert _working(env, 6) == []
    _apply(env, {"last_prompt_at": _t(7)})
    cs.apply(env["bank"], bank_paths=env["paths"], harness="claude-code", session_id=SID, events={"ended_at": _t(4)}, deadline=None)
    assert _working(env, 8) == [(SID, _t(7))], "an older end that arrives late ends nothing"


def test_a_turn_with_no_sign_of_its_end_stops_counting_at_the_cap_with_nothing_written(env):
    _apply(env, {"last_prompt_at": _t(0)})
    before = _file(env).read_bytes()
    assert _working(env, 29) == [(SID, _t(0))] and _working(env, 30) == []
    assert _file(env).read_bytes() == before


def test_an_agent_working_alone_for_hours_stays_at_work_while_its_tools_are_heard(env):
    _apply(env, {"last_prompt_at": _t(0)})
    for minute in range(20, 200, 20):
        _apply(env, {"seen_at": _t(minute)})
    assert _working(env, 209) == [(SID, _t(0))], "since the prompt, not since the last tool"
    assert _working(env, 210) == []
    _apply(env, {"ended_at": _t(185)})
    _apply(env, {"seen_at": _t(186)})
    assert _working(env, 187) == [], "a word that comes in late does not bring an ended turn back"
    _apply(env, {"seen_at": _t(1)}, sid=SID2)
    assert _get(env, sid=SID2) is None, "nor does it make a session"


def test_the_change_signal_moves_when_work_starts_and_ends_and_on_nothing_else(env, monkeypatch):
    monkeypatch.setattr(cs, "WORKING_CAP", timedelta(days=3650))   # the stamp reads the real clock
    _apply(env, {"last_prompt_at": _t(0)})
    busy = cs.working_stamp(env["bank"])
    assert busy != "0"
    _apply(env, {"started_at": _t(0)}, sid=SID2)
    assert cs.working_stamp(env["bank"]) == busy, "another session's start is not work"
    cs.apply(env["bank"], bank_paths=env["paths"], harness="claude-code", session_id=SID, events={"ended_at": _t(1)}, deadline=None)
    assert cs.working_stamp(env["bank"]) == "0"


def test_an_end_makes_no_row_and_an_app_that_never_tells_one_is_never_at_work(env):
    assert cs.apply(env["bank"], bank_paths=env["paths"], harness="codex", session_id=SID, events={"ended_at": _t(0)}, deadline=None) == "ok"
    assert _get(env, harness="codex") is None
    other = next(h for h in cs.HARNESSES if h not in cs.WORKING_HARNESSES)
    _apply(env, {"last_prompt_at": _t(0)}, harness=other)
    assert _working(env, 1) == []
