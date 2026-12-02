"""2026-12-02: what really waits for Sleep, and since when.

- A finished run's filed rows linger with its drain state; they are done, never waiting (`sleep_queue.waiting`). The
  phone's `GET /capture/queue` counted them ("59 waiting" beside the Mac's "9 to read").
- A conversation the run filed that then went on is waiting again, for its new part (state `waiting`, not `filed`).
- A waiting episode's age is its oldest UNREAD part (`episode_waiting.waiting_since`): the first turn after Sleep last
  read it (`read_at`, or for a read before the stamp its last `Sleep cycle` commit), so a session read last night and
  continued today is fresh, never "7d, overdue".
Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.services import bank_index, episode_waiting, markdown_parser, sleep_cycle, sleep_debt, sleep_drain


NOW = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)


def _session(start: str, read_at: str | None, turns: list[str], **extra) -> dict:
    fm = {"id": "ep_2026-11-24_001", "timestamp": start, "processed": False,
          "turns": [{"offset": i * 10, "ts": t, "speaker": "user"} for i, t in enumerate(turns)], **extra}
    if read_at:
        fm[episode_waiting.READ_AT] = read_at
    return fm


def test_never_read_waits_from_its_own_time():
    fm = _session("2026-11-24T18:00:00+00:00", None, ["2026-11-24T18:00:00+00:00", "2026-12-02T09:00:00+00:00"])
    assert episode_waiting.waiting_since(fm) == "2026-11-24T18:00:00+00:00"


def test_a_session_read_and_continued_waits_from_its_first_new_turn():
    fm = _session("2026-11-24T18:00:00+00:00", "2026-12-02T03:18:00+00:00",
                  ["2026-11-24T18:00:00+00:00", "2026-12-01T20:00:00+00:00",
                   "2026-12-02T09:30:00+00:00", "2026-12-02T12:00:00+00:00"])
    assert episode_waiting.waiting_since(fm) == "2026-12-02T09:30:00+00:00"
    # The tail's turns count too (`tail_turns`, `at`), and the oldest unread one wins.
    fm["tail_turns"] = [{"offset": 999, "at": "2026-12-02T08:00:00+00:00", "speaker": "user"}]
    assert episode_waiting.waiting_since(fm) == "2026-12-02T08:00:00+00:00"


def test_no_dated_new_turn_falls_back_to_the_last_capture_then_the_read():
    fm = _session("2026-11-24T18:00:00+00:00", "2026-12-02T03:18:00+00:00", [],
                  captured_at="2026-12-02T11:00:00+00:00")
    assert episode_waiting.waiting_since(fm) == "2026-12-02T11:00:00+00:00"
    fm.pop("captured_at")
    assert episode_waiting.waiting_since(fm) == "2026-12-02T03:18:00+00:00"


def test_a_read_episode_has_no_wait():
    fm = _session("2026-11-24T18:00:00+00:00", "2026-12-02T03:18:00+00:00", [], processed=True)
    assert episode_waiting.waiting_since(fm) is None


def test_sleep_stamps_when_it_read(tmp_path):
    path = tmp_path / "episodes" / "ep_2026-12-01_001.md"
    path.parent.mkdir(parents=True)
    markdown_parser.write(path, {"id": "ep_2026-12-01_001", "timestamp": "2026-12-01T10:00:00+00:00",
                                 "processed": False}, "user: A synthetic line.\n")
    assert sleep_cycle._mark_episodes_processed([{"id": "ep_2026-12-01_001", "filepath": path}]) == 1
    fm = markdown_parser.parse(path).frontmatter
    assert fm["processed"] is True and fm["processed_by"] == "sleep"
    assert datetime.fromisoformat(fm[episode_waiting.READ_AT]) > datetime.now(timezone.utc) - timedelta(minutes=1)


def _git(root, *args, env=None):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=env)


def test_a_read_before_the_stamp_is_found_in_the_banks_git(tmp_path):
    episode_waiting.forget()
    root = tmp_path / "bank"
    (root / "episodes").mkdir(parents=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    path = root / "episodes" / "ep_2026-11-24_001.md"
    markdown_parser.write(path, {"id": "ep_2026-11-24_001", "processed": True}, "user: A synthetic line.\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Sleep cycle 2026-12-02 (batch 1 of 1)")
    found = episode_waiting.legacy_reads(root, wait=True)
    assert "ep_2026-11-24_001" in found
    read = found["ep_2026-11-24_001"]
    fm = _session("2026-11-24T18:00:00+00:00", None,
                  ["2026-11-24T18:00:00+00:00", (read + timedelta(hours=2)).isoformat()])
    assert episode_waiting.waiting_since(fm, found) == episode_waiting._iso(read + timedelta(hours=2))
    episode_waiting.forget()


def test_overdue_counts_from_the_unread_part(tmp_path):
    memory = tmp_path / "bank"
    (memory / "episodes").mkdir(parents=True)
    markdown_parser.write(memory / "episodes" / "ep_2026-11-24_001.md",
                          {"id": "ep_2026-11-24_001", "timestamp": "2026-11-24T18:00:00+00:00", "source": "claude-code",
                           "origin": "claude-code", "processed": False,
                           episode_waiting.READ_AT: "2026-12-02T03:18:00+00:00",
                           "turns": [{"offset": 0, "ts": "2026-11-24T18:00:00+00:00", "speaker": "user"},
                                     {"offset": 9, "ts": "2026-12-02T12:00:00+00:00", "speaker": "user"}]},
                          "user: A synthetic line.\n")
    bank_index.invalidate()
    count, oldest_hours, _ = sleep_debt._count_and_oldest(memory, now=NOW.astimezone().replace(tzinfo=None))
    assert count == 1
    assert oldest_hours is not None and oldest_hours < 4   # three hours, not eight days


# --- the queue: a lingering finished run --------------------------------------------------------------------------


@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app
    from api.routers import devices as devices_router

    monkeypatch.setattr(devices_router, "_WRONG_CODES", None)
    memory = _bank(tmp_path)
    (memory / "episodes" / "ep_2026-09-01_001.md").unlink()
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, memory
    config.get_settings.cache_clear()
    sleep_cycle.get_sleep_state().drain = None


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _ep(memory, n, *, origin, processed, extra=None):
    ep_id = f"ep_2026-11-30_{n:03d}"
    fm = {"id": ep_id, "timestamp": f"2026-11-30T10:{n:02d}:00+00:00", "title": f"Item {n}", "source": origin,
          "origin": origin, "processed": processed, **(extra or {})}
    markdown_parser.write(memory / "episodes" / f"{ep_id}.md", fm, "user: A synthetic line.\n")
    return ep_id


def test_a_finished_runs_filed_rows_are_done_and_a_continued_one_waits(server):
    client, master, memory = server
    made = client.post("/devices/pairing", json={}, headers=_auth(master)).json()
    token = client.post("/pair", json={"code": made["code"], "name": "Phone A"}).json()["token"]
    filed = [_ep(memory, n, origin="claude-code", processed=True,
                 extra={"processed_by": "sleep", episode_waiting.READ_AT: "2026-12-02T03:00:00+00:00"})
             for n in range(1, 6)]
    went_on = _ep(memory, 6, origin="claude-code", processed=False,
                  extra={episode_waiting.READ_AT: "2026-12-02T03:00:00+00:00",
                         "turns": [{"offset": 0, "ts": "2026-11-30T10:06:00+00:00", "speaker": "user"},
                                   {"offset": 9, "ts": "2026-12-02T09:00:00+00:00", "speaker": "user"}]})
    new = _ep(memory, 7, origin="imessage", processed=False)
    bank_index.invalidate()
    ds = sleep_drain.DrainState(drain_id="sleep_done", frozen_ids=[*filed, went_on], batch_size=25, batch=1, batches=1)
    ds.filed_ids = {*filed, went_on}
    ds.origin_of = {i: "claude-code" for i in ds.filed_ids}
    ds.memory_path = memory
    sleep_cycle.get_sleep_state().drain = ds   # the run is over; its state lingers

    mac = client.get("/sleep/queue", headers=_auth(master)).json()
    states = {r["id"]: r["state"] for r in mac["items"]}
    assert all(states[i] == "filed" for i in filed)
    assert states[went_on] == "waiting" and states[new] == "waiting"
    assert mac["total"] == 7 and mac["waiting"] == 2
    row = next(r for r in mac["items"] if r["id"] == went_on)
    assert row["waitingSince"] == "2026-12-02T09:00:00+00:00"

    phone = client.get("/capture/queue", headers=_auth(token)).json()
    assert phone["total"] == 2
    assert {s["origin"]: s["count"] for s in phone["sources"]} == {"claude-code": 1, "imessage": 1}

    listed = client.get("/sleep/episodes", params={"processed": "false"}, headers=_auth(master)).json()
    since = {e["id"]: e.get("waitingSince") for e in listed}
    assert since[went_on] == "2026-12-02T09:00:00+00:00"
    assert since[new] == "2026-11-30T10:07:00+00:00"
