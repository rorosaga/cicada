"""ROR-129 — the one-time class read: dry run counts and prices, apply is one commit under the model's name, the person's
word and an existing class are never replaced, a second run asks nothing, and the rule is Stage 1's own words."""
from __future__ import annotations

import json
import re
import subprocess
from types import SimpleNamespace

import pytest

from api.config import Settings
from api.scripts import read_fact_classes
from api.services import (
    claims as claims_mod, engine_schemas, engine_select, entity_extractor, fact_class_pass as passes, markdown_parser, providers,
)
from api.services.claims import Claim


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _fact(cid, predicate="holds", obj="x", **kw):
    base = dict(id=cid, text=f"fact {cid}", subject="owner", predicate=predicate, object=obj, confidence=0.8,
                valid_from="2022-01-01", recorded_at="2026-10-08", source_episodes=["ep_2022-03-01_001"])
    base.update(kw)
    return Claim(**base)


def _page(repo, pid, fm, cs):
    markdown_parser.write(repo / "entities" / f"{pid}.md", fm, claims_mod.write_claims("# P\n", cs))


@pytest.fixture
def bank(tmp_path):
    repo = tmp_path / "bank"
    (repo / "entities").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@cicada.local")
    _git(repo, "config", "user.name", "T")
    _page(repo, "owner", {"name": "Owner", "type": "person", "status": "active", "decay_class": "evergreen"}, [
        _fact("sib", "brother-of", "alex-example"),                       # a model reads this one evergreen
        _fact("tmp", "has-balance-of", "40 EUR"),                          # and this one volatile
        _fact("plain", "likes", "tea"),                                    # active: stored too, so a rerun asks nothing
        _fact("odd", "wibbles", "z"),                                      # the model answers with no class: left classless
        _fact("kept", "brother-of", "kim-example", decay_class="evergreen", class_by="user"),   # the person's keep
        _fact("letfade", "cousin-of", "lee-example", class_by="user"),     # the person said let it fade
        _fact("done", "lives-in", "Lima", decay_class="durable", class_by="model"),   # already has a class
        _fact("read", "plays", "chess", class_by="model"),               # the model read it, its default: not asked
        _fact("closed", "brother-of", "old-example", valid_to="2024-01-01"),           # closed: not a live fact
        _fact("event", "happened", "a trip"),                              # an event, dated history
    ])
    _page(repo, "other", {"name": "Other", "type": "project", "status": "active", "decay_class": "durable"},
          [_fact("o1", "uses", "sqlite", subject="other")])                # a page that always faded by its class
    _page(repo, "a-book", {"name": "A Book", "type": "media", "status": "active", "decay_class": "evergreen"},
          [_fact("m", "highlighted", "a passage", subject="a-book")])      # media never fades
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    return repo


def _settings():
    return Settings(_env_file=None, llm_mode="local")


@pytest.fixture(autouse=True)
def _no_plan_beside(monkeypatch):
    """No test probes the machine's own Claude sign-in; a test that wants the plan beside a key says so."""
    async def beside(settings, registry=None, *, user_triggered):
        return None, "not_signed_in"

    monkeypatch.setattr(engine_select, "claude_plan_beside", beside)


def _engine(monkeypatch, calls, *, label="local"):
    async def resolve(settings, registry=None, *, user_triggered=True):
        return settings.model_copy(update={"llm_mode": label}), "synthetic"

    monkeypatch.setattr(engine_select, "resolve_settings", resolve)

    def resolve_llm_fn(settings, **kwargs):
        async def call(**kw):
            text = kw["messages"][-1]["content"]
            calls.append(text)
            table = {}
            for number, line in re.findall(r"^(\d+)\. (.*)$", text, re.M):
                table[number] = ("evergreen" if "brother" in line else "volatile" if "balance" in line else
                                 "active" if "likes" in line else "banana")
            return SimpleNamespace(model="synthetic-model", usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
                                   choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"classes": table})))])
        return call

    monkeypatch.setattr(providers, "resolve_llm_fn", resolve_llm_fn)


def _claim(repo, pid, cid):
    page = markdown_parser.parse(repo / "entities" / f"{pid}.md")
    return next(c for c in claims_mod.parse_claims(page.body) if c.id == cid)


def test_the_dry_run_counts_and_prices_and_calls_nothing(bank, monkeypatch):
    calls = []
    _engine(monkeypatch, calls)
    head = _git(bank, "rev-parse", "HEAD")
    result = passes.run(bank, _settings(), mode="dry")
    counts = result.counts()
    assert counts["eligible_pages"] == 1                  # the owner's: evergreen and not media
    assert counts["facts_open"] == 8 and counts["to_read"] == 4
    assert counts["kept_by_person"] == 2 and counts["already_classed"] == 2   # a let-fade is the person's too
    assert counts["calls_estimated"] == 1 and counts["input_tokens_estimated"] > 0 and counts["output_tokens_estimated"] > 0
    assert counts["engine"] == "ollama" and calls == []
    assert _git(bank, "rev-parse", "HEAD") == head and _git(bank, "status", "--porcelain") == ""


def test_apply_writes_every_answer_in_one_commit_under_the_models_name(bank, monkeypatch):
    calls = []
    _engine(monkeypatch, calls)
    result = passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)
    assert result.committed and result.written == 4 and result.unanswered == 1     # "banana" is no class
    assert result.classes == {"evergreen": 1, "volatile": 1, "active": 1}
    assert (_claim(bank, "owner", "sib").decay_class, _claim(bank, "owner", "sib").class_by) == ("evergreen", "model")
    assert _claim(bank, "owner", "tmp").decay_class == "volatile"
    assert _claim(bank, "owner", "plain").decay_class == "active"                  # stored too: a rerun asks nothing
    odd = _claim(bank, "owner", "odd")
    assert (odd.decay_class, odd.class_by) == (None, "model")                      # read, the default: never asked again
    message = _git(bank, "log", "-1", "--format=%B")
    assert "Cicada-Author: synthetic-model" in message and "maintenance/fact-classes" in message
    assert _git(bank, "show", "--stat", "--format=", "HEAD").count("entities/") == 1   # the owner's page alone
    assert result.input_tokens == 100 and result.output_tokens == 20                # measured, when reported


def test_the_persons_word_and_an_existing_class_are_never_replaced(bank, monkeypatch):
    _engine(monkeypatch, [])
    passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)
    kept = _claim(bank, "owner", "kept")
    assert (kept.decay_class, kept.class_by) == ("evergreen", "user")
    fade = _claim(bank, "owner", "letfade")
    assert (fade.decay_class, fade.class_by) == (None, "user")                      # still "let it fade"
    done = _claim(bank, "owner", "done")
    assert (done.decay_class, done.class_by) == ("durable", "model")
    for pid, cid in (("other", "o1"), ("a-book", "m"), ("owner", "closed"), ("owner", "event")):
        assert _claim(bank, pid, cid).decay_class is None                           # not eligible: untouched


def test_a_second_run_asks_nothing_new(bank, monkeypatch):
    calls = []
    _engine(monkeypatch, calls)
    passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)
    before = len(calls)
    again = passes.run(bank, _settings(), mode="dry")
    assert again.to_read == 0 and before == 1


def test_it_refuses_before_any_call_while_sleep_runs(bank, monkeypatch):
    calls = []
    _engine(monkeypatch, calls)
    with pytest.raises(passes.SleepRunning):
        passes.run(bank, _settings(), mode="apply", sleep_running=lambda: True)
    assert calls == []


def test_a_page_written_since_the_survey_is_skipped(bank, monkeypatch):
    _engine(monkeypatch, [])
    result = passes.survey(bank)
    asyncio_run = __import__("asyncio").run
    asyncio_run(passes.read(result, _settings()))
    (bank / "entities" / "owner.md").write_text((bank / "entities" / "owner.md").read_text() + "\nnote\n")
    passes.apply(bank, result, sleep_running=lambda: False)
    assert result.written == 0 and result.changed_since_read == 4


def test_a_metered_key_is_refused_unless_agreed(bank, monkeypatch):
    calls = []
    _engine(monkeypatch, calls, label="byok")
    with pytest.raises(passes.EngineRefused):
        passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)
    assert passes.run(bank, _settings(), mode="dry").engine_reason == "metered_only"   # the dry run only reports it
    assert calls == []
    result = passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False, allow_metered=True)
    assert result.engine_reason == "metered" and result.written == 4                    # by name, it may


def test_the_script_is_a_dry_run_unless_told(bank, monkeypatch, capsys):
    _engine(monkeypatch, [])
    monkeypatch.setattr(read_fact_classes, "backend_running", lambda: False)
    monkeypatch.setattr("api.config.Settings", lambda *a, **k: _settings())
    assert read_fact_classes.main(["--bank", str(bank)]) == 0
    assert json.loads(capsys.readouterr().out)["to_read"] == 4
    assert _claim(bank, "owner", "sib").decay_class is None
    assert read_fact_classes.main(["--bank", str(bank), "--apply", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["written"] == 1


def test_the_class_rule_is_stage_ones_own_words():
    """No second rule: every line of the pass's rule is in the extractor's FACT CLASS paragraph, word for word."""
    prompt = " ".join(entity_extractor.EXTRACTION_PROMPT.split()) if hasattr(entity_extractor, "EXTRACTION_PROMPT") else ""
    if not prompt:
        source = open(entity_extractor.__file__, encoding="utf-8").read()
        prompt = " ".join(source.split())
    for line in passes.RULE.split("\n- "):
        assert " ".join(line.lstrip("- ").split()) in prompt


def test_the_extraction_model_marks_every_fact_it_read_even_with_no_class():
    """Ruling 94: a fact Stage 1 wrote has been read for a class; with none it is the default and fades by its page."""
    assert entity_extractor._fact_class_kwargs({"fact_class": "evergreen"}) == {"decay_class": "evergreen",
                                                                                 "class_by": "model"}
    assert entity_extractor._fact_class_kwargs({}) == {"decay_class": None, "class_by": "model"}
    assert entity_extractor._fact_class_kwargs({"fact_class": "banana"}) == {"decay_class": None, "class_by": "model"}


def test_a_finished_past_fact_is_evergreen_and_every_fact_gets_a_class():
    """Owner 2026-12-02: what already happened stays true (a school completed, something founded, a past internship), so
    the rule names it evergreen, and Stage 1 classes every fact it writes (the plan's schema requires the field)."""
    rule = " ".join(passes.RULE.split())
    assert "a finished milestone of their life story" in rule and "a finished everyday act" in rule
    assert "a current role, home or course of study" in rule
    for strict in (True, False):
        schema = engine_schemas.extraction_schema(strict=strict)["properties"]
        for part in ("relationships", "values"):
            assert "fact_class" in schema[part]["items"]["required"]


# ---- the write charges the real age, and Sleep runs it by itself (owner 2026-12-02) -------------------------------


def _run_tail(bank, **kw):
    import asyncio

    return asyncio.run(passes.run_tail(bank, _settings(), user_triggered=True, **kw))


def test_a_newly_classed_fact_is_charged_its_real_age_in_the_same_write(bank, monkeypatch):
    """Said in 2022, read in 2026: classed volatile or active, it fades by that age at once, not from the read day; an
    evergreen answer is never charged. One commit carries both, so it is the undo."""
    _engine(monkeypatch, [])
    result = passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)
    tmp, plain, sib = (_claim(bank, "owner", c) for c in ("tmp", "plain", "sib"))
    assert tmp.confidence < 0.2 and plain.confidence < 0.2 and claims_mod.is_faded(tmp)
    assert tmp.faded_by_age and str(tmp.decayed_through)[:10] >= "2026-10-08"   # measured from the read day on
    assert sib.confidence == 0.8 and not claims_mod.is_faded(sib)
    assert result.lowered == 3 and result.faded == 3              # "odd" too, at the default
    assert _git(bank, "rev-list", "--count", "HEAD") == "2\n"                   # init + the one commit


def test_a_second_run_changes_no_byte(bank, monkeypatch):
    _engine(monkeypatch, [])
    passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)
    before = (bank / "entities" / "owner.md").read_bytes()
    passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)   # nothing left to ask
    assert (bank / "entities" / "owner.md").read_bytes() == before


def test_sleeps_step_writes_and_its_caller_commits(bank, monkeypatch):
    import asyncio

    from api.services import sleep_cycle

    calls = []
    _engine(monkeypatch, calls)
    asyncio.run(sleep_cycle._fact_classes_safely(bank, _settings(), user_triggered=False))
    assert len(calls) == 1 and _git(bank, "status", "--porcelain") == ""
    message = _git(bank, "log", "-1", "--format=%B")
    assert "sleep/fact-classes" in message and "Cicada-Author: synthetic-model" in message
    asyncio.run(sleep_cycle._fact_classes_safely(bank, _settings(), user_triggered=False))
    assert _git(bank, "rev-list", "--count", "HEAD") == "2\n"                   # nothing new to write: no commit


def test_a_run_is_bounded_and_the_next_one_resumes(bank, monkeypatch):
    calls = []
    _engine(monkeypatch, calls)
    monkeypatch.setattr(passes, "BATCH_FACTS", 1)
    monkeypatch.setattr(passes, "CALLS_PER_RUN", 2)
    import asyncio

    from api.services import sleep_cycle

    first = _run_tail(bank)
    assert len(calls) == 2 and first.left_for_next_run == 2 and first.written == 2
    _run_tail(bank)
    assert len(calls) == 2            # its write not committed yet: the page is left to it
    _git(bank, "checkout", "-q", "--", ".")
    calls.clear()
    asyncio.run(sleep_cycle._fact_classes_safely(bank, _settings(), user_triggered=True))   # writes and commits two
    asyncio.run(sleep_cycle._fact_classes_safely(bank, _settings(), user_triggered=True))   # the next run, the rest
    assert len(calls) == 4 and _claim(bank, "owner", "plain").decay_class == "active"


def test_nothing_unread_resolves_no_engine(bank, monkeypatch):
    _engine(monkeypatch, [])
    passes.run(bank, _settings(), mode="apply", sleep_running=lambda: False)
    monkeypatch.setattr(passes, "survey", lambda *a, **k: passes.Survey())

    async def boom(*a, **k):
        raise AssertionError("no engine is resolved when nothing waits")

    monkeypatch.setattr(passes, "engine_for", boom)
    assert _run_tail(bank).paths == []


def test_sleep_on_a_key_reads_on_the_plan_beside_it_and_never_spends_the_key(bank, monkeypatch):
    import asyncio

    calls = []
    _engine(monkeypatch, calls, label="byok")
    resolved, label, why = asyncio.run(passes.engine_for(_settings(), user_triggered=False))
    assert resolved is None and why == "metered_only"
    assert _run_tail(bank).written == 0 and calls == []                           # skipped: nothing sent

    async def beside(settings, registry=None, *, user_triggered):
        return settings.model_copy(update={"llm_mode": "agent"}), "plan"

    monkeypatch.setattr(engine_select, "claude_plan_beside", beside)
    resolved, label, why = asyncio.run(passes.engine_for(_settings(), user_triggered=False))
    assert why == "plan" and label == "claude-cli"


def test_a_scheduled_run_reaches_a_plan_only_through_the_switch(bank, monkeypatch):
    import asyncio

    _engine(monkeypatch, [], label="agent")
    monkeypatch.setattr(engine_select, "scheduled_plan_allowed", lambda registry: False)
    assert asyncio.run(passes.engine_for(_settings(), user_triggered=False))[2] == "scheduled_plan"
    assert asyncio.run(passes.engine_for(_settings(), user_triggered=True))[2] == "plan"


def test_a_failed_commit_puts_every_page_back(bank, monkeypatch):
    import asyncio

    from api.services import git_service, sleep_cycle

    _engine(monkeypatch, [])
    before = (bank / "entities" / "owner.md").read_bytes()

    def fail(*a, **k):
        raise RuntimeError("disk")

    monkeypatch.setattr(git_service, "commit_paths_sync", fail)
    asyncio.run(sleep_cycle._fact_classes_safely(bank, _settings(), user_triggered=True))
    assert (bank / "entities" / "owner.md").read_bytes() == before and _git(bank, "status", "--porcelain") == ""
