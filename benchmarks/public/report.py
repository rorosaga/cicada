"""Aggregate a run folder into scores comparable to the published ones, with their cost (standard library only).

Per answer path (``ask`` = ``cicada_ask``; ``full-context`` = the raw-history control), per category:

- **LoCoMo:** J (Mem0's judge; categories 1–4, adversarial apart) and LoCoMo's token F1. The headline is J over
  categories 1–4, the number Mem0 (66.9, full-context 72.9), Zep (75.1 by its own re-run) and Letta (74.0) report —
  their reader and judge models differ from this run's, so the comparison is indicative, never a leaderboard.
- **LongMemEval:** accuracy with the original per-type judge prompts, per type and overall (task-averaged too, as
  some vendors report it), abstention apart.

Cost is what the run measured: plan calls by phase and stage, their wall seconds, and Sleep's wall time. No dollar
figure: a plan call has no per-call price.
"""
from __future__ import annotations

import json
from collections import defaultdict
from math import comb
from pathlib import Path

from benchmarks.public import gold


def _rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    last: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            last[row.get("key") or str(len(last))] = row
    return list(last.values())


def _calls(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _pct(hits: int, n: int) -> float | None:
    return round(100.0 * hits / n, 1) if n else None


def gain_over_closed_book(paths: dict, judged: list[dict], cfg: dict) -> dict:
    """Each path's accuracy beside closed-book's, over the questions both have a verdict on: right counts, the points
    gained, and the questions only one of them got right. A personalization question can be answered by general
    knowledge and by guessing what the question implies, so the memory's worth is this gain, not the accuracy."""
    if "closed-book" not in paths:
        return {}
    verdicts = {p: {r["qid"]: r["correct"] for r in judged if r["path"] == p and r["correct"] is not None}
                for p in paths}
    base = verdicts["closed-book"]
    out = {}
    for path in paths:
        if path == "closed-book":
            continue
        both = [q for q in verdicts[path] if q in base]
        this, closed = sum(verdicts[path][q] for q in both), sum(base[q] for q in both)
        out[path] = {"n": len(both), "right": this, "closed_book_right": closed,
                     "gain_points": round(100.0 * (this - closed) / len(both), 1) if both else None,
                     "only_this": sum(1 for q in both if verdicts[path][q] and not base[q]),
                     "only_closed_book": sum(1 for q in both if base[q] and not verdicts[path][q])}
    return out


def summarize(run_dir: Path) -> dict:
    cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    judged, second, answers, calls, units, expected = [], [], [], [], [], []
    changed = gold.changes(cfg["dataset"])
    for unit_dir in sorted((run_dir / "units").glob("*")) if (run_dir / "units").is_dir() else []:
        judged += _rows(unit_dir / "judgments.jsonl")
        second += _rows(unit_dir / gold.VERDICTS)
        answers += _rows(unit_dir / "answers.jsonl")
        calls += _calls(unit_dir / "calls.jsonl")
        if (unit_dir / "unit.json").is_file():
            unit = json.loads((unit_dir / "unit.json").read_text(encoding="utf-8"))
            expected += [q for q in unit["questions"] if not (cfg["dataset"] == "locomo" and q["abstention"])]
        state = json.loads((unit_dir / "state.json").read_text()) if (unit_dir / "state.json").is_file() else {}
        units.append({"unit": unit_dir.name, "done": bool(state.get("done")), "sleep_seconds":
                      (state.get("sleep") or {}).get("seconds"), "bank": state.get("bank")})
    locomo = cfg["dataset"] == "locomo"
    paths: dict[str, dict] = {}
    for path in [p for p in cfg["paths"] if p not in ("doors", "reach")]:
        rows = [r for r in judged if r["path"] == path]
        cats: dict[str, list] = defaultdict(list)
        for r in rows:
            cats[("abstention" if r["abstention"] and not locomo else r["category"])].append(r)
        per_cat = {}
        for cat, rs in sorted(cats.items()):
            graded = [r for r in rs if r["correct"] is not None]
            entry = {"n": len(graded), "accuracy": _pct(sum(r["correct"] for r in graded), len(graded)),
                     "ungraded": len(rs) - len(graded)}
            if locomo:
                f1s = [r["f1"] for r in rs if r.get("f1") is not None]
                entry["f1"] = round(100 * sum(f1s) / len(f1s), 1) if f1s else None
            per_cat[cat] = entry
        head = [r for r in rows if r["correct"] is not None and not (locomo and r["abstention"])]
        block = {"categories": per_cat, "n": len(head), "accuracy": _pct(sum(r["correct"] for r in head), len(head))}
        if locomo:
            f1s = [r["f1"] for r in rows if r.get("f1") is not None and not r["abstention"]]
            block["f1"] = round(100 * sum(f1s) / len(f1s), 1) if f1s else None
        else:
            accs = [c["accuracy"] for k, c in per_cat.items() if c["accuracy"] is not None and k != "abstention"]
            block["task_averaged"] = round(sum(accs) / len(accs), 1) if accs else None
        if changed:
            block["corrected_gold"] = gold.both(head, second, changed)
        ans = [a for a in answers if a["path"] == path]
        by_key = {a.get("key"): a for a in ans}
        wrong = [r for r in head if r["correct"] is False]
        # A wrong answer that named a gap at least admitted something was missing; one that named none was a
        # confident wrong answer — the worse failure. (Ask fills `gaps` generously, so the first is an upper bound
        # on honest misses, not proof that the answer abstained.)
        block["wrong_with_gap"] = sum(1 for r in wrong if (by_key.get(r.get("key")) or {}).get("gaps"))
        block["wrong_confident"] = len(wrong) - block["wrong_with_gap"]
        block["answer_errors"] = sum(1 for a in ans if a.get("error"))
        # Honest denominators: a question with no answer (it failed) or no verdict (the judge failed) is never
        # silently left out — it is counted here, and `accuracy_all` scores it as not correct.
        graded_keys = {r["key"] for r in head}
        answered = {a["key"] for a in ans if not a.get("error")}
        want = [f"{q['qid']}|{path}" for q in expected]
        block["expected"] = len(want)
        block["unanswered"] = sum(1 for k in want if k not in answered)
        block["ungraded"] = sum(1 for k in want if k in answered and k not in graded_keys)
        block["accuracy_all"] = _pct(sum(r["correct"] for r in head), len(want)) if want else None
        block["abstained"] = sum(1 for a in ans if not a.get("cited") and path == "ask")
        if path == "ask":
            block["retrieval"] = retrieval_stats(ans, by_cat={r["key"]: c for c, rs in cats.items() for r in rs})
        spent = [int(a["tokens"]) for a in ans if a.get("tokens")]
        right = sum(1 for r in head if r["correct"])
        block["tokens"] = {"n": len(spent), "spent": sum(spent), "p50": _quantile(spent, 0.5) or 0,
                           "per_right": round(sum(spent) / right) if right else None,
                           "door_chars_p50": _quantile([a["door_chars"] for a in ans if "door_chars" in a], 0.5),
                           "door_chars_p95": _quantile([a["door_chars"] for a in ans if "door_chars" in a], 0.95)}
        loops = [a for a in ans if "tool_calls" in a and not a.get("error")]
        if loops:
            # A loop path (agent_loop): how many tool calls it made, which, and what the plan call cost at list price.
            per_q = [int(a["tool_calls"] or 0) for a in loops]
            costs = [float(a["cost_usd"] or 0) for a in loops]
            tools: dict[str, int] = defaultdict(int)
            for a in loops:
                for t in a.get("tools") or []:
                    tools[t] += 1
            block["loop"] = {"n": len(loops), "tool_calls_mean": round(sum(per_q) / len(per_q), 2),
                             "tool_calls_p50": _quantile(per_q, 0.5), "tool_calls_max": max(per_q),
                             "capped": sum(1 for a in loops if a.get("tool_calls_refused")),
                             "no_call": sum(1 for c in per_q if c == 0), "tools": dict(sorted(tools.items())),
                             "cost_usd": round(sum(costs), 4),
                             "cost_usd_per_right": round(sum(costs) / right, 5) if right else None}
        small = {k: [a[k] for a in ans if a.get(k) is not None] for k in ("rerank_ms", "pick_ms", "search_ms")}
        if any(small.values()):
            block["small_model_ms"] = {k: {"p50": _quantile(v, 0.5), "p95": _quantile(v, 0.95)} for k, v in small.items()
                                       if v}
        picks = [a for a in ans if "picks" in a]
        if picks:
            block["picker"] = {"n": len(picks), "quotes": sum(a["picks"] for a in picks),
                               "quotes_exact": sum(a["picks_exact"] for a in picks),
                               "abstained": sum(1 for a in picks if a.get("abstained")),
                               "unparsed": sum(1 for a in picks if a.get("unparsed")),
                               "answer_turn_quoted": sum(1 for a in picks if a.get("picked_turns"))}
        secs = sorted(a["seconds"] for a in ans if a.get("seconds") is not None)
        block["answer_seconds_p50"] = secs[len(secs) // 2] if secs else None
        block["answer_seconds_p95"] = secs[min(len(secs) - 1, int(0.95 * len(secs)))] if secs else None
        paths[path] = block
    cost: dict[str, dict] = defaultdict(lambda: {"calls": 0, "failed": 0, "seconds": 0.0})
    for c in calls:
        key = f"{c['phase']}/{c['stage']}"
        cost[key]["calls"] += 1
        cost[key]["failed"] += 0 if c["ok"] else 1
        cost[key]["seconds"] = round(cost[key]["seconds"] + c["seconds"], 1)
    by_phase: dict[str, dict] = defaultdict(lambda: {"calls": 0, "seconds": 0.0})
    for c in calls:
        by_phase[c["phase"]]["calls"] += 1
        by_phase[c["phase"]]["seconds"] = round(by_phase[c["phase"]]["seconds"] + c["seconds"], 1)
    gain = gain_over_closed_book(paths, judged, cfg)
    doors = door_stats([row for unit_dir in sorted((run_dir / "units").glob("*")) if (run_dir / "units").is_dir()
                        for row in _rows(unit_dir / "doors.jsonl")])
    return {"config": cfg, "units": units, "paths": paths, "gain_over_closed_book": gain, "doors": doors, "calls_by_stage": dict(cost),
            "calls_by_phase": dict(by_phase), "calls_total": len(calls),
            "sleep_wall_seconds": round(sum(u["sleep_seconds"] or 0 for u in units), 1)}


def door_stats(rows: list[dict]) -> dict:
    """Per door and category: questions with at least one answer turn handed over, answer turns handed over, and how
    much the door said. The abstention questions count only as how often a door said anything."""
    out: dict[str, dict] = {}
    for door in sorted({d for r in rows for d in r["doors"]}):
        cats: dict[str, list] = defaultdict(list)
        for r in rows:
            cats["abstention" if r["abstention"] else r["category"]].append(r["doors"][door])
            cats["(all)"].append(r["doors"][door])
        block = {}
        for cat, ds in sorted(cats.items()):
            marked = [d for d in ds if d["evidence_turns"]]
            block[cat] = {"n": len(ds), "any": sum(1 for d in marked if d["evidence_shown"]), "marked": len(marked),
                          "turns": sum(d["evidence_shown"] for d in marked),
                          "turns_marked": sum(d["evidence_turns"] for d in marked),
                          "spoke": sum(1 for d in ds if d["chars"]), "chars_p50": _quantile([d["chars"] for d in ds], .5),
                          "ms_p50": _quantile([d["ms"] for d in ds], .5), "ms_p95": _quantile([d["ms"] for d in ds], .95),
                          "errors": sum(1 for d in ds if d.get("error"))}
        out[door] = block
    return out


def per_question(run_dir: Path, path: str, *, corrected_gold: bool = False) -> dict[str, dict]:
    """Every graded question on ``path``: its category and verdict, the row a method comparison reads. With
    ``corrected_gold``, the verdict on the corrected gold where a question has one; {} while any is not judged yet."""
    cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    changed = gold.changes(cfg["dataset"]) if corrected_gold else {}
    rows, second = [], []
    for unit_dir in sorted((run_dir / "units").glob("*")) if (run_dir / "units").is_dir() else []:
        rows += [r for r in _rows(unit_dir / "judgments.jsonl") if r["path"] == path and r["correct"] is not None]
        second += _rows(unit_dir / gold.VERDICTS)
    now = gold.verdicts(rows, second, changed)
    if any(v is None for v in now.values()):
        return {}
    return {r["qid"]: {"category": "abstention" if r["abstention"] else r["category"], "correct": bool(now[r["key"]])}
            for r in rows}


def repeats(run_dirs: list[Path], *, base: str = "ask-loop") -> dict:
    """Several runs of the same questions, per path: each run's right count, the mean and range, the same per
    category, tokens per right answer, seconds, and the flips between two runs (the noise one run carries). Beside
    ``base``: the gap within each run, where both met the same hour and the same served model, and the questions one
    side gets right in most runs and the other in few. A question with no answer or no verdict counts as not right."""
    sums = [summarize(d) for d in run_dirs]
    datasets_seen = {s["config"]["dataset"] for s in sums}
    if len(datasets_seen) != 1:
        raise SystemExit(f"the runs are of different datasets: {', '.join(sorted(datasets_seen))}")
    names = list(dict.fromkeys(p for s in sums for p in s["paths"]))
    verdicts = {p: [(d.name, per_question(d, p)) for d, s in zip(run_dirs, sums) if p in s["paths"]] for p in names}
    out: dict = {"dataset": datasets_seen.pop(), "runs": [d.name for d in run_dirs], "base": base, "paths": {}}
    for path in names:
        blocks = [(d.name, s["paths"][path]) for d, s in zip(run_dirs, sums) if path in s["paths"]]
        rights = {name: sum(q["correct"] for q in qs.values()) for name, qs in verdicts[path]}
        asked = max(b["expected"] for _n, b in blocks)
        flips = []
        for i, (_a, qa) in enumerate(verdicts[path]):
            for _b, qb in verdicts[path][i + 1:]:
                both = qa.keys() & qb.keys()
                if both:
                    flips.append(100.0 * sum(qa[q]["correct"] != qb[q]["correct"] for q in both) / len(both))
        cats: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
        for name, qs in verdicts[path]:
            for q in qs.values():
                cats[q["category"]][name].append(q["correct"])
        row = {"questions": asked, "right": rights, **_spread(list(rights.values())),
               "incomplete": {n: b["unanswered"] + b["ungraded"] for n, b in blocks if b["unanswered"] + b["ungraded"]},
               "flips_per_100": round(sum(flips) / len(flips), 1) if flips else None,
               "tokens_per_right": _spread([b["tokens"]["per_right"] for _n, b in blocks if b["tokens"]["per_right"]]),
               "seconds_p50": _spread([b["answer_seconds_p50"] for _n, b in blocks if b["answer_seconds_p50"]]),
               "seconds_p95": _spread([b["answer_seconds_p95"] for _n, b in blocks if b["answer_seconds_p95"]]),
               "categories": {c: {"n": max(len(v) for v in by.values()), **_spread([sum(v) for v in by.values()])}
                              for c, by in sorted(cats.items())}}
        fixed = [per_question(d, path, corrected_gold=True) for d, s in zip(run_dirs, sums) if path in s["paths"]]
        if gold.changes(out["dataset"]):
            row["corrected_gold"] = (_spread([sum(q["correct"] for q in qs.values()) for qs in fixed])
                                     if all(fixed) else {})
        if path != base and base in verdicts:
            there = dict(verdicts[base])
            gaps = [rights[n] - sum(q["correct"] for q in there[n].values()) for n in rights if n in there]
            mine, theirs = _rates(verdicts[path]), _rates(verdicts[base])
            shared = mine.keys() & theirs.keys()
            row["gap"] = {"per_run": gaps, **_spread(gaps)}
            row["wins"] = sorted(q for q in shared if mine[q] > 0.5 and theirs[q] < 0.5)
            row["losses"] = sorted(q for q in shared if mine[q] < 0.5 and theirs[q] > 0.5)
        out["paths"][path] = row
    return out


def _rates(runs: list[tuple[str, dict]]) -> dict[str, float]:
    """Each question's share of the runs that got it right, over the runs that graded it."""
    seen: dict[str, list] = defaultdict(list)
    for _name, qs in runs:
        for qid, q in qs.items():
            seen[qid].append(q["correct"])
    return {qid: sum(v) / len(v) for qid, v in seen.items()}


def _spread(values: list[float]) -> dict:
    return {"mean": round(sum(values) / len(values), 1), "low": min(values), "high": max(values)} if values else {}


def render_repeats(r: dict) -> str:
    def sp(d: dict, f: str = "{:g}") -> str:
        return f"{f.format(d['mean'])} ({f.format(d['low'])}-{f.format(d['high'])})" if d else "-"

    lines = [f"{r['dataset']} · {len(r['runs'])} run(s): {' '.join(r['runs'])}", "",
             f"| path | runs | right, mean (range) | right on the corrected gold | % mean (range) | gap to {r['base']} | flips per 100 | "
             "tokens per right | answer s p50 | p95 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for path, b in r["paths"].items():
        pct = {k: 100.0 * b[k] / b["questions"] for k in ("mean", "low", "high")} if b["questions"] else {}
        lines.append(f"| {path} | {len(b['right'])} | {sp(b)} of {b['questions']} | "
                     f"{'no changes' if 'corrected_gold' not in b else sp(b['corrected_gold']) if b['corrected_gold'] else 'not judged yet'} | "
                     f"{sp(pct, '{:.1f}')} | "
                     f"{sp(b.get('gap') or {}, '{:+g}')} | {b['flips_per_100'] if b['flips_per_100'] is not None else '-'} | "
                     f"{sp(b['tokens_per_right'], '{:,.0f}')} | {sp(b['seconds_p50'])} | {sp(b['seconds_p95'])} |")
    cats = list(dict.fromkeys(c for b in r["paths"].values() for c in b["categories"]))
    lines += ["", "| path | " + " | ".join(cats) + " |", "|---" * (len(cats) + 1) + "|"]
    for path, b in r["paths"].items():
        cells = [b["categories"].get(c) for c in cats]
        lines.append(f"| {path} | " + " | ".join(f"{sp(c)} of {c['n']}" if c else "-" for c in cells) + " |")
    for path, b in r["paths"].items():
        if b["incomplete"]:
            lines.append(f"\nINCOMPLETE {path}: " + ", ".join(f"{n} {k} without a verdict" for n, k in b["incomplete"].items()))
        if "wins" in b:
            lines.append(f"\n{path} right in most runs where {r['base']} is wrong in most: {' '.join(b['wins']) or '-'}")
            lines.append(f"{path} wrong in most runs where {r['base']} is right in most: {' '.join(b['losses']) or '-'}")
    return "\n".join(lines)


def _sign_p(wins: int, losses: int) -> float:
    """The two-sided sign test over the questions that changed."""
    n = wins + losses
    if not n:
        return 1.0
    tail = sum(comb(n, k) for k in range(0, min(wins, losses) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def compare(a: dict[str, dict], b: dict[str, dict], *, a_name: str = "A", b_name: str = "B") -> dict:
    """Which method got what right, question by question, over the questions both graded: the score per category, what
    each alone got, both, neither, and the sign test on the difference. The same question can flip between runs of one
    method: a difference is read against a repeat, never on its own."""
    shared = sorted(set(a) & set(b))
    cats: dict[str, list] = defaultdict(list)
    for qid in shared:
        cats[a[qid]["category"]].append(qid)
        cats["(all)"].append(qid)
    rows = {}
    for cat, qids in sorted(cats.items()):
        only_a = [q for q in qids if a[q]["correct"] and not b[q]["correct"]]
        only_b = [q for q in qids if b[q]["correct"] and not a[q]["correct"]]
        rows[cat] = {"n": len(qids), a_name: sum(a[q]["correct"] for q in qids), b_name: sum(b[q]["correct"] for q in qids),
                     f"only_{a_name}": only_a, f"only_{b_name}": only_b,
                     "neither": sum(1 for q in qids if not a[q]["correct"] and not b[q]["correct"]),
                     "sign_p": round(_sign_p(len(only_a), len(only_b)), 4)}
    return rows


def render_compare(rows: dict, a_name: str, b_name: str, *, show_ids: bool = True) -> str:
    lines = [f"{'category':28} {'n':>4} {a_name:>12} {b_name:>12} {'only ' + a_name:>12} {'only ' + b_name:>12} "
             f"{'neither':>8} {'sign p':>7}"]
    for cat, r in rows.items():
        lines.append(f"{cat:28} {r['n']:>4} {r[a_name]:>12} {r[b_name]:>12} {len(r['only_' + a_name]):>12} "
                     f"{len(r['only_' + b_name]):>12} {r['neither']:>8} {r['sign_p']:>7}")
    if show_ids and "(all)" in rows:
        lines.append(f"only {a_name}: {' '.join(rows['(all)']['only_' + a_name]) or '-'}")
        lines.append(f"only {b_name}: {' '.join(rows['(all)']['only_' + b_name]) or '-'}")
    return "\n".join(lines)


def render_doors(doors: dict) -> str:
    lines = ["\n  what each door hands over (no model): questions with an answer turn · answer turns · spoke · chars p50 · ms p50/p95"]
    for door, block in doors.items():
        lines.append(f"  {door}")
        for cat, c in block.items():
            lines.append(f"    {cat:28} {c['any']:>4}/{c['marked']:<4} {c['turns']:>4}/{c['turns_marked']:<4} "
                         f"spoke {c['spoke']:>4}/{c['n']:<4} {str(c['chars_p50']):>7} ch  {c['ms_p50']}/{c['ms_p95']} ms"
                         + (f"  {c['errors']} errors" if c["errors"] else ""))
    return "\n".join(lines)


def _quantile(values: list[float], q: float) -> float | None:
    vals = sorted(values)
    return vals[min(len(vals) - 1, int(q * len(vals)))] if vals else None


def retrieval_stats(ans: list[dict], *, by_cat: dict[str, str]) -> dict:
    """What reached Ask's prompt: questions with at least one of the dataset's answer turns shown verbatim (over the
    questions whose answer turns the dataset marks), prompt size, and the time spent before the model call."""
    rows = [a for a in ans if not a.get("error") and "evidence_turns" in a]
    out: dict = {"n": len(rows), "model_called": sum(1 for a in rows if a.get("model_called"))}
    marked = [a for a in rows if a["evidence_turns"]]
    out["answer_turn_shown"] = sum(1 for a in marked if a["evidence_shown"])
    out["answer_turn_marked"] = len(marked)
    out["answer_turn_shown_pct"] = _pct(out["answer_turn_shown"], len(marked))
    per: dict[str, list] = defaultdict(list)
    for a in marked:
        per[by_cat.get(a["key"], "?")].append(a)
    out["by_category"] = {c: f"{sum(1 for a in rs if a['evidence_shown'])}/{len(rs)}" for c, rs in sorted(per.items())}
    chars = [a["prompt_chars"] for a in rows if a.get("model_called")]
    ms = [a["context_ms"] for a in rows if a.get("context_ms") is not None]
    out["prompt_chars_p50"], out["prompt_chars_p95"] = _quantile(chars, 0.5), _quantile(chars, 0.95)
    out["prompt_chars_max"] = max(chars) if chars else None
    out["context_ms_p50"], out["context_ms_p95"] = _quantile(ms, 0.5), _quantile(ms, 0.95)
    return out


def render_gold(g: dict, metric: str = "accuracy") -> str:
    """The second number: the same answers on the corrected gold (``gold_changes/README.md``)."""
    if g["unjudged"]:
        return (f"corrected gold: {g['unjudged']} of {g['changed']} changed questions not judged on it yet "
                "(`python -m benchmarks.public.gold judge <run>`)")
    return (f"corrected gold: {metric} {g['accuracy']}% · {g['changed']} changed questions, now right "
            f"{len(g['gained'])}, now wrong {len(g['lost'])}")


def render(s: dict) -> str:
    cfg = s["config"]
    locomo = cfg["dataset"] == "locomo"
    lines = [f"\n{cfg['dataset']} · Cicada {cfg.get('revision', '?')} · Sleep {cfg['sleep_model']} "
             f"(+{cfg['disambiguation_model']}) · answer {cfg['answer_model']} · judge {cfg['judge_model']} · "
             f"{len(s['units'])} unit(s), {sum(1 for u in s['units'] if u['done'])} done"]
    metric = "J" if locomo else "accuracy"
    for path, b in s["paths"].items():
        extra = f" · F1 {b['f1']}" if locomo and b.get("f1") is not None else \
            (f" · task-averaged {b['task_averaged']}" if b.get("task_averaged") is not None else "")
        lines.append(f"\n  {path}: {metric} {b['accuracy']}% over {b['n']} questions{extra}"
                     f" · answer p50 {b['answer_seconds_p50']} s, p95 {b['answer_seconds_p95']} s"
                     + (f" · {b['answer_errors']} answer errors" if b["answer_errors"] else ""))
        if b.get("corrected_gold"):
            lines.append("    " + render_gold(b["corrected_gold"], metric))
        if b.get("unanswered") or b.get("ungraded"):
            lines.append(f"    INCOMPLETE: {b['unanswered']} unanswered, {b['ungraded']} ungraded of {b['expected']} — "
                         f"counting them as not correct: {b['accuracy_all']}% (--resume retries them)")
        if b.get("wrong_with_gap") or b.get("wrong_confident"):
            lines.append(f"    wrong: {b['wrong_with_gap']} named a gap, {b['wrong_confident']} confidently wrong")
        cost = b.get("tokens")
        if cost and cost.get("spent"):
            lines.append(f"    tokens: {cost['spent']:,} on {cost['n']} answers · p50 {cost['p50']:,} · "
                         f"per right answer {cost['per_right'] or 0:,}"
                         + (f" · door chars p50 {cost['door_chars_p50']:,} p95 {cost['door_chars_p95']:,}"
                            if cost.get("door_chars_p50") is not None else ""))
        lp = b.get("loop")
        if lp:
            lines.append(f"    loop: tool calls mean {lp['tool_calls_mean']} p50 {lp['tool_calls_p50']} max "
                         f"{lp['tool_calls_max']} · capped {lp['capped']} · none {lp['no_call']} · list price "
                         f"${lp['cost_usd']} (${lp['cost_usd_per_right']} per right) · {lp['tools']}")
        if b.get("small_model_ms"):
            lines.append("    ms: " + " · ".join(f"{k} p50 {v['p50']} p95 {v['p95']}" for k, v in b["small_model_ms"].items()))
        pk = b.get("picker")
        if pk:
            lines.append(f"    picker: {pk['quotes_exact']}/{pk['quotes']} quotes verbatim · abstained {pk['abstained']} · "
                         f"unparsed {pk['unparsed']} · an answer turn quoted on {pk['answer_turn_quoted']}/{pk['n']}")
        rv = b.get("retrieval")
        if rv and rv.get("n"):
            lines.append(f"    answer turn in the prompt: {rv['answer_turn_shown']}/{rv['answer_turn_marked']} "
                         f"({rv['answer_turn_shown_pct']}%) · model called {rv['model_called']}/{rv['n']} · prompt "
                         f"chars p50 {rv['prompt_chars_p50']} p95 {rv['prompt_chars_p95']} · context build ms p50 "
                         f"{rv['context_ms_p50']} p95 {rv['context_ms_p95']}")
        for cat, c in b["categories"].items():
            f1 = f"  F1 {c['f1']}" if locomo and c.get("f1") is not None else ""
            lines.append(f"    {cat:28} {str(c['accuracy']):>6}%  (n={c['n']}){f1}"
                         + (f"  ungraded {c['ungraded']}" if c["ungraded"] else ""))
    for path, g in (s.get("gain_over_closed_book") or {}).items():
        lines.append(f"\n  {path} above closed-book: {g['right']} v {g['closed_book_right']} right of {g['n']} "
                     f"({g['gain_points']:+} points) · only {path} right {g['only_this']}, only closed-book right "
                     f"{g['only_closed_book']}")
    if s.get("doors"):
        lines.append(render_doors(s["doors"]))
    lines.append(f"\n  plan calls: {s['calls_total']} · Sleep wall {s['sleep_wall_seconds']} s")
    for phase, c in sorted(s["calls_by_phase"].items()):
        lines.append(f"    {phase:8} {c['calls']:5} calls  {c['seconds']:8.1f} call-seconds")
    if cfg["dataset"] in ("personalizationv4", "personamem-v2"):
        lines.append("\n  Graded by the judge against the reference answer, not by the nearest choice: not comparable "
                     "with the papers' accuracy. Read a path by its gain above closed-book.")
    elif locomo:
        lines.append("\n  Published LoCoMo J (categories 1-4, gpt-4o-mini readers, different judges): Mem0 66.9, "
                     "Mem0g 68.4, full-context 72.9, Zep 75.1 (its re-run), Letta filesystem 74.0. Indicative only.")
    else:
        lines.append("\n  Published LongMemEval (gpt-4o reader + judge): full-context S 60.6, oracle 87.0 (paper); "
                     "Zep 71.2 on S. Indicative only.")
    return "\n".join(lines)
