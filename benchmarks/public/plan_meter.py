"""Read the Claude plan's usage windows, for a benchmark's before-and-after budget check (standard library only).

    python -m benchmarks.public.plan_meter            # one line: each window's utilization and reset

One tiny ``claude -p`` on haiku (no tools, no settings, no session kept) whose ``stream-json`` carries the CLI's own
``rate_limit_event`` (``api.services.agent_stream`` reads the same event for Sleep). The weekly figure moves in whole
points, so a run that spends less than one point reads the same before and after: read it around a run long enough
to move it, or bound the cost by the run's calls (2026-11-07 note).
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime


def read() -> dict[str, dict]:
    proc = subprocess.run(
        ["claude", "-p", "--model", "haiku", "--output-format", "stream-json", "--verbose", "--tools", "",
         "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence", "Reply with: ok"],
        text=True, capture_output=True, timeout=120, check=False,
        env={**__import__("os").environ, "CICADA_CAPTURE": "off", "CICADA_RECALL": "off"})
    windows: dict[str, dict] = {}
    for line in proc.stdout.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        info = obj.get("rate_limit_info") if isinstance(obj, dict) and obj.get("type") == "rate_limit_event" else None
        if not isinstance(info, dict):
            continue
        for name, entry in (info.get("unifiedWindows") or {}).items():
            if isinstance(entry, dict):
                windows[name] = {"utilization": entry.get("utilization"), "resets_at": entry.get("resetsAt")}
        if info.get("rateLimitType") and info.get("utilization") is not None:
            windows.setdefault(info["rateLimitType"], {"utilization": info["utilization"],
                                                       "resets_at": info.get("resetsAt")})
    return windows


def main() -> int:
    windows = read()
    if not windows:
        print("no rate_limit_event in the reply (the CLI sends one only on some calls): try again", file=sys.stderr)
        return 1
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    print(stamp, " ".join(f"{name}={round(100 * float(w['utilization']), 1)}%" for name, w in sorted(windows.items())
                          if w.get("utilization") is not None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
