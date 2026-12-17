"""Rail: never drop a claims-ledger line. A function that reads a page's claims and writes them back must read them
with ``parse_claims(..., strict=True)``: the lenient read skips a line it cannot parse, and ``write_claims`` then
re-renders the block without it. Neon's review (2026-12-08) found ``fact_keep`` doing this; three inbox answers did too.
"""
from __future__ import annotations

import ast
import pathlib

import pytest

from api.services import claims as claims_mod, fact_keep, markdown_parser
from api.services.claims import Claim, MalformedClaimsBlockError

API = pathlib.Path(__file__).resolve().parents[1]

#: Functions that call both but never write a lenient read back, with why.
ALLOWED = {
    ("services/books.py", "undo_status"): "the lenient read re-reads the page after its strict write",
    ("services/book_marks.py", "without_marks"): "returns a body for a reader; never written to the page",
}


def _offenders() -> list[str]:
    out = []
    for path in API.rglob("*.py"):
        rel = path.relative_to(API).as_posix()
        # Cicada's own code only: CI keeps its virtualenv inside api/ (`api/.venv`), third-party files included.
        if rel.startswith("tests/") or any(part.startswith(".") or part == "__pycache__" for part in path.relative_to(API).parts):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or (rel, fn.name) in ALLOWED:
                continue
            lax, writes = [], False
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                strict = any(k.arg == "strict" and getattr(k.value, "value", None) is True for k in node.keywords)
                if name == "parse_claims" and not strict:
                    lax.append(node.lineno)
                writes = writes or name == "write_claims"
            if lax and writes:
                out.append(f"api/{rel}:{lax[0]} {fn.name}")
    return sorted(out)


def test_every_read_modify_write_of_claims_reads_strictly():
    assert _offenders() == [], "read with parse_claims(..., strict=True) and handle MalformedClaimsBlockError"


def test_keeping_a_fact_never_drops_a_line_it_cannot_read(tmp_path):
    (tmp_path / "entities").mkdir()
    body = claims_mod.write_claims("# Owner\n", [
        Claim(id="c1", text="A", subject="o", predicate="p", object="a", confidence=0.5),
        Claim(id="c2", text="B", subject="o", predicate="p", object="b", confidence=0.5)])
    lines = body.split("\n")
    last = max(i for i, line in enumerate(lines) if line.startswith('{"'))
    lines.insert(last + 1, '{"id": "c3", "text": "C", "confidence": "not-a-number"}')
    page = tmp_path / "entities" / "owner.md"
    markdown_parser.write(page, {"name": "Owner", "type": "person"}, "\n".join(lines))
    before = page.read_bytes()
    with pytest.raises(MalformedClaimsBlockError):
        fact_keep.set_keep(tmp_path, "owner", "c1", True)
    assert page.read_bytes() == before
