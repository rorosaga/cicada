#!/usr/bin/env python3
"""The README's Sponsors section, written from the one file that names sponsors (G268). The app reads the same file from
its own bundle. Run after changing a line of it; `api/tests/test_sponsors.py` fails while the two disagree."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = ROOT / "app/CicadaApp/Sources/CicadaApp/Resources/credits/sponsors.txt"
README = ROOT / "README.md"
START = "<!-- sponsors:start (shows only when there is someone to name) -->\n"
END = "<!-- sponsors:end -->\n"
#: A GitHub name (letters, digits and single inner hyphens, 39 at most), then its places in this order.
LINE = re.compile(r"((?=.{1,39} )[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*) (app|readme|app readme)")


def parse(text: str) -> list[tuple[str, set[str]]]:
    """Every name with its places; ValueError names the first line that breaks the format."""
    out: list[tuple[str, set[str]]] = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        m = LINE.fullmatch(line)
        if not m:
            raise ValueError(f"line {n}: write `<github-name> app`, `<github-name> readme` or `<github-name> app readme`")
        if out and out[-1][0].lower() >= m[1].lower():
            raise ValueError(f"line {n}: names go in alphabetical order, each once")
        out.append((m[1], set(m[2].split())))
    return out


def section(sponsors: list[tuple[str, set[str]]]) -> str:
    """What stands between the README's two markers: nothing when nobody is named there."""
    names = [f"[{name}](https://github.com/{name})" for name, places in sponsors if "readme" in places]
    if not names:
        return ""
    return "\n## Sponsors\n\nThank you for helping to keep Cicada going:\n" + ",\n".join(names) + ".\n\n"


def rendered(readme: str, sponsors: list[tuple[str, set[str]]]) -> str:
    if readme.count(START) != 1 or readme.count(END) != 1:
        raise ValueError("README.md needs its two sponsors markers, once each")
    before, rest = readme.split(START)
    return before + START + section(sponsors) + END + rest.split(END)[1]


if __name__ == "__main__":
    text = README.read_text(encoding="utf-8")
    README.write_text(rendered(text, parse(NAMES.read_text(encoding="utf-8"))), encoding="utf-8", newline="\n")
