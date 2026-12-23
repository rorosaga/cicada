"""Write the training record out as training pairs, on this computer (G283, ruling 115, slice 4).

    api/.venv/bin/python -m api.scripts.export_training_record OUT_DIR [--memory DIR] [--model TEXT ...]
        [--not-model TEXT ...] [--step NAME ...] [--outcome NAME ...] [--test-share 0.1] [--traces]

One JSON line per answered call, in ``OUT_DIR/<step>/train.jsonl`` and ``test.jsonl``. The split is by time, never at
random: the newest share of each step's calls is the test set, so nothing a model trains on was said after what it is
tested on. ``--traces`` writes ``OUT_DIR/traces.jsonl`` as well: one OpenTelemetry-style span per call (the ``gen_ai.*``
names), which any viewer that reads JSON lines can open.

**Every line names the model that wrote its answer.** Some providers restrict training a model on what their models wrote;
``--model`` and ``--not-model`` filter on it. Whether to is the person's question and is not decided here (ruling 115).

The files hold the person's conversations in the clear. They are written 0600 where the person said, never inside a memory
or a git checkout, and a delete in Cicada does not reach them: delete the folder when the training is done.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

from api.services import training_outcomes, training_record


def _inside(folder: Path) -> str | None:
    """Why this folder will not do: inside a memory, inside Cicada's own folder, or inside a git checkout."""
    from api.services.auth import cicada_home

    if folder.is_relative_to(Path(cicada_home()).resolve()):
        return "that is Cicada's own folder"
    for parent in (folder, *folder.parents):
        if (parent / "entities").is_dir() and (parent / "inbox").is_dir():
            return "that is inside a memory"
        if (parent / ".git").exists():
            return "that is inside a git checkout, where it could be pushed"
    return None


def _wanted(record: dict, args) -> bool:
    model = str(record.get("model") or "").lower()
    if record.get("error") or not (record.get("output") or {}).get("content"):
        return False
    if args.step and record.get("stage") not in args.step:
        return False
    if args.model and not any(m.lower() in model for m in args.model):
        return False
    return not any(m.lower() in model for m in args.not_model or ())


def pair(record: dict, labels: list[dict]) -> dict:
    """One training pair: the messages as the model read them, its answer as the last one, and where it came from."""
    return {"messages": [*(record.get("input") or []),
                         {"role": "assistant", "content": record["output"]["content"]}],
            "step": record.get("stage"), "written_by": record.get("model"), "engine": record.get("engine"),
            "at": record.get("at"), "prompt_version": record.get("prompt"), "cicada": record.get("cicada"),
            "outcome": training_outcomes.summary(labels), "labels": labels, "id": record.get("id")}


def span(record: dict, labels: list[dict]) -> dict:
    """The same call as a span, in OpenTelemetry's names for a model call."""
    tokens, about = record.get("tokens") or {}, record.get("about") or {}
    return {"name": f"chat {record.get('model')}", "span_id": record.get("id"),
            "trace_id": (record.get("run") or {}).get("cycle_id"), "start_time": record.get("at"),
            "duration_ms": record.get("duration_ms"),
            "attributes": {"gen_ai.operation.name": "chat", "gen_ai.request.model": record.get("asked_model"),
                           "gen_ai.response.model": record.get("model"),
                           "gen_ai.usage.input_tokens": tokens.get("input_tokens"),
                           "gen_ai.usage.output_tokens": tokens.get("output_tokens"),
                           "gen_ai.input.messages": record.get("input"), "gen_ai.output.messages": record.get("output"),
                           "cicada.step": record.get("stage"), "cicada.engine": record.get("engine"),
                           "cicada.options": record.get("options"), "cicada.cost_usd": record.get("cost_usd"),
                           "cicada.prompt_version": record.get("prompt"), "cicada.about": about,
                           "cicada.outcomes": labels, "error.type": record.get("error")}}


def _open(path: Path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8")


def export(memory_path: Path, out: Path, args) -> dict:
    """Two passes over the record, so that a large one never sits in memory: first what to take, then the writing."""
    stamps: dict[str, list[str]] = defaultdict(list)
    index = []
    for record in training_record.records(memory_path):
        index.append({k: record.get(k) for k in ("stage", "at", "about", "error")})
        if _wanted(record, args):
            stamps[record["stage"]].append(str(record["at"]))
    outcomes = training_outcomes.Outcomes(memory_path, index)
    share = min(max(args.test_share, 0.0), 1.0)
    first_test = {step: sorted(at)[len(at) - round(len(at) * share)] if round(len(at) * share) else None
                  for step, at in stamps.items()}
    files, counts, models = {}, Counter(), Counter()
    traces = _open(out / "traces.jsonl") if args.traces else None
    try:
        for record in training_record.records(memory_path):
            labels = outcomes.of(record)
            if traces:
                traces.write(json.dumps(span(record, labels), ensure_ascii=False) + "\n")
            step = record.get("stage")
            if step not in first_test or not _wanted(record, args):
                continue
            if args.outcome and training_outcomes.summary(labels) not in args.outcome:
                continue
            part = "test" if first_test[step] and str(record["at"]) >= first_test[step] else "train"
            if (step, part) not in files:
                files[(step, part)] = _open(out / str(step) / f"{part}.jsonl")
            files[(step, part)].write(json.dumps(pair(record, labels), ensure_ascii=False) + "\n")
            counts[f"{step}/{part}"] += 1
            models[str(record.get("model"))] += 1
    finally:
        for handle in (*files.values(), *([traces] if traces else [])):
            handle.close()
    return {"pairs": dict(sorted(counts.items())), "written_by": dict(models.most_common())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--memory", type=Path, help="the memory whose calls to export; the one in use without it")
    parser.add_argument("--model", action="append", help="only answers of a model whose name holds this text")
    parser.add_argument("--not-model", action="append", help="no answers of a model whose name holds this text")
    parser.add_argument("--step", action="append", help="only this step, such as extraction")
    parser.add_argument("--outcome", action="append", choices=training_outcomes.OUTCOMES)
    parser.add_argument("--test-share", type=float, default=0.1)
    parser.add_argument("--traces", action="store_true")
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    if why := _inside(out):
        print(f"Not written: {why}. Choose a folder of your own.", file=sys.stderr)
        return 2
    if out.exists() and any(out.iterdir()):
        print("Not written: that folder is not empty.", file=sys.stderr)
        return 2
    if args.memory is None:
        from api.config import get_settings

        args.memory = Path(get_settings().memory_path)
    print(json.dumps(export(args.memory, out, args), indent=1))
    print("These files hold your conversations' words in the clear. A delete in Cicada does not reach them.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
