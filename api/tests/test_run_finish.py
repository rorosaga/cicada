"""`run_finish` (G237 step 1, behind ``sleep_finish_once``): a run's page text and its check for repeated facts happen once,
after its last batch, over everything the run said. One test for each way a deferral can go wrong, on made-up data."""
import asyncio
import json
import re
from collections import Counter
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from api.config import Settings
from api.services import conflict_resolver as cr, engine_errors, entity_body, fact_fold, markdown_parser as md
from api.services import prose_owed, run_finish, section_provenance, sleep_cycle, sleep_spend
from api.tests import drain_harness as h

HOT = "alpha-project"
SIDES = "abcdefghijkl"


class Engine:
    """The text call and the repeats judge, counted. The judge names a repeat by its last word being the same."""

    def __init__(self):
        self.calls: Counter = Counter()
        self.prompts: list[str] = []
        self.asked: list[str] = []
        self.fail_text_after: int | None = None
        self.judge_down = False
        self.habit_prompts: list[str] = []
        self.habits_down = False
        self.habits = lambda prompt: []

    async def text(self, **kw):
        prompt = kw["messages"][-1]["content"]
        if kw["messages"][0]["role"] == "system" and "find how this person works" in kw["messages"][0]["content"]:
            self.calls["habits"] += 1
            self.habit_prompts.append(prompt)
            if self.habits_down:
                raise engine_errors.EngineError("plan limit")
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
                content=json.dumps({"skills": self.habits(prompt)})))])
        if self.fail_text_after is not None and self.calls["text"] >= self.fail_text_after:
            raise engine_errors.EngineError("plan limit")
        self.calls["text"] += 1
        self.prompts.append(prompt)
        reply = {"summary": "alpha-project is a notes app, now in its last state.", "history": []}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(reply)))])

    def judge(self, prompt: str) -> dict:
        self.calls["repeats"] += 1
        if self.judge_down:
            raise RuntimeError("no engine")
        self.asked.append(prompt)
        if "DROP:" in prompt:
            return {"pairs": [{"pair": int(n), "missing": [], "same": True} for n in re.findall(r"^(\d+)\. DROP", prompt, re.M)]}
        lines = [(int(n), bool(new), text) for n, new, text in re.findall(r"^(\d+)\. (NEW )?(.+)$", prompt, re.M)]
        out = []
        for n, new, text in lines:
            for m, _new, other in lines:
                if new and m < n and set(re.findall(r"\w+", text.lower())) == set(re.findall(r"\w+", other.lower())):
                    out.append({"line": n, "in_full_by": m})
                    break
        return {"answers": out}


def _update(page: str, ep: str, facts, summary: str, history=()):
    rows = [{"episode": ep, "kind": "reasoning", "hash": "0" * 12}]
    inputs = [{"field": "key_facts", "text": f, "evidence": rows} for f in facts]
    return {"id": page, "action": "update", "source_episode": ep, "source_episodes": [ep], "trigger": "sleep/extraction",
            "source_episode_timestamp": f"{ep[3:13]}T10:00:00", "source_episode_timestamps": [f"{ep[3:13]}T10:00:00"],
            "entity": {"name": page, "type": "project", "summary": summary, "description": summary,
                       "key_facts": list(facts), "history_entries": list(history), "links": [], "open_questions": [],
                       section_provenance.INPUTS: inputs}}


def _page(memory, page=HOT):
    return md.parse(memory / "entities" / f"{page}.md")


def _facts(memory, page=HOT) -> list[str]:
    return entity_body._bullet_lines(entity_body.parse_sections(_page(memory, page).body).get("Key Facts", ""))


@pytest.fixture
def run(tmp_path, monkeypatch):
    return wire(tmp_path, monkeypatch, Engine())


def wire(tmp_path, monkeypatch, engine):
    """``run(per_episode, once=…)``: a drain of one conversation a batch, each bringing ``per_episode(i)``'s updates."""
    rig = h.install(monkeypatch)
    monkeypatch.setattr(cr.litellm, "acompletion", engine.text)

    def judge_for(_settings):
        def judge(prompt):
            return engine.judge(prompt)
        judge.model = "small"
        return judge

    monkeypatch.setattr(fact_fold, "judge_for", judge_for)
    monkeypatch.setattr(sleep_spend, "guard_for", lambda *a, **k: None)   # a made-up model has no price to hold a limit to
    state = SimpleNamespace(engine=engine, rig=rig, memory=None, updates=None)

    async def resolve(extracted, existing, settings_, cancel_check=None, **_kw):
        changes = [c for r in extracted for c in state.updates(state.ids.index(r["episode_id"]), r["episode_id"])]
        merged: dict = {}
        for c in changes:
            merged.setdefault(c["id"], c)
        return {"changes": list(merged.values()), "relationships": [], "episode_cooccurrences": {}}

    async def each_batch(*_a, **_k):
        engine.calls["habits"] += 1
        return []

    monkeypatch.setattr("api.services.entity_resolver.resolve", resolve)
    monkeypatch.setattr("api.services.skill_extractor.detect_patterns", each_batch)

    def seed(memory):
        for page in (HOT, *(f"side-{c}" for c in SIDES)):
            md.write(memory / "entities" / f"{page}.md",
                     {"name": page, "type": "project", "status": "active", "confidence": 0.7, "created": "2026-08-01",
                      "last_referenced": "2026-08-01", "source_episodes": ["ep_2026-08-01_001"]},
                     f"## Summary\n{page} is a notes app.\n\n## Key Facts\n- {page} started in a garage in Lima.\n")

    def go(updates, *, n=6, once=True, **over):
        state.updates = updates
        if state.memory is None:
            state.ids = h.episode_ids(n)
            state.memory = h.seed_bank(tmp_path, state.ids, extra=seed)
        settings = Settings(_env_file=None, CICADA_MEMORY_PATH=state.memory, llm_mode="byok", litellm_model="gpt-5.4-mini",
                            sleep_max_episodes_per_cycle=1, sleep_finish_once=once, agent_max_concurrency=2,
                            link_enrich_enabled=False, **over)
        asyncio.run(sleep_cycle.run(settings, f"c{len(rig.prose_calls)}", drain=True))
        return state

    state.go = go
    return state


def _said_each_batch(i, ep):
    return [_update(HOT, ep, [f"alpha-project moved its {'abcdefghijklmnop'[i]}{i} server to rack {i}."],
                    f"alpha-project was shown to group {i}.", [{"date": f"2026-09-{i + 1:02d}", "event": f"Reached step {i}"}])]


def test_a_page_is_written_once_a_run_from_everything_the_run_said(run):
    run.go(_said_each_batch, n=11)
    assert run.engine.calls["text"] == 1
    prompt = run.engine.prompts[0]
    for i in range(11):   # more than eight: every fact, every summary sentence, every dated entry, with its day
        assert f"rack {i}." in prompt and f"group {i}." in prompt and f"Reached step {i}" in prompt
    assert "(2026-09-01)" in prompt
    assert "rack" not in prompt.partition("NEW INFORMATION")[0], "the page as it stood before the run"
    page = _page(run.memory)
    assert "now in its last state" in page.body and prose_owed.KEY not in page.frontmatter
    assert all(any(f"rack {i}." in f for f in _facts(run.memory)) for i in range(11)), "no fact is lost"
    assert not h.git(run.memory, "status", "--porcelain").strip()


def test_a_repeat_said_in_the_first_batches_is_folded_at_the_end(run):
    """The fault: only the last batch's own pages were ever checked. Here the page last comes up in the third of six."""
    def updates(i, ep):
        text = {0: "The studio of alpha-project has 14 blue chairs.", 1: "Blue chairs: alpha-project has the studio of 14.",
                2: "14 chairs of alpha-project, the blue studio has."}.get(i)
        return [_update(HOT, ep, [text], "")] if text else [_update(f"side-{SIDES[i]}", ep, [f"It has {i} doors."], "")]

    run.go(updates)
    kept = [f for f in _facts(run.memory) if "14" in f]
    assert len(kept) == 1, kept
    assert run_finish.REPEATS_KEY not in _page(run.memory).frontmatter
    rows = section_provenance.matched(_page(run.memory).frontmatter, _page(run.memory).body)["key_facts"]
    assert {e.episode for _h, evs in rows.values() for e in evs} >= set(run.ids[:3]), "every conversation that said it"


def test_facts_no_rule_could_fold_cost_no_call(run):
    run.go(_said_each_batch)
    assert run.engine.calls["repeats"] == 0


def test_a_run_cut_by_a_limit_is_finished_by_the_next(run):
    run.engine.fail_text_after = 0
    run.go(_said_each_batch)
    held = _page(run.memory)
    assert prose_owed.owed(held.frontmatter) and all(h.is_processed(run.memory, i) for i in run.ids)
    assert len(_facts(run.memory)) >= 7, "what the batches read is on the page"
    assert not h.git(run.memory, "status", "--porcelain").strip()
    run.engine.fail_text_after = None
    run.go(_said_each_batch)   # nothing left to read: the text is still written
    assert run.engine.calls["text"] == 1 and not prose_owed.owed(_page(run.memory).frontmatter)
    assert all(f"rack {i}." in run.engine.prompts[0] for i in range(6))


def test_a_run_the_person_stops_leaves_its_pages_marked(run):
    async def stop(batch_no, _episodes):
        if batch_no == 3:
            sleep_cycle.request_cancel()

    run.rig.on_extract = stop
    run.go(_said_each_batch)
    assert run.engine.calls["text"] == 0 and prose_owed.owed(_page(run.memory).frontmatter)
    run.rig.on_extract = None
    run.go(_said_each_batch)
    assert run.engine.calls["text"] == 1 and all(f"rack {i}." in run.engine.prompts[0] for i in range(6))


def test_a_check_whose_call_failed_stays_owed(run):
    def updates(i, ep):
        return [_update(HOT, ep, ["The studio of alpha-project has 14 blue chairs." if i % 2 else
                                  "Blue chairs: alpha-project has the studio of 14."], "")]

    run.engine.judge_down = True
    run.go(updates, n=2)
    assert run_finish.repeats(_page(run.memory).frontmatter)
    run.engine.judge_down = False
    run.go(updates)
    assert not run_finish.repeats(_page(run.memory).frontmatter)
    assert len([f for f in _facts(run.memory) if "14" in f]) == 1


def test_an_engine_that_stopped_answering_is_not_asked_once_a_page(run):
    def updates(i, ep):
        page = f"side-{'abcdefgh'[i // 2]}"
        return [_update(page, ep, [f"The studio of {page} has 14 blue chairs." if i % 2 else
                                   f"Blue chairs: {page} has the studio of 14."], "")]

    run.engine.judge_down = True
    run.go(updates, n=16)
    assert run.engine.calls["repeats"] <= 4   # three in a row, and one that was already under way
    assert all(run_finish.repeats(_page(run.memory, f"side-{c}").frontmatter) for c in "abcdefgh")


def test_a_batch_on_the_lighter_model_does_not_take_the_page_from_the_run(tmp_path):
    """Such a batch writes its own pages' text itself. On a page the run already owes one, that text would be told of this
    batch alone, and the mark that names the rest would come off."""
    fm = {"name": HOT, "type": "project", prose_owed.KEY: {"since": "2026-09-01", "days": ["2026-09-01"], "on": {"a" * 12: "2026-09-01"}}}
    page = {"id": HOT, "frontmatter": fm, "body": f"## Summary\n{HOT} is a notes app.\n"}
    settings = Settings(_env_file=None, CICADA_MEMORY_PATH=tmp_path, llm_mode="byok", sleep_finish_once=True)
    change = _update(HOT, "ep_2026-09-02_001", ["It has 3 rooms."], "It was moved.")
    out = asyncio.run(cr.resolve_and_prune([change], [page], settings, decay=False, prose="own"))
    assert out[0][prose_owed.KEY]["dated"] and "prose_attempted" not in out[0]


def test_work_owed_is_paid_before_reading_when_the_person_set_a_line(run, monkeypatch):
    """Otherwise a line reached while reading, night after night, would leave the pages waiting for ever."""
    run.engine.fail_text_after = 0
    run.go(_said_each_batch, n=2)
    assert prose_owed.owed(_page(run.memory).frontmatter)
    run.engine.fail_text_after = None
    more = h.episode_ids(2, day="2026-09-02")
    run.ids = run.ids + more
    for ep in more:
        md.write(run.memory / "episodes" / f"{ep}.md", {"id": ep, "processed": False, "source": "mcp",
                                                        "timestamp": "2026-09-02T10:00:00"}, "More was said.")
    h.git(run.memory, "add", "-A")
    h.git(run.memory, "commit", "-qm", "more")
    line = MagicMock()
    line.batch_size = lambda size: size
    line.is_reached = lambda: len(run.rig.extract_batches) >= 3   # reached once the first new one is read
    line.sentence = "The line was reached."
    monkeypatch.setattr(sleep_spend, "guard_for", lambda *a, **k: line)
    run.go(lambda i, ep: [_update("side-a", ep, [f"It has {i} doors."], "")])
    assert run.engine.calls["text"] >= 1 and not prose_owed.owed(_page(run.memory).frontmatter)


def test_a_page_whose_text_waits_for_a_reader_still_waits_after_its_check(tmp_path):
    (tmp_path / "entities").mkdir()
    path = tmp_path / "entities" / f"{HOT}.md"
    fm = {"name": HOT, "type": "project", prose_owed.KEY: {"since": "2026-09-01", "days": ["2026-09-01"], "said": []}}
    run_finish.owe_repeats(fm, ["It has 14 chairs.", "It has 3 rooms."])
    md.write(path, fm, f"## Summary\n{HOT} is a notes app.\n\n## Key Facts\n- It has 14 chairs.\n- It has 3 rooms.\n")
    cr.apply_changes([{"id": HOT, "action": "prose", "entity": {}, "trigger": "sleep/prose", run_finish.REPEATS_KEY: True,
                       "repeats_left": [prose_owed.said_hash("It has 3 rooms.")]}], tmp_path)
    page = md.parse(path)
    assert prose_owed.owed(page.frontmatter)
    assert run_finish.repeats(page.frontmatter) == {prose_owed.said_hash("It has 3 rooms.")}, "a failed call stays owed"
    assert "14 chairs" in page.body and "3 rooms" in page.body


def test_a_page_a_person_edited_is_never_folded_later_nor_rewritten(run):
    def edited(i, ep):
        if i == 0:
            path = run.memory / "entities" / f"{HOT}.md"
            page = md.parse(path)
            md.write(path, {**page.frontmatter, "human_edited": True}, page.body)
            h.git(run.memory, "commit", "-qam", "edit")
        return _said_each_batch(i, ep)

    run.go(edited)
    page = _page(run.memory)
    assert run.engine.calls["text"] == 0 and "alpha-project is a notes app." in page.body
    assert prose_owed.KEY not in page.frontmatter and run_finish.REPEATS_KEY not in page.frontmatter


def test_a_long_pass_commits_in_slices(run, monkeypatch):
    monkeypatch.setattr(run_finish, "SLICE", 2)
    run.go(lambda i, ep: [_update(f"side-{SIDES[i]}", ep, [f"It has {i} doors."], "It is painted.")])
    assert run.engine.calls["text"] == 6
    subjects = h.git(run.memory, "log", "--format=%s").splitlines()
    assert sum("(finishing)" in s for s in subjects) >= 3


def test_with_the_switch_off_nothing_is_marked(run):
    run.go(_said_each_batch, once=False)
    assert run.engine.calls["text"] == 6
    assert not any(k in _page(run.memory).frontmatter for k in (prose_owed.KEY, run_finish.REPEATS_KEY))


BATCHES = 36


@pytest.mark.parametrize("once", [False, True])
def test_calls_over_a_run_of_many_batches(run, once):
    """The count the PR gives: one page in every batch, twelve in turn, one fact in four said again in other words."""
    def updates(i, ep):
        fact = (f"The rack {i - 1} of alpha-project holds the server {i - 1}." if i % 4 == 3 else
                f"alpha-project: the server {i} holds the rack of {i}.")
        return [_update(HOT, ep, [fact], f"alpha-project was shown to group {i}."),
                _update(f"side-{SIDES[i % 12]}", ep, [f"It has {i} doors."], f"It is on show {i}.")]

    run.go(updates, n=BATCHES, once=once)
    calls = dict(run.engine.calls)
    print(f"once={once}: {calls}")
    if once:
        assert calls["text"] == 13, "a page is written once"
        assert calls["habits"] == 1
        assert calls["repeats"] <= BATCHES, "against more than two a batch without the switch"
    else:
        assert calls["text"] == 2 * BATCHES and calls["habits"] == BATCHES
        assert calls["repeats"] > 2 * BATCHES
    kept = [f for f in _facts(run.memory) if "server" in f]
    assert len(kept) == BATCHES * 3 // 4, "each fact once, none lost"
