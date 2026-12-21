#!/usr/bin/env python3
"""G182, G92 — how often releases are checked and downloaded, from GitHub's own download counts.

Every release publishes ``latest.json``, and an installed app reads the newest one at launch and every six hours, so
that file's download count is "update checks made while this version was the newest". GitHub keeps the count; Cicada
sends nothing for it and learns no id, address or machine. It does not say which version a checking Mac runs, and it
counts every fetch (the install line, a person clicking the file), so read it as a ceiling on checks, not a head count.

    python3 scripts/release/update_counts.py                      # asks `gh` for this repo's releases
    python3 scripts/release/update_counts.py --json releases.json # a saved reply of the releases API
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

REPO = "rorosaga/cicada"


def _when(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def rows(releases: list[dict], now: datetime) -> list[dict]:
    """One row per published release, newest first. A draft or a pre-release is never the newest an app reads."""
    published = sorted(
        (r for r in releases if not r.get("draft") and not r.get("prerelease") and r.get("published_at")),
        key=lambda r: _when(r["published_at"]),
    )
    out = []
    for i, release in enumerate(published):
        until = _when(published[i + 1]["published_at"]) if i + 1 < len(published) else now
        days = max((until - _when(release["published_at"])).total_seconds() / 86_400, 0.0)
        assets = {a["name"]: int(a.get("download_count") or 0) for a in release.get("assets", [])}
        checks = assets.get("latest.json")
        out.append({
            "version": release["tag_name"].removeprefix("v"),
            "days_newest": days,
            "checks": checks,
            # Under one day a rate says more than was measured.
            "checks_per_day": checks / days if checks is not None and days >= 1 else None,
            "downloads": sum(n for name, n in assets.items() if name.endswith((".zip", ".dmg"))),
        })
    return out[::-1]


def table(found: list[dict]) -> str:
    lines = [f"{'version':<10}{'days newest':>12}{'checks':>8}{'per day':>9}{'downloads':>11}"]
    for r in found:
        checks = "-" if r["checks"] is None else str(r["checks"])
        rate = "-" if r["checks_per_day"] is None else f"{r['checks_per_day']:.1f}"
        lines.append(f"{r['version']:<10}{r['days_newest']:>12.1f}{checks:>8}{rate:>9}{r['downloads']:>11}")
    return "\n".join(lines)


def _fetch(repo: str) -> list[dict]:
    reply = subprocess.run(["gh", "api", "--paginate", "--slurp", f"repos/{repo}/releases"],
                           capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return [release for page in json.loads(reply) for release in page]


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="a saved reply of the releases API, instead of asking gh")
    parser.add_argument("--repo", default=REPO)
    args = parser.parse_args(argv)
    releases = json.loads(args.json.read_text(encoding="utf-8")) if args.json else _fetch(args.repo)
    print(table(rows(releases, datetime.now(timezone.utc))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
