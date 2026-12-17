"""The public benchmark's second judge: the same answers, another judge, in a copy the reports read as a run."""
import json
from types import SimpleNamespace

import pytest

from benchmarks.public import report, second_judge


def _run(tmp_path):
    run = tmp_path / "run"
    unit = run / "units" / "u"
    unit.mkdir(parents=True)
    (run / "config.json").write_text(json.dumps({"dataset": "longmemeval-m", "paths": ["ask"], "sleep_model": "s",
                                                 "disambiguation_model": "d", "answer_model": "a", "judge_model": "haiku"}))
    qs = [{"qid": q, "question": f"{q}?", "answer": "Oslo", "category": "multi-session", "abstention": False}
          for q in ("q1", "q2", "q3")]
    (unit / "unit.json").write_text(json.dumps({"dataset": "longmemeval-m", "questions": qs}))
    (unit / "answers.jsonl").write_text("".join(json.dumps(
        {"key": f"{q}|ask", "qid": q, "path": "ask", "answer": a, "seconds": 1, "tokens": 300}) + "\n"
        for q, a in (("q1", "Oslo"), ("q2", "Bergen"), ("q3", ""))))
    (unit / "judgments.jsonl").write_text("".join(json.dumps(
        {"key": f"{q}|ask", "qid": q, "path": "ask", "category": "multi-session", "abstention": False,
         "correct": False, "f1": None}) + "\n" for q in ("q1", "q2", "q3")))
    return run


def _judge(replies):
    left = iter(replies)

    def judge(messages):
        reply = next(left)
        if reply is None:
            raise RuntimeError("no reply")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])
    return judge


def test_the_same_answers_get_a_second_score_and_the_run_is_left_alone(tmp_path):
    run = _run(tmp_path)
    before = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
    out = second_judge.view(run, "sonnet", 3)
    unit = out / "units" / "u"
    # q1: most votes say yes, with a lost call asked again; q2: most say no; q3 has no text, so no call and not right
    judge = _judge(["Yes", None, "No", "Yes", "No", "Yes", "No"])
    assert second_judge.judge_unit(unit, judge, 3, concurrency=1) == 0
    assert {p: p.read_bytes() for p in run.rglob("*") if p.is_file()} == before
    first, second = (report.summarize(d)["paths"]["ask"] for d in (run, out))
    assert (first["accuracy"], second["accuracy"]) == (0.0, 33.3) and second["ungraded"] == 0
    assert second["tokens"]["per_right"] == 900                               # its own rights, the same tokens
    assert second_judge.judge_unit(unit, _judge([]), 3, concurrency=1) == 0   # settled: nothing is judged twice


def test_a_vote_that_never_came_is_not_a_no(tmp_path):
    out = second_judge.view(_run(tmp_path), "sonnet", 3)
    unit = out / "units" / "u"
    judge = _judge(["Yes", None, None, None, "No", "No", "No"])
    assert second_judge.judge_unit(unit, judge, 3, concurrency=1) == 1
    assert report.summarize(out)["paths"]["ask"]["ungraded"] == 1             # shown as missing, never as wrong
    assert second_judge.judge_unit(unit, _judge(["Yes", "Yes", "No"]), 3, concurrency=1) == 0
    assert report.summarize(out)["paths"]["ask"]["ungraded"] == 0


def test_answers_changed_after_judging_are_refused(tmp_path):
    run = _run(tmp_path)
    second_judge.view(run, "sonnet", 3)
    assert second_judge.view(run, "sonnet", 3).name == "run.sonnet-x3"        # the same answers: judged on
    with (run / "units" / "u" / "answers.jsonl").open("a") as fh:
        fh.write(json.dumps({"key": "q3|ask", "qid": "q3", "path": "ask", "answer": "Oslo"}) + "\n")
    with pytest.raises(SystemExit, match="changed after they were judged"):
        second_judge.view(run, "sonnet", 3)
