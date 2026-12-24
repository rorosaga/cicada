"""Two names, one person or thing: the whole path on an invented bank (G209, 2026-12-22).

`same_name_e2e.py` is one name for two people. This is the other half: a typo, a nickname, initials, another alphabet or
language, an acronym, beside pairs that only look like one (two sisters, a company and its app, a nickname that is someone
else), and doubts a later night settles either way. Each case ends as one page or two, and says who was mixed.

    api/.venv/bin/python -m benchmarks.consolidation.two_names_e2e --out <new folder>            # the signed-in Claude plan
    api/.venv/bin/python -m benchmarks.consolidation.two_names_e2e --read <that folder>          # the report again, no model
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

FIXTURE = Path(__file__).with_name("two_names_e2e.json")


def _fold(text) -> str:
    return " ".join(str(text or "").casefold().split())


def _held(bank: Path) -> list[dict]:
    store = bank / "pending_entities.jsonl"
    return [json.loads(raw) for raw in store.read_text(encoding="utf-8").splitlines() if raw.strip()] if store.exists() else []


def report(bank: Path, cases: list[dict]) -> list[dict]:
    """Per case: the pages and waiting lines each name is on, whether one page holds both sides, what is asked about it."""
    from benchmarks.consolidation.run import entity_rows
    from api.services import markdown_parser, same_name_doubts
    from api.services.id_utils import sanitize_id

    pages, claims = entity_rows(bank)
    owner = {p["id"] for p in pages if p["owner"]}
    lines = {p["id"]: [_fold(x) for x in [*p["prose"].splitlines(), *(f"{c['text']} {c['object']}" for c in claims if c["page"] == p["id"])]]
             for p in pages}
    asked = []
    for path in sorted((bank / "inbox").glob("inbox-*.md")):
        fm = markdown_parser.parse(path).frontmatter or {}
        asked.append(fm)
    doubts = same_name_doubts.kept(bank)
    rows = []
    for case in cases:
        on = {}
        for side in ("a", "b"):
            names = {_fold(n) for n in case[side]}
            on[side] = {p["id"] for p in pages if p["id"] not in owner
                        and names & {_fold(p["name"]), *map(_fold, p["aliases"])}}
            on[side + "_held"] = [r["name"] for r in _held(bank) if _fold(r.get("name")) in names]
        def says(page: str, words: list[str], other: list[str]) -> bool:
            # A line that names the other side says something about both ("Bea met Beatriz Luna, the dentist"), so it mixes nothing.
            return any(any(w in ln for w in words) and not any(_fold(n) in ln for n in other) for ln in lines[page])

        a_on = {i for i in on["a"] | on["b"] if says(i, case["a_words"], case["a"] if i not in on["a"] and case["truth"] != "one" else [])}
        b_on = {i for i in on["a"] | on["b"] if says(i, case["b_words"], case["b"] if i not in on["b"] and case["truth"] != "one" else [])}
        both = sorted(a_on & b_on)
        one_page = len(on["a"] | on["b"]) == 1 and not on["a_held"] and not on["b_held"] and bool(on["a"] & on["b"] or both)
        ids = on["a"] | on["b"]
        names = {_fold(n) for n in case["a"] + case["b"]}
        questions = [f"{q.get('kind')}: {q.get('title') or q.get('question') or q.get('entity_name')}" for q in asked
                     if q.get("entity_id") in ids or q.get("merge_target_hint") in ids or _fold(q.get("entity_name")) in names]
        truth = case["truth"]
        verdict = ("WRONG JOIN" if (both or one_page) and truth != "one" else "joined" if one_page
                   else "missed" if truth == "one" else "apart")
        doubt = any(set(p) <= ids | {sanitize_id(n) for n in case["a"] + case["b"]} for p in doubts)
        rows.append({"case": case["name"], "truth": truth, "verdict": verdict, "pages": sorted(ids),
                     "held": on["a_held"] + on["b_held"], "both_on": both, "questions": questions, "doubt": doubt})
    return rows


def show(rows: list[dict]) -> None:
    for r in rows:
        print(f"{r['verdict']:11} {r['truth']:8} {r['case']:32} pages={r['pages']} waiting={r['held']} doubt={r['doubt']} asked={r['questions']}")
    print("wrong joins:", sum(r["verdict"] == "WRONG JOIN" for r in rows), " joined:",
          sum(r["verdict"] == "joined" for r in rows), "of", sum(r["truth"] == "one" for r in rows))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--read", type=Path)
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--judge", default="haiku")
    parser.add_argument("--clock", type=date.fromisoformat, default=date(2026, 12, 20))
    a = parser.parse_args()
    fixture = json.loads(a.fixture.read_text(encoding="utf-8"))
    out = a.read or a.out
    if out is None:
        parser.error("--out or --read")
    if not a.read:
        from benchmarks.consolidation import run as bench

        os.environ["CICADA_TWO_NAMES"] = "true"        # off by default (ruling 121)

        bench.PEOPLE["two_names"] = a.fixture
        out.mkdir(parents=True, exist_ok=True)
        snap = bench.run_leg(a.model, out, clock=a.clock, engine="plan", judge=a.judge, person="two_names")
        (out / "snap.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    rows = report(out / "bank", fixture["cases"])
    (out / "report.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    show(rows)
    return 1 if any(r["verdict"] == "WRONG JOIN" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
