"""One-time repair of claim spans that no longer point at their words (2026-12-08). See
``api/services/span_repair.py``.

  api/.venv/bin/python scripts/stale_spans_repair.py --memory <bank> --plan plan.jsonl
      the DRY RUN: reads the bank and its git history, writes only the plan file (one row per stale span: ids,
      old and new offsets and hashes, moved / no_match / no_version). Never a word of a conversation.
  api/.venv/bin/python scripts/stale_spans_repair.py --memory <live bank> --apply plan.jsonl [--check]
      the LIVE run: only the plan's ``moved`` rows; held in write admission, Sleep must be idle (asked of the
      backend), ONE commit authored ``cicada`` (``git revert`` undoes it). ``--check`` writes nothing.
"""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def sleep_is_running(base: str) -> bool:
    """The backend's own answer (a read-only GET): this process cannot see Sleep's flag."""
    token = (Path.home() / ".cicada" / "api_token").read_text().strip()
    req = urllib.request.Request(base.rstrip("/") + "/sleep/status", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        st = json.load(resp)
    return st.get("status") != "idle" or bool(st.get("writing"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--memory", required=True, type=Path)
    ap.add_argument("--plan", type=Path, help="dry run: write the plan here")
    ap.add_argument("--apply", type=Path, help="live: apply this reviewed plan")
    ap.add_argument("--check", action="store_true", help="with --apply: say what would be written, write nothing")
    ap.add_argument("--backend", default="http://127.0.0.1:8000")
    ap.add_argument("--no-sleep-check", action="store_true", help="a copy: there is no Sleep to ask")
    args = ap.parse_args()
    if bool(args.plan) == bool(args.apply):
        ap.error("give exactly one of --plan and --apply")

    from api.services import span_repair

    mem = args.memory.expanduser().resolve()
    if args.plan:
        rows = span_repair.plan(mem)
        args.plan.write_text("".join(json.dumps(r) + "\n" for r in rows))
        print(json.dumps(span_repair.totals(rows)))
        return 0
    rows = [json.loads(line) for line in args.apply.read_text().splitlines() if line.strip()]
    running = (lambda: False) if args.no_sleep_check else (lambda: sleep_is_running(args.backend))
    try:
        result = span_repair.apply(mem, rows, sleep_running=running, check=args.check)
    except span_repair.SleepRunning as exc:
        print(f"nothing written: {exc}")
        return 2
    print(json.dumps(result.as_dict()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
