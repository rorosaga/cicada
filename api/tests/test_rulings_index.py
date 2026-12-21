"""Every ruling in docs/goals/TODO.md has its one row in the index above them, and every row has its ruling."""
from __future__ import annotations

import re
from pathlib import Path

TODO = Path(__file__).resolve().parents[2] / "docs" / "goals" / "TODO.md"


def test_the_index_and_the_rulings_name_the_same_numbers():
    section = TODO.read_text(encoding="utf-8").split("\n## Rulings that cost", 1)[1]
    index, rulings = section.split("\n### The rulings\n", 1)
    rows = re.findall(r"(?m)^\| (\d+[a-z]?) \|", index)
    heads = re.findall(r"(?m)^(\d+[a-z]?)\. \*\*", rulings)
    assert sorted(rows) == sorted(heads), (
        f"no index row: {sorted(set(heads) - set(rows))}; row with no ruling: {sorted(set(rows) - set(heads))}; "
        f"twice: {sorted({n for n in rows if rows.count(n) > 1} | {n for n in heads if heads.count(n) > 1})}"
    )
