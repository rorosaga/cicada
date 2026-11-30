"""The Writer's light tier, measured: arm a night, then read it one page at a time (ruling 85, `writer_tier`).

    api/.venv/bin/python -m api.scripts.writer_shadow arm --bank <path> [--nights 1]
    api/.venv/bin/python -m api.scripts.writer_shadow off --bank <path>
    api/.venv/bin/python -m api.scripts.writer_shadow report --bank <path> [--run ID] [--json]

``arm`` writes one small file beside the bank's own Sleep state (outside the bank): the next run that writes a page
also makes each save-only page's write on the engine's light model, checks it by code and throws it away. Every page is
still written by the person's model exactly as before; the shadow adds the light model's calls (measured 2026-11-30:
about a twentieth of a rewrite's price each). It turns itself off when its nights are used.

``report`` prints **one row per page** (ids, counts and enums only; never a word of a page or of an answer): the tier
the rule gave it and why, and for a light page the check of the person's model's write beside the light one's. Counts
alone do not decide this (the 2026-10-20 sweep wrote eight wrong settles from counts): the page ids are there so the
reader can open each page. A totals block closes it. It starts no run and calls no model. Exit 0 done, 2 not a bank.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def _why(side: dict | None) -> str:
    if not isinstance(side, dict):
        return "-"
    if side.get("ok"):
        return "ok"
    error = f":{side['error']}" if side.get("error") else ""
    return "FAIL " + ",".join(str(w) for w in side.get("why") or []) + error


def summarize(rows: list[dict]) -> dict:
    light = [r for r in rows if r.get("tier") == "light"]
    compared = [r for r in light if isinstance(r.get("light"), dict)]
    agree = [r["agree"] for r in compared if isinstance(r.get("agree"), (int, float))]
    return {
        "pages": len(rows),
        "main": dict(Counter(str(r.get("reason")) for r in rows if r.get("tier") != "light")),
        "light": len(light),
        "light_passed": sum(1 for r in compared if r["light"].get("ok")),
        "light_failed": dict(Counter(w for r in compared if not r["light"].get("ok") for w in r["light"].get("why") or [])),
        "main_model_failed_the_same_check": sum(1 for r in compared if not (r.get("main") or {}).get("ok")),
        "agreement_mean": round(sum(agree) / len(agree), 2) if agree else None,
        "models": dict(Counter(f"{r.get('main_model')} -> {r.get('light_model')}" for r in compared)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("arm", "off", "report"))
    parser.add_argument("--bank", required=True, type=Path)
    parser.add_argument("--nights", type=int, default=1)
    parser.add_argument("--run", default=None, help="report one run's rows (default: the latest run)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    bank = args.bank.expanduser()
    if not (bank / "entities").is_dir():
        print(f"not a bank: {bank}", file=sys.stderr)
        return 2
    from api.services import writer_tier

    if args.action == "arm":
        state = writer_tier.arm(bank, args.nights)
        print(f"Armed for {state['nights']} run(s). Every page is still written as before; this only measures.")
        return 0
    if args.action == "off":
        print("Off." if writer_tier.disarm(bank) else "It was not armed.")
        return 0
    rows = writer_tier.rows(bank)
    runs = list(dict.fromkeys(str(r.get("run")) for r in rows))
    run = args.run or (runs[-1] if runs else None)
    rows = [r for r in rows if str(r.get("run")) == run]
    out = {"run": run, "runs": runs, "armed": writer_tier.armed(bank), "rows": rows, "totals": summarize(rows)}
    if args.json:
        print(json.dumps(out, indent=1, sort_keys=True))
        return 0
    print(f"run {run} ({len(rows)} page(s) written); runs recorded: {len(runs)}")
    print(f"{'page':40} {'type':9} {'tier':5} {'reason':20} {'main':22} {'light':30} {'share m/l':10} agree")
    for r in rows:
        main_side, light_side = r.get("main"), r.get("light")
        share = "-"
        if isinstance(main_side, dict) and isinstance(light_side, dict):
            share = f"{main_side.get('share')}/{light_side.get('share')}"
        print(f"{str(r.get('page'))[:40]:40} {str(r.get('type'))[:9]:9} {str(r.get('tier')):5} "
              f"{str(r.get('reason'))[:20]:20} {_why(main_side)[:22]:22} {_why(light_side)[:30]:30} {share:10} "
              f"{r.get('agree') if r.get('agree') is not None else '-'}")
    print(json.dumps(out["totals"], indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
