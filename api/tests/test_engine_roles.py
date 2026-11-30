"""The role table is complete and says what the code does (``engine_roles``, owner 2026-11-30)."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from api.services import cycle_usage, engine_roles

API = Path(__file__).resolve().parents[1]

#: Ledger rows that are not model calls carry a ``stage`` too (a capture, an audit line, a read): never a role's.
NOT_A_MODEL_CALL = frozenset({"capture", "driver", "feedback", "handshake", "hook_recall", "recall", "reconcile", "remote",
                              "structural", "sync"})


def _stages_named_in_code() -> dict[str, set[str]]:
    """Every stage label a call site, a default or a module's ``STAGE`` names, with the files that name it."""
    found: dict[str, set[str]] = {}

    def add(value, path: Path) -> None:
        if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value:
            found.setdefault(value.value, set()).add(str(path.relative_to(API)))

    for path in sorted(API.rglob("*.py")):
        rel = path.relative_to(API).parts
        if rel[0] in ("tests", ".venv") or "tests" in rel:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                callee = getattr(node.func, "attr", None) or getattr(node.func, "id", "")
                kinds = [k.value.value for k in node.keywords
                         if k.arg == "kind" and isinstance(k.value, ast.Constant)]
                if callee == "UsageEvent" and kinds != ["llm_call"]:
                    continue   # a ledger row of another kind
                for k in node.keywords:
                    if k.arg == "stage":
                        add(k.value, path)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = node.args
                named = [*args.posonlyargs, *args.args]
                for arg, default in zip(named[len(named) - len(args.defaults):], args.defaults):
                    if arg.arg == "stage":
                        add(default, path)
                for arg, default in zip(args.kwonlyargs, args.kw_defaults):
                    if arg.arg == "stage" and default is not None:
                        add(default, path)
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "STAGE":
                add(node.value, path)
    return found


def test_every_stage_a_model_call_names_has_a_role():
    """The gate: a new model step cannot ship without saying which role it plays (or that it is the person's own ask)."""
    named = _stages_named_in_code()
    known = set(engine_roles.ROLE_BY_STAGE) | engine_roles.OUTSIDE | NOT_A_MODEL_CALL
    unknown = {stage: sorted(files) for stage, files in named.items() if stage not in known}
    assert not unknown, f"a stage with no role in engine_roles.ROLE_BY_STAGE: {unknown}"
    # The scan sees what it is meant to see: the stages the ledger is full of.
    assert {"extraction", "merge", "disambiguation", "web_check", "ask"} <= set(named)


def test_the_table_names_only_the_four_roles_and_no_stage_twice():
    assert set(engine_roles.ROLE_BY_STAGE.values()) == set(engine_roles.ROLES)
    assert not (set(engine_roles.ROLE_BY_STAGE) & engine_roles.OUTSIDE)
    assert set(engine_roles.SLOT_TODAY) == set(engine_roles.ROLES)
    assert set(engine_roles.SLOT_TODAY.values()) <= {"main", "small"}
    assert engine_roles.role_of("merge") == "writer" and engine_roles.role_of("ask") is None
    assert engine_roles.role_of(None) is None and engine_roles.role_of("no-such-stage") is None


def _call(stage, model, cost, *, ok=True, engine="anthropic-api", billing="usage", tokens=(100, 20)):
    return SimpleNamespace(stage=stage, model=model, engine=engine, billing=billing, cost_usd=cost,
                           equiv_cost_usd=cost, ok=ok, input_tokens=tokens[0], output_tokens=tokens[1])


def test_a_runs_cost_by_role_sums_its_calls_and_leaves_out_what_has_no_role():
    calls = [_call("extraction", "model-main", 0.30), _call("extraction", "model-main", 0.10, ok=False),
             _call("merge", "model-main", 0.50), _call("merge", "model-small", 0.01),
             _call("disambiguation", "model-small", 0.02), _call("fact_fold", "model-small", 0.01),
             _call("ask", "model-main", 9.00), _call("no-such-stage", "model-main", 9.00)]
    rows = cycle_usage._roles_of(calls)
    assert [r.role for r in rows] == ["reader", "writer", "judge"], "the selector's order; a role nothing called is absent"
    reader, writer, judge = rows
    assert (reader.calls, reader.failed_calls, round(reader.cost_usd, 2), reader.basis) == (2, 1, 0.40, "charged")
    assert (writer.calls, round(writer.cost_usd, 2), writer.models) == (2, 0.51, ["model-main", "model-small"])
    assert (judge.calls, round(judge.cost_usd, 2), judge.stages) == (2, 0.03, ["disambiguation", "fact_fold"])
    assert reader.input_tokens == 200 and reader.output_tokens == 40
    assert round(sum(r.cost_usd for r in rows), 2) == 0.94, "Ask and an unmapped label are in no role"
    assert cycle_usage._roles_of([]) == []


def test_a_role_on_two_bills_says_mixed():
    rows = cycle_usage._roles_of([_call("web_check", "model-main", 0.05),
                                  _call("web_context", "plan-model", None, engine="claude-cli", billing="subscription")])
    assert [(r.role, r.basis, r.calls) for r in rows] == [("researcher", "mixed", 2)]
