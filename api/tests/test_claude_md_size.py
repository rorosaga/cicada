"""CLAUDE.md stays a map, not the manual (2026-10-01; the rails left it 2026-12-04).

CLAUDE.md is loaded into every agent session. It had grown to 203,000 characters — past Claude Code's 150,000-character
warning — because every feature PR added its implementation detail there. The detail moved word for word to
``docs/architecture/``; CLAUDE.md keeps the mission, the working rules, every rail in short form and a map of the area
docs. A PR updates the area doc its change makes wrong and touches CLAUDE.md only when a rail changes.

2026-12-04 (text audit): a blinded ablation (two real tasks, three replicates each, full text vs rails only vs a short
root) found the in-context rails and mission did not change agents' work, so they moved word for word to
``docs/architecture/rails.md`` and ``docs/goals/mission.md``. CLAUDE.md keeps where things are, the privacy rule word
for word, and one imperative line per rail no lint enforces (coordinator, 2026-12-04: a rail's worth shows in rare
violations two tasks cannot measure), under the heading of its section in rails.md. The limit keeps it that size.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE = ROOT / "CLAUDE.md"
LIMIT = 6_000


def test_claude_md_stays_under_the_limit():
    size = len(CLAUDE.read_text(encoding="utf-8"))
    assert size <= LIMIT, (
        f"CLAUDE.md is {size:,} characters (limit {LIMIT:,}). A rail goes in docs/architecture/rails.md, detail in its "
        "area doc; CLAUDE.md only points at them."
    )


def test_every_architecture_doc_it_links_exists_and_is_linked():
    text = CLAUDE.read_text(encoding="utf-8")
    linked = set(re.findall(r"\]\((docs/architecture/[\w.-]+\.md)\)", text))
    assert linked, "CLAUDE.md must map the area docs"
    for rel in linked:
        assert (ROOT / rel).is_file(), f"CLAUDE.md links {rel}, which does not exist"
    on_disk = {f"docs/architecture/{p.name}" for p in (ROOT / "docs/architecture").glob("*.md")}
    assert on_disk <= linked, f"area docs CLAUDE.md does not map: {sorted(on_disk - linked)}"


# Rails a lint enforces, so CLAUDE.md need not carry a line for them: {rails.md section: count}.
ENFORCED = {"Storage, claims and provenance": 6}   # Events (G141): test_event_claims_one_writer.py; Save groups (G260 S5): test_saved_groups.py; Reminders (G272): test_reminders.py; Backups (G282): test_backup.py; Training record (G283): test_training_record.py; Facts ledger (G290): test_facts_ledger.py


def _bullets_by_section(text: str, start: str) -> dict[str, int]:
    out, section = {}, None
    for line in text[text.index(start):].splitlines():
        if line.startswith("### "):
            section = line[4:].strip()
        elif section and line.startswith("- "):
            out[section] = out.get(section, 0) + 1
    return out


def test_every_rail_no_lint_enforces_has_its_line_in_claude_md():
    rails = _bullets_by_section((ROOT / "docs/architecture/rails.md").read_text(encoding="utf-8"), "## The rails")
    rails = {k: v - ENFORCED.get(k, 0) for k, v in rails.items() if v - ENFORCED.get(k, 0)}
    mapped = _bullets_by_section(CLAUDE.read_text(encoding="utf-8"), "## Rails")
    assert mapped == rails, f"CLAUDE.md lines per rails.md section {mapped} != rails without a lint {rails}"
