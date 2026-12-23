"""Speed win 1 (G171): a rewrite of ``graph_edges.yaml`` dumps only the rows the file does not hold yet, and the bytes are
the whole dump's."""
from __future__ import annotations

import random
import re
from datetime import date
from pathlib import Path

import pytest

from api.services import markdown_parser

ODD = ["plain", "it's: odd", "- dash", "a\n- b\nc", "line one\n\nline two", "é ñ", "🎉 party", "yes", "null", "2026-01-02", "1",
       "", " lead", "trail ", "#x", "word " * 60, "a\n" + "- long " * 40, "x: |\n  y", "'q'", '"dq"', "tab\there", "\\n- "]


def _row(rng):
    row = {"source": rng.choice(ODD) + str(rng.randrange(400)), "target": rng.choice(ODD), "label": rng.choice(ODD)}
    if rng.random() < 0.5:
        row.update(claim_id=f"clm-{rng.randrange(9999)}", valid_from=rng.choice([None, date(2026, 1, 2), "2026-01-02", 1, True, 1.0]))
    return row


@pytest.fixture
def dumps(monkeypatch):
    """How many rows each real dump was given."""
    seen = []
    real = markdown_parser._dump
    monkeypatch.setattr(markdown_parser, "_dump", lambda data: (seen.append(len(data.get("edges") or ())), real(data))[1])
    return seen


def test_a_rewrite_reuses_the_rows_the_file_holds_and_the_bytes_are_the_whole_dumps(tmp_path, dumps):
    rng = random.Random(7)
    f = tmp_path / "graph_edges.yaml"
    rows = [_row(rng) for _ in range(900)]
    markdown_parser.write_yaml(f, {"edges": rows})
    assert dumps == [900]
    for _ in range(12):
        rows = [dict(r) for r in rows if rng.random() > 0.05] + [_row(rng) for _ in range(rng.randrange(0, 60))]
        if rng.random() < 0.4:
            rng.shuffle(rows)
        dumps.clear()
        markdown_parser.write_yaml(f, {"edges": rows})
        assert sum(dumps) < 60
        assert f.read_bytes() == markdown_parser._dump({"edges": rows}).encode()
        assert markdown_parser.load_yaml(f.read_text()) == {"edges": rows}


def test_a_file_someone_else_wrote_or_another_shape_is_dumped_whole(tmp_path, dumps):
    rng = random.Random(3)
    f = tmp_path / "graph_edges.yaml"
    rows = [_row(rng) for _ in range(600)]
    markdown_parser.write_yaml(f, {"edges": rows})
    f.write_text(f.read_text() + "# by hand\n")
    for data in ({"edges": rows}, {"edges": rows, "more": 1}, {"edges": [*rows, rows[0]]}, {"edges": [*rows, {"a": [1]}]}):
        dumps.clear()
        markdown_parser.write_yaml(f, data)
        assert dumps == [len(data["edges"])]
        assert f.read_bytes() == markdown_parser._dump(data).encode()


def test_nobody_parses_the_edge_file_for_itself():
    """`markdown_parser.load_yaml_file` parses it once per change, with the fast loader. Sleep's exclusive-relation check
    took ~8 s a batch at the owner's size with PyYAML's own (2026-12-22)."""
    own = re.compile(r"yaml\.(safe_)?load\((edges|graph)\w*\.read_text|yaml\.(safe_)?load\([^\n]*graph_edges")
    services = Path(__file__).resolve().parents[1]
    assert [f.name for d in ("services", "routers", "mcp_tools") for f in sorted((services / d).rglob("*.py"))
            if own.search(f.read_text(encoding="utf-8"))] == []
