"""G274: the re-telling counter reads what Cicada held from history, and only the person's own words. No model."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime

import pytest

from api.services.claims import Claim, write_claims
from benchmarks.retold import held, judge, run, turns


def _at(day: str) -> int:
    return int(datetime.fromisoformat(f"{day}T12:00:00+00:00").timestamp())


def _commit(bank, day: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_DATE": f"{day}T12:00:00+00:00", "GIT_COMMITTER_DATE": f"{day}T12:00:00+00:00"}
    subprocess.run(["git", "-C", str(bank), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(bank), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"],
                   check=True, env=env)


def _page(bank, *claims: Claim) -> None:
    (bank / "entities").mkdir(exist_ok=True)
    (bank / "entities" / "alpha-project.md").write_text(
        "---\nid: alpha-project\n---\n" + write_claims("# Alpha\n", list(claims)), encoding="utf-8")


def _claim(text: str, **kw) -> Claim:
    return Claim(id=kw.pop("id", "c1"), text=text, subject="alpha-project", predicate="uses", **kw)


def _episode(bank, name: str, body: str, *header: str) -> None:
    (bank / "episodes").mkdir(exist_ok=True)
    (bank / "episodes" / f"{name}.md").write_text(
        "\n".join(["---", f"id: {name}", *header, "---", body]) + "\n", encoding="utf-8")


CODE = ("source: claude-code", "harness: claude-code", "capture_kind: transcript")


@pytest.fixture
def bank(tmp_path):
    b = tmp_path / "bank"
    b.mkdir()
    subprocess.run(["git", "-C", str(b), "init", "-q"], check=True)
    (b / "episodes").mkdir()
    (b / "episodes" / ".keep").write_text("")
    return b


def test_a_claim_restated_later_is_still_held_before_the_restatement(bank):
    """``recorded_at`` moves to the day of a restatement; the history keeps the day Cicada first held it."""
    _page(bank, _claim("Alpha uses Postgres", recorded_at="2026-11-01", source_episodes=["ep_a"]))
    _commit(bank, "2026-11-01")
    _page(bank, _claim("Alpha uses Postgres", recorded_at="2026-11-20", source_episodes=["ep_a", "ep_b"]))
    _commit(bank, "2026-11-20")
    ledger = held.Held(list(held.read(bank)))
    found = ledger.search("Alpha uses Postgres", _at("2026-11-10"), episodes={"ep_b"}, session=None)
    assert [(c.text, c.first) for c in found] == [("Alpha uses Postgres", _at("2026-11-01"))]
    assert ledger.search("Alpha uses Postgres", _at("2026-10-30"), episodes={"ep_b"}, session=None) == []


def test_a_claim_removed_closed_or_from_the_same_conversation_is_not_held(bank):
    _page(bank, _claim("Alpha uses Postgres", source_episodes=["ep_a"]),
          _claim("Alpha uses Redis", id="c2", source_episodes=["ep_a"]))
    _commit(bank, "2026-11-01")
    _page(bank, _claim("Alpha uses Postgres", source_episodes=["ep_a"], valid_to="2026-11-05"))
    _commit(bank, "2026-11-05")
    ledger = held.Held(list(held.read(bank)))

    def texts(day, episodes):
        return sorted(c.text for c in ledger.search("Alpha uses Postgres Redis", _at(day), episodes=episodes, session=None))

    assert texts("2026-11-03", {"ep_z"}) == ["Alpha uses Postgres", "Alpha uses Redis"]
    assert texts("2026-11-06", {"ep_z"}) == []
    assert texts("2026-11-03", {"ep_a"}) == []


def test_a_pages_older_claims_count_from_its_ledger(bank):
    _page(bank)
    (bank / "entities" / "alpha-project.claims.jsonl").write_text(
        json.dumps({"id": "c9", "text": "Alpha ships on Fridays", "subject": "alpha-project"}) + "\n")
    _commit(bank, "2026-11-01")
    assert [c.page for c in held.read(bank)] == ["alpha-project"]


def test_a_page_still_in_yaml_reads_the_same_as_json_lines(bank):
    entry = "- id: {}\n  text: {}\n  subject: alpha-project\n  source_episodes: [ep_a]\n"
    page = bank / "entities" / "alpha-project.md"
    page.parent.mkdir()
    one, two = entry.format("c1", "Alpha uses Postgres"), entry.format("c2", "Alpha ships on Fridays")
    page.write_text(f"# Alpha\n\n```claims\n{one}```\n")
    _commit(bank, "2026-11-01")
    page.write_text(f"# Alpha\n\n```claims\n{one}{two}```\n")
    _commit(bank, "2026-11-02")
    _page(bank, _claim("Alpha ships on Fridays", id="c2", source_episodes=["ep_a"]))
    _commit(bank, "2026-11-03")
    got = {c.id: (c.since, c.until, c.first) for c in held.read(bank)}
    assert got == {"c1": (_at("2026-11-01"), _at("2026-11-03"), _at("2026-11-01")),
                   "c2": (_at("2026-11-02"), None, _at("2026-11-02"))}


def test_only_the_persons_own_messages_to_an_assistant_are_read(bank):
    _episode(bank, "ep_2026-11-02_001",
             "user: alpha uses postgres, remember that <pasted_content id=\"1\">the log says mysql</pasted_content>\n"
             "assistant: noted\nuser: ok thanks\nuser: > quoted line here from elsewhere\nand we ship alpha on fridays",
             *CODE, "session_id: s1", "timestamp: '2026-11-02T10:00:00+00:00'")
    _episode(bank, "ep_2026-11-02_002", "speaker:Bob: dinner is at nine tonight\nuser: see you there at nine then",
             "source: whatsapp", "timestamp: '2026-11-02T10:00:00+00:00'", "correspondent: {name: Bob, kind: person}")
    _episode(bank, "ep_2026-11-02_003", "user: You are worker one, read the brief and do it", *CODE, "session_id: s3",
             "timestamp: '2026-11-02T10:00:00+00:00'", "prompt_sources: {typed: 1}", "prompt_marks: [m1]")
    _episode(bank, "ep_2026-11-02_004", "user: start the worker for the brief now please", *CODE, "session_id: s4",
             "timestamp: '2026-11-02T11:00:00+00:00'", "prompt_sources: {typed: 1}", "prompt_marks: [m2]", "sent_marks: [m1]")
    rows, count = turns.read(bank)
    assert [(t.episode[-3:], t.text) for t in rows] == [
        ("001", "alpha uses postgres, remember that"), ("001", "and we ship alpha on fridays"),
        ("004", "start the worker for the brief now please")]
    assert rows[1].before == "noted"
    assert count.left_out == {"a session an agent drove": 1, "under 4 words of the person's own": 1}


def test_a_note_an_agent_saved_counts_from_the_day_it_was_saved(bank):
    _episode(bank, "ep_2026-11-03_001", "assistant: One pull request per feature. The person asked for it twice.",
             "source: agent-memory", "harness: claude-code", "evidence_kind: assistant", "origin_session_id: s1")
    _commit(bank, "2026-11-03")
    notes = held.Held(list(held.read_notes(bank)))
    ask = dict(episodes={"ep_z"}, limit=3)
    assert [n.first for n in notes.search("one pull request per feature", _at("2026-11-09"), session="s9", **ask)] == [
        _at("2026-11-03")]
    assert notes.search("one pull request per feature", _at("2026-11-02"), session="s9", **ask) == []
    assert notes.search("one pull request per feature", _at("2026-11-09"), session="s1", **ask) == []   # its own session


def test_a_long_message_is_read_whole_in_pieces():
    text = "Alpha ships on Fridays. " * 600
    parts = turns.pieces(text.strip())
    assert all(len(p) <= turns.PIECE_CHARS for p in parts)
    assert " ".join(parts).split() == text.split()


def test_a_statement_needs_its_exact_quote_and_a_match_needs_an_offered_note():
    batch = [{"text": "btw alpha uses Postgres now"}]
    reply = json.dumps({"told": [{"m": 1, "fact": "Alpha uses Postgres", "quote": "alpha uses postgres", "kind": "fact"},
                                 {"m": 1, "fact": "Alpha uses Redis", "quote": "alpha uses redis", "kind": "fact"},
                                 {"m": 4, "fact": "x", "quote": "alpha", "kind": "fact"}], "not_typed": [9]})
    told, agent, dropped = judge.read_tells(reply, batch)
    assert [t["fact"] for t in told] == ["Alpha uses Postgres"] and agent == [] and dropped == 2
    offered = [{"candidates": [{"page": "p", "text": "t"}]}] * 3
    got = judge.read_held(json.dumps({"answers": [{"s": 1, "verdict": "same", "notes": ["n1"]},
                                                  {"s": 2, "verdict": "same", "notes": ["n7"]}]}), offered)
    assert [g["verdict"] for g in got] == ["same", "part", "unread"]


def _told(key, turn, when, page="alpha-project", tier="claim", verdict="same"):
    note = {"tier": tier, "page": page, "id": "c1", "text": "t", "first": when - 5 * 86400}
    return {"key": key, "turn": turn, "episode": turn.split("#")[0], "when": when, "session": None,
            "assistant": "claude-code", "fact": "f", "quote": "q", "kind": "fact", "verdict": verdict, "notes": [note]}


def test_the_report_counts_a_fact_once_a_conversation_and_leaves_agents_out():
    when = _at("2026-11-10")
    ts = [{"key": k, "episode": k.split("#")[0], "when": when, "assistant": "claude-code"}
          for k in ("ep_1#1", "ep_1#3", "ep_2#1", "ep_3#1")]
    read = [{"key": t["key"], "not_typed": t["key"] == "ep_3#1"} for t in ts]
    rows = [_told("a", "ep_1#1", when), _told("b", "ep_1#3", when), _told("c", "ep_2#1", when, tier="conversation"),
            _told("d", "ep_3#1", when), _told("e", "ep_2#1", when, page="beta", verdict="part")]
    s = run.summary(read, ts, rows)
    assert s["all"] == {"messages": 3, "told": 4, "retold": 1, "from_a_note": 0, "retold_conversation_only": 1,
                        "messages_with_a_retold_fact": 1, "per_100_messages": 33.33, "share_of_told": 0.25}
    assert s["days_held_median"] == 5.0 and s["not_typed"] == 1
    assert "f" not in json.dumps(list(s["by_week"].values())[0]).split('"')


def test_the_steps_run_end_to_end_with_a_scripted_model(bank, tmp_path, monkeypatch):
    _page(bank, _claim("Alpha uses Postgres", source_episodes=["ep_2026-11-01_001"]))
    _commit(bank, "2026-11-01")
    _episode(bank, "ep_2026-11-08_001", "user: remember that alpha uses postgres, so write the query for it", *CODE,
             "session_id: s1", "timestamp: '2026-11-08T10:00:00+00:00'")
    _commit(bank, "2026-11-08")
    out = tmp_path / "out"

    def model(prompt):
        if "CASE 1" in prompt:
            assert "so write the query for it" in prompt
            return '{"answers": [{"c": 1, "why": "said to inform", "explains": true, "held": true}]}'
        if "STATEMENT" in prompt:
            assert "n1 [alpha-project] Alpha uses Postgres" in prompt
            return '{"answers": [{"s": 1, "verdict": "same", "notes": ["n1"]}]}'
        return '{"told": [{"m": 1, "fact": "Alpha uses Postgres", "quote": "alpha uses postgres", "kind": "fact"}]}'

    monkeypatch.setattr(judge, "plan_model", lambda name: model)
    for step in ("held", "turns", "tells", "match", "check", "tells", "match", "check", "report"):   # a second pass asks nothing again
        run.main([step, "--out", str(out), "--bank", str(bank)])
    assert len((out / "matched.jsonl").read_text().splitlines()) == 1
    s = run.summary(run._rows(out / "read.jsonl"), run._rows(out / "turns.jsonl"), run.checked(out))
    assert s["all"]["per_100_messages"] == 100.0 and s["days_held_median"] == 6.9


def test_the_live_bank_and_a_folder_in_a_repository_are_refused(bank, tmp_path):
    with pytest.raises(SystemExit, match="live bank"):
        run.check_bank(bank, live=bank)
    with pytest.raises(SystemExit, match="git checkout"):
        run.check_out(bank / "out")


def test_a_match_counts_only_once_checked_explained_and_really_held(tmp_path):
    rows = [_told(k, "ep_1#1", _at("2026-11-10")) for k in "abcd"]
    (tmp_path / "matched.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    said = [{"key": "a", "explains": True, "held": True}, {"key": "b", "explains": False, "held": True},
            {"key": "c", "explains": True, "held": False}]
    (tmp_path / "checked.jsonl").write_text("".join(json.dumps(r) + "\n" for r in said))
    assert [r["verdict"] for r in run.checked(tmp_path)] == ["same", "mentioned", "near", "unchecked"]
    with pytest.raises(ValueError):
        judge.read_check('{"answers": [{"c": 1, "explains": true}]}', [{}])
