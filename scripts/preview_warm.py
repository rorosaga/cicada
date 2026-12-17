"""One-time picture backfill for saves (G260 S1): the nightly warm-up's work, run now.

    api/.venv/bin/python -m scripts.preview_warm --memory <bank> [--dry-run] [--limit N] [--coverage]

``--dry-run`` lists every save it would ask for (entity id, origin, host, kind; no title, nothing fetched).
``--coverage`` prints ``coverage_report.saves``: per origin, how many saves have a picture on this Mac, and why not. The real run asks
through ``media_preview.warm_previews``: both fetch gates must be on, the preview rail, never the covers host.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
from pathlib import Path

from api.services import coverage_report, media_preview


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--memory", required=True, type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--coverage", action="store_true")
    ap.add_argument("--limit", type=int, default=10_000)
    args = ap.parse_args()
    if args.coverage:
        print(coverage_report.text("saves", coverage_report.saves(args.memory)))
        return
    if args.dry_run:
        plan = media_preview.warm_plan(args.memory)[:args.limit]
        for item in plan:
            print(f"{item.entity_id}\t{item.origin}\t{item.host}\t{item.kind}")
        print(f"# {len(plan)} would be asked;", dict(collections.Counter(i.origin for i in plan)))
        return
    print(asyncio.run(media_preview.warm_previews(args.memory, limit=args.limit)))


if __name__ == "__main__":
    main()
