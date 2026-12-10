"""Corrected gold in the public benchmark (G274): the blind reader never shows a gold before the first answer, a change
is applied without touching the set, and a run reports both scores with the original first."""
import json
from types import SimpleNamespace

import pytest

from benchmarks.public import gold, gold_read, judges, report

Q = {"qid": "c:q1", "question": "Where did she go?", "answer": "Rome", "category": "single-hop", "category_id": 4,
     "abstention": False, "evidence": ["D1:1"], "question_date": None}


def _change(**kw):
    return {"qid": "c:q1", "question": Q["question"], "original": "Rome", "kind": "wrong_value", "corrected": "Oslo",
            "also_accepted": [], "reason": "", "evidence": [], "searched": {}, **kw}


def _unit(dataset="locomo", **q):
    return {"unit_id": "c", "dataset": dataset, "owner": {"name": "alice-example"},
            "other": {"name": "bob-example", "kind": "person"}, "clock": "2023-05-09T10:00:00+00:00",
            "sessions": [{"source_id": "bench:c:session-1", "date": "2023-05-08T10:00:00+00:00", "title": "t",
                          "turns": [{"speaker": "user", "text": "I flew to Oslo.\nIt was cold.", "dia_id": "D1:1", "ts": ""},
                                    {"speaker": "other", "text": "Nice “trip”!", "dia_id": "D1:2", "ts": ""}]}],
            "questions": [{**Q, **q}]}


def test_the_first_prompt_holds_no_gold_and_no_hint_of_one():
    sitting = {"name": "c", "unit": _unit(answer="GOLD-XYZ"), "questions": _unit(answer="GOLD-XYZ")["questions"]}
    first = gold_read.answer_prompt(sitting)
    assert "Where did she go?" in first and "I flew to Oslo." in first
    assert "GOLD-XYZ" not in first and "single-hop" not in first and "c:q1" not in first
    assert "GOLD-XYZ" in gold_read.check_prompt(sitting)


def test_the_gold_is_asked_only_after_the_answer_is_on_disk(tmp_path, monkeypatch):
    sitting = {"name": "q_abs", "unit": _unit(), "questions": _unit()["questions"]}
    seen = []

    def claude(prompt, schema, folder, log, model, resume=""):
        seen.append((resume, (tmp_path / "q_abs.json").is_file(), folder))
        rows = [{"id": "1", "verdict": "keep", "evidence": []}]
        return {"answers": rows, "checks": rows}, "s1"

    monkeypatch.setattr(gold_read, "_claude", claude)
    gold_read.sit(sitting, tmp_path, "m")
    assert [(r, saved) for r, saved, _ in seen] == [("", False), ("s1", True)]
    assert seen[0][2] == seen[1][2] and not {"abs", "gold", "reader"} & set(seen[0][2].as_posix().replace("/", "_").split("_"))
    gold_read.sit(sitting, tmp_path, "m")
    assert len(seen) == 2                                          # a finished sitting is never read again


def test_quotes_are_checked_word_for_word_and_searches_come_from_the_tool_log(tmp_path):
    known = gold_read.turns(_unit())
    ok = [{"turn": "D1:1", "words": "flew to  Oslo ... cold"}, {"turn": "[D1:2]", "words": 'Nice "trip"!'}]
    assert gold_read.bad_quotes(ok, known) == []
    assert gold_read.bad_quotes([{"turn": "D1:1", "words": "flew to Rome"}, {"turn": "D9:9", "words": "x"}], known) == [
        "D1:1", "D9:9"]
    log = tmp_path / "l.jsonl"
    log.write_text(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Grep", "input": {"pattern": "oslo|rome"}}, {"type": "text", "text": "x"}]}}) + "\n")
    assert gold_read.searches(log) == ["oslo|rome"]


def test_a_change_is_applied_by_kind_and_refused_on_another_gold():
    assert gold.corrected(Q, _change())["answer"] == "Oslo"
    both = gold.corrected(Q, _change(kind="several_right", also_accepted=["Oslo"]))
    assert both["answer"] == "Rome OR Oslo" and not both["abstention"]
    none = gold.corrected(Q, _change(kind="not_answerable", corrected="She names no city."))
    assert none["abstention"] and "She names no city." in judges.question_prompt("locomo", none, "Rome")
    assert Q["answer"] == "Rome"
    with pytest.raises(ValueError):
        gold.corrected(Q, _change(original="Paris"))


def test_every_committed_change_still_fits_its_schema():
    for dataset, name in gold.FILES.items():
        for row in gold.changes(dataset).values():
            assert row["kind"] in gold_read.KINDS[1:] and row["evidence"] and row["reason"], (name, row["qid"])
            assert row["also_accepted"] if row["kind"] == "several_right" else row["corrected"], (name, row["qid"])
            assert all(row["searched"][r] for r in ("a", "b")), (name, row["qid"])


def test_a_run_reports_both_golds_and_never_half_of_the_second(tmp_path, monkeypatch):
    (tmp_path / "locomo-200.jsonl").write_text(json.dumps(_change()) + "\n")
    monkeypatch.setattr(gold, "FOLDER", tmp_path)
    run = tmp_path / "run"
    unit = run / "units" / "c"
    unit.mkdir(parents=True)
    (run / "config.json").write_text(json.dumps({"dataset": "locomo", "paths": ["ask"], "sleep_model": "s",
                                                 "disambiguation_model": "d", "answer_model": "a", "judge_model": "j"}))
    (unit / "unit.json").write_text(json.dumps({**_unit(), "questions": [Q, {**Q, "qid": "c:q2"}]}))
    (unit / "answers.jsonl").write_text("".join(json.dumps(
        {"key": f"{q}|ask", "qid": q, "path": "ask", "answer": "Oslo", "seconds": 1}) + "\n" for q in ("c:q1", "c:q2")))
    (unit / "judgments.jsonl").write_text("".join(json.dumps(
        {"key": f"{q}|ask", "qid": q, "path": "ask", "category": "single-hop", "abstention": False, "correct": ok,
         "f1": 0}) + "\n" for q, ok in (("c:q1", False), ("c:q2", True))))
    ask = report.summarize(run)["paths"]["ask"]
    assert ask["accuracy"] == 50.0 and ask["corrected_gold"]["accuracy"] is None
    assert "1 of 1 changed questions not judged" in report.render(report.summarize(run))

    prompts = []

    def judge(messages):
        prompts.append(messages[0]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"label": "CORRECT"}'))])

    assert gold.judge_unit(unit, judge, votes=3) == 1                 # the changed question only, three votes
    assert len(prompts) == 3 and "Gold answer: Oslo" in prompts[0]
    assert gold.judge_unit(unit, judge, votes=3) == 0                 # settled: never judged twice
    s = report.summarize(run)
    ask = s["paths"]["ask"]
    assert ask["accuracy"] == 50.0 and ask["corrected_gold"]["accuracy"] == 100.0
    assert ask["corrected_gold"]["gained"] == ["c:q1"] and ask["corrected_gold"]["lost"] == []
    text = report.render(s)
    assert text.index("J 50.0%") < text.index("corrected gold: J 100.0%")

    many = report.repeats([run], base="ask")
    assert many["paths"]["ask"]["mean"] == 1 and many["paths"]["ask"]["corrected_gold"]["mean"] == 2
    assert "| 1 (1-1) of 2 | 2 (2-2) |" in report.render_repeats(many)

    (tmp_path / "locomo-200.jsonl").write_text(json.dumps(_change(corrected="Bergen")) + "\n")
    assert report.summarize(run)["paths"]["ask"]["corrected_gold"]["accuracy"] is None   # a stale verdict never counts
    assert "not judged yet" in report.render_repeats(report.repeats([run], base="ask"))
