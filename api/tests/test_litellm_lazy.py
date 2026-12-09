"""LiteLLM is loaded on first use, never at start, and pricing a Claude call without it agrees with it.

Neon (Gemini, 9 Dec) measured `import api.main` at 310.7 MB / 3,090 modules with LiteLLM imported eagerly and 175.6 MB /
1,489 without. Two things keep that saving honest:

* every Cicada module takes LiteLLM from ``price_supplement.load_litellm()``, which registers the supplement's rows
  (G50/G215/G237) before anything reads a price or a capability, so no caller meets a table missing them;
* ``price_supplement.table_cost`` prices a Claude call from LiteLLM's own bundled rows without importing it, and must
  give the figure ``litellm.cost_per_token`` gives, tier and cache rates included (the review found Neon's first cut
  5x high for Haiku 5.5 and half for Sonnet 4.5 past 200k input tokens).
"""
from __future__ import annotations

import ast
import contextlib
import io
import itertools
import subprocess
import sys
from pathlib import Path

import pytest

from api.services import price_supplement, pricing

ROOT = Path(__file__).resolve().parents[2]


def _litellm_imports(path: Path) -> list[int]:
    text = path.read_text(encoding="utf-8")
    if "litellm" not in text:
        return []
    tree = ast.parse(text, filename=str(path))
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name == "litellm" or a.name.startswith("litellm.") for a in node.names):
            lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").split(".")[0] == "litellm":
            lines.append(node.lineno)
    return lines


def test_no_module_imports_litellm_but_load_litellm():
    """A bare ``import litellm`` would read prices before the supplement's rows are registered (and, at module level,
    put ~135 MB back on every start)."""
    allowed = {ROOT / "api" / "services" / "price_supplement.py"}
    found = []
    for base in ("api", "scripts", "mcp"):
        for path in (ROOT / base).rglob("*.py"):
            if ".venv" in path.parts or "tests" in path.parts or path in allowed:
                continue
            found += [f"{path.relative_to(ROOT)}:{line}" for line in _litellm_imports(path)]
    assert not found, f"use price_supplement.load_litellm(), not import litellm: {found}"


def test_backend_and_mcp_start_without_litellm():
    code = ("import importlib.util, sys, api.main\n"
            "spec = importlib.util.spec_from_file_location('cicada_mcp_server_lazy', 'mcp/server.py')\n"
            "spec.loader.exec_module(importlib.util.module_from_spec(spec))\n"
            "print('litellm' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip().splitlines()[-1] == "False"


def test_load_litellm_registers_the_supplement_rows():
    litellm = price_supplement.load_litellm()
    for model in price_supplement.CLAUDE_PRICES:
        assert model in litellm.model_cost, model
    for model in price_supplement.ROWS:
        assert model in litellm.model_cost, model


def _litellm_figure(litellm, model, i, o, cr, cw):
    """What ``estimate_cost`` returned when it always asked LiteLLM."""
    with contextlib.redirect_stdout(io.StringIO()):
        return pricing.estimate_cost(model, i, o, cr, cw, cost_fn=litellm.cost_per_token)


def test_table_cost_agrees_with_litellm_for_every_claude_row():
    litellm = price_supplement.load_litellm()
    table = price_supplement._claude_table()
    assert table, "LiteLLM's bundled table could not be read: every Claude price would import LiteLLM"
    assert set(price_supplement.CLAUDE_PRICES) <= set(table)
    tokens = [150_000, 200_000, 200_001, 300_000]
    checked = 0
    for model in sorted(table):
        for mid in (model, f"anthropic/{model}"):
            for i, o, cr, cw in itertools.product(tokens, [2_000], [0, 120_000], [0, 90_000]):
                ours = price_supplement.table_cost(mid, i, o, cr, cw)
                assert ours is not None, mid
                long_prompt = price_supplement.CLAUDE_LONG_PROMPT.get(price_supplement.claude_row_id(mid))
                if long_prompt and i > long_prompt[0]:
                    continue  # LiteLLM has no 100k tier: ``test_the_long_prompt_rate_agrees_in_both_paths`` covers it
                assert ours == _litellm_figure(litellm, mid, i, o, cr, cw), (mid, i, o, cr, cw)
                assert pricing.estimate_cost(mid, i, o, cr, cw) == ours
                checked += 1
    assert checked > 500


@pytest.mark.parametrize("model", ["claude-sonnet-5-5-20990101", "openrouter/anthropic/claude-sonnet-4.5", "gpt-4o",
                                   "bedrock/anthropic.claude-3-haiku-20240307-v1:0", "sonnet", ""])
def test_other_ids_are_left_to_litellm(model):
    assert price_supplement.table_cost(model, 1_000, 100) is None


def test_the_review_cases_past_200k_input_tokens():
    """300k in / 1k out, the figures dev gave before LiteLLM went lazy (neon_review, 9 Dec)."""
    assert pricing.estimate_cost("claude-haiku-5-5", 300_000, 1_000) == 0.1525  # over 100k: the long-prompt rates
    assert pricing.estimate_cost("anthropic/claude-sonnet-4-5", 300_000, 1_000) == 1.8225


@pytest.mark.parametrize("model", ["claude-haiku-5-5", "anthropic/claude-haiku-5-5"])
def test_the_long_prompt_rate_agrees_in_both_paths(model):
    """G50: a Haiku 5.5 call over 100k prompt tokens pays the long-prompt rate on all of it. ``claude_cost`` (the
    engine's figure) and ``estimate_cost`` (every other reader) must give the same dollars; ``input_tokens`` is the
    uncached rest for the first and gross for the second."""
    cost = price_supplement.claude_cost(model, input_tokens=20_000, output_tokens=2_000, cache_read=70_000,
                                        cache_write=40_000)
    assert cost == pricing.estimate_cost(model, 130_000, 2_000, 70_000, 40_000)
    short = price_supplement.claude_cost(model, input_tokens=20_000, output_tokens=2_000, cache_read=30_000,
                                         cache_write=40_000)
    assert short == pricing.estimate_cost(model, 90_000, 2_000, 30_000, 40_000) and short < cost
