#!/usr/bin/env python3
"""Hold a signed Cicada.app to what Apple's notary service checks, before Apple is asked (G182).

    check_signed.py <Cicada.app> --team TEAMID      a Developer ID build: every file is signed by that team
    check_signed.py <Cicada.app> --rehearsal        a self-signed or ad hoc rehearsal: everything but the team
                                                    (an ad hoc signature carries no timestamp, so that is noted)

For every Mach-O file, and every Mach-O inside a zip or wheel (the service opens nested archives): a signature that
verifies, the hardened runtime, a secure timestamp, the team, an SDK of macOS 10.9 or later, and no get-task-allow.
Executables carry the entitlements of their kind. Exits 1 listing each file and what is wrong with it; it never prints
a certificate's name. Stdlib only.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import os
import plistlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
MAGIC = {b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}


def is_macho(head: bytes) -> bool:
    if head[:4] not in MAGIC:
        return False
    # A Java class file shares 0xcafebabe; a fat Mach-O's architecture count is small.
    return not (head[:4] == b"\xca\xfe\xba\xbe" and int.from_bytes(head[4:8], "big") > 30)


def machos(root: Path) -> List[Path]:
    found = []
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = Path(base) / name
            if not path.is_symlink():
                with open(path, "rb") as fh:
                    if is_macho(fh.read(8)):
                        found.append(path)
    return sorted(found)


def archived_machos(root: Path) -> List[str]:
    """Mach-O files inside zips and wheels: the service unpacks them, and nothing signs them there."""
    found = []
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = Path(base) / name
            if path.is_symlink() or not zipfile.is_zipfile(path):
                continue
            try:
                with zipfile.ZipFile(path) as archive:
                    for entry in archive.infolist():
                        if not entry.is_dir():
                            with archive.open(entry) as fh:
                                if is_macho(fh.read(8)):
                                    found.append(f"{path}!{entry.filename}")
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError):
                continue
    return found


def parse_display(text: str) -> Dict[str, object]:
    """The facts of one `codesign -dvvv` answer."""
    flags = re.search(r"flags=0x[0-9a-f]+\(([^)]*)\)", text)
    team = re.search(r"^TeamIdentifier=(.+)$", text, re.M)
    return {
        "flags": set(flags.group(1).split(",")) if flags else set(),
        "team": team.group(1).strip() if team and team.group(1).strip() != "not set" else "",
        "timestamp": bool(re.search(r"^Timestamp=", text, re.M)),
        "developer_id": "Authority=Developer ID Application:" in text,
    }


def sdk_of(text: str) -> Optional[tuple]:
    """The lowest SDK `otool -l` records (LC_BUILD_VERSION or LC_VERSION_MIN_MACOSX)."""
    found = [tuple(int(p) for p in v.split(".")[:2]) for v in re.findall(r"^\s+sdk (\d+(?:\.\d+)+)", text, re.M)]
    return min(found) if found else None


def judge(facts: Dict[str, object], sdk: Optional[tuple], entitlements: Dict[str, object], wanted: Dict[str, object],
          team: str) -> List[str]:
    """What the service would refuse, or what would be wrong with this build. `team` is "" in a rehearsal."""
    wrong = []
    if "runtime" not in facts["flags"]:
        wrong.append("no hardened runtime")
    adhoc = "adhoc" in facts["flags"]
    if not facts["timestamp"] and not (adhoc and not team):
        wrong.append("no secure timestamp")
    if team and not facts["developer_id"]:
        wrong.append("not signed with a Developer ID Application certificate")
    if team and facts["team"] != team:
        wrong.append("signed by another team" if facts["team"] else "signed by no team")
    if sdk is not None and sdk < (10, 9):
        wrong.append(f"built with the macOS {sdk[0]}.{sdk[1]} SDK (10.9 or later is needed)")
    if entitlements.get("com.apple.security.get-task-allow"):
        wrong.append("get-task-allow is set")
    if entitlements != wanted:
        wrong.append(f"entitlements differ: has {sorted(entitlements)}, wants {sorted(wanted)}")
    return wrong


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True)


def check(path: Path, main: Path, team: str) -> List[str]:
    verified = _run("codesign", "--verify", "--strict", str(path))
    if verified.returncode != 0:
        return ["its signature does not verify"]
    facts = parse_display(_run("codesign", "-dvvv", str(path)).stderr.decode("utf-8", "replace"))
    raw = _run("codesign", "-d", "--entitlements", "-", "--xml", str(path)).stdout
    entitlements = plistlib.loads(raw) if raw.strip() else {}
    executable = os.access(path, os.X_OK) and path.suffix not in (".so", ".dylib")
    wanted: Dict[str, object] = {}
    if path == main:
        wanted = plistlib.loads((HERE / "Cicada.entitlements").read_bytes())
    elif executable:
        wanted = plistlib.loads((HERE / "Cicada-helper.entitlements").read_bytes())
    return judge(facts, sdk_of(_run("otool", "-l", str(path)).stdout.decode("utf-8", "replace")), entitlements, wanted, team)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("app", type=Path)
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--team", default="")
    who.add_argument("--rehearsal", action="store_true")
    args = parser.parse_args(argv)
    app = args.app.resolve()
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    main_binary = app / "Contents" / "MacOS" / info["CFBundleExecutable"]
    files = machos(app / "Contents")
    if main_binary not in files:
        print(f"✗ no main executable at {main_binary}", file=sys.stderr)
        return 1
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(zip(files, pool.map(lambda p: check(p, main_binary, args.team), files)))
    bad = {str(p.relative_to(app)): w for p, w in results.items() if w}
    bad.update({str(Path(e).relative_to(app)): ["code inside an archive, which nothing signs"] for e in archived_machos(app)})
    for name, wrong in sorted(bad.items()):
        print(f"✗ {name}: {'; '.join(wrong)}", file=sys.stderr)
    if bad:
        print(f"✗ {len(bad)} of {len(files)} code files would be refused", file=sys.stderr)
        return 1
    print(f"  ✓ {len(files)} code files: signed, hardened runtime, SDK and entitlements as Apple asks"
          + (", one team, timestamped" if args.team else " (a rehearsal: the team is not checked)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
