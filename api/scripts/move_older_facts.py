"""Move the older facts of a memory's very long pages beside them: run by the person, never by an update (G290;
``api.services.facts_move``).

    api/.venv/bin/python -m api.scripts.move_older_facts --bank <path>            # dry run: counts only
    api/.venv/bin/python -m api.scripts.move_older_facts --bank <path> --apply    # move them, one `cicada` commit
    api/.venv/bin/python -m api.scripts.move_older_facts --bank <path> --undo     # put every one back, one commit

A page with more than ``facts_ledger.FACTS_MAX`` facts keeps the ``facts_ledger.SPILL_TO`` that matter most now; the rest
go, word for word, to ``entities/<id>.facts.jsonl`` beside it, where search, Ask and every reader still find them. Until this
has run once a memory moves nothing, whatever version of the app it has and however long a page grows; from then on a page
that grows past the limit is split as it is written. ``--undo`` works at any later time, for every page.

Refused while Sleep runs. A page with changes git does not hold yet is left alone and counted. Prints one JSON object of
counts (never a page name or a word of the memory). Exit 0 done, 2 not a memory, 3 refused, 4 a page did not read back the
same and was put back as it was.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from api.scripts.migrate_claims_jsonl import backend_running


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="move_older_facts", description=__doc__.splitlines()[0])
    parser.add_argument("--bank", required=True, help="the memory's directory (holds entities/)")
    does = parser.add_mutually_exclusive_group()
    does.add_argument("--apply", action="store_true", help="move and commit; without it, report counts only")
    does.add_argument("--undo", action="store_true", help="put every moved fact back on its page and commit")
    args = parser.parse_args(argv)
    bank = Path(args.bank).expanduser().resolve()
    if not (bank / "entities").is_dir():
        print(json.dumps({"error": "not a memory: no entities/ directory"}))
        return 2

    from api.services import facts_move

    if not (args.apply or args.undo):
        print(json.dumps(facts_move.survey(bank).counts()))
        return 0
    try:
        result = facts_move.run(bank, sleep_running=backend_running, undo=args.undo)
    except facts_move.SleepRunning as exc:
        print(json.dumps({"refused": str(exc)}))
        return 3
    print(json.dumps(result.counts()))
    return 4 if result.failed_check else 0


if __name__ == "__main__":
    sys.exit(main())
