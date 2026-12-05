"""Does a cross-encoder move the answer turns up? The reranker arms' free half: no plan call, no judge.

    api/.venv/bin/python -m benchmarks.public.rerank_reach --cache ~/code/cicada-work/bench-public --run <run dir> [--out f.json]

For every question of a run whose banks exist (the run's own, or what ``--banks-from`` cloned into it), the turn
search's pool (``conversation_search.search``, :data:`retrieval_arms.POOL_K` hits) is read once, then ranked three
ways: the search's own fused order, and each cross-encoder of :data:`retrieval_arms.RERANKERS`. Per order it counts the
questions with at least one of the dataset's answer turns in the top 5 and top 10, and every answer turn found there
(``unit.evidence_shown`` on the rendered hits: a 40-character stretch of the turn, verbatim), with the rerank time.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--run", type=Path, required=True, help="a run folder with units/*/unit.json and banks/*")
    ap.add_argument("--rerankers", default=",".join(__import__("benchmarks.public.retrieval_arms",
                                                               fromlist=["x"]).RERANKERS))
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    home = args.cache.expanduser().absolute() / "home"
    os.environ.update(HOME=str(home), CICADA_HOME=str(home), CICADA_EMBEDDING_MODE="local", HF_HUB_OFFLINE="1",
                      TRANSFORMERS_OFFLINE="1", CICADA_CAPTURE="off", CICADA_TELEMETRY="off", CICADA_RECALL="off")
    from benchmarks.public import unit

    unit.isolate_settings()
    from benchmarks.public import retrieval_arms

    paths = [p for p in args.rerankers.split(",") if p]
    rankers = {p: retrieval_arms.Reranker(retrieval_arms.RERANKERS[p]) for p in paths}
    orders = ["fused", *paths]
    totals = {o: defaultdict(int) for o in orders}
    by_cat: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: {o: defaultdict(int) for o in orders})
    ms = defaultdict(list)
    run = args.run.expanduser().absolute()
    for unit_dir in sorted((run / "units").glob("*")):
        u = json.loads((unit_dir / "unit.json").read_text(encoding="utf-8"))
        bank = run / "banks" / unit_dir.name
        if not (bank / "episodes").is_dir():
            continue
        os.environ["CICADA_MEMORY_PATH"] = str(bank)
        for q in u["questions"]:
            if q.get("abstention") or not unit.evidence_turns(u, q):
                continue
            started = time.perf_counter()
            pool = retrieval_arms.pool(bank, q["question"], retrieval_arms.POOL_K)
            ms["search"].append((time.perf_counter() - started) * 1000)
            ranked = {"fused": pool}
            for p, r in rankers.items():
                ranked[p], took = r.rank(q["question"], pool)
                ms[p].append(took)
            for o in orders:
                for k in (5, 10, retrieval_arms.POOL_K):
                    shown = unit.evidence_shown(u, q, retrieval_arms.render(ranked[o][:k]))
                    for bucket in (totals[o], by_cat[q["category"]][o]):
                        bucket[f"any@{k}"] += bool(shown["evidence_shown"])
                        bucket[f"turns@{k}"] += shown["evidence_shown"]
                for bucket in (totals[o], by_cat[q["category"]][o]):
                    bucket["questions"] += 1
                    bucket["turns_marked"] += shown["evidence_turns"]

    def q50(v):
        v = sorted(v)
        return round(v[len(v) // 2], 1) if v else None

    def q95(v):
        v = sorted(v)
        return round(v[int(0.95 * len(v))], 1) if v else None

    out = {"run": str(run), "pool": retrieval_arms.POOL_K, "totals": {o: dict(t) for o, t in totals.items()},
           "by_category": {c: {o: dict(t) for o, t in v.items()} for c, v in sorted(by_cat.items())},
           "ms": {k: {"p50": q50(v), "p95": q95(v)} for k, v in ms.items()}}
    text = json.dumps(out, indent=1)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
