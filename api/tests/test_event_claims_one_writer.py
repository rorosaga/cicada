"""G141: only ``progress.py`` writes a ``happened`` or ``milestone`` claim (CLAUDE.md, "Events").

Without progress's rules a plain write stores a happening with no status and no born-closed validity. The agent door
refuses one at run time (``agentic_write``); this lint keeps every other module from building one: a ``predicate=``
keyword whose value is the event predicate, by its constant or its literal, appears only in the one writer.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WRITER = REPO / "api" / "services" / "progress.py"
EVENT_NAMES = {"HAPPENED", "MILESTONE"}
EVENT_LITERALS = {"happened", "milestone"}


def _python_files():
    for root in (REPO / "api", REPO / "mcp"):
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = [d for d in dirnames if d not in {".venv", "tests", "__pycache__"}]
            for name in filenames:
                if name.endswith(".py"):
                    yield Path(dirpath) / name


def _is_event(value: ast.expr) -> bool:
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value.strip().lower() in EVENT_LITERALS
    if isinstance(value, ast.Name):
        return value.id in EVENT_NAMES
    if isinstance(value, ast.Attribute):
        return value.attr in EVENT_NAMES
    return False


def _event_writes(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.keyword) and node.arg == "predicate" and _is_event(node.value)]


def test_only_progress_builds_an_event_claim():
    offenders = [f"{p.relative_to(REPO)}:{line}" for p in _python_files() if p != WRITER for line in _event_writes(p)]
    assert offenders == [], f"an event claim built outside progress.py (G141): {offenders}"


def test_the_lint_sees_the_writer_it_exists_for():
    assert _event_writes(WRITER), "progress.py no longer builds an event claim the way this lint looks for one"
