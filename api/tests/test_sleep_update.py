"""A long Sleep makes room for an update and goes on by itself (`sleep_update`, G294).

What must hold: nothing read twice, no commit half done, what the run owed still done, once, and never a loop. The
restart is a new ``_PROCESS`` and an empty Sleep state over the same files."""
from __future__ import annotations

import asyncio
import json
import re
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from drain_harness import episode_ids, git, install, seed_bank, settings, waiting

from api import main
from api.config import get_settings
from api.services import (
    agent_engine, home_move, keep_awake, run_finish, sleep_cycle, sleep_paused, sleep_run_prefs, sleep_runs, sleep_spend,
    sleep_update as up,
)
from api.services.connections import registry as registry_module

IDS = episode_ids(9)


class FakeScheduler:
    def __init__(self):
        self.jobs = {}

    def add_job(self, func, trigger, id=None, args=None, **kw):
        self.jobs[id] = SimpleNamespace(func=func, at=trigger.run_date.timestamp(), args=args, kw=kw)

    def remove_job(self, id):
        self.jobs.pop(id)


def _idle():
    s = sleep_cycle.get_sleep_state()
    s.status, s.drain, s.drain_run, s.cancel_requested, s.error = "idle", None, False, False, None


@pytest.fixture(autouse=True)
def sched(monkeypatch):
    _idle()
    up.reset_for_tests()
    registry_module.reset_registry()
    fake = FakeScheduler()
    up.bind(fake)
    monkeypatch.setattr(keep_awake, "may_start_scheduled", lambda: True)
    monkeypatch.setattr(keep_awake, "switch_on", lambda _s: False)
    yield fake
    up.bind(None)
    up.reset_for_tests()
    registry_module.reset_registry()
    _idle()
    main.app.dependency_overrides.clear()


def _cfg(memory, **kw):
    return settings(memory, sleep_max_episodes_per_cycle=3, **kw)


def _ask_in(cfg, *batches, version="v2"):
    """An updater that asks while each of these batches reads."""
    async def hook(batch_no, _episodes):
        if batch_no in batches:
            assert up.ask(cfg, f"{version}.{batch_no}") == {"state": "soon", "why": None}
    return hook


def _run(cfg, cid="sleep_u", user=True, **kw):
    asyncio.run(sleep_cycle.run(cfg, cid, user_triggered=user, drain=True, **kw))
    return sleep_cycle.get_sleep_state()


def _restart(monkeypatch):
    """The process is gone and another one starts over the same files."""
    _idle()
    up.reset_for_tests()
    monkeypatch.setattr(up, "_PROCESS", f"another-{time.time_ns()}")


def _go_on(cfg, monkeypatch, sched):
    monkeypatch.setattr("api.config.get_settings", lambda: cfg)
    job = sched.jobs[up.JOB_ID]
    asyncio.run(job.func(*job.args))
    return sleep_cycle.get_sleep_state()


def _bank(memory):
    """Every file of the bank as committed, with a clean tree. Only the clock time of a read differs between two runs."""
    assert git(memory, "status", "--porcelain") == ""
    return {p: re.sub(r"(?m)^read_at: .*$", "read_at: -", git(memory, "show", f"HEAD:{p}"))
            for p in git(memory, "ls-files").split() if p != "_state.md"}


@pytest.mark.parametrize("once", [False, True])
@pytest.mark.parametrize("stop_in", [1, 2, 3])
def test_a_run_makes_room_and_ends_as_one_that_never_stopped(tmp_path, monkeypatch, sched, stop_in, once):
    extra = {"sleep_finish_once": once}
    plain_rig = install(monkeypatch)
    plain = _cfg(seed_bank(tmp_path / "plain", IDS), **extra)
    _run(plain)

    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path / "room", IDS), **extra)
    memory = cfg.memory_path
    rig.on_extract = _ask_in(cfg, stop_in)
    state = _run(cfg)
    if stop_in == 3 and not once:      # its last batch: the run is over, there is nothing to stop
        assert sleep_paused.load(memory) is None and rig.tail
        return
    rec = sleep_paused.get_paused(memory)
    assert state.status == "idle" and rec["reason"] == "update" and state.error is None
    assert len(waiting(memory)) == 9 - 3 * stop_in and git(memory, "status", "--porcelain") == ""
    assert rig.tail == [], "not the run's end: its upkeep waits for it"
    assert sleep_runs.load(memory)["runs"]["sleep_u"]["state"] == "paused"

    _restart(monkeypatch)
    assert up.at_start(cfg) and sched.jobs[up.JOB_ID].at <= time.time() + up.GO_ON_S + 1   # a second for the clock's own steps
    state = _go_on(cfg, monkeypatch, sched)

    assert rig.extract_batches == plain_rig.extract_batches, "nothing read twice, nothing left out"
    assert rig.link_calls == plain_rig.link_calls and rig.tail == plain_rig.tail
    assert sum(1 for c in rig.prune_calls if c.get("decay")) == sum(1 for c in plain_rig.prune_calls if c.get("decay"))
    assert _bank(memory) == _bank(plain.memory_path)
    assert state.drain.finished and state.drain.filed == 9 and state.drain.drain_id == "sleep_u"
    assert sleep_paused.load(memory) is None and sched.jobs == {}
    run = sleep_runs.load(memory)["runs"]["sleep_u"]
    assert run["state"] == "finished" and [p["reason"] for p in run["pauses"]] == ["update"] and run["pauses"][0]["to"]


def test_what_a_run_had_done_is_not_done_again(tmp_path, monkeypatch, sched):
    """Every field of the block comes back, whichever door the run goes on by."""
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))
    rig.on_extract = _ask_in(cfg, 1)
    _run(cfg)
    rec = sleep_paused.get_paused(cfg.memory_path)
    left = waiting(cfg.memory_path)[-2:]
    rec["update"].update(links_ran=True, policy_ran=True, returned_saves=left, finish_seen=["a-page"],
                         finish_failed={"b-page": ["h1"]})
    rec["decay_ran"] = True
    state = _run(cfg, "sleep_u2", continue_from=rec)
    ds = state.drain
    assert ds.links_ran and ds.policy_ran and rig.link_calls == 0 and not any(c.get("decay") for c in rig.prune_calls)
    assert waiting(cfg.memory_path) == left and ds.returned_saves == left, "saves already left to the pile are not read"
    assert ds.finish_seen >= {"a-page"} and ds.finish_failed == {"b-page": {"h1"}}


def test_the_spending_limit_is_the_runs_not_each_legs(tmp_path, monkeypatch):
    first = sleep_spend.SpendGuard(5.0)
    first.reserve_usd = 0.75
    first.observe(3.0)
    first.note_filed(3)
    kept = json.loads(json.dumps(first.carry()))
    second = sleep_spend.SpendGuard(5.0)
    second.reserve_usd = 0.75
    second.restore(kept)
    assert second.spent_usd == 3.0 and second.batch_size(25) == first.batch_size(25)
    second.observe(1.9)
    second.note_filed(1)
    assert second._per_conversation == pytest.approx(1.9), "the first leg's spend is not charged to the next batch"
    second.end_reading()
    assert not second.is_reached()
    second.observe(0.2)
    assert second.is_reached()


def test_a_scheduled_run_goes_on_as_one(tmp_path, monkeypatch, sched):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))
    rig.on_extract = _ask_in(cfg, 1)
    _run(cfg, user=False)
    seen = []
    from api.services import engine_select
    real = engine_select.resolve_settings

    async def spy(s, *, user_triggered=True, **kw):
        seen.append(user_triggered)
        return await real(s, user_triggered=user_triggered, **kw)

    monkeypatch.setattr(engine_select, "resolve_settings", spy)
    _restart(monkeypatch)
    up.at_start(cfg)
    state = _go_on(cfg, monkeypatch, sched)
    assert state.drain.started_by == "schedule" and seen and not any(seen), "ruling 4: never as the person's own run"
    assert waiting(cfg.memory_path) == []


def test_an_options_change_waits_for_the_next_run(tmp_path, monkeypatch, sched):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, episode_ids(25)))
    reg = registry_module.get_registry(settings(None))
    sleep_run_prefs.write(reg, batch_size=10)
    rig.on_extract = _ask_in(cfg, 1)
    _run(cfg)
    sleep_run_prefs.write(reg, batch_size=50)
    _go_on(cfg, monkeypatch, sched)
    assert [len(b) for b in rig.extract_batches] == [10, 10, 5]


# --------------------------------------------------------------------------- never a loop


def test_no_update_came_so_it_goes_on_and_does_not_stop_for_that_version_again(tmp_path, monkeypatch, sched):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))

    async def hook(batch_no, _eps):
        got = up.ask(cfg, "broken")
        assert got == ({"state": "soon", "why": None} if batch_no == 1 else {"state": "wait", "why": "tried"})

    rig.on_extract = hook
    _run(cfg)
    assert sched.jobs[up.JOB_ID].at == pytest.approx(time.time() + up.HOLD_S, abs=20)
    assert sched.jobs[up.JOB_ID].kw["misfire_grace_time"] is None, "a Mac asleep at that moment goes on when it wakes"
    _go_on(cfg, monkeypatch, sched)
    assert waiting(cfg.memory_path) == [] and len(rig.extract_batches) == 3 and sched.jobs == {}


def test_the_updater_that_gave_up_lets_it_go_on_at_once(tmp_path, monkeypatch, sched):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))
    rig.on_extract = _ask_in(cfg, 1)
    _run(cfg)
    assert up.ask(cfg, "v3") == {"state": "go", "why": None}, "it asks again right before anything moves"
    assert sleep_paused.get_paused(cfg.memory_path)["update"]["versions"] == ["v2.1", "v3"]
    assert up.release(cfg) and sched.jobs[up.JOB_ID].at <= time.time() + 2
    assert _go_on(cfg, monkeypatch, sched).drain.finished
    assert up.release(cfg) is False


@pytest.mark.parametrize("updates,version,why", [
    (None, "a", None),
    ({"count": 1, "last_at": 1000, "versions": ["a"]}, "a", "tried"),
    ({"count": 1, "last_at": 1000, "versions": ["a"]}, "b", "too_soon"),
    ({"count": 1, "last_at": 1000 - up.GAP_S, "versions": ["a"]}, "b", None),
    ({"count": up.MAX_UPDATES, "last_at": 1, "versions": ["a"]}, "b", "used"),
    ({"count": 1, "last_at": 9000, "versions": ["a"]}, "b", None),   # the clock went back: the count still bounds it
])
def test_how_often_one_run_makes_room(updates, version, why):
    assert up.refused(updates, version, now=1000) == why


def test_a_second_update_in_the_same_night(tmp_path, monkeypatch, sched):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, episode_ids(12)))
    monkeypatch.setattr(up, "GAP_S", 0)
    rig.on_extract = _ask_in(cfg, 1, 2)
    _run(cfg)
    _restart(monkeypatch)
    up.at_start(cfg)
    _go_on(cfg, monkeypatch, sched)
    rec = sleep_paused.get_paused(cfg.memory_path)
    assert rec["reason"] == "update" and rec["update"]["count"] == 2 and len(waiting(cfg.memory_path)) == 6
    assert up.JOB_ID in sched.jobs, "the second stop has its own wait"
    _restart(monkeypatch)
    up.at_start(cfg)
    _go_on(cfg, monkeypatch, sched)
    assert waiting(cfg.memory_path) == [] and len(rig.extract_batches) == 4


def test_how_often_it_made_room_outlives_another_pause(tmp_path, monkeypatch, sched):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, episode_ids(12)))

    async def hook(batch_no, _eps):
        if batch_no == 1:
            up.ask(cfg, "v2")
        if batch_no == 2:
            sleep_cycle.request_cancel()
        if batch_no == 3:
            assert up.ask(cfg, "v2") == {"state": "wait", "why": "tried"}

    rig.on_extract = hook
    _run(cfg)
    _go_on(cfg, monkeypatch, sched)
    rec = sleep_paused.get_paused(cfg.memory_path)
    assert rec["reason"] == "user" and rec["updates"]["count"] == 1 and "update" not in rec
    _run(cfg, "sleep_hand", continue_from=rec)
    assert waiting(cfg.memory_path) == []


def test_a_run_waits_fifteen_minutes_in_all_however_often_an_updater_asks(tmp_path, monkeypatch, sched):
    _rig, cfg = _stopped(tmp_path, monkeypatch)
    stopped_at = sleep_paused.get_paused(cfg.memory_path)["paused_at_ts"]
    assert up.HOLD_S == 15 * 60
    monkeypatch.setattr(up, "_now", lambda: stopped_at + 10 * 60)
    assert up.ask(cfg, "v8") == {"state": "go", "why": None}
    at = sched.jobs[up.JOB_ID].at
    assert at == pytest.approx(stopped_at + up.HOLD_S, abs=2), "asking again never makes the wait longer"
    monkeypatch.setattr(up, "_now", lambda: stopped_at + up.HOLD_S - up.LAST_GO_S + 1)
    assert up.ask(cfg, "v9") == {"state": "wait", "why": "used"} and sched.jobs[up.JOB_ID].at == at


def test_switched_off_no_run_stops_and_one_that_did_goes_on(tmp_path, monkeypatch, sched):
    from api.services.auth import cicada_home

    rig, cfg = _stopped(tmp_path, monkeypatch)
    cicada_home().mkdir(parents=True, exist_ok=True)
    (cicada_home() / up.OFF_FILE).touch()
    at = sched.jobs[up.JOB_ID].at
    assert up.ask(cfg, "v3") == {"state": "wait", "why": "off"} and sched.jobs[up.JOB_ID].at == at
    seen = []

    async def hook(_batch_no, _eps):
        seen.append(up.ask(cfg, "v4"))

    rig.on_extract = hook
    assert _go_on(cfg, monkeypatch, sched).drain.finished
    assert seen and all(got == {"state": "wait", "why": "off"} for got in seen)


def test_switched_off_after_the_ask_the_run_does_not_stop(tmp_path, monkeypatch, sched):
    from api.services.auth import cicada_home

    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))

    async def hook(batch_no, _eps):
        if batch_no == 1:
            assert up.ask(cfg, "v2")["state"] == "soon"
            cicada_home().mkdir(parents=True, exist_ok=True)
            (cicada_home() / up.OFF_FILE).touch()

    rig.on_extract = hook
    assert _run(cfg).drain.finished and waiting(cfg.memory_path) == []


def test_an_updater_told_to_go_is_never_met_by_a_run_that_was_starting(tmp_path, monkeypatch, sched):
    rig, cfg = _stopped(tmp_path, monkeypatch)
    real = up._why_not

    async def slow(*args):
        got = await real(*args)
        assert up.ask(cfg, "v3") == {"state": "go", "why": None}
        return got

    monkeypatch.setattr(up, "_why_not", slow)
    _go_on(cfg, monkeypatch, sched)
    assert len(rig.extract_batches) == 1 and sched.jobs[up.JOB_ID].at > time.time() + up.HOLD_S - 60


def _stopped(tmp_path, monkeypatch, *, user=True, change=None):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))
    rig.on_extract = _ask_in(cfg, 1)
    _run(cfg, user=user)
    rec = dict(sleep_paused.get_paused(cfg.memory_path))
    if change:
        change(rec)
        sleep_paused.save(cfg.memory_path, rec)
    _restart(monkeypatch)
    up.at_start(cfg)
    return rig, cfg


@pytest.mark.parametrize("user", [True, False])
@pytest.mark.parametrize("why,change", [
    ("format", lambda r: r["update"].update(format=99)),
    ("too_late", lambda r: r.update(paused_at_ts=int(time.time()) - up.MAX_AGE_S - 60)),
    ("engine_changed", lambda r: r.update(engine_label="another")),
    ("kept_failing", lambda r: r["update"].update(tries=up.MAX_TRIES)),
])
def test_a_run_that_cannot_go_on_says_why_and_loses_nothing(tmp_path, monkeypatch, sched, why, change, user):
    rig, cfg = _stopped(tmp_path, monkeypatch, user=user, change=change)
    _go_on(cfg, monkeypatch, sched)
    rec = sleep_paused.get_paused(cfg.memory_path)
    assert len(rig.extract_batches) == 1 and len(waiting(cfg.memory_path)) == 6 and sched.jobs == {}
    assert sleep_paused.to_wire(rec)["update"] == {"goes_on": False, "blocked": why}
    assert sleep_paused.schedule_may_replace(rec) is (not user), "a scheduled one is the next night's, the person's is theirs"
    _run(cfg, "sleep_hand", continue_from=rec)     # Continue still works
    assert waiting(cfg.memory_path) == []


def test_a_night_with_the_lid_closed_goes_on_in_the_morning(tmp_path, monkeypatch, sched):
    _rig, cfg = _stopped(tmp_path, monkeypatch, change=lambda r: r.update(paused_at_ts=int(time.time()) - 8 * 3600))
    assert _go_on(cfg, monkeypatch, sched).drain.finished


def test_something_else_running_is_waited_out(tmp_path, monkeypatch, sched):
    rig, cfg = _stopped(tmp_path, monkeypatch, user=False)
    sleep_cycle.get_sleep_state().status = "running"
    _go_on(cfg, monkeypatch, sched)
    assert up.waiting(sleep_paused.get_paused(cfg.memory_path)) and sched.jobs[up.JOB_ID].at > time.time() + 60
    _idle()
    monkeypatch.setattr(keep_awake, "may_start_scheduled", lambda: False)     # a closed laptop's few-second wake
    _go_on(cfg, monkeypatch, sched)
    assert len(rig.extract_batches) == 1 and up.JOB_ID in sched.jobs
    monkeypatch.setattr(home_move, "sleep_closed", lambda: True)
    _go_on(cfg, monkeypatch, sched)
    assert sleep_paused.get_paused(cfg.memory_path)["update"]["blocked"] == "moved"


def test_a_start_that_never_reads_is_tried_three_times(tmp_path, monkeypatch, sched):
    rig, cfg = _stopped(tmp_path, monkeypatch)

    async def dies(*_a, **_k):
        _idle()

    monkeypatch.setattr(sleep_cycle, "run", dies)
    for n in range(1, up.MAX_TRIES + 1):
        _go_on(cfg, monkeypatch, sched)
        assert sleep_paused.get_paused(cfg.memory_path)["update"]["tries"] == n and up.JOB_ID in sched.jobs
    _go_on(cfg, monkeypatch, sched)
    assert sleep_paused.get_paused(cfg.memory_path)["update"]["blocked"] == "kept_failing" and sched.jobs == {}


def test_a_run_cut_while_it_reads_again_is_an_ordinary_restart(tmp_path, monkeypatch, sched):
    """A new version that takes the process down with it: the run is not started over by itself."""
    rig, cfg = _stopped(tmp_path, monkeypatch)

    async def cut(_n, _eps):
        raise SystemExit

    rig.on_extract = cut
    with pytest.raises(SystemExit):
        _go_on(cfg, monkeypatch, sched)
    _restart(monkeypatch)
    assert sleep_paused.recover_after_restart(cfg.memory_path) == "paused"
    assert sleep_paused.get_paused(cfg.memory_path)["reason"] == "restart" and up.at_start(cfg) is False


# --------------------------------------------------------------------------- the other pauses keep their own


@pytest.mark.parametrize("by,reason", [("user", "user"), ("five_hour", "plan_window")])
def test_a_pause_of_the_persons_or_the_plans_wins_over_an_update(tmp_path, monkeypatch, sched, by, reason):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))

    async def hook(batch_no, eps):
        if batch_no == 2:
            up.ask(cfg, "v2")
            if by == "user":
                sleep_cycle.request_cancel()
                return None
            agent_engine.trip_breaker("Your plan's 5-hour window is full.", resets_at=int(time.time()) + 3600, kind=by)
            return [e["id"] for e in eps]

    rig.on_extract = hook
    _run(cfg)
    rec = sleep_paused.get_paused(cfg.memory_path)
    assert rec["reason"] == reason and "update" not in rec and sched.jobs == {}
    assert not up.asked() and rig.tail, "the run ended as it always did"


def test_pause_pressed_while_the_update_goes_in_keeps_it_paused(tmp_path, monkeypatch, sched):
    rig, cfg = _stopped(tmp_path, monkeypatch, user=False)
    main.app.dependency_overrides[get_settings] = lambda: cfg
    assert TestClient(main.app).post("/sleep/cancel").json()["status"] == "paused"
    rec = sleep_paused.get_paused(cfg.memory_path)
    assert rec["reason"] == "user" and sched.jobs == {} and up.at_start(cfg) is False
    assert not sleep_paused.schedule_may_replace(rec, time.time() + 9e6), "a person's Pause is never the schedule's"
    assert "update" not in sleep_paused.to_wire(rec)
    assert TestClient(main.app).post("/sleep/cancel").json()["status"] == "not_running"
    _run(cfg, "sleep_hand", continue_from=rec)
    assert waiting(cfg.memory_path) == [] and len(rig.extract_batches) == 3


def test_an_updater_that_went_away_stops_nothing(tmp_path, monkeypatch, sched):
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))

    async def hook(batch_no, _eps):
        if batch_no == 1:
            up.ask(cfg, "v2")
            up._asked["at"] -= up.ASK_FRESH_S + 1

    rig.on_extract = hook
    assert _run(cfg).drain.finished and sleep_paused.load(cfg.memory_path) is None


# --------------------------------------------------------------------------- with nothing to install


def test_a_night_with_no_update_writes_what_it_always_wrote(tmp_path, monkeypatch, sched):
    """The run's own file holds no word of this, running or paused, so an older version reads it as before."""
    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))
    seen = []

    async def hook(batch_no, _eps):
        seen.append(sleep_paused.load(cfg.memory_path))
        if batch_no == 3:
            sleep_cycle.request_cancel()

    rig.on_extract = hook
    _run(cfg)
    for rec in [*seen, sleep_paused.load(cfg.memory_path)]:
        assert not {"update", "updates"} & set(rec)


def test_what_a_run_leaves_for_the_next_version_has_a_number(tmp_path, monkeypatch, sched):
    """A key that changes here changes what another version reads: a new meaning of an old one needs a new ``FORMAT``."""
    _rig, cfg = _stopped(tmp_path, monkeypatch)
    rec = sleep_paused.get_paused(cfg.memory_path)
    assert up.FORMAT == 1 and up.READS == {1}
    assert set(rec["update"]) == {"format", "by", "from", "count", "last_at", "versions", "tries", "blocked", *up.CARRIED}
    assert set(rec) == {
        "run_id", "started_by", "phase", "frozen_ids", "frozen", "filed", "calls", "committed_batches", "batch",
        "batch_size", "requeued", "requeued_ids", "skipped", "attempts", "timeout_attempts", "first_run", "owner_beliefs",
        "engine_label", "engine_model", "elapsed_ms", "paused_ms", "options", "totals", "decay_ran", "auto_continue",
        "auto_used", "updates", "reason", "engine_kind", "offline_cause", "sentence", "resets_at", "limit", "paused_at",
        "paused_at_ts", "can_continue", "update"}
    assert (run_finish.OWED_FILE, run_finish.HABITS, run_finish.QUESTIONS, run_finish.ASKED, run_finish.REPEATS_KEY,
            run_finish.CHECKED_KEY) == ("finish_owed.json", "habits", "questions", "asked", "repeats_owed",
                                        "repeats_checked")


# --------------------------------------------------------------------------- the door


def test_the_door(tmp_path, monkeypatch, sched):
    from api.services import auth

    rig = install(monkeypatch)
    cfg = _cfg(seed_bank(tmp_path, IDS))
    main.app.dependency_overrides[get_settings] = lambda: cfg
    client = TestClient(main.app)
    assert client.post("/sleep/update/ask", json={"version": "a"}).json() == {"state": "go", "why": None}
    assert client.post("/sleep/update/done").json()["state"] == "none"
    assert auth._master_only("/sleep/update/ask", "POST") and not auth._master_only("/sleep/trigger", "POST")
    said = {}

    async def hook(batch_no, _eps):
        if batch_no == 1:
            said["ask"] = up.ask(cfg, "v2")
            said["waiting"] = up.asked()

    rig.on_extract = hook
    _run(cfg)
    assert said == {"ask": {"state": "soon", "why": None}, "waiting": True}
    body = client.get("/sleep/status").json()
    assert body["status"] == "idle" and body["updateWaiting"] is False and body["drain"]["active"] is False
    assert body["paused"]["reason"] == "update" and body["paused"]["update"] == {"goesOn": True, "blocked": None}
    s = sleep_cycle.get_sleep_state()
    s.status, s.drain_run = "running", False
    assert client.post("/sleep/update/ask", json={"version": "b"}).json() == {"state": "wait", "why": "ending"}
