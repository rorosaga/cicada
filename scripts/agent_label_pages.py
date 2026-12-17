"""Pages Sleep made from an agent's own label, listed and archived (G264). A dry run unless ``--apply``.

The dry run reads the bank (no model, no write) and prints, per page, the id, type, status and how many of its source
conversations are agent sessions or the person's own; titles are never printed. A page one of the person's own
conversations names is KEPT, and so is any page ``--keep`` names (`agent_label_sweep.plan`).

``--apply`` asks the RUNNING backend to archive them (`POST /agent-label-pages/archive`): one admitted transaction, one
Cicada commit through the bank's one git writer, refused (409) while Sleep holds the pages or when the plan moved since
the dry run. Undo: revert that commit.

  api/.venv/bin/python scripts/agent_label_pages.py --memory /path/to/bank [--keep id ...]          # dry run
  api/.venv/bin/python scripts/agent_label_pages.py --memory /path/to/bank [--keep id ...] --apply --plan <stamp> \\
      --api http://127.0.0.1:8000 --token-file ~/.cicada/api_token
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.services import agent_label_sweep  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--memory", type=Path, required=True, help="the bank folder")
    parser.add_argument("--keep", nargs="*", default=[], help="page ids to keep although they match")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--plan", help="the stamp the dry run printed, for --apply")
    parser.add_argument("--api", help="the running backend, for --apply")
    parser.add_argument("--token-file", type=Path, help="its api_token file, for --apply")
    args = parser.parse_args(argv)
    rows, n_labels = agent_label_sweep.plan(args.memory, args.keep)
    print(f"labels the bank's agent sessions give: {n_labels}")
    print("id | type | status | sources | agent sessions | person's conversations | person's names it | verdict")
    for r in rows:
        print(f"{r['id']} | {r['type']} | {r['status']} | {r['sources']} | {r['agent_sources']} | "
              f"{r['person_sources']} | {r['person_says_it']} | {'KEEP' if r['keep'] else 'archive'}")
    n_archive = sum(1 for r in rows if not r["keep"])
    stamp = agent_label_sweep.stamp(rows)
    print(f"matched {len(rows)}, archive {n_archive}, keep {len(rows) - n_archive}; plan {stamp}")
    if not args.apply:
        print("dry run: nothing written.")
        return 0
    if not args.api or not args.token_file or not args.plan:
        print("--apply needs --plan, --api and --token-file: the running backend does the writing")
        return 2
    if args.plan != stamp:
        print("refused: this is not what the dry run listed. Run the dry run again.")
        return 1
    body = {"plan": stamp, "keep": list(args.keep)}
    request = urllib.request.Request(
        f"{args.api.rstrip('/')}/agent-label-pages/archive", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {args.token_file.read_text().strip()}"})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:   # noqa: S310 - the person's own backend
            answer = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        print(f"refused: {exc.code}")
        return 1
    print(f"archived {answer.get('archived')}, kept {answer.get('kept')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
