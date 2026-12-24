"""The Sleep page's year (G125, owner 2026-12-22): what came in per day and from where, whether Sleep ran, what a day
changed and cost. Real git, a made-up bank, no model."""
from __future__ import annotations

import asyncio
import subprocess
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from api.services import handshake, markdown_parser, sleep_consolidated, sleep_days, sleep_history, telemetry, when

BODY = "entities/alpha-project.md: create (source: ep_a, trigger: sleep/extraction)\n\nCicada-Author: model-a"


def _git(bank, *args, at="2026-10-07T12:00:00+00:00"):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args], cwd=bank, check=True,
                   capture_output=True, env={"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
                                             "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at})
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=bank, capture_output=True, text=True).stdout.strip()


def _episode(bank, stem, at, origin, **extra):
    markdown_parser.write(bank / "episodes" / f"{stem}.md",
                          {"id": stem, "timestamp": at, "source": "test", "origin": origin, "processed": True,
                           "title": f"Title {stem}", **extra}, "body")


@pytest.fixture
def bank(tmp_path, monkeypatch):
    from api.config import get_settings
    from api.main import app

    memory = tmp_path / "memory"
    (memory / "entities").mkdir(parents=True)
    (memory / "episodes").mkdir()
    (memory / "entities" / "alpha-project.md").write_text("---\ntype: project\n---\nbody\n")
    _episode(memory, "ep_a", "2026-10-08T15:00:00+00:00", "telegram-chats")
    _episode(memory, "ep_b", "2026-10-08T16:00:00+00:00", "claude-code")
    _episode(memory, "ep_c", "2026-10-08T17:00:00+00:00", "claude-code")
    # 02:30 UTC on the 10th is still the 9th in the person's zone.
    _episode(memory, "ep_late", "2026-10-10T02:30:00+00:00", "claude-code")
    _episode(memory, "ep_old", "2026-05-12T15:00:00+00:00", "chatgpt-export")
    _episode(memory, "ep_own", "2026-10-08T18:00:00+00:00", "sleep")
    _episode(memory, "ep_gone", "2026-10-08T19:00:00+00:00", "claude-code", deleted=True)
    _git(memory, "init", "-q")
    _git(memory, "add", "-A")
    _git(memory, "commit", "-q", "-m", "Capture 2026-10-07")
    monkeypatch.setattr(handshake, "local_timezone", lambda: "America/Caracas")
    settings = get_settings()
    monkeypatch.setattr(type(settings), "memory_path", property(lambda self: memory))
    sleep_days._walks.clear()
    monkeypatch.setattr(sleep_days, "start_warm", lambda memory_path: None)
    sleep_days._counts.clear()
    app.dependency_overrides[get_settings] = lambda: settings
    yield memory
    app.dependency_overrides.pop(get_settings, None)


@pytest.fixture
def client(bank):
    from api.main import app

    return TestClient(app)


def _year(client, **params):
    return client.get("/sleep/days", params={"end": "2026-10-12", **params}).json()


def test_the_year_counts_each_day_by_source_in_the_persons_zone(client):
    year = _year(client)
    days = {d["day"]: d for d in year["days"]}
    assert days["2026-10-08"]["count"] == 3
    assert days["2026-10-08"]["sources"] == {"telegram-chats": 1, "claude-code": 2}
    assert days["2026-10-09"]["count"] == 1 and "2026-10-10" not in days
    assert year["sources"][0] == {"origin": "claude-code", "count": 3}
    assert (year["began"], year["first"]) == ("2026-10-07", "2026-05-12")


def test_a_day_sleep_ran_is_marked_and_a_decay_pass_is_not_one(client, bank):
    assert not any(d["runs"] for d in _year(client)["days"])
    _git(bank, "commit", "-q", "--allow-empty", "-m", "Sleep cycle 2026-10-08\n\n" + BODY, at="2026-10-09T03:00:00+00:00")
    _git(bank, "commit", "-q", "--allow-empty", "-m", "Sleep cycle 2026-10-11 (decay)", at="2026-10-11T12:00:00+00:00")
    # The new commits are read on top of the walk already kept.
    assert [d["day"] for d in _year(client)["days"] if d["runs"]] == ["2026-10-08"]


def test_the_saves_of_one_run_are_one_run(client, bank):
    for i, (at, batch) in enumerate([("08T12", 1), ("08T13", 2), ("08T20", 1), ("09T05", 2), ("09T15", None)]):
        _git(bank, "commit", "-q", "--allow-empty", "-m", "Sleep cycle 2026-10-08" + (f" (batch {batch} of 2)" if batch else ""),
             at=f"2026-10-{at}:00:00+00:00")
    # The second run crossed midnight for the person, so it ran on both days.
    assert {d["day"]: d["runs"] for d in _year(client)["days"] if d["runs"]} == {"2026-10-08": 2, "2026-10-09": 2}


def test_a_new_conversation_is_counted_without_a_restart(client, bank):
    before = {d["day"]: d["count"] for d in _year(client)["days"]}
    _episode(bank, "ep_new", "2026-10-11T15:00:00+00:00", "telegram-chats")
    assert {d["day"]: d["count"] for d in _year(client)["days"]} == {**before, "2026-10-11": 1}


def test_a_rewritten_history_is_walked_again(client, bank):
    _git(bank, "commit", "-q", "--allow-empty", "-m", "Sleep cycle 2026-10-08\n\n" + BODY, at="2026-10-08T12:00:00+00:00")
    assert any(d["runs"] for d in _year(client)["days"])
    _git(bank, "commit", "-q", "--amend", "--allow-empty", "-m", "Capture 2026-10-08", at="2026-10-08T12:00:00+00:00")
    assert not any(d["runs"] for d in _year(client)["days"])


def test_a_day_before_this_memory_began_is_not_known(client):
    day = client.get("/sleep/days/2026-05-12").json()
    assert (day["known"], day["count"], day["history"], day["cost"]) == (False, 1, [], None)
    assert client.get("/sleep/days/2026-10-09").json()["known"] is True


def _call(monkeypatch, bank, *events):
    monkeypatch.setattr(telemetry, "read_events", lambda start=None, end=None: list(events))


def _event(at="2026-10-08T15:00:00Z", *, bank="memory", cost=None, billing="usage", tokens=10):
    return telemetry.UsageEvent(kind="llm_call", ts=at, bank=bank, input_tokens=tokens, cost_usd=cost, billing=billing,
                                equiv_cost_usd=1.5 if billing == "subscription" else cost, refs={"cycle_id": "c1"})


def test_a_days_cost_is_what_was_charged_that_day(client, bank, monkeypatch):
    _call(monkeypatch, bank, _event(cost=0.25), _event(cost=0.5),
          _event(cost=9, bank="another"), _event("2026-10-10T15:00:00Z", cost=9),
          _event("2026-10-09T03:00:00Z", cost=0.05),               # still the 8th for the person
          _event(tokens=0))                                        # a call that failed before it was answered
    assert client.get("/sleep/days/2026-10-08").json()["cost"] == {
        "chargedUsd": 0.8, "onPlan": False, "onThisMac": False, "unpriced": 0}


def test_a_plans_day_has_no_price(client, bank, monkeypatch):
    _call(monkeypatch, bank, _event(billing="subscription"))
    assert client.get("/sleep/days/2026-10-08").json()["cost"] == {
        "chargedUsd": None, "onPlan": True, "onThisMac": False, "unpriced": 0}


def test_an_answered_call_without_a_price_makes_the_day_partial(client, bank, monkeypatch):
    _call(monkeypatch, bank, _event(cost=0.2), _event())
    assert client.get("/sleep/days/2026-10-08").json()["cost"]["unpriced"] == 1


def test_a_day_with_no_call_on_record_has_no_cost(client, bank, monkeypatch):
    _call(monkeypatch, bank)
    assert client.get("/sleep/days/2026-10-08").json()["cost"] is None


def test_the_day_carries_its_consolidations_as_the_history_lists_them(client, bank):
    commit = _git(bank, "commit", "-q", "--allow-empty", "-m", "Sleep cycle 2026-10-08\n\n" + BODY,
                  at="2026-10-08T12:00:00+00:00")
    history = client.get("/sleep/days/2026-10-08").json()["history"]
    assert [h["commitHash"] for h in history] == [commit]
    listed = next(h for h in client.get("/sleep/history").json() if h["commitHash"] == commit)
    assert {k: v for k, v in history[0].items() if not k.startswith("entities")} == \
        {k: v for k, v in listed.items() if not k.startswith("entities")}
    # The history classified the commit, so the day now has its page counts too.
    sleep_days._walks.clear()
    assert client.get("/sleep/days/2026-10-08").json()["history"][0] == listed


def _run(bank, commit, batch=1, ts="2026-10-08T12:00:03Z", name=None):
    return telemetry.UsageEvent(kind="sleep_run", ts=ts, bank=name or bank.name, refs={
        "commit": commit, "batch": batch, "batches": 2, "drain_id": "run_a", "usage_tagged": True})


def test_a_click_never_classifies_a_commit_and_the_pass_ahead_does(client, bank, monkeypatch):
    commit = _git(bank, "commit", "-q", "--allow-empty", "-m", "Sleep cycle 2026-10-08\n\n" + BODY,
                  at="2026-10-08T12:00:00+00:00")
    from api.services import commit_changes
    asked = []
    real = commit_changes.classify_commit

    async def spy(memory_path, sha):
        asked.append(sha)
        return await real(memory_path, sha)

    monkeypatch.setattr(commit_changes, "classify_commit", spy)
    assert client.get("/sleep/days/2026-10-08").json()["history"] and asked == []
    monkeypatch.setattr(sleep_days, "REST", 0)
    assert asyncio.run(sleep_days.warm(bank)) == 1 and asked == [commit]
    assert asyncio.run(sleep_days.warm(bank)) == 0, "remembered: nothing is read twice"
    assert asyncio.run(sleep_consolidated.remembered(bank, commit))


def test_a_run_finds_its_commits_again_after_the_history_was_rewritten(bank):
    commits = [("b" * 40, when.parse_instant("2026-10-08T12:10:00Z"), 2), ("a" * 40, when.parse_instant("2026-10-08T12:00:00Z"), 1)]
    rows = [_run(bank, "0" * 40), _run(bank, "1" * 40, 2, "2026-10-08T12:10:04Z"),
            _run(bank, "a" * 40), _run(bank, "2" * 40, 1, "2026-10-08T18:00:00Z"), _run(bank, "3" * 40, name="another")]
    got = [e.refs["commit"][0] for e in sleep_history.rejoin(rows, commits, bank.name)]
    assert got == ["a", "b", "a", "2", "3"], "by save and instant; no match and another bank's row stay as they were"
    assert rows[0].refs["commit"] == "0" * 40, "the ledger's cached rows are not changed"


def test_one_sources_items_are_the_ones_counted(client):
    answer = client.get("/sleep/days/2026-10-08/items", params={"origin": "claude-code", "limit": 1})
    assert answer.headers["x-total-count"] == "2" and [r["id"] for r in answer.json()] == ["ep_c"]
    rest = client.get("/sleep/days/2026-10-08/items", params={"origin": "claude-code", "offset": 1}).json()
    assert [r["id"] for r in rest] == ["ep_b"]
    both = client.get("/sleep/days/2026-10-08/items", params={"origin": ["claude-code", "telegram-chats"]})
    assert both.headers["x-total-count"] == "3"


@pytest.mark.parametrize("path", ["/sleep/days?end=2026-10-12", "/sleep/days/2026-10-08",
                                  "/sleep/days/2026-10-08/items?origin=claude-code"])
def test_an_unchanged_answer_is_not_sent_twice(client, path):
    etag = client.get(path).headers["etag"]
    assert client.get(path, headers={"If-None-Match": etag}).status_code == 304


def test_a_day_that_is_no_day_is_refused(client):
    assert client.get("/sleep/days/yesterday").status_code == 400


def test_the_zone_is_the_machines(bank):
    assert sleep_days.episode_day({"timestamp": "2026-10-10T02:30:00Z"}, ZoneInfo("America/Caracas")).isoformat() == "2026-10-09"
