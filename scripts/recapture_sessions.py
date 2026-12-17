"""One-time recapture of Claude Code sessions cut before Sleep read them (G110, ruling 100). See
``api/services/session_recapture.py``.

  api/.venv/bin/python scripts/recapture_sessions.py --memory <bank copy> --table out.tsv --no-sleep-check
      the DRY RUN: run it on a COPY of the bank with a scratch CICADA_HOME; it writes the copy, never the live bank.
  api/.venv/bin/python scripts/recapture_sessions.py --memory <live bank> --apply --table out.tsv
      the LIVE run: held in write admission, Sleep must be idle (asked of the backend), ONE commit with trailers.

The table has ids, numbers and an enum per session: no title, no conversation content.
"""
import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def sleep_is_idle(base: str) -> bool:
    """The backend's own answer (a read-only GET): this process cannot see Sleep's flag."""
    token = (Path.home() / ".cicada" / "api_token").read_text().strip()
    req = urllib.request.Request(base.rstrip("/") + "/sleep/status", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        st = json.load(resp)
    return st.get("status") == "idle" and not st.get("writing")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--memory", required=True, type=Path, help="the bank (a copy for a dry run)")
    ap.add_argument("--apply", action="store_true", help="the live run: admission, Sleep idle, one commit")
    ap.add_argument("--table", type=Path, help="write the per-session table here (TSV)")
    ap.add_argument("--backend", default="http://127.0.0.1:8000")
    ap.add_argument("--no-sleep-check", action="store_true", help="a copy: there is no Sleep to ask")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--commit-pending", type=Path, metavar="TABLE",
                    help="resume: commit, once, the episodes of this table's revision rows that a run wrote and could not commit")
    args = ap.parse_args()

    from api.config import get_settings
    from api.services import session_recapture as sr, write_admission

    keep = get_settings().capture_assistant_replies
    mem = args.memory.expanduser().resolve()
    idle = None if args.no_sleep_check else (lambda: sleep_is_idle(args.backend))
    if args.commit_pending:
        ids = {l.split("\t")[0] for l in args.commit_pending.read_text().splitlines()[1:] if l.split("\t")[5] == "revision"}
        written = sr.uncommitted(mem, ids)
        with write_admission.shared(mem):
            ok = bool(written) and sr.commit(mem, [], written)
        print(json.dumps({"episodes": len(written), "committed": ok}))
        return 0
    if args.apply:
        try:
            rows, committed = sr.apply(mem, keep_assistant=keep, sleep_is_idle=idle, limit=args.limit)
        except write_admission.SleepHolding:
            print("Sleep holds the pages: nothing written. Run again once it is idle.")
            return 2
    else:
        # The dry run writes the copy through the same writer; the commit is the copy's, so a revert is tried there.
        rows, written = sr.run(mem, keep_assistant=keep, limit=args.limit)
        committed = sr.commit(mem, rows, written) if os.path.isdir(mem / ".git") else False
    if args.table:
        args.table.write_text("\n".join("\t".join(r) for r in [sr.HEADER, *(row.cells() for row in rows)]) + "\n")
    print(json.dumps({**sr.totals(rows), "committed": committed}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
