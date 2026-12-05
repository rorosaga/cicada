"""A small classifier as a search gate: does this turn need the person's memory at all? (owner, 2026-12-04, measured
as an option, never a default). No plan call: the search model Cicada already ships, and a logistic regression.

    api/.venv/bin/python -m benchmarks.public.search_gate --cache ~/code/cicada-work/bench-public

**Data.** Turns that need memory: LongMemEval questions (first person, "what did I …"); the 100 the LongMemEval_S runs
score are held out for the test, the other 400 train. LoCoMo's 200 (third person, about two speakers) are a transfer
test only. Turns that do not: databricks-dolly-15k instructions (general tasks, CC BY-SA 3.0), split by a fixed seed.
A third, small test is synthetic first-person turns with hard cases on both sides (``fixtures/gate-turns.json``).

**Model.** EmbeddingGemma 2 (the bank's own search model, on the device) embeds each turn as a query; a
class-balanced logistic regression reads the vector. Beside it, two rules with no model: "always search" (what the hook
does now: every turn is looked up) and "first person" (the turn says I, my, me, we …).

**Read it as** how many of the turns that need no memory the gate would skip while keeping 99% and 95% of those that
do, and the time one turn costs. The datasets differ in style (questions against instructions), so the held-out
figures are an upper bound; the synthetic set is the closer test, and it is small.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from pathlib import Path

DOLLY = {"file": "databricks-dolly-15k.jsonl",
         "url": "https://huggingface.co/datasets/databricks/databricks-dolly-15k/resolve/"
                "bdd27f4d94b9c1f951818a7da7fd7aeea5dbff1a/databricks-dolly-15k.jsonl",
         "sha256": "2df9083338b4abd6bceb5635764dab5d833b393b55759dffb0959b6fcbf794ec"}
FIRST_PERSON = re.compile(r"\b(i|i'm|i've|i'd|my|me|mine|we|our|us)\b", re.I)
SEED = 0


def _sha(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(cache: Path, eval_qids: set[str]) -> dict[str, list[tuple[str, int]]]:
    from benchmarks.public import datasets

    data = cache / "data"
    lme = json.loads(datasets.dataset_path("longmemeval-s", data).read_text(encoding="utf-8"))
    loc = datasets.load_units("locomo", data)
    dolly_path = data / DOLLY["file"]
    if not dolly_path.is_file() or _sha(dolly_path) != DOLLY["sha256"]:
        raise SystemExit(f"{dolly_path} missing or not the pinned file: fetch {DOLLY['url']}")
    dolly = [json.loads(line)["instruction"] for line in dolly_path.read_text(encoding="utf-8").splitlines() if line]
    rng = random.Random(SEED)
    rng.shuffle(dolly)
    lme_train = [(q["question"], 1) for q in lme if q["question_id"] not in eval_qids]
    lme_test = [(q["question"], 1) for q in lme if q["question_id"] in eval_qids]
    locomo = [(q["question"], 1) for u in loc for q in u["questions"] if q["category"] != "adversarial"][:200]
    fixture = json.loads((Path(__file__).with_name("fixtures") / "gate-turns.json").read_text(encoding="utf-8"))
    return {"train": lme_train + [(t, 0) for t in dolly[:2000]],
            "test_lme": lme_test + [(t, 0) for t in dolly[2000:3000]],
            "test_locomo": locomo + [(t, 0) for t in dolly[3000:4000]],
            "test_synthetic": [(t["text"], int(t["memory"])) for t in fixture["turns"]]}


def skip_at_recall(scores, labels, keep: float) -> dict:
    """The threshold that keeps ``keep`` of the memory turns, and the share of the others it skips."""
    pos = sorted(s for s, y in zip(scores, labels) if y == 1)
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return {}
    cut = pos[int((1 - keep) * len(pos))]   # scores at or above `cut` are searched
    return {"keep": keep, "threshold": round(float(cut), 4),
            "memory_kept": round(sum(s >= cut for s in pos) / len(pos), 3),
            "other_skipped": round(sum(s < cut for s in neg) / len(neg), 3)}


def at_threshold(scores, labels, cut: float) -> dict:
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    return {"memory_kept": round(sum(s >= cut for s in pos) / len(pos), 3) if pos else None,
            "other_skipped": round(sum(s < cut for s in neg) / len(neg), 3) if neg else None,
            "n_memory": len(pos), "n_other": len(neg)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--eval-qids", type=Path, help="a file of the LongMemEval question ids held out (default: the "
                    "first 100, what `run --limit 100` scores)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    cache = args.cache.expanduser().absolute()
    home = cache / "home"
    os.environ.update(HOME=str(home), CICADA_HOME=str(home), CICADA_EMBEDDING_MODE="local", HF_HUB_OFFLINE="1",
                      TRANSFORMERS_OFFLINE="1", CICADA_CAPTURE="off", CICADA_TELEMETRY="off")
    from benchmarks.public import datasets, unit

    unit.isolate_settings()
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score

    from api.config import Settings
    from api.services import providers

    if args.eval_qids:
        eval_qids = set(args.eval_qids.read_text().split())
    else:
        units = datasets.select(datasets.load_units("longmemeval-s", cache / "data"), units_limit=None, only=None,
                                per_category=None, limit=100, skip_categories=())
        eval_qids = {u["unit_id"] for u in units}
    sets = load(cache, eval_qids)
    embed, model = providers.resolve_embed_fn(Settings(_env_file=None, embedding_mode="local"))

    def vectors(texts: list[str]) -> np.ndarray:
        out = [embed(texts[i:i + 64], is_query=True) for i in range(0, len(texts), 64)]
        return np.vstack(out)

    vecs = {name: vectors([t for t, _ in rows]) for name, rows in sets.items()}
    labels = {name: [y for _, y in rows] for name, rows in sets.items()}
    clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=1.0)
    clf.fit(vecs["train"], labels["train"])
    report: dict = {"model": model, "classifier": "logistic regression on the turn's embedding",
                    "train": {"memory": sum(labels["train"]), "other": len(labels["train"]) - sum(labels["train"])}}
    # One operating point, chosen on the held-out LongMemEval test, then read on every set.
    lme_scores = clf.predict_proba(vecs["test_lme"])[:, 1]
    chosen = {keep: skip_at_recall(lme_scores, labels["test_lme"], keep) for keep in (0.99, 0.95)}
    report["operating_points"] = chosen
    for name in ("test_lme", "test_locomo", "test_synthetic"):
        scores = clf.predict_proba(vecs[name])[:, 1]
        fp = [bool(FIRST_PERSON.search(t)) for t, _ in sets[name]]
        report[name] = {
            "auc": round(float(roc_auc_score(labels[name], scores)), 4),
            **{f"at_{int(k * 100)}": at_threshold(scores, labels[name], c["threshold"]) for k, c in chosen.items()},
            "first_person_rule": at_threshold([float(f) for f in fp], labels[name], 0.5),
            "always_search": at_threshold([1.0] * len(scores), labels[name], 0.5),
        }
        if name == "test_synthetic":
            cut = chosen[0.95]["threshold"]
            report[name]["misses"] = [t for (t, y), s in zip(sets[name], scores) if y == 1 and s < cut]
            report[name]["false_searches"] = [t for (t, y), s in zip(sets[name], scores) if y == 0 and s >= cut]
    # The cost of one turn: embed it alone (the hook sees one at a time) and score it.
    turns = [t for t, _ in sets["test_synthetic"]]
    times = []
    for t in turns:
        started = time.perf_counter()
        clf.predict_proba(embed([t], is_query=True))
        times.append((time.perf_counter() - started) * 1000)
    times.sort()
    report["ms_per_turn"] = {"p50": round(times[len(times) // 2], 1), "p95": round(times[int(0.95 * len(times))], 1)}
    text = json.dumps(report, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
