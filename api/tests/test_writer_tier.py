"""The Writer's light tier: the rule, the check, the tier on (ruling 85a) and the shadow that measured it (ruling 85)."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from api.config import Settings
from api.services import conflict_resolver as cr, engine_roles, markdown_parser as md, providers, sleep_spend
from api.services import writer_tier
from api.tests.test_page_articles_sleep import ARTICLE_MARK, PAGE, _answer, _fields

SAVE = {"source": "url", "origin": "github-starred"}                       # a list save
BARE = {"source": "bookmark", "origin": "chrome-bookmark"}                 # a browser bookmark
NOTED = {"source": "url", "origin": "github-starred", "has_note": True}    # a save carrying the person's own note
CHAT = {"source": "claude-code"}


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(writer_tier, "_TOUCHED", {})
    path = tmp_path / "bank"
    (path / "episodes").mkdir(parents=True)
    (path / "entities").mkdir()
    for name, fm in (("ep_save", SAVE), ("ep_bare", BARE), ("ep_noted", NOTED), ("ep_chat", CHAT)):
        md.write(path / "episodes" / f"{name}.md", {"id": name, **fm}, "body")
    return path


def _tier(bank, **over):
    kw = dict(entity_id="some-tool", entity_type="tool", frontmatter={"type": "tool"}, body=PAGE, sources=["ep_save"],
              memory_path=bank, owner_id="owner-page", touched=())
    kw.update(over)
    return writer_tier.tier(**kw)


@pytest.mark.parametrize("over, expected", [
    ({}, ("light", "saves_only")),
    ({"sources": ["ep_save", "ep_bare"]}, ("light", "saves_only")),
    ({"entity_id": "owner-page"}, ("main", "owner_page")),
    ({"frontmatter": {"type": "tool", "owner": True}}, ("main", "owner_page")),
    ({"frontmatter": {"type": "person"}}, ("main", "person")),
    ({"frontmatter": {}, "entity_type": "project"}, ("main", "project")),
    ({"frontmatter": {"type": "tool", "human_edited": True}}, ("main", "person_words")),
    ({"body": PAGE + "\n\n## My own notes\nSomething I wrote."}, ("main", "person_words")),
    ({"frontmatter": {"type": "tool", "corrections": [{"old": "a", "new": "b"}]}}, ("main", "person_words")),
    ({"sources": ["ep_save", "ep_chat"]}, ("main", "conversation")),
    ({"sources": ["ep_noted"]}, ("main", "conversation")),
    ({"sources": ["ep_gone"]}, ("main", "unknown_source")),
    ({"sources": []}, ("main", "no_sources")),
    ({"memory_path": None}, ("main", "no_sources")),
    ({"touched": {"some-tool"}}, ("main", "conversation_earlier")),
])
def test_the_rule_is_light_only_for_a_page_only_saves_touched(bank, over, expected):
    assert _tier(bank, **over) == expected


def test_the_check_counts_what_a_rewrite_lost():
    before = ("## Summary\nA tool with [[SQLite]] inside. " + "It does many things. " * 30
              + "\n\n## Key Facts\n- Uses SQLite for sync.\n- Docs at https://example.com/docs\n\n## History\n- 2026-01-10: First.")
    assert writer_tier.check(before, before)["ok"]
    assert writer_tier.check(before, None) == {"ok": False, "why": ["invalid"]}
    rephrased = before.replace("It does many things. " * 30, "It does a great many things. " * 22)
    assert writer_tier.check(before, rephrased)["ok"], "prose is rewritten freely"
    lost = writer_tier.check(before, "## Summary\nShort.\n\n## Key Facts\n- Uses SQLite for sync.")
    assert not lost["ok"] and lost["why"] == ["links_lost", "urls_lost", "lines_lost", "cut_short"]
    assert (lost["links_lost"], lost["urls_lost"], lost["lines_lost"]) == (1, 1, 2)
    assert writer_tier.check("", "## Summary\nA new page.")["ok"], "a new page has nothing to lose"
    assert writer_tier.check("## Summary\nTiny.", "## Summary\nT.")["ok"], "a short page has no share to hold"


def test_a_night_is_taken_once_and_then_it_is_off_again(bank):
    assert writer_tier.armed(bank) is None and not writer_tier._takes(bank, "run-1")
    writer_tier.arm(bank, 1)
    assert writer_tier._takes(bank, "run-1") and writer_tier._takes(bank, "run-1"), "the same run's later batches too"
    assert not writer_tier._takes(bank, "run-2")
    assert writer_tier.arm(bank, 99)["nights"] == writer_tier.MAX_NIGHTS
    assert writer_tier.disarm(bank) and writer_tier.armed(bank) is None and not writer_tier.disarm(bank)


def test_the_light_tier_is_the_writers_and_no_choice_routes_it():
    assert engine_roles.role_of(writer_tier.STAGE) == "writer"
    assert writer_tier.STAGE not in engine_roles.ROUTED_STAGES["writer"]
    assert writer_tier.STAGE not in sleep_spend.LINE_STAGES, "its own scope: no run's line ever sees it"
    key = Settings(_env_file=None, llm_mode="byok", litellm_model="main-m", litellm_disambiguation_model="small-m",
                   consolidation_model="pinned-m", role_models={"writer": "writer-m"})
    assert writer_tier.model_of(key, "merge") == "writer-m"
    assert writer_tier.model_of(writer_tier.light_settings(key), writer_tier.STAGE) == "small-m"
    plan = Settings(_env_file=None, llm_mode="agent", agent_model="sonnet", agent_disambiguation_model="haiku")
    assert writer_tier.model_of(plan, "merge") == "sonnet"
    assert writer_tier.model_of(writer_tier.light_settings(plan), writer_tier.STAGE) == "haiku"


# ------------------------------------------------------------------------------------------------- through Stage 3

def _stage3(bank, monkeypatch, *, sources, page_type="tool", light_reply=None, arm=True, run_id="run-1", live=False):
    """One update of one page through `resolve_and_prune` and `apply_changes`: the stages each call was made under,
    the page as written, and the shadow's rows."""
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    settings = Settings(_env_file=None, page_articles_enabled=True, page_article_min_material=1,
                        litellm_model="main-m", litellm_disambiguation_model="small-m", sleep_writer_light_tier=live)
    stages: list[str] = []
    real = providers.resolve_llm_fn

    def spy(settings_, **kw):
        stages.append(kw.get("stage"))
        return real(settings_, **{**kw, "sink": lambda e: None})

    async def fake(**kwargs):
        text = "\n\n".join(m["content"] for m in kwargs["messages"])
        assert ARTICLE_MARK in text
        if kwargs["model"] == "small-m":
            if isinstance(light_reply, Exception):
                raise light_reply
            answer = light_reply(text) if light_reply else _answer(text)
        else:
            answer = _answer(text)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(answer)))])

    monkeypatch.setattr(cr, "resolve_llm_fn", spy)
    monkeypatch.setattr(cr.litellm, "acompletion", fake)
    monkeypatch.setattr(sleep_spend, "_cost", lambda model, i, o: {"main-m": 1.0, "small-m": 0.1}.get(model))
    monkeypatch.setattr(writer_tier, "_run_id", lambda: run_id)
    frontmatter = {"name": "alpha-project", "type": page_type, "source_episodes": ["ep_save"],
                   "last_referenced": "2026-01-10"}
    md.write(bank / "entities/alpha-project.md", frontmatter, PAGE)
    existing = [{"id": "alpha-project", "frontmatter": frontmatter, "body": PAGE},
                {"id": "sqlite", "frontmatter": {"name": "SQLite", "type": "tool"}, "body": "## Summary\nA database."}]
    change = {"id": "alpha-project", "action": "update", "entity": _fields(), "source_episodes": list(sources),
              "source_episode_timestamps": ["2026-03-02T10:00:00+00:00"]}
    if arm:
        writer_tier.arm(bank, 1)
    changes = asyncio.run(cr.resolve_and_prune([change], existing, settings, decay=False, now=None))
    cr.apply_changes([c for c in changes if c["id"] == "alpha-project"], bank)
    return stages, md.parse(bank / "entities/alpha-project.md").body, writer_tier.rows(bank)


def test_unarmed_nothing_is_measured_and_nothing_is_recorded(bank, monkeypatch):
    stages, _body, rows = _stage3(bank, monkeypatch, sources=["ep_bare"], arm=False)
    assert stages == ["merge"] and rows == []
    assert not (writer_tier._dir(bank, create=False) / writer_tier.LOG_FILE).exists()


def test_a_save_only_page_is_also_written_on_the_light_model_and_the_page_is_the_main_models(bank, monkeypatch):
    _stages, plain, _rows = _stage3(bank, monkeypatch, sources=["ep_bare"], arm=False)

    def other_words(text):
        answer = _answer(text)
        answer["summary"]["text"] = "alpha-project is a notes app whose first prototype was in January 2026."
        return answer

    stages, shadowed, rows = _stage3(bank, monkeypatch, sources=["ep_bare"], light_reply=other_words)
    assert stages == ["merge", writer_tier.STAGE]
    assert shadowed == plain, "nothing the light model wrote reaches the page"
    row, = rows
    assert (row["page"], row["tier"], row["reason"], row["kind"]) == ("alpha-project", "light", "saves_only", "article")
    assert (row["main_model"], row["light_model"]) == ("main-m", "small-m")
    assert row["main"]["ok"] and row["light"]["ok"] and 0 < row["agree"] <= 1
    assert row["light"]["paragraphs"] >= 1 and row["light"]["dropped"] == {}
    text = json.dumps(row)
    assert "notes app" not in text and "SQLite" not in text, "ids, counts and enums: never a word of a page"


def test_a_page_a_conversation_touched_is_recorded_as_the_main_models_and_costs_no_call(bank, monkeypatch):
    stages, _body, rows = _stage3(bank, monkeypatch, sources=["ep_bare", "ep_chat"])
    assert stages == ["merge"]
    assert [(r["tier"], r["reason"]) for r in rows] == [("main", "conversation")]
    assert "light" not in rows[0] and "main" not in rows[0]
    # The same run's next batch: saves alone now, but a conversation touched the page in this run.
    stages, _body, rows = _stage3(bank, monkeypatch, sources=["ep_bare"])
    assert stages == ["merge"] and (rows[-1]["tier"], rows[-1]["reason"]) == ("main", "conversation_earlier")


def test_a_project_page_stays_with_the_main_model(bank, monkeypatch):
    stages, _body, rows = _stage3(bank, monkeypatch, sources=["ep_bare"], page_type="project")
    assert stages == ["merge"] and (rows[0]["tier"], rows[0]["reason"]) == ("main", "project")


def test_a_light_write_that_loses_something_or_fails_is_a_row_and_never_the_runs_problem(bank, monkeypatch):
    def invalid(_text):
        return {"summary": {"text": "It is good now.", "from": []}}   # uncited and relative: no valid article

    stages, body, rows = _stage3(bank, monkeypatch, sources=["ep_bare"], light_reply=invalid)
    assert stages == ["merge", writer_tier.STAGE] and "first prototyped in January 2026" in body
    assert rows[-1]["light"] == {"ok": False, "why": ["invalid"]} and rows[-1]["main"]["ok"]

    stages, body, rows = _stage3(bank, monkeypatch, sources=["ep_bare"], light_reply=RuntimeError("secret words"),
                                 run_id="run-1")
    assert "first prototyped in January 2026" in body
    assert rows[-1]["light"]["ok"] is False and "secret" not in json.dumps(rows[-1])


def test_a_second_run_is_not_measured_once_the_night_is_used(bank, monkeypatch):
    _stage3(bank, monkeypatch, sources=["ep_bare"])
    stages, _body, rows = _stage3(bank, monkeypatch, sources=["ep_bare"], arm=False, run_id="run-2")
    assert stages == ["merge"] and len(rows) == 1


def test_the_report_prints_one_row_a_page_and_its_totals(bank, monkeypatch, capsys):
    from api.scripts import writer_shadow

    _stage3(bank, monkeypatch, sources=["ep_bare"])
    assert writer_shadow.main(["report", "--bank", str(bank)]) == 0
    out = capsys.readouterr().out
    assert "alpha-project" in out and "saves_only" in out and '"light_passed": 1' in out
    assert writer_shadow.main(["report", "--bank", str(bank), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["totals"]["light"] == 1 and data["run"] == "run-1" and len(data["rows"]) == 1
    assert writer_shadow.main(["report", "--bank", str(bank / "nope")]) == 2


def test_the_light_model_is_used_only_when_it_is_lighter_priced_and_on_the_same_key(monkeypatch):
    monkeypatch.setattr(sleep_spend, "_cost", lambda model, i, o: {"claude-big": 1.0, "claude-small": 0.1}.get(model))
    key = Settings(_env_file=None, llm_mode="byok", litellm_model="claude-big", litellm_disambiguation_model="claude-small")
    assert writer_tier.light_model(key, writer_tier.light_settings(key)) == ("claude-small", "")
    unpriced = key.model_copy(update={"litellm_disambiguation_model": "claude-tiny"})
    assert writer_tier.light_model(unpriced, writer_tier.light_settings(unpriced)) == (None, "light_unpriced")
    other = key.model_copy(update={"litellm_disambiguation_model": "gpt-5.4-nano"})
    assert writer_tier.light_model(other, writer_tier.light_settings(other)) == (None, "light_other_key")
    same = key.model_copy(update={"litellm_disambiguation_model": "claude-big"})
    assert writer_tier.light_model(same, writer_tier.light_settings(same)) == (None, "no_lighter_model")
    # A pin for the consolidation stages with no light model of its own: never the person's default model instead.
    pinned = Settings(_env_file=None, llm_mode="byok", litellm_model="claude-big", litellm_disambiguation_model="",
                      consolidation_model="openrouter/some/pin")
    assert writer_tier.light_model(pinned, writer_tier.light_settings(pinned))[0] is None
    plan = Settings(_env_file=None, llm_mode="agent", agent_model="sonnet", agent_disambiguation_model="haiku")
    assert writer_tier.light_model(plan, writer_tier.light_settings(plan)) == ("haiku", "")


def test_the_light_call_runs_in_a_scope_of_its_own_and_is_capped(bank, monkeypatch):
    from api.services import agent_engine

    seen = []
    real = cr._decide_page

    async def spy(job, settings, cycle_day, *, stage="merge"):
        seen.append((stage, agent_engine.current_scope()))
        return await real(job, settings, cycle_day, stage=stage)

    monkeypatch.setattr(cr, "_decide_page", spy)
    _stage3(bank, monkeypatch, sources=["ep_bare"])
    assert [st for st, _ in seen] == ["merge", writer_tier.STAGE]
    light_scope = seen[1][1]
    assert light_scope == f"{writer_tier.SCOPE_PREFIX}run-1" and agent_engine.cycle_id_from_scope(light_scope) is None

    monkeypatch.setattr(writer_tier, "MAX_CALLS", 0)
    seen.clear()
    _stage3(bank, monkeypatch, sources=["ep_bare"])
    assert [st for st, _ in seen] == ["merge"] and writer_tier.rows(bank)[-1]["light_skipped"] == "max_calls"


def test_a_page_this_batchs_conversation_reached_is_not_light_in_the_same_batch(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    shadow = writer_tier.Shadow(Settings(_env_file=None, memory_path=bank, llm_mode="agent"), {}, run_id="r",
                                owner_id=None)
    shadow.note([{"id": "some-tool", "source_episodes": ["ep_chat"]}], lambda c: c["source_episodes"])
    job = {"change": {"id": "some-tool"}, "entity_type": "tool", "existing_body": PAGE}
    assert shadow.tier_of(job, ["ep_save"]) == ("main", "conversation_earlier")
    other = writer_tier.Shadow(Settings(_env_file=None, memory_path=bank, llm_mode="agent"), {}, run_id="r2",
                               owner_id=None)
    assert other.tier_of(job, ["ep_save"]) == ("light", "saves_only"), "another run's pages are its own"
    assert shadow.touched is not other.touched


def test_the_call_cap_spans_the_runs_batches(bank, monkeypatch):
    """Each batch builds its own Shadow; the cap is a night's, so a later batch counts the calls earlier ones made
    (2026-11-30's night ran 114 light calls against a cap of 100 when it counted per batch)."""
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    for page in ("a", "b"):
        writer_tier._append(bank, {"run": "r", "page": page, "tier": "light", "light": {"ok": True}})
    writer_tier._append(bank, {"run": "r", "page": "c", "tier": "light", "light_skipped": "max_calls"})
    writer_tier._append(bank, {"run": "other", "page": "d", "tier": "light", "light": {"ok": True}})
    shadow = writer_tier.Shadow(Settings(_env_file=None, memory_path=bank, llm_mode="agent"), {}, run_id="r",
                                owner_id=None)
    assert shadow.calls == 2


# ------------------------------------------------------------------------------------------- the tier on (ruling 85a)

def _run_record(bank, run_id="run-1"):
    from api.services import sleep_local, sleep_runs

    sleep_local.write_json(sleep_runs._path(bank, create=True), {"runs": {run_id: {"id": run_id}}, "order": [run_id]})


def _writer(bank, run_id="run-1"):
    from api.services import sleep_runs

    return sleep_runs.get(bank, run_id).get("writer")


def test_on_a_save_only_page_is_written_by_the_light_model_alone(bank, monkeypatch):
    _run_record(bank)

    def other_words(text):
        answer = _answer(text)
        answer["summary"]["text"] = "alpha-project is a notes app whose first prototype was in January 2026."
        return answer

    stages, body, rows = _stage3(bank, monkeypatch, sources=["ep_bare"], light_reply=other_words, arm=False, live=True)
    assert stages == [writer_tier.STAGE], "one call, on the light model"
    assert "notes app" in body, "the light model's page is the page"
    assert rows == [], "no shadow while the tier is on"
    assert _writer(bank) == {"light": 1, "main": 0, "redone": 0, "redone_why": {}}


def test_on_the_main_model_writes_a_page_again_when_the_light_answer_is_invalid_or_fails(bank, monkeypatch):
    _run_record(bank)

    def invalid(_text):
        return {"summary": {"text": "It is good now.", "from": []}}

    stages, body, _rows = _stage3(bank, monkeypatch, sources=["ep_bare"], light_reply=invalid, arm=False, live=True)
    assert stages == [writer_tier.STAGE, "merge"] and "first prototyped in January 2026" in body
    stages, body, _rows = _stage3(bank, monkeypatch, sources=["ep_bare"], light_reply=RuntimeError("boom"), arm=False,
                                  live=True)
    assert stages == [writer_tier.STAGE, "merge"] and "first prototyped in January 2026" in body
    assert _writer(bank) == {"light": 0, "main": 0, "redone": 2, "redone_why": {"invalid": 2}}, "a failed call is no answer"


def test_on_a_light_write_that_fails_the_check_is_redone_on_the_main_model(bank, monkeypatch):
    _run_record(bank)
    monkeypatch.setattr(writer_tier, "check", lambda before, after: {"ok": False, "why": ["lines_lost"]})
    stages, body, _rows = _stage3(bank, monkeypatch, sources=["ep_bare"], arm=False, live=True)
    assert stages == [writer_tier.STAGE, "merge"]
    assert _writer(bank)["redone_why"] == {"check": 1}


def test_on_every_other_page_is_the_main_models_and_counted(bank, monkeypatch):
    _run_record(bank)
    stages, _body, _rows = _stage3(bank, monkeypatch, sources=["ep_bare", "ep_chat"], arm=False, live=True)
    assert stages == ["merge"]
    stages, _body, _rows = _stage3(bank, monkeypatch, sources=["ep_bare"], page_type="project", arm=False, live=True)
    assert stages == ["merge"]
    assert _writer(bank) == {"light": 0, "main": 2, "redone": 0, "redone_why": {}}


def test_off_or_with_no_lighter_model_every_page_is_the_main_models(bank, monkeypatch):
    stages, _body, _rows = _stage3(bank, monkeypatch, sources=["ep_bare"], arm=False, live=False)
    assert stages == ["merge"]
    settings = Settings(_env_file=None, memory_path=bank, litellm_model="main-m", litellm_disambiguation_model="")
    assert writer_tier.Live.start(settings, {}) is None
    assert Settings(_env_file=None).sleep_writer_light_tier is True, "on by default (ruling 85a)"


def test_the_runs_writer_counts_add_up_over_batches_and_legs_and_reach_the_detail(bank):
    from api.services import sleep_run_detail, sleep_runs

    _run_record(bank)
    sleep_runs.note_writer(bank, "run-1", {"light": 3, "main": 2, "redone": 1, "redone_why": {"check": 1}})
    sleep_runs.note_writer(bank, "run-1", {"light": 1, "main": 0, "redone": 1, "redone_why": {"invalid": 1}})
    sleep_runs.note_writer(bank, "no-such-run", {"light": 9})
    assert _writer(bank) == {"light": 4, "main": 2, "redone": 2, "redone_why": {"check": 1, "invalid": 1}}
    ds = SimpleNamespace(drain_id="run-1", owner_beliefs=None, started_by="schedule", frozen=1, filed=1, parked=[],
                         skipped=0, committed_batches=1, batches=1, calls=1, elapsed_ms=lambda: 1, paused_ms=0,
                         first_run=False)
    sleep_runs.record_leg(bank, ds, state="finished")
    assert _writer(bank)["light"] == 4, "a leg's summary keeps the counts"
    detail = asyncio.run(sleep_run_detail.build(bank, "run-1"))
    assert detail.writer.model_dump(by_alias=True) == {"light": 4, "main": 2, "redone": 2,
                                                        "redoneWhy": {"check": 1, "invalid": 1}}
