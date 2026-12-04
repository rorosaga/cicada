"""The Writer shadow's readout: per lazy-article rule, how often a page it would have skipped was read within a week
(`lazy_articles`).

    api/.venv/bin/python -m api.scripts.lazy_articles_readout --bank <path> [--window 7] [--json]

Counts only (ids never printed): the nights logged, the Writer's calls on the nights whose window has closed, and per
rule the page-nights skipped, the share of the Writer's calls that is, and the miss rate three ways: opened (the app's
card, ``cicada_recall_detail``, ``cicada_project``), real reads (opened, or shown by recall or Ask: ruling 70's own
reads), and with the recall hook's injections. It starts no run, calls no model and writes nothing. Exit 0 printed,
2 not a bank, 3 no shadow store for this bank yet.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _pct(x) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bank", required=True, type=Path)
    parser.add_argument("--window", type=int, default=None, help="days after a night a read counts (default 7)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    bank = args.bank.expanduser()
    if not (bank / "entities").is_dir():
        print(f"not a bank: {bank}", file=sys.stderr)
        return 2
    from api.services import lazy_articles

    out = lazy_articles.readout(bank, window=args.window or lazy_articles.WINDOW_DAYS)
    if out is None:
        print("no Writer shadow store for this bank yet (it starts at the next Sleep run)", file=sys.stderr)
        return 3
    if args.json:
        print(json.dumps(out, indent=2))
        return 0
    print(f"nights closed: {len(out['nights_closed'])} ({', '.join(out['nights_closed']) or '-'})")
    print(f"nights still in their {out['window_days']}-day window: {', '.join(out['nights_open']) or '-'}")
    print(f"Writer calls on closed nights: {out['writer_calls']}")
    print()
    print(f"{'rule':<12} {'skipped':>8} {'new':>5} {'of calls':>9} {'pages':>6} "
          f"{'miss opened':>12} {'miss real':>10} {'miss +hook':>11}")
    for rule, r in out["rules"].items():
        print(f"{rule:<12} {r['skipped']:>8} {r['skipped_new']:>5} {_pct(r['share_of_calls']):>9} {r['unique_pages']:>6} "
              f"{_pct(r['miss_rate_opened']):>12} {_pct(r['miss_rate']):>10} {_pct(r['miss_rate_with_hook']):>11}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
