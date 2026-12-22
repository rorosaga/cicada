"""G283, ruling 115, slice 2: what became of what a model wrote, read from the bank. Invented values only."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from api.services import merge_rejections, telemetry, training_outcomes as to
from api.services.claims import RETRACT_PREDICATE, Claim, write_claims

EP = "ep_2026-12-01_001"
AT = "2026-12-01T10:00:00.000+00:00"


def _claim(cid: str, text: str, **kw) -> Claim:
    base = dict(id=cid, text=text, subject="alpha-project", predicate="value-of-budget", object="900 euros",
                object_kind="literal", observer="agent", context="general", epistemic="explicit",
                source_trust="agent_extracted", confidence=0.6, valid_from="2026-12-01", recorded_at="2026-12-01",
                source_episodes=[EP], authored_by="haiku")
    return Claim(**{**base, **kw})


@pytest.fixture
def bank(tmp_path) -> Path:
    memory = tmp_path / "memory"
    for name in ("entities", "episodes", "inbox"):
        (memory / name).mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(memory)], check=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
        subprocess.run(["git", "-C", str(memory), "config", key, value], check=True)
    return memory


def _page(memory: Path, page: str, claims: list[Claim]) -> None:
    (memory / "entities" / f"{page}.md").write_text(
        f"---\nid: {page}\nname: {page}\ntype: project\n---\n" + write_claims("Prose.\n", claims), encoding="utf-8")


def _commit(memory: Path, body: str, day: str) -> str:
    subprocess.run(["git", "-C", str(memory), "commit", "-q", "--allow-empty", "-m", body], check=True,
                   env={**os.environ, "GIT_COMMITTER_DATE": day, "GIT_AUTHOR_DATE": day})
    return subprocess.run(["git", "-C", str(memory), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def _record(stage: str, reply, about: dict, at: str = AT, **kw) -> dict:
    return {"stage": stage, "at": at, "about": about, "output": {"content": json.dumps(reply)}, "error": None, **kw}


def _answered(memory: Path, item: str, at: str, **refs) -> None:
    telemetry.record(telemetry.UsageEvent(kind="resolution", stage="feedback", bank=memory.name, invocations=0,
                                          billing="free", ts=at, refs={"item_id": item, **refs}))


def _extraction(*values: str) -> dict:
    return _record("extraction", {"values": [{"entity": "Alpha Project", "attribute": "budget", "value": v} for v in values],
                                  "relationships": "not a list"}, {"episodes": [EP]})


def test_each_fact_of_an_extraction_gets_its_own_outcome(bank):
    text = "Alpha Project budget: {} euros".format
    _page(bank, "alpha-project", [
        _claim("c1", text(1)),
        _claim("c2", text(2), picked="2026-12-05"),
        _claim("c3", text(3), valid_to="2026-12-04", superseded_by="c9"),
        _claim("c4", text(4), valid_to="2026-12-04", superseded_by="r4"),
        _claim("r4", "misread", predicate=RETRACT_PREDICATE, object="c4", authored_by="claude-code"),
        _claim("c5", text(5), valid_to="2026-12-04", superseded_by="c1"),
        _claim("c6", text(6), source_episodes=["ep_2026-12-01_002"]),      # another conversation's fact, same step
        _claim("c9", "the person's own", source_trust="user_stated")])
    labels = to.Outcomes(bank).of(_extraction("1 euros", "2 euros", "3 euros", "4 euros", "5 euros", "6 euros", "7 euros"))
    assert {x["ref"]: (x["outcome"], x["by"]) for x in labels} == {
        "c1": ("kept", None), "c2": ("kept", "person"), "c3": ("corrected", "person"), "c4": ("retracted", "agent"),
        "c5": ("changed", None)}
    assert to.summary(labels) == "retracted"


def test_a_fact_a_check_named_is_followed_by_its_id(bank):
    _page(bank, "alpha-project", [_claim("c1", "x")])
    labels = to.Outcomes(bank).of(_record("value_match", {"answers": []}, {"claims": ["c1", "gone"], "pages": ["alpha-project"]}))
    assert labels == [{"of": "fact", "ref": "c1", "outcome": "kept", "by": None, "at": None}]


def test_a_question_settled_undone_and_answered_another_way(bank, monkeypatch):
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    later = "2026-12-02T10:00:00+00:00"
    _answered(bank, "inbox-001", "2026-11-01T10:00:00+00:00", option_key="b", action="pick")     # before it was asked
    _answered(bank, "inbox-002", later, by="sleep", action="answer")
    _answered(bank, "inbox-003", later, by="sleep", action="answer")
    _answered(bank, "inbox-003", "2026-12-03T10:00:00+00:00", by="person", action="undo")
    _answered(bank, "inbox-004", later, option_key="b", action="pick:b")
    _answered(bank, "inbox-005", later, option_key="a", action="pick:a")
    _answered(bank, "inbox-006", later, action="answer")
    _answered(bank, "inbox-007", later, action="skip")
    out = to.Outcomes(bank)

    def said(item, reply=None):
        got = out.of(_record("inbox_tend", reply or {"answered": True, "option": "a"}, {"questions": [item]}))
        return [(x["outcome"], x["by"]) for x in got]

    assert [said(f"inbox-00{n}") for n in range(1, 8)] == [
        [], [("kept", None)], [("undone", "person")], [("answered_differently", "person")], [("kept", "person")],
        [("answered", "person")], []]
    assert said("inbox-004", {"answered": False}) == []


def test_the_persons_word_on_a_pair_against_the_models(bank):
    merge_rejections.add_rejected(bank, "alpha", "alpha-project")
    merge_rejections.add_same(bank, "beta", "beta-garden")
    out = to.Outcomes(bank)
    one = out.of(_record("disambiguation", {"decision": "same"}, {"mention": ["alpha"], "pages": ["alpha-project"]}))
    assert [(x["ref"], x["outcome"]) for x in one] == [(["alpha", "alpha-project"], "answered_differently")]
    rows = {"decisions": [{"entry": 1, "decision": "same"}, {"entry": 2, "decision": "different"}]}
    two = out.of(_record("disambiguation", rows, {"mention": ["beta"], "pages": ["beta-garden", "gamma-press"]}))
    assert [(x["ref"][1], x["outcome"]) for x in two] == [("beta-garden", "kept")]


def test_a_pages_text_is_judged_until_the_step_writes_it_again(bank):
    _page(bank, "alpha-project", [])
    _page(bank, "beta-garden", [])
    first = _record("merge", {}, {"pages": ["alpha-project"]})
    second = _record("merge", {}, {"pages": ["alpha-project"]}, at="2026-12-03T10:00:00+00:00")
    other = _record("merge", {}, {"pages": ["beta-garden"]})
    _commit(bank, "Page fixed\n\nentities/alpha-project.md: edited (trigger: mcp/edit_page)", "2026-12-04T10:00:00+00:00")
    sha = _commit(bank, "Sleep\n\nentities/beta-garden.md: updated (trigger: sleep/merge)", "2026-12-04T11:00:00+00:00")
    _commit(bank, "Pinned\n\nentities/beta-garden.md: updated (trigger: user/companion_app)", "2026-12-04T12:00:00+00:00")
    out = to.Outcomes(bank, [first, second, other])
    assert [(x["outcome"], x["by"]) for r in (first, second, other) for x in out.of(r)] == [
        ("kept", None), ("corrected", "agent"), ("kept", None)]
    _commit(bank, f"Undone\n\nUndoes: {sha}", "2026-12-05T10:00:00+00:00")
    assert [x["outcome"] for x in to.Outcomes(bank).of(other)] == ["undone"]


def test_a_failed_call_and_an_unknown_one_have_no_label(bank):
    out = to.Outcomes(bank)
    assert out.of(_record("extraction", {}, {"episodes": [EP]}, error="EngineError")) == []
    assert out.of(_record("ask", "prose", {})) == [] and to.summary([]) is None


def test_reading_the_outcomes_writes_nothing(bank):
    _page(bank, "alpha-project", [_claim("c1", "x")])
    before = {p: p.stat().st_mtime_ns for p in bank.rglob("*") if p.is_file()}
    to.Outcomes(bank).of(_extraction("1 euros"))
    assert {p: p.stat().st_mtime_ns for p in bank.rglob("*") if p.is_file()} == before
