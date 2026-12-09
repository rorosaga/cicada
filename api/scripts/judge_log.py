"""Turn the private judge-verdict log on or off on this Mac (ruling 107, `services/judge_log`).

    api/.venv/bin/python -m api.scripts.judge_log on | off | status

It is machine-wide and starts no run. The rows go to ``$CICADA_HOME/sleep/<bank>/judge-shadow.jsonl``: ids, score bands
and verdicts, never text. ``off`` keeps what was already written.
"""
from __future__ import annotations

import argparse

from api.services import judge_log


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("on", "off", "status"))
    args = parser.parse_args(argv)
    switch = judge_log.switch_path()
    if args.action == "on":
        switch.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        switch.touch(mode=0o600)
    elif args.action == "off":
        switch.unlink(missing_ok=True)
    rows = 0
    for log in switch.parent.glob(f"sleep/*/{judge_log.LOG_FILE}"):
        with log.open("rb") as fh:
            rows += sum(1 for _ in fh)
    print(f"judge log: {'on' if judge_log.on() else 'off'}, {rows} row(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
