"""CLAUDE.md and the rails point, they do not explain (text audit 2026-12-04).

CLAUDE.md and ``docs/architecture/rails.md`` name the module or file that holds each rail (`episode_scrub`,
`docs/architecture/storage.md`) instead of describing it, so the pointer must stay true: every backticked file path
resolves in the tree, and every backticked snake_case name is a name the code still uses. A rename that leaves either
pointing at nothing fails here.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXTS = (ROOT / "CLAUDE.md", ROOT / "docs" / "architecture" / "rails.md")
CODE_DIRS = ("api", "mcp", "app/CicadaApp/Sources", "scripts", "plugins", "clients", "benchmarks")
CODE_EXT = {".py", ".swift", ".sh", ".js", ".ts", ".json", ".plist", ".toml", ".yml", ".yaml"}
BASES = ("", "docs", "docs/architecture", "docs/goals", "docs/design", "api/tests", "api/services")
FILE_RE = re.compile(r"`([A-Za-z0-9_./~-]+\.(?:py|md|sh|swift|json|jsonl|yml|yaml|txt|toml))`")
NAME_RE = re.compile(r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+)`")
# Files a person's bank or home holds, never a path in this tree.
NOT_IN_TREE = {"_state.md", "_bank.yaml", "~/.claude.json", "~/.cicada/secrets.env",
               "groups/groups.yaml", "groups/placements.jsonl"}


def _code_words() -> set[str]:
    words: set[str] = set()
    for rel in CODE_DIRS:
        for dirpath, dirnames, filenames in os.walk(ROOT / rel, followlinks=False):
            dirnames[:] = [d for d in dirnames if d not in {".venv", "node_modules", ".build", "__pycache__", "tests"}]
            for name in filenames:
                path = Path(dirpath) / name
                words.add(path.stem)
                if path.suffix in CODE_EXT:
                    try:
                        words.update(re.findall(r"[a-z][a-z0-9_]+", path.read_text(encoding="utf-8", errors="ignore")))
                    except OSError:
                        continue
    return words


def _resolves(rel: str) -> bool:
    rel = rel.removeprefix("./")
    return any((ROOT / base / rel).exists() for base in BASES)


def _text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in TEXTS)


def test_every_file_claude_md_names_exists():
    text = _text()
    missing = sorted({f for f in FILE_RE.findall(text) if f not in NOT_IN_TREE and not _resolves(f)})
    assert missing == [], f"CLAUDE.md or rails.md names files that are not in the tree: {missing}"


def test_every_snake_case_name_claude_md_points_at_is_still_in_the_code():
    words = _code_words()
    text = _text()
    dangling = sorted({n for n in NAME_RE.findall(text) if n not in words})
    assert dangling == [], f"CLAUDE.md or rails.md points at names no code uses any more: {dangling}"


def test_the_lint_reads_the_pointers_it_exists_for():
    text = _text()
    assert len(set(NAME_RE.findall(text))) >= 20 and len(set(FILE_RE.findall(text))) >= 5
