"""The test files not yet held to pass on Windows (G187): `windows-pending.txt`, one file name per line.

`conftest.py` marks every test in those files `windows_pending`. Two CI jobs then run two steps each: `crucial-windows`
over the crucial tier (every PR and push to dev), `backend-windows` over the whole suite in shards (a push to dev):

* `-m "... and not windows_pending"`: must pass.
* `-m "... and windows_pending" --junitxml=<report>`, then this script on the report. It fails when a listed file
  ran and none of its tests failed: that file is green on Windows and its line must go. So the list only shrinks.
  A line starting with `~` names a file that fails only on some runs; it is left out of that check. The crucial job
  passes `--crucial`: it judges only a file the crucial tier runs whole, since a file listed for a failure outside the
  tier passes there and is still pending.

    python api/tests/_windows_pending.py [--crucial] <junit.xml>   exit 1 naming the files to take off the list
    python api/tests/_windows_pending.py --failing <junit.xml>     print the files with a failure, one per line
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

LIST = Path(__file__).resolve().parent / "windows-pending.txt"


#: A line that starts with this names a file that fails on Windows only on some runs: it is not held to pass, and a
#: run where it passes does not ask for its line back.
SOMETIMES = "~"


def _lines(path: Path) -> list[str]:
    try:
        raw = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [line.split("#", 1)[0].strip() for line in raw if line.split("#", 1)[0].strip()]


def files(path: Path = LIST) -> frozenset[str]:
    """The listed file names, without comments or blanks. Empty when the list is missing."""
    return frozenset(line.lstrip(SOMETIMES).strip() for line in _lines(path))


def sometimes(path: Path = LIST) -> frozenset[str]:
    """The listed files that fail only on some runs (a ``~`` line)."""
    return frozenset(line.lstrip(SOMETIMES).strip() for line in _lines(path) if line.startswith(SOMETIMES))


def outcomes(report: Path) -> dict[str, list[int]]:
    """``{test file name: [tests that ran, tests that failed or errored]}`` from a junit report."""
    out: dict[str, list[int]] = {}
    for case in ET.parse(report).getroot().iter("testcase"):
        name = (case.get("classname") or "").split(".")
        file = next((part for part in name if part.startswith("test_")), "") + ".py"
        if file == ".py":
            continue
        row = out.setdefault(file, [0, 0])
        if case.find("skipped") is None:
            row[0] += 1
        if case.find("failure") is not None or case.find("error") is not None:
            row[1] += 1
    return out


def passing(report: Path, listed: frozenset[str] | None = None) -> list[str]:
    """The listed files that ran with no failure: their lines must leave the list. Never a ``~`` file."""
    listed = files() - sometimes() if listed is None else listed
    seen = outcomes(report)
    return sorted(f for f in listed if f in seen and seen[f][0] > 0 and seen[f][1] == 0)


def whole_crucial() -> frozenset[str]:
    """The test files the crucial tier runs whole (a bare `test_x.py` line in `crucial.txt`)."""
    try:
        from api.tests import _crucial
    except ImportError:   # run as a script from the repository root (the CI step): its folder is not a package there
        sys.path.insert(0, str(LIST.parent))
        import _crucial

    return frozenset(name for name, inner in _crucial.backend_entries() if not inner)


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--failing":
        for name, (_ran, failed) in sorted(outcomes(Path(argv[1])).items()):
            if failed:
                print(name)
        return 0
    crucial_only = argv[:1] == ["--crucial"]
    argv = argv[1:] if crucial_only else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    judged = files() - sometimes()
    done = passing(Path(argv[0]), judged & whole_crucial() if crucial_only else judged)
    if done:
        print("These files pass on Windows now. Take them off api/tests/windows-pending.txt:")
        for name in done:
            print(f"  {name}")
        return 1
    print(f"{len(files())} files still pending on Windows")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
