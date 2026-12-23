"""`run_finish`, the second half (G237 step 1): habits and open questions, read once over all of a run's conversations."""
import asyncio
import json
import re


from api.services import inbox_tend, markdown_parser as md, run_finish, run_habits, skill_hold
from api.tests import drain_harness as h
from api.tests import test_inbox_tend as ti
from api.tests.test_run_finish import HOT, SIDES, _update, run  # noqa: F401 - `run` is a fixture

HABIT = "Checks the open issues before planning"


def _different_pages(i, ep):
    return [_update(f"side-{SIDES[i]}", ep, [f"Plan {i} was made after going through the open issues."], "")]


def _tags(prompt: str) -> list[str]:
    return re.findall(r"^(C\d+) \(", prompt, re.M)


def _habit(prompt, first=0, last=-1, **over):
    tags = _tags(prompt)
    return {"name": HABIT, "same_as": None, "description": "Goes through the open issues first, then plans.",
            "evidence_entities": re.findall(r"^- \[(.+?)\]", prompt, re.M), "conversations": [tags[first], tags[last]],
            "confidence": 0.8, **over}


def _skills(memory) -> list[str]:
    return sorted(p.stem for p in (memory / "entities").glob("*.md") if md.parse(p).frontmatter.get("type") == "skill")


def _skill_page(memory, slug, name, **fm):
    md.write(memory / "entities" / f"{slug}.md",
             {"name": name, "type": "skill", "status": "active", "confidence": 0.7, "created": "2026-08-01",
              "last_referenced": "2026-08-01", "source_episodes": ["ep_2026-08-01_001"], **fm},
             f"## Summary\n{name}, every time.\n")
    h.git(memory, "add", "-A")
    h.git(memory, "commit", "-qm", "seed skill")


def test_a_habit_shown_in_the_first_and_last_batch_is_found_once_with_both(run):  # noqa: F811
    """The fault: only the last batch was looked at. Here nothing but the whole run shows it."""
    run.engine.habits = lambda prompt: [_habit(prompt)]
    run.go(_different_pages)
    assert run.engine.calls["habits"] == 1
    prompt = run.engine.habit_prompts[0]
    assert all(f"Plan {i} was made" in prompt for i in range(6))
    assert len(_skills(run.memory)) == 1
    page = md.parse(run.memory / "entities" / f"{_skills(run.memory)[0]}.md")
    assert set(page.frontmatter["source_episodes"]) == {run.ids[0], run.ids[-1]}
    assert not run_finish.due(run.memory, run_finish_settings(run)), "nothing is owed"


def run_finish_settings(state):
    from api.config import Settings

    return Settings(_env_file=None, CICADA_MEMORY_PATH=state.memory, llm_mode="byok", sleep_finish_once=True)


def test_a_known_habit_in_other_words_strengthens_its_page(run):  # noqa: F811
    """The benchmark's 410 habit pages: one habit, a new wording and a new page each time it was seen."""
    run.go(_different_pages, n=2)
    _skill_page(run.memory, "issues-first", "Issues first")
    more = h.episode_ids(2, day="2026-09-02")
    run.ids = run.ids + more
    for ep in more:
        md.write(run.memory / "episodes" / f"{ep}.md", {"id": ep, "processed": False, "source": "mcp",
                                                        "timestamp": "2026-09-02T10:00:00"}, "More was said.")
    h.git(run.memory, "add", "-A")
    h.git(run.memory, "commit", "-qm", "more")
    run.engine.habits = lambda prompt: [_habit(prompt, same_as="issues first")]
    run.go(_different_pages)
    assert "- Issues first: Issues first, every time." in run.engine.habit_prompts[-1]
    assert _skills(run.memory) == ["issues-first"]
    assert set(more) <= set(md.parse(run.memory / "entities" / "issues-first.md").frontmatter["source_episodes"])


def test_a_habit_the_person_removed_never_comes_back(run):  # noqa: F811
    run.go(_different_pages, n=2)
    _skill_page(run.memory, "issues-first", "Issues first", status="dropped")
    known, removed = run_habits._known(run.memory, [{"id": "issues-first", **vars(md.parse(run.memory / "entities" / "issues-first.md"))}])
    assert removed == ["Issues first"] and not known
    assert run_habits._checked({"name": "Going by issues", "same_as": "Issues first", "description": "x",
                                "conversations": ["C1"]}, {"C1": "ep_2026-09-01_000"}, known, {"issues-first"}) is None


def test_one_conversation_is_held_and_shown_to_the_next_run(run):  # noqa: F811
    run.engine.habits = lambda prompt: [_habit(prompt, last=0)]
    run.go(_different_pages, n=3)
    assert _skills(run.memory) == [] and [x.name for x in skill_hold.load(run.memory)] == [HABIT]
    known, _ = run_habits._known(run.memory, [])
    assert list(known.values())[0][1].startswith("(seen once so far)")


def test_a_conversation_the_model_made_up_or_that_left_nothing_there_is_no_evidence(run):  # noqa: F811
    run.engine.habits = lambda prompt: [_habit(prompt, conversations=["C99", "C1"]),
                                        _habit(prompt, name="Another", evidence_entities=["Nobody"])]
    run.go(_different_pages, n=3)
    assert _skills(run.memory) == [], "one real conversation, and a page that does not exist"


def test_a_run_cut_before_its_habits_owes_them(run):  # noqa: F811
    run.engine.habits_down = True
    run.go(_different_pages)
    assert run_finish.reads(run.memory, run_finish.HABITS) == [[i] for i in run.ids]
    assert not h.git(run.memory, "status", "--porcelain").strip(), "the queue is beside the bank, not in it"
    run.engine.habits_down = False
    run.engine.habits = lambda prompt: [_habit(prompt)]
    run.go(_different_pages)
    assert len(_skills(run.memory)) == 1 and not run_finish.reads(run.memory, run_finish.HABITS)


def test_the_run_s_questions_are_read_once_and_then_the_small_stuff_once(run, monkeypatch):  # noqa: F811
    seen = []

    async def tend(memory_path, settings, *, episodes, run_policy, batches=None, **_kw):
        seen.append((len(episodes), run_policy, batches))
        return inbox_tend.Report(run_read=True)

    monkeypatch.setattr(inbox_tend, "tend", tend)
    run.go(_different_pages)
    assert seen == [(0, True, [[i] for i in run.ids])]
    assert not run_finish.reads(run.memory, run_finish.QUESTIONS)


def test_questions_a_limit_cut_short_stay_owed(run, monkeypatch):  # noqa: F811
    async def tend(*_a, **_kw):
        return inbox_tend.Report(stopped="plan_limit")

    monkeypatch.setattr(inbox_tend, "tend", tend)
    run.go(_different_pages, n=3)
    assert run_finish.reads(run.memory, run_finish.QUESTIONS) == [[i] for i in run.ids]


# --------------------------------------------------------------------------- one question over many conversations

memory = ti.memory


def _gadget(memory, **fm):
    ti._entity(memory, "example-gadget", type="tool", name="Example Gadget", status="active")
    ti._item(memory, "inbox-001", kind="clarification", entity_id="example-gadget", entity_name="Example Gadget",
             title="Who or what is Example Gadget?", source_episode="ep_2026-09-01_001", **fm)


def test_a_question_five_batches_touched_is_one_read_and_quotes_the_right_conversation(memory):  # noqa: F811
    _gadget(memory)
    ids = [f"ep_2026-10-0{n}_001" for n in range(1, 6)]
    for n, eid in enumerate(ids):
        ti._episode(memory, eid, "user: Example Gadget is the soldering station on my desk." if n == 2
                    else f"user: I moved Example Gadget again, time {n}.")
    ti._commit(memory)
    calls: list = []
    fn = ti._fake({"answered": True, "answer": "the soldering station on my desk", "states": True, "conversation": "C3",
                   "quote": "Example Gadget is the soldering station on my desk"}, calls)
    report = asyncio.run(inbox_tend.tend(memory, ti._Settings(memory), episodes=[], run_policy=False, llm_fn=fn,
                                         batches=[[i] for i in ids]))
    assert report.settled == 1 and report.read == 1 and report.run_read and len(calls) == 2   # the read and its second look
    text = json.dumps(calls[0], default=str)
    assert all(f"time {n}" in text for n in (0, 1, 3, 4)) and "answer from the later one" in text


def test_an_older_line_never_answers_a_conflict_raised_after_it(memory):  # noqa: F811
    ti._tool_conflict(memory)
    cited = inbox_tend._cited_episodes(memory, md.parse(memory / "inbox" / "inbox-001.md").frontmatter)
    before, after = "ep_2026-10-01_001", "ep_2026-10-03_001"
    for eid in (before, after):
        ti._episode(memory, eid, "user: Tool A is an agent harness, not an agent itself.")
    ti._commit(memory)
    items = inbox_tend.pending(memory)
    out = inbox_tend.touched_in_run(memory, [[before], sorted(cited), [after]], items)
    assert [eid for _p, _f, rows in out for _t, eid, _l in rows] == [after]


def test_no_engine_leaves_the_questions_owed(memory):  # noqa: F811
    _gadget(memory)
    ti._episode(memory, "ep_2026-10-01_001", "user: Example Gadget is the soldering station on my desk.")
    report = inbox_tend.Report()
    asyncio.run(inbox_tend.run_pass(memory, ti._Settings(memory), [["ep_2026-10-01_001"]], report, llm_fn=None))
    assert not report.run_read


def test_a_long_run_is_read_in_a_few_calls_and_none_of_it_is_left_out():
    convos = [run_habits._Conversation(f"ep_2026-09-01_{n:03d}", "2026-09-01", False, "mcp",
                                       [(HOT, f"line {k} of {n} " + "x" * 200) for k in range(5)]) for n in range(100)]
    calls = run_habits._calls(convos)
    assert 2 <= len(calls) <= 4 and sum(len(c) for c in calls) == 100
    assert all(sum(len(b) for _t, _c, b in c) <= run_habits.CALL_CHARS for c in calls)


