"""The same stored answers, judged by another judge: a light copy of a run that every report command reads as a run.

    python -m benchmarks.public.second_judge RUN [RUN ...] [--judge-model sonnet] [--votes 3]

writes ``RUN.sonnet-x3`` beside each run: its config, questions, answers and token counts, and the new judge's verdicts
in place of the first ones. No new answer is made and the run itself is only read, so ``report``, ``compare``,
``repeats`` and ``gold judge`` give the score by either judge from the same answers.

With no judge named it is the dataset's agreed one (``judges.AGREED``). An answer is right when most of its votes say
so. A vote that never came is not a No: the answer stays ungraded and the command, which then exits 4, asks again when
it is run again. An answer with no text is wrong under every judge, with no call.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmarks.public import judges
from benchmarks.public.gold import _rows

#: What a report reads beside the verdicts. The unit's bank stays where it is.
COPIED = ("unit.json", "calls.jsonl", "state.json", "answers.jsonl")  # the answers last: they say the copy is whole


def votes_of(judge, dataset: str, q: dict, answer: str, votes: int, tries: int = 3) -> list[bool]:
    """Up to ``votes`` verdicts on one answer; shorter when a vote never came after ``tries``."""
    got: list[bool] = []
    for _ in range(votes):
        for _try in range(tries):
            try:
                reply = judge(messages=[{"role": "user", "content": judges.question_prompt(dataset, q, answer)}])
                label = judges.question_label(dataset, q, (reply.choices[0].message.content or "").strip())
            except Exception:  # noqa: BLE001: a failed call is a missing vote, tried again
                label = None
            if label is not None:
                got.append(label)
                break
        else:
            return got
    return got


def view(run: Path, model: str, votes: int) -> Path:
    """The run's copy for this judge, made on first use. One whose answers the run has since changed is refused: its
    verdicts would belong to other answers."""
    out = run.with_name(f"{run.name}.{model}-x{votes}")
    for unit in sorted((run / "units").glob("*")):
        there = out / "units" / unit.name
        if not (unit / "answers.jsonl").is_file():
            raise SystemExit(f"{run.name}: {unit.name} has no answers yet; finish the run first")
        if (there / "answers.jsonl").is_file():
            if (there / "answers.jsonl").read_bytes() != (unit / "answers.jsonl").read_bytes():
                raise SystemExit(f"{run.name}: {unit.name}'s answers changed after they were judged; delete {out}")
            continue
        there.mkdir(parents=True, exist_ok=True)
        for name in COPIED:
            if (unit / name).is_file():
                shutil.copy2(unit / name, there / name)
    cfg = json.loads((run / "config.json").read_text(encoding="utf-8"))
    (out / "config.json").write_text(json.dumps({**cfg, "judge_model": model, "judge_votes": votes,
                                                 "judged_again_from": run.name}, indent=1), encoding="utf-8")
    return out


def judge_unit(unit_dir: Path, judge, votes: int, concurrency: int = 4) -> int:
    """Judge what one copied unit still lacks; returns how many answers miss a vote."""
    unit = json.loads((unit_dir / "unit.json").read_text(encoding="utf-8"))
    qs = {q["qid"]: q for q in unit["questions"]}
    done, last = _rows(unit_dir / "judgments.jsonl"), _rows(unit_dir / "answers.jsonl")
    todo = [a for a in last.values() if a["key"] not in done and not a.get("error") and a["qid"] in qs]

    def one(a: dict) -> dict | None:
        q, text = qs[a["qid"]], str(a.get("answer") or "")
        got = votes_of(judge, unit["dataset"], q, text, votes) if text.strip() else [False] * votes
        if len(got) < votes:
            return None
        f1 = judges.locomo_f1(text, q["answer"], q["category_id"]) if unit["dataset"] == "locomo" else None
        return {"key": a["key"], "qid": a["qid"], "path": a["path"], "category": q["category"],
                "abstention": q["abstention"], "correct": sum(got) * 2 > votes, "votes": got, "f1": f1}

    missing = 0
    with ThreadPoolExecutor(concurrency) as pool, (unit_dir / "judgments.jsonl").open("a", encoding="utf-8") as fh:
        for row in pool.map(one, todo):
            if row is None:
                missing += 1
            else:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                fh.flush()
    return missing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="+", type=lambda s: Path(s).expanduser().absolute())
    ap.add_argument("--judge-model", help="default: the dataset's agreed judge")
    ap.add_argument("--votes", type=int, help="an odd number; default: the dataset's agreed votes")
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args(argv)
    if args.votes is not None and (args.votes < 1 or args.votes % 2 == 0):
        ap.error("--votes must be odd, so no answer ends in a tie")
    os.environ.update(CICADA_CAPTURE="off", CICADA_RECALL="off", CICADA_TELEMETRY="off")
    from api.config import Settings
    from api.services import providers

    short = 0
    for run in args.runs:
        agreed = judges.AGREED.get(json.loads((run / "config.json").read_text(encoding="utf-8"))["dataset"], ("haiku", 1))
        model, votes = args.judge_model or agreed[0], args.votes or agreed[1]
        judge = providers.resolve_llm_fn(Settings(_env_file=None, llm_mode="agent", agent_model=model),
                                         stage="judge", is_async=False)
        out = view(run, model, votes)
        missing = sum(judge_unit(u, judge, votes, args.concurrency) for u in sorted((out / "units").glob("*")))
        print(f"{out}: {'done' if not missing else f'{missing} answers miss a vote, run this again'}", flush=True)
        short += missing
    return 4 if short else 0


if __name__ == "__main__":
    raise SystemExit(main())
