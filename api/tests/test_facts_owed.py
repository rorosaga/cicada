"""G286: a conversation is never marked read while what was read from it is lost (`facts_owed`).

The rig is the drain tests' (a real git bank; only the model and the indexes are faked), with one stated fact a
conversation. Every failure is a real one at the seam it happens at, and each test ends the same way: every fact is on
its page exactly once, no conversation was read twice, and nothing is owed any more.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from api.services import claim_pipeline, claims, entity_extractor, entity_resolver, episode_forget, facts_owed
from api.services import git_service, inbox_generator, markdown_parser, sleep_cycle
from drain_harness import episode_ids, git, install, is_processed, seed_bank, settings, waiting


@pytest.fixture(autouse=True)
def _idle():
    def reset():
        s = sleep_cycle.get_sleep_state()
        s.status, s.drain, s.drain_run, s.cancel_requested, s.index_warning = "idle", None, False, False, None
    reset()
    yield
    reset()


@pytest.fixture
def bank(tmp_path, monkeypatch):
    ids = episode_ids(3)
    memory, rig = seed_bank(tmp_path, ids), install(monkeypatch)
    read, resolve = entity_extractor.extract, entity_resolver.resolve

    async def with_facts(*a, **kw):
        out = await read(*a, **kw)
        for r in out:
            r["relationships"] = [{"source": r["episode_id"], "target": f"Tool of {r['episode_id']}", "label": "uses",
                                   "confidence": 0.8, "source_episode": r["episode_id"]}]
        return out

    async def with_names(extracted, *a, **kw):
        return {**await resolve(extracted, *a, **kw),
                "name_to_id": {r["episode_id"]: f"e-{r['episode_id']}" for r in extracted}}

    monkeypatch.setattr(entity_extractor, "extract", with_facts)
    monkeypatch.setattr(entity_resolver, "resolve", with_names)
    return memory, ids, rig


def sleep(memory, name="c1", **kw):
    asyncio.run(sleep_cycle.run(settings(memory), name, **{"drain": True, **kw}))
    return sleep_cycle.get_sleep_state()


def facts(memory, ep_id) -> int:
    page = memory / "entities" / f"e-{ep_id}.md"
    return len([c for c in claims.parse_claims(markdown_parser.parse(page).body) if c.predicate == "uses"]) \
        if page.exists() else 0


def assert_settled(memory, ids, rig):
    assert [facts(memory, i) for i in ids] == [1] * len(ids)
    assert waiting(memory) == []
    assert sorted(i for batch in rig.extract_batches for i in batch) == ids   # each read once
    assert not facts_owed.path(memory).exists()
    assert facts_owed.sentence(memory) is None
    assert git(memory, "status", "--porcelain").strip() == ""


def breaks(monkeypatch, times, error=OSError("disk full")):
    """The claim step fails its first ``times`` calls."""
    real, left = claim_pipeline.run_claim_pipeline, [times]

    def step(*a, **kw):
        if left[0] > 0:
            left[0] -= 1
            raise error
        return real(*a, **kw)
    monkeypatch.setattr(claim_pipeline, "run_claim_pipeline", step)
    return left


@pytest.mark.parametrize("drain", [False, True])
def test_a_failed_fact_step_is_said_and_paid_by_the_next_run_once(bank, monkeypatch, drain):
    memory, ids, rig = bank
    left = breaks(monkeypatch, 10**6)
    state = sleep(memory, drain=drain)
    assert [facts(memory, i) for i in ids] == [0, 0, 0]
    assert "3 conversations could not be written" in state.index_warning
    assert "warning" in state.progress
    assert facts_owed.FILE in git(memory, "ls-files")   # the promise is in the memory's own history

    # A second night that fails too keeps it, still said.
    state = sleep(memory, "c2", drain=drain)
    assert facts_owed.load(memory)[0]["tries"] == 1 and "3 conversations" in state.index_warning

    left[0] = 0
    state = sleep(memory, "c3", drain=drain)      # nothing waits to be read, and it still arrives
    assert state.index_warning is None
    assert_settled(memory, ids, rig)
    assert "Cicada-Engine:" in git(memory, "log", "-1", "--grep=written late", "--format=%B")
    sleep(memory, "c4", drain=drain)
    assert_settled(memory, ids, rig)


def test_a_passing_failure_is_retried_in_the_same_run(bank, monkeypatch):
    memory, ids, rig = bank
    breaks(monkeypatch, 1)
    assert sleep(memory).index_warning is None
    assert_settled(memory, ids, rig)


def test_one_page_that_cannot_be_written_is_owed_alone(bank, monkeypatch):
    memory, ids, rig = bank
    real, bad = markdown_parser.write, [f"e-{ids[1]}.md"]

    def write(path, fm, body, *a, **kw):
        if path.name in bad and claims.parse_claims(body):
            raise OSError("disk")
        return real(path, fm, body, *a, **kw)
    monkeypatch.setattr(markdown_parser, "write", write)
    state = sleep(memory)
    assert [facts(memory, i) for i in ids] == [1, 0, 1]
    assert "1 conversation could not be written" in state.index_warning
    bad.clear()
    sleep(memory, "c2")
    assert_settled(memory, ids, rig)


def test_a_disk_that_cannot_keep_the_promise_stops_the_batch_before_it_writes(bank, monkeypatch):
    memory, ids, rig = bank

    def full(*_a, **_kw):
        raise OSError("disk full")
    with monkeypatch.context() as m:
        m.setattr(facts_owed, "_save", full)
        assert sleep(memory).error
    assert waiting(memory) == ids and rig.generate_calls == 0 and git(memory, "status", "--porcelain") == ""
    sleep(memory, "c2")
    assert [facts(memory, i) for i in ids] == [1, 1, 1] and waiting(memory) == []


def test_a_failed_commit_loses_nothing_and_the_next_run_commits_it(bank, monkeypatch):
    memory, ids, rig = bank

    async def refused(*_a, **_kw):
        raise git_service.GitError("index.lock")
    with monkeypatch.context() as m:
        m.setattr(git_service, "commit_changes", refused)
        assert sleep(memory).error
    assert facts_owed.load(memory)[0]["uncommitted"] is True
    sleep(memory, "c2")
    assert_settled(memory, ids, rig)


@pytest.mark.parametrize("wrote_first", [False, True])
def test_a_run_killed_in_the_fact_step_is_finished_by_the_next(bank, monkeypatch, wrote_first):
    memory, ids, rig = bank
    real = claim_pipeline.run_claim_pipeline

    def killed(*a, **kw):
        if wrote_first:
            real(*a, **kw)
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(claim_pipeline, "run_claim_pipeline", killed)
        with pytest.raises(BaseException):
            sleep(memory)
    assert waiting(memory) == ids
    sleep(memory, "c2")
    assert_settled(memory, ids, rig)


def test_a_question_that_could_not_be_written_is_asked_the_next_night(bank, monkeypatch):
    memory, ids, rig = bank
    real_pipeline, real_ask, asked = claim_pipeline.run_claim_pipeline, inbox_generator.write_claim_nudges, []
    nudge = {"id": f"e-{ids[0]}", "action": "conflict_nudge", "source_episode": ids[0]}
    monkeypatch.setattr(claim_pipeline, "run_claim_pipeline", lambda *a, **kw: {
        **real_pipeline(*a, **kw), "nudges": [] if kw.get("skip_written") else [nudge]})

    def ask(nudges, *a, **kw):
        if len(asked) < 2 and nudges:
            asked.append("failed")
            raise OSError("disk")
        asked.extend(nudges)
        return {"written": len(nudges), "merged": 0}
    monkeypatch.setattr(inbox_generator, "write_claim_nudges", ask)
    assert "could not be written" in sleep(memory).index_warning
    sleep(memory, "c2")
    assert asked == ["failed", "failed", nudge]
    assert_settled(memory, ids, rig)
    assert real_ask is not ask


def test_a_deleted_conversation_leaves_what_is_owed(bank, monkeypatch):
    memory, ids, _rig = bank
    breaks(monkeypatch, 10**6)
    sleep(memory)
    text = facts_owed.path(memory).read_text(encoding="utf-8")
    plan = episode_forget.plan(memory, [ids[0]])
    assert facts_owed.FILE in episode_forget.candidate_paths(memory, plan)
    kept, _ = episode_forget.transform(facts_owed.FILE, text, plan)
    assert ids[0] not in kept and ids[1] in kept
    gone, _ = episode_forget.transform(facts_owed.FILE, text, episode_forget.plan(memory, ids))
    assert gone == ""


def test_an_edited_conversation_is_left_unread_instead(bank, monkeypatch):
    memory, ids, _rig = bank
    owed = facts_owed.begin(memory, settings(memory), "b", [{"id": i, "revision": "r"} for i in ids],
                            [{"episode_id": i} for i in ids], {}, revised=[ids[2]])
    assert list(owed.record["episodes"]) == ids[:2] and [r["episode_id"] for r in owed.record["extracted"]] == ids[:2]
    assert json.loads(facts_owed.path(memory).read_text(encoding="utf-8"))["id"] == "b"
    assert is_processed(memory, ids[2]) is False


@pytest.mark.parametrize("fails", [False, True])
def test_an_older_fact_written_late_never_replaces_a_newer_one(bank, monkeypatch, fails):
    """Batch 1's fact is owed while batch 2 writes a newer value of the same thing: paid late, it ends as on a good night."""
    memory, ids, _rig = bank
    page, prices = f"e-{ids[0]}", dict(zip(ids, ("10 euros", "12 euros", "15 euros")))
    read = entity_extractor.extract

    async def priced(*a, **kw):
        out = await read(*a, **kw)
        for r in out:
            i = r["episode_id"]
            r["relationships"] = []
            r["values"] = [{"entity": "Alpha Plan", "attribute": "price", "value": prices[i], "source_episode": i,
                            "source_episode_timestamp": f"2026-09-0{ids.index(i) + 1}T10:00:00"}]
        return out

    async def one_page(extracted, *a, **kw):
        return {"changes": [{"id": page, "action": "update" if (memory / "entities" / f"{page}.md").exists() else "create",
                             "source_episode": r["episode_id"], "source_episodes": [r["episode_id"]],
                             "trigger": "sleep/extraction",
                             "entity": {"name": "Alpha Plan", "type": "tool", "confidence": 0.7}} for r in extracted],
                "relationships": [], "episode_cooccurrences": {}, "name_to_id": {"alpha plan": page}}
    monkeypatch.setattr(entity_extractor, "extract", priced)
    monkeypatch.setattr(entity_resolver, "resolve", one_page)
    real = claim_pipeline.run_claim_pipeline

    def step(rows, *a, **kw):
        if fails and any(r.get("episode_id") == ids[0] for r in rows) and sleep_cycle.get_sleep_state().cycle_id == "c1":
            raise OSError("disk")
        return real(rows, *a, **kw)
    monkeypatch.setattr(claim_pipeline, "run_claim_pipeline", step)
    asyncio.run(sleep_cycle.run(settings(memory, sleep_max_episodes_per_cycle=1), "c1", drain=True))
    assert bool(facts_owed.load(memory)) is fails
    sleep(memory, "c2")
    held = claims.parse_claims(markdown_parser.parse(memory / "entities" / f"{page}.md").body)
    assert sorted((c.object, c.valid_to is None) for c in held) == [
        ("10 euros", False), ("12 euros", False), ("15 euros", True)]


def test_an_edited_conversation_whose_facts_failed_is_read_again_where_it_changed(bank, monkeypatch):
    memory, ids, rig = bank
    sleep(memory)
    path = memory / "episodes" / f"{ids[0]}.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, {**parsed.frontmatter, "processed": False}, parsed.body + "\n\nAnd a new line about Tool Z.")
    git(memory, "commit", "-qam", "edit")
    breaks(monkeypatch, 1)
    sleep(memory, "c2")
    assert rig.extract_batches == [ids, [ids[0]], [ids[0]]]   # its second try, in the same run
    assert_settled(memory, ids, type("R", (), {"extract_batches": [ids]}))
