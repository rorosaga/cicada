"""An open question is read once per run, and only over words that could settle it (2026-12-25, G237).

A real night read 49 open questions 165 times, in 21 batches, and none was answered: each batch read the first eight its
conversations touched, the same ones every time, over lines none of which said any of the options. Made-up data."""
import asyncio

import pytest

from api.services import inbox_tend, markdown_parser as md, run_finish, sleep_cycle
from api.tests import drain_harness as h, test_inbox_tend as ti
from api.tests.test_run_finish_reads import _gadget

memory = ti.memory


def _touched(memory, *batches):
    return inbox_tend.touched_in_run(memory, [list(b) for b in batches], inbox_tend.pending(memory))


def _pass(memory, fn, *batches):
    report = inbox_tend.Report()
    asyncio.run(inbox_tend.run_pass(memory, ti._Settings(memory), [list(b) for b in batches], report, llm_fn=fn))
    return report


@pytest.mark.parametrize("line, read", [
    ("Tool A crashed twice while I was testing the agent.", False),
    ("Tool A is an agent harness, not an agent itself.", True),
    ("Tool A calls itself an AI agent in the readme.", True),
])
def test_a_conflict_is_read_only_over_a_line_that_says_one_of_its_options(memory, line, read):  # noqa: F811
    ti._tool_conflict(memory)
    ep = ti._episode(memory, "ep_2026-10-01_001", f"user: {line}")
    ti._commit(memory)
    assert bool(_touched(memory, [ep["id"]])) is read
    assert bool(inbox_tend.touched(memory, [ep], inbox_tend.pending(memory))) is read


def test_what_the_answer_check_would_take_is_never_left_out(memory):  # noqa: F811
    """The line is tried with the check its answer has to pass, over more words than any quote of it: nothing is lost."""
    ti._tool_conflict(memory)
    ti._commit(memory)
    fm = md.parse(memory / "inbox" / "inbox-001.md").frontmatter
    may = inbox_tend._may_answer(memory, fm)
    for quote in ("an agent harness", "Agent   Harness", "AI agent", "a harness for any agent", "nothing of the kind"):
        for key, label in (("a", "agent harness"), ("b", "AI agent")):
            if inbox_tend.answer_supported(memory, fm, {"action": "resolve", "option_key": key}, quote, label=label):
                assert may(f"So I said Tool A is {quote}, as far as I know."), quote


@pytest.mark.parametrize("line, read", [
    ("Alex moved to the coast.", False),
    ("Alex, that is Alex Example from the choir, moved to the coast.", True),
])
def test_a_same_as_question_is_read_only_over_a_line_that_names_both(memory, line, read):  # noqa: F811
    ti._entity(memory, "alex-example", type="person", name="Alex Example", status="active", aliases=["Alex"])
    ti._item(memory, "inbox-001", kind="merge_suggestion", entity_id="alex", entity_name="Alex",
             merge_target_hint="alex-example", suggested_classification="person")
    ep = ti._episode(memory, "ep_2026-10-01_001", f"user: {line}")
    ti._commit(memory)
    assert bool(_touched(memory, [ep["id"]])) is read


def test_who_is_it_is_read_only_over_a_line_that_shows_the_name(memory):  # noqa: F811
    """A long turn is shown cut: with the name past the cut, no words of what is shown could be taken."""
    _gadget(memory)
    late = ti._episode(memory, "ep_2026-10-01_001", "user: " + "I tidied the shed. " * 30 + "Example Gadget is there.")
    early = ti._episode(memory, "ep_2026-10-02_001", "user: Example Gadget is there. " + "I tidied the shed. " * 30)
    ti._commit(memory)
    assert [eid for _p, _f, rows in _touched(memory, [late["id"], early["id"]]) for _t, eid, _l in rows] == [early["id"]]


def test_two_of_one_name_cost_no_call(memory):  # noqa: F811
    ti._entity(memory, "alex-example", type="person", name="Alex", status="active")
    ti._item(memory, "inbox-001", kind="merge_suggestion", entity_id="alex", entity_name="Alex",
             merge_target_hint="alex-example", suggested_classification="person")
    ep = ti._episode(memory, "ep_2026-10-01_001", "user: Alex moved to the coast.")
    ti._commit(memory)
    assert not _touched(memory, [ep["id"]])


def test_the_line_that_answers_is_not_crowded_out_by_later_ones_that_cannot(memory):  # noqa: F811
    ti._tool_conflict(memory)
    ep = ti._episode(memory, "ep_2026-10-01_001", "\n\n".join(
        ["user: Tool A is an agent harness, I checked."] + [f"user: Tool A crashed again, time {n}." for n in range(9)]))
    ti._commit(memory)
    [(_p, _fm, rows)] = _touched(memory, [ep["id"]])
    assert [line for _t, _e, line in rows] == ["Tool A is an agent harness, I checked."]


def test_past_the_cap_a_question_waits_and_is_read_next_time_never_dropped(memory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(inbox_tend, "CONVERSATION_CAP", 2)
    for n in range(1, 4):
        ti._entity(memory, f"gadget-{n}", type="tool", name=f"Gadget {n}", status="active")
        ti._item(memory, f"inbox-00{n}", kind="clarification", entity_id=f"gadget-{n}", entity_name=f"Gadget {n}",
                 title=f"Who or what is Gadget {n}?", source_episode="ep_2026-09-01_001")
    ep = ti._episode(memory, "ep_2026-10-01_001", "user: I moved Gadget 1, Gadget 2 and Gadget 3 again.")["id"]
    ti._commit(memory)
    calls: list = []
    run_finish.owe_reads(memory, [ep], (run_finish.QUESTIONS,))
    fn = ti._fake({"answered": False}, calls)
    assert not _pass(memory, fn, [ep]).run_read and len(calls) == 2
    assert _pass(memory, fn, [ep]).run_read and len(calls) == 3
    assert "Gadget 3?" in calls[2]


def test_a_question_whose_call_failed_is_still_owed_and_only_that_one_is_read_again(memory):  # noqa: F811
    _gadget(memory)
    ti._entity(memory, "tin-drum", type="tool", name="Tin Drum", status="active")
    ti._item(memory, "inbox-002", kind="clarification", entity_id="tin-drum", entity_name="Tin Drum",
             title="Who or what is Tin Drum?", source_episode="ep_2026-09-01_001")
    ep = ti._episode(memory, "ep_2026-10-01_001", "user: I moved Example Gadget and Tin Drum again.")["id"]
    ti._commit(memory)
    calls: list = []
    answer = ti._fake({"answered": False}, calls)

    def fails(messages, **kw):
        if "Tin Drum?" in messages[0]["content"]:
            raise OSError("no answer")
        return answer(messages, **kw)

    run_finish.owe_reads(memory, [ep], (run_finish.QUESTIONS,))
    assert not _pass(memory, fails, [ep]).run_read and len(calls) == 1
    assert _pass(memory, answer, [ep]).run_read and len(calls) == 2 and "Tin Drum?" in calls[1]


def test_a_question_that_changed_is_read_again_over_the_same_words(memory):  # noqa: F811
    _gadget(memory)
    ep = ti._episode(memory, "ep_2026-10-01_001", "user: I moved Example Gadget again.")["id"]
    ti._commit(memory)
    calls: list = []
    fn = ti._fake({"answered": False}, calls)
    run_finish.owe_reads(memory, [ep], (run_finish.QUESTIONS,))
    _pass(memory, fn, [ep])
    _pass(memory, fn, [ep])
    assert len(calls) == 1
    item = memory / "inbox" / "inbox-001.md"
    doc = md.parse(item)
    md.write(item, {**doc.frontmatter, "why_asked": "it was moved twice"}, doc.body)
    _pass(memory, fn, [ep])
    assert len(calls) == 2


# --------------------------------------------------------------------------- the run itself, with the switch off


async def _nothing(*_a, **_k):
    return None


@pytest.fixture
def night(tmp_path, monkeypatch):
    """Five conversations in batches of two, each naming the one gadget there is a question about."""
    h.install(monkeypatch)
    ids = h.episode_ids(5)

    def extra(bank):
        (bank / "inbox").mkdir(exist_ok=True)
        ti._entity(bank, "example-gadget", type="tool", name="Example Gadget", status="active")
        ti._item(bank, "inbox-001", kind="clarification", entity_id="example-gadget", entity_name="Example Gadget",
                 title="Who or what is Example Gadget?", source_episode="ep_2026-08-01_001")
        for n, ep in enumerate(ids):
            doc = md.parse(bank / "episodes" / f"{ep}.md")
            md.write(bank / "episodes" / f"{ep}.md", {**doc.frontmatter, "source": "claude-code"}, f"user: I moved Example Gadget again, time {n}.")

    bank = h.seed_bank(tmp_path, ids, extra=extra)
    calls: list = []
    monkeypatch.setattr(inbox_tend, "default_llm_fn", lambda *_a, **_k: ti._fake({"answered": False}, calls))
    # Ruling 82's second look, by the main model over the whole record, is a step of its own with its own memory.
    monkeypatch.setattr(sleep_cycle, "_question_revisit_safely", _nothing)
    state = sleep_cycle.get_sleep_state()

    def go(name, **over):
        state.status, state.drain, state.drain_run, state.cancel_requested = "idle", None, False, False
        asyncio.run(sleep_cycle.run(h.settings(bank, sleep_max_episodes_per_cycle=2, **over), name,
                                    user_triggered=True, drain=True))
        return [c for c in calls if "Example Gadget?" in c]

    yield bank, go, ids
    state.status, state.drain, state.drain_run = "idle", None, False


def test_a_night_in_three_batches_reads_the_question_once_over_all_of_it(night):
    bank, go, ids = night
    [prompt] = go("sleep_once")
    assert all(f"time {n}" in prompt for n in range(5))
    assert not run_finish.reads(bank, run_finish.QUESTIONS), "nothing is owed"


def test_a_run_stopped_after_a_batch_owes_its_questions_to_the_next_run(night, monkeypatch):
    bank, go, ids = night
    real, n = sleep_cycle._run_batch, []

    async def stops(*a, **kw):
        out = await real(*a, **kw)
        n.append(1)
        if len(n) == 1:
            sleep_cycle.get_sleep_state().cancel_requested = True
        return out

    monkeypatch.setattr(sleep_cycle, "_run_batch", stops)
    assert go("sleep_cut") == [] and len(h.waiting(bank)) == 3
    assert len(run_finish.reads(bank, run_finish.QUESTIONS)) == 1
    prompts = go("sleep_next")
    said = " ".join(prompts)
    assert [said.count(f"time {k}.") for k in range(5)] == [1] * 5, "each line once, none left out"
    assert not run_finish.reads(bank, run_finish.QUESTIONS)
