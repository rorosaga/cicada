"""No em dash in a backend string (owner 2026-12-01: "remove em dashes from everything app wide").

The backend's strings reach the person: an error the app shows, an MCP reply or the primer an agent relays, a
notification, Sleep's own sentences, and the prompts whose style the page writers copy. A sentence is rewritten with
a comma, colon, period or parentheses, never a hyphen in its place. Docstrings and comments are not checked. A parser
that must still match the character in older pages or in someone else's text spells it ``\\u2014``, so the rule is
exact: any literal em dash inside a string token fails.
"""
from __future__ import annotations

import ast
import io
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DASH = "—"
STRING_TOKENS = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1), getattr(tokenize, "TSTRING_MIDDLE", -1)}


def _bare_string_lines(source: str) -> set[int]:
    """Lines of docstrings and other bare string statements: comments in all but name."""
    lines: set[int] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            lines.update(range(node.value.lineno, (node.value.end_lineno or node.value.lineno) + 1))
    return lines


def em_dash_lines(source: str) -> list[int]:
    """The lines where a string token (not a docstring) holds a literal em dash."""
    if DASH not in source:
        return []
    skip = _bare_string_lines(source)
    hits: set[int] = set()
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type not in STRING_TOKENS or DASH not in tok.string:
            continue
        for offset, line in enumerate(tok.string.split("\n")):
            number = tok.start[0] + offset
            if DASH in line and number not in skip:
                hits.add(number)
    return sorted(hits)


def _sources() -> list[Path]:
    paths = [*(ROOT / "api").rglob("*.py"), *(ROOT / "mcp").rglob("*.py")]
    return sorted(p for p in paths if "/tests/" not in p.as_posix() and "/.venv/" not in p.as_posix())


def test_the_scanner_sees_strings_not_comments():
    source = (
        '"""A docstring — fine."""\n'
        "# a comment — fine\n"
        'A = "caught — here"\n'
        'B = f"{A} caught — too"\n'
        'C = r"\\u2014 an escape is fine"\n'
        "def f():\n"
        '    """Fine — a docstring."""\n'
        '    return "caught — again"\n'
    )
    assert em_dash_lines(source) == [3, 4, 8]


def test_no_em_dash_in_any_backend_string():
    offenders = [f"{p.relative_to(ROOT)}:{n}" for p in _sources()
                 for n in em_dash_lines(p.read_text(encoding="utf-8"))]
    assert offenders == [], "an em dash in a string: rewrite the sentence with a comma, colon or period"
