"""Join every existing save to the lines of the person's own words that hold its link (G259; ``saved_join``).

    api/.venv/bin/python -m api.scripts.saved_join_backfill --bank <path>            # dry run: counts
    api/.venv/bin/python -m api.scripts.saved_join_backfill --bank <path> --items    # dry run: one line a save
    api/.venv/bin/python -m api.scripts.saved_join_backfill --bank <path> --apply    # write, then commit

The live Sleep pass joins only what is new since a bank's first join; a pair older than that (a note written before the
feature, a save imported before it) waits for this. Writing to an existing bank is the owner's call, after a dry run read
item by item (``--items`` prints the save's page, its door, and the person's words found for it, to this terminal only:
never paste it into a commit, a PR or a test). ``--apply`` writes ``said_with`` (and the ``named`` mark when absent) on
each save's episode, frontmatter only, and commits them in one commit, under the bank's write admission and page lock like the backend's own writers. No
model, no fetch. Exit 0 done, 2 not a bank, 3 Sleep holds the pages.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bank", required=True, type=Path)
    parser.add_argument("--items", action="store_true", help="print one line a save (to this terminal only)")
    parser.add_argument("--apply", action="store_true", help="write and commit")
    args = parser.parse_args(argv)
    bank = args.bank.expanduser().resolve()
    if not (bank / "episodes").is_dir() or not (bank / "entities").is_dir():
        print(json.dumps({"error": "not a bank"}))
        return 2

    from api.services import bank_index, episode_ids, saved_join

    found = saved_join.pairs(bank)
    doors: Counter = Counter()
    said_in: Counter = Counter()
    for stem, fm, chosen in found:
        doors[str(fm.get("origin") or fm.get("source") or "")] += 1
        for said in chosen:
            f = bank_index.file(bank, "episodes", f"{said.episode}.md")
            said_in[str(((f.frontmatter or {}) if f else {}).get("origin") or "")] += 1
        if args.items:
            words = []
            for said in chosen:
                f = bank_index.file(bank, "episodes", f"{said.episode}.md")
                if f is not None:
                    words.append(saved_join._clean(f.body()[said.start:said.end]))
            print(f"{fm.get('media_entity_id')}\t{fm.get('origin')}\t{' | '.join(w for w in words if w)}")
    report = {"saves_to_join": len(found), "by_door": dict(doors.most_common()), "words_from": dict(said_in.most_common())}
    if not args.apply:
        print(json.dumps(report, indent=2))
        return 0
    from api.services import git_service, page_lock, write_admission

    # The live backend's own write path: admission held shared (Sleep cannot open its window meanwhile, and a Sleep
    # holding the pages refuses this), then the page lock, then git's write lock inside the commit (R-B1).
    try:
        with write_admission.admitted(bank), page_lock.page_lock(bank):
            paths = saved_join.join(bank, at=episode_ids.utc_now_iso(), backfill=True)
            report["written"] = len(paths)
            if paths and (bank / ".git").exists():
                git_service.commit_paths_sync(
                    bank, f"Saves joined to the person's own words ({len(paths)})\n\nCicada-Author: cicada", paths)
                report["committed"] = True
    except write_admission.SleepHolding:
        print(json.dumps({"error": "Sleep is holding this bank's pages: run it again once Sleep has finished"}))
        return 3
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
