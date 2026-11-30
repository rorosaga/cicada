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


# ------------------------------------------------------------------------------------------------ step b: routing

from api.config import Settings  # noqa: E402
from api.services import engine_select, light_reads, providers, sleep_spend  # noqa: E402


class _Fake:
    def __init__(self):
        self.models: list[str] = []

    def __call__(self, **kw):
        self.models.append(kw["model"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
                               usage={"total_tokens": 1, "cost": 0.0}, model=kw["model"])


def _sent_on_a_key(settings, stage, model=None):
    fake = _Fake()
    providers.resolve_llm_fn(settings, model=model, completion=fake, stage=stage, sink=lambda e: None)(
        messages=[{"role": "user", "content": "x"}])
    return fake.models[0]


def _sent_on_the_plan(settings, stage, agent_runner, agent_envelopes):
    runner = agent_runner(agent_envelopes["success"])
    providers.resolve_llm_fn(settings, stage=stage, sink=lambda e: None, runner=runner)(
        messages=[{"role": "user", "content": "x"}])
    argv = runner.calls[0]["argv"]
    return argv[argv.index("--model") + 1]


def test_only_roles_with_a_slot_route_and_only_their_own_stages():
    assert engine_roles.CHOOSABLE == ("writer", "researcher")
    for role, stages in engine_roles.ROUTED_STAGES.items():
        assert all(engine_roles.ROLE_BY_STAGE[s] == role for s in stages)
    s = Settings(_env_file=None, role_models={"writer": "w-model", "researcher": " r-model ", "reader": "x", "judge": "y",
                                              "nobody": "z"})
    assert engine_roles.chosen(s) == {"writer": "w-model", "researcher": "r-model"}, "the Reader and the Judge are slots"
    assert engine_roles.model_for(s, "merge") == "w-model" and engine_roles.model_for(s, "rewrite") == "w-model"
    assert engine_roles.model_for(s, "web_check") == "r-model" and engine_roles.model_for(s, "web_context") == "r-model"
    # The Writer's light work, every Reader and Judge stage, and the person's own questions keep their call site's pick.
    for stage in ("in_short", "book_why", "extraction", "disambiguation", "conflict", "fact_fold", "ask", None, "nope"):
        assert engine_roles.model_for(s, stage) == ""
    assert engine_roles.model_for(Settings(_env_file=None), "merge") == ""
    assert engine_roles.model_for(SimpleNamespace(), "merge") == "", "a stand-in with no field routes nothing"


def test_with_nothing_chosen_a_key_sends_every_stage_on_the_model_it_did_before():
    s = Settings(_env_file=None, llm_mode="byok", litellm_model="main-m", litellm_disambiguation_model="small-m")
    assert _sent_on_a_key(s, "merge", s.effective_consolidation_model) == "main-m"
    assert _sent_on_a_key(s, "web_check") == "main-m"
    assert _sent_on_a_key(s, "disambiguation", "small-m") == "small-m"


def test_a_chosen_writer_writes_pages_on_a_key_and_nothing_else_moves():
    s = Settings(_env_file=None, llm_mode="byok", litellm_model="main-m", litellm_disambiguation_model="small-m",
                 role_models={"writer": "writer-m"})
    assert _sent_on_a_key(s, "merge", s.effective_consolidation_model) == "writer-m"
    assert _sent_on_a_key(s, "rewrite", s.effective_consolidation_model) == "writer-m"
    assert _sent_on_a_key(s, "extraction", s.litellm_model) == "main-m"
    assert _sent_on_a_key(s, "conflict", s.effective_consolidation_model) == "main-m"
    assert _sent_on_a_key(s, "web_check") == "main-m"
    assert _sent_on_a_key(s, "disambiguation", "small-m") == "small-m"
    small = __import__("api.services.in_short", fromlist=["x"]).small_tier(s)
    assert _sent_on_a_key(small, "in_short") == "small-m", "a one-line summary stays on the light model"


def test_a_chosen_role_wins_on_the_plan_too_over_the_lookup_tier(agent_runner, agent_envelopes):
    plain = Settings(_env_file=None, llm_mode="agent", agent_model="sonnet", agent_disambiguation_model="haiku")
    assert _sent_on_the_plan(plain, "merge", agent_runner, agent_envelopes) == "sonnet"
    s = plain.model_copy(update={"role_models": {"writer": "haiku", "researcher": "opus"}})
    assert _sent_on_the_plan(s, "merge", agent_runner, agent_envelopes) == "haiku"
    assert _sent_on_the_plan(s, "extraction", agent_runner, agent_envelopes) == "sonnet"
    assert _sent_on_the_plan(s, "disambiguation", agent_runner, agent_envelopes) == "haiku"
    from api.services import web_lookup

    tier = web_lookup.lookup_tier(s, s)   # the plan's lookup tier is the default; the Researcher's own model wins
    assert _sent_on_the_plan(tier, "web_check", agent_runner, agent_envelopes) == "opus"
    assert _sent_on_the_plan(web_lookup.lookup_tier(plain, plain), "web_check", agent_runner, agent_envelopes) \
        == plain.web_check_agent_model


def test_a_local_engine_has_no_roles():
    s = Settings(_env_file=None, llm_mode="local", ollama_model="tiny", role_models={"writer": "writer-m"})
    assert _sent_on_a_key(s, "merge") == "ollama/tiny"


class _Reg:
    def __init__(self, entry):
        self._entry = entry

    def prefs(self):
        return {engine_select.SLEEP_ENGINE_PREF_KEY: self._entry}


def test_stored_roles_belong_to_the_mode_that_wrote_them_and_to_the_main_models_key():
    plan = _Reg({"mode": "agent", "model": "sonnet", "roles": {"writer": {"model": "haiku"}, "reader": {"model": "x"},
                                                              "researcher": {"model": ""}, "judge": "junk"}})
    assert engine_select._model_overrides(plan, "agent") == {"agent_model": "sonnet", "role_models": {"writer": "haiku"}}
    assert engine_select._model_overrides(plan, "byok") == {}, "another mode reads none of it"
    key = _Reg({"mode": "byok", "model": "claude-main",
                "roles": {"writer": {"model": "claude-light"}, "researcher": {"model": "gpt-other-key"}}})
    assert engine_select._model_overrides(key, "byok")["role_models"] == {"writer": "claude-light"}, \
        "a model billed to another key is left out: that role follows the Reader's"
    assert "role_models" not in engine_select._model_overrides(_Reg({"mode": "local", "model": "t",
                                                                     "roles": {"writer": {"model": "w"}}}), "local")
    # No main model stored: the environment's reads, and the same rule is applied against it.
    env_main = Settings(_env_file=None, litellm_model="claude-env")
    assert engine_select.role_models_for(env_main, {"role_models": {"writer": "gpt-x", "researcher": "claude-y"}}) \
        == {"role_models": {"researcher": "claude-y"}}
    assert engine_select.role_models_for(env_main, {"role_models": {"writer": "claude-z"}}) == {}


def test_a_batch_of_old_saves_runs_on_its_one_model_whatever_a_role_chose():
    s = Settings(_env_file=None, llm_mode="agent", agent_model="sonnet", role_models={"writer": "opus"})
    found = light_reads.lighter(s)
    assert found is not None and found.settings.role_models == {}
    assert s.role_models == {"writer": "opus"}, "the run's own settings are not touched"


def test_a_roles_model_needs_a_price_before_a_metered_run_starts(monkeypatch):
    priced = {"claude-main": 1.0, "claude-light": 0.1}
    monkeypatch.setattr(sleep_spend, "_cost", lambda model, i, o: priced.get(model))
    base = dict(_env_file=None, llm_mode="byok", litellm_model="claude-main", litellm_disambiguation_model="claude-light")
    fine = sleep_spend.guard_for(Settings(**base, role_models={"writer": "claude-light"}), 5.0)
    assert fine is not None and not fine.no_price
    unknown = sleep_spend.guard_for(Settings(**base, role_models={"writer": "claude-nobody-priced"}), 5.0)
    assert unknown is not None and unknown.no_price, "a model with no known price stops the run (ruling 63 (g))"


def test_a_tools_preflight_checks_a_roles_model_like_the_main_one(monkeypatch):
    import asyncio

    from api.services import cli_engines

    async def connected(spec, **_kw):
        return SimpleNamespace(connected=True, models=["offered"], sentence="", detail="", as_of=0)

    monkeypatch.setattr(cli_engines, "astatus", connected)
    kept = SimpleNamespace(cli_engine_model="offered", cli_engine_disambiguation_model="", role_models={})
    assert asyncio.run(cli_engines.preflight(cli_engines.CURSOR, kept))[0] is True
    gone = SimpleNamespace(cli_engine_model="offered", cli_engine_disambiguation_model="",
                           role_models={"writer": "no-longer-listed"})
    ok, sentence, _fill = asyncio.run(cli_engines.preflight(cli_engines.CURSOR, gone))
    assert ok is False and "no-longer-listed" in sentence
