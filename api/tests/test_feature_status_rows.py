"""`docs/goals/feature-status.md` never keeps a row that is still waiting on its own PR (5 Dec 2026).

Every PR wrote its row before it had a number ("PR open | pending", "(this PR)") and nothing came back to settle it:
by 5 Dec about 170 rows read open for PRs merged weeks before. A PR cannot know its number until `gh pr create`
returns it, so the working order is: open the PR, then write the row (`merged`, its `#n`, today's date) in a second
commit before the squash-merge. This lint is what makes the order stick: it fails on a status that says a PR is open,
pending or in review, on a PR cell that says `pending` or `this PR`, and on a status that names a branch instead of a
PR. `PR #n` is allowed (a number is a record anyone can look up), and so are `building` and `proposed`.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "docs" / "goals" / "feature-status.md"

# A status that says the PR is not yet known or not yet merged, and a PR cell that is a placeholder.
_BAD_STATUS = re.compile(
    r"^PR$|^PR \(|\bPRs? (open|pending)\b|\bthis (PR|branch)\b|\bin review\b|\bnot merged\b|\bPR to `dev`"
    r"|\bPR not opened\b|\bno PR yet\b|\bCommitted on a branch\b|\bbranch pushed\b|\bBuilt,? PR\b",
    re.I,
)
_BAD_PR = re.compile(r"^(pending|this PR|\(this PR\))$|\bthis PR\b", re.I)


def _rows():
    for n, line in enumerate(FILE.read_text(encoding="utf-8").splitlines(), 1):
        if not line.startswith("|") or n < 11:
            continue
        cells = [c.strip() for c in line.strip()[1:].rstrip("|").strip().split(" | ")]
        yield n, cells


def test_no_row_waits_on_a_pr_that_has_no_number_or_never_settled():
    bad = []
    for n, cells in _rows():
        # Five columns: ID, Feature, Status, PR, Updated. A shorter row (older, hand-written) is checked on every
        # cell after its feature text instead, so a placeholder cannot hide in it.
        status, pr = (cells[-3], cells[-2]) if len(cells) >= 5 else (" | ".join(cells[2:]), "")
        if _BAD_STATUS.search(status) or _BAD_PR.search(pr):
            bad.append(f"line {n}: status {status[:50]!r}, PR {pr[:30]!r}")
    assert not bad, (
        "feature-status.md rows must not wait on their own PR. Open the PR, take its number from `gh pr create`, then "
        "write the row (`merged`, `#n`, the date) in a second commit before you squash-merge:\n" + "\n".join(bad)
    )
