"""Score on two golds: the question set's own, and the one ``gold_changes`` corrects (its README has the protocol).

The original is always the first number. A change touches a handful of questions, so the corrected score reuses the
original verdict everywhere else: the two numbers differ only by what the changes did, never by a second roll of the
judge. A run judges the changed questions on both golds as it goes; a run made before the changes gets the second
verdicts from

    python -m benchmarks.public.gold judge RUN [RUN ...] [--votes N] [--judge-model M]

which asks the plan's judge about the changed questions only and makes no new answer; ``run report`` then shows both. Verdicts on the corrected gold
live beside the first ones in ``judgments-corrected.jsonl``, each stamped with the change it was judged on, so an edited
change is judged again and a stale verdict is never counted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmarks.public import judges

FOLDER = Path(__file__).resolve().parent / "gold_changes"
#: Which change file a run's dataset reads. LongMemEval-M asks the same questions over a longer history, which nobody
#: has searched, so it keeps its own gold.
FILES = {"locomo": "locomo-200.jsonl", "longmemeval-s": "longmemeval-s-100.jsonl"}
VERDICTS = "judgments-corrected.jsonl"


def changes(dataset: str, folder: Path | None = None) -> dict[str, dict]:
    """The dataset's corrections by question id ({} when it has none)."""
    path = (folder or FOLDER) / FILES.get(dataset, "-")
    if not path.is_file():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["qid"]: {**r, "mark": hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()[:12]}
            for r in rows}


def corrected(q: dict, change: dict) -> dict:
    """The question with its corrected right answer. It keeps its category, so no category changes size."""
    if str(q["answer"]) != change["original"]:
        raise ValueError(f"{q['qid']}: the change was written against another gold")
    if change["kind"] == "not_answerable":
        return {**q, "answer": change["corrected"], "abstention": True}
    if change["kind"] == "several_right":
        return {**q, "answer": " OR ".join([change["original"], *change["also_accepted"]])}
    return {**q, "answer": " OR ".join([change["corrected"], *change["also_accepted"]]), "abstention": False}


def verdict(judge, dataset: str, q: dict, answer: str, votes: int = 1) -> dict:
    """The majority of ``votes`` judgments of one answer (``None`` when a tie or no reply leaves none)."""
    got = []
    for _ in range(votes):
        try:
            reply = judge(messages=[{"role": "user", "content": judges.question_prompt(dataset, q, answer)}])
            got.append(judges.question_label(dataset, q, reply.choices[0].message.content or ""))
        except Exception:  # noqa: BLE001 — a failed call is a missing vote; `judge` asks again on the next run
            got.append(None)
    yes, no = got.count(True), got.count(False)
    return {"correct": None if yes == no else yes > no, "votes": got}


def verdicts(original: list[dict], second: list[dict], changed: dict[str, dict]) -> dict[str, bool | None]:
    """Each graded answer's verdict on the corrected gold, by key: the second one for a changed question (``None`` until
    it is judged on the change as it stands), the original one everywhere else."""
    marks = {r["key"]: r["correct"] for r in second if r.get("mark") == (changed.get(r["qid"]) or {}).get("mark")}
    return {r["key"]: marks.get(r["key"]) if r["qid"] in changed else r["correct"] for r in original}


def both(original: list[dict], second: list[dict], changed: dict[str, dict]) -> dict:
    """One path's score on both golds, from its graded rows. ``gained`` and ``lost`` are the questions whose verdict
    the corrections turned; ``unjudged`` the changed ones with no verdict on the corrected gold yet, which keep the
    corrected score from being stated at all."""
    now = verdicts(original, second, changed)
    touched = [r for r in original if r["qid"] in changed]
    unjudged = [r["qid"] for r in touched if now[r["key"]] is None]
    cats: dict[str, list[bool]] = {}
    for r in original:
        cats.setdefault("abstention" if r["abstention"] else r["category"], []).append(bool(now[r["key"]]))
    pct = lambda v: round(100.0 * sum(v) / len(v), 1) if v else None  # noqa: E731
    return {"changed": len(touched), "unjudged": len(unjudged),
            "gained": sorted(r["qid"] for r in touched if now[r["key"]] and not r["correct"]),
            "lost": sorted(r["qid"] for r in touched if r["correct"] and now[r["key"]] is False),
            "accuracy": None if unjudged else pct([bool(v) for v in now.values()]),
            "categories": None if unjudged else {c: pct(v) for c, v in sorted(cats.items())}}


def _rows(path: Path) -> dict[str, dict]:
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    return {r["key"]: r for r in map(json.loads, filter(str.strip, lines))}


def judge_unit(unit_dir: Path, judge, *, votes: int = 1, concurrency: int = 4, folder: Path | None = None) -> int:
    """Judge one unit's stored answers to the changed questions on the corrected gold; returns how many it judged. An
    answer already judged on the same change is left alone."""
    unit = json.loads((unit_dir / "unit.json").read_text(encoding="utf-8"))
    changed = changes(unit["dataset"], folder)
    qs = {q["qid"]: q for q in unit["questions"] if q["qid"] in changed}
    have = _rows(unit_dir / VERDICTS)

    def settled(a: dict) -> bool:
        row = have.get(a["key"]) or {}
        return row.get("correct") is not None and row.get("mark") == changed[a["qid"]]["mark"]

    todo = [a for a in _rows(unit_dir / "answers.jsonl").values()
            if a["qid"] in qs and not a.get("error") and not settled(a)]

    def one(a: dict) -> dict:
        change = changed[a["qid"]]
        return {"key": a["key"], "qid": a["qid"], "path": a["path"], "mark": change["mark"],
                **verdict(judge, unit["dataset"], corrected(qs[a["qid"]], change), a["answer"], votes)}

    if todo:
        with ThreadPoolExecutor(concurrency) as pool, (unit_dir / VERDICTS).open("a", encoding="utf-8") as fh:
            for row in pool.map(one, todo):
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(todo)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("judge", help="judge stored answers to the changed questions on the corrected gold")
    p.add_argument("runs", nargs="+", type=lambda s: Path(s).expanduser().absolute())
    p.add_argument("--judge-model", help="default: the run's own judge")
    p.add_argument("--votes", type=int, help="default: the run's own votes")
    p.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args(argv)
    os.environ.update(CICADA_CAPTURE="off", CICADA_RECALL="off", CICADA_TELEMETRY="off")
    from api.config import Settings
    from api.services import providers

    for run_dir in args.runs:
        # The judge that gave the run its first verdicts, so the two scores differ by the gold alone.
        cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
        model, votes = args.judge_model or cfg["judge_model"], args.votes or cfg.get("judge_votes", 1)
        judge = providers.resolve_llm_fn(Settings(_env_file=None, llm_mode="agent", agent_model=model),
                                         stage="judge", is_async=False)
        n = sum(judge_unit(u, judge, votes=votes, concurrency=args.concurrency)
                for u in sorted((run_dir / "units").glob("*")))
        print(f"{run_dir.name}: judged {n} answers on the corrected gold", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
