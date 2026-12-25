"""Sleep tends the inbox (ruling 29, owner 2026-10-17).

"a single consolidation also should take care of cleaning up the inbox … as conversations come through, questions get
answered. There are also many things that maybe can be assumed."

Synthetic banks only (tool-a, tool-b, bob-example, alice-example, example-film, <owner>); the engine is a fake; git is
real; nothing reaches a network or a paid API."""
from __future__ import annotations

import asyncio
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from api.tests import _clock
from api.services import (
    bank_index,
    consumption_stats,
    git_service,
    inbox_actor,
    inbox_tend,
    markdown_parser,
    predicates,
    run_finish,
    sleep_cycle,
    web_settle,
)
from api.services.claims import Claim, Evidence, parse_claims, write_claims

pytestmark = pytest.mark.usefixtures("pinned_clock")

TODAY = _clock.PINNED_DAY.isoformat()


def run(coro):
    return asyncio.run(coro)


def _git(memory: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(memory), *args], check=True, capture_output=True, text=True).stdout


def _commit(memory: Path, msg: str = "seed") -> None:
    _git(memory, "add", "-A")
    _git(memory, "commit", "-qm", msg)
    bank_index.invalidate()


class _Settings:
    def __init__(self, memory_path: Path):
        self.memory_path = memory_path
        self.inbox_defer_days = 30
        self.litellm_model = "test-model"
        self.inbox_stale_after_days = 90
        self.llm_mode = "byok"


def _entity(memory: Path, eid: str, *, body: str | None = None, **fm) -> None:
    base = {"name": eid.replace("-", " ").title(), "type": "concept", "status": "decaying", "confidence": 0.35,
            "created": "2026-01-01", "last_referenced": "2026-05-01", "source_episodes": [], "tags": [],
            "related": [], "version": 1}
    base.update(fm)
    markdown_parser.write(memory / "entities" / f"{eid}.md", base, body or f"## Summary\n{base['name']} line.\n")


def _item(memory: Path, item_id: str, body: str = "Context.", **fm) -> Path:
    # Ruling 105: a fading check or a "what is X?" waits 30 days from its creation before a quiet rule may close it.
    fresh = fm.get("kind") in ("decay", "clarification")
    base = {"status": "pending", "priority": 0.5, "created_date": TODAY if fresh else "2026-09-01"}
    base.update(fm)
    path = memory / "inbox" / f"{item_id}.md"
    markdown_parser.write(path, base, body)
    return path


def _episode(memory: Path, eid: str, body: str, **fm) -> dict:
    meta = {"id": eid, "timestamp": f"{eid[3:13]}T09:00:00+00:00", "processed": True, "title": "chat"}
    meta.update(fm)
    markdown_parser.write(memory / "episodes" / f"{eid}.md", meta, body)
    return {"id": eid, "content": markdown_parser.parse(memory / "episodes" / f"{eid}.md").body}


@pytest.fixture
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(inbox_tend, "_RECORD_READ", {})
    m = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (m / sub).mkdir(parents=True)
    predicates.install_predicate_map(m)
    _git(m, "init", "-q")
    _git(m, "config", "user.email", "t@example.com")
    _git(m, "config", "user.name", "t")
    _entity(m, "owner-example", type="person", owner=True, name="Owner Example", status="active")
    _commit(m)
    return m


def _decide(memory: Path, item_id: str):
    path = memory / "inbox" / f"{item_id}.md"
    return inbox_tend.policy(memory, path, markdown_parser.parse(path).frontmatter)


def _settle(memory: Path, d) -> bool:
    d.fingerprint = (memory / "inbox" / f"{d.item_id}.md").read_bytes()
    return run(inbox_tend.apply(memory, _Settings(memory), d))


def _head_message(memory: Path) -> str:
    """The newest settle's commit message (a tend refreshes `_state.md` in its own commit after)."""
    return _git(memory, "log", "-1", "--fixed-strings", "--grep=Inbox settled by Sleep", "--format=%B")


# --------------------------------------------------------------------------- the policy table


def test_merge_same_spelling_settles_and_a_person_never_does(memory):
    _entity(memory, "tool-a", type="tool", name="Tool A", aliases=["ToolA"])
    _entity(memory, "tool-a-2", type="tool", name="tool-A")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-a-2", entity_name="tool-A",
          merge_target_hint="tool-a", suggested_classification="tool — could refer to the same entity as Tool A")
    _entity(memory, "bob-example", type="person", name="Bob Example")
    _entity(memory, "bob-example-2", type="person", name="Bob example")
    _item(memory, "inbox-002", kind="merge_suggestion", entity_id="bob-example-2", entity_name="Bob example",
          merge_target_hint="bob-example", suggested_classification="person — could refer to Bob Example")
    _entity(memory, "tool-b", type="tool", name="Tool B")
    _entity(memory, "tool-bee", type="tool", name="Tool Bee")
    _item(memory, "inbox-003", kind="merge_suggestion", entity_id="tool-bee", entity_name="Tool Bee",
          merge_target_hint="tool-b", suggested_classification="tool")
    _entity(memory, "tool-c", type="tool", name="Tool C")
    _entity(memory, "tool-c-place", type="location", name="Tool C")
    _item(memory, "inbox-004", kind="merge_suggestion", entity_id="tool-c-place", entity_name="Tool C",
          merge_target_hint="tool-c", suggested_classification="location")

    d, _ = _decide(memory, "inbox-001")
    assert d.rule == "same_spelling" and d.request == {"action": "merge", "merge_target": "tool-a"}
    assert _decide(memory, "inbox-002") == (None, "person")      # who someone is: only their own words
    assert _decide(memory, "inbox-003") == (None, "needs_judge")
    # Not the same kind of thing: read by the judge (G21, 2026-12-06), whose "same" never joins across types.
    assert _decide(memory, "inbox-004") == (None, "needs_judge")


def test_normalization_spelling_only(memory):
    _entity(memory, "tool-a", type="tool")
    _item(memory, "inbox-001", kind="normalization", entity_id="tool-a", raw_predicate="Built With",
          canonical_predicate="built-with", claim_id="clm_x")
    _item(memory, "inbox-002", kind="normalization", entity_id="tool-a", raw_predicate="powered by",
          canonical_predicate="uses", claim_id="clm_y")
    assert _decide(memory, "inbox-001")[0].rule == "spelling_fold"
    assert _decide(memory, "inbox-002") == (None, "needs_judge")   # a meaning, not a spelling: only the judge


def test_a_fold_cicada_ships_settles_by_rule_and_a_learned_one_still_asks(memory):
    """Owner decision A (2026-10-22): a fold from Cicada's own shipped seed (``synonyms``) is curated, like an
    ending — settled by Sleep, undoable; only a fold the bank learned asks. benchmarks/newuser: a stranger's first
    inbox was three "Confirm a predicate fold" questions about the seed's own synonyms."""
    _entity(memory, "tool-a", type="tool")
    _item(memory, "inbox-001", kind="normalization", entity_id="tool-a", raw_predicate="built with",
          canonical_predicate="uses", claim_id="clm_x")
    _item(memory, "inbox-002", kind="normalization", entity_id="tool-a", raw_predicate="Collaborates With",
          canonical_predicate="works-with", claim_id="clm_y")
    _item(memory, "inbox-003", kind="normalization", entity_id="tool-a", raw_predicate="leans on",
          canonical_predicate="uses", claim_id="clm_z")      # a bank-learned fold: not in the shipped seed
    _item(memory, "inbox-004", kind="normalization", entity_id="tool-a", raw_predicate="built with",
          canonical_predicate="depends-on", claim_id="clm_w")   # the seed folds it elsewhere: not this fold
    for item in ("inbox-001", "inbox-002"):
        d, _ = _decide(memory, item)
        assert (d.rule, d.request) == ("seed_fold", {"action": "resolve", "option_key": "0"})
    assert _decide(memory, "inbox-003") == (None, "needs_judge")
    assert _decide(memory, "inbox-004") == (None, "needs_judge")
    assert "seed_fold" in inbox_tend.ENGINE_FREE and "seed_fold" in inbox_tend.RULES


def test_a_fading_check_is_archived_by_kind_or_waits_for_the_person(memory):
    """Ruling 105: a concept, tool, company or media page that fades is archived by Sleep (the one-off rule when only
    one conversation and nothing of the person's rests on it); a person's page waits for the person, closing after 30
    days with the page as it is; a page the person kept is never archived by a rule."""
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    _entity(memory, "bob-example", type="person", source_episodes=["ep_2026-05-01_001"])
    _entity(memory, "two-talks", type="concept", source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    kept = write_claims("## Summary\nKept.\n", [Claim(
        id="clm_u", text="x", subject="said-once", predicate="description", object="a thing", observer="owner-example",
        source_trust="user_stated", origin="clarification", valid_from="2026-05-01", recorded_at="2026-05-01")])
    _entity(memory, "said-once", type="concept", source_episodes=["ep_2026-05-01_001"], body=kept)
    _entity(memory, "kept-tool", type="tool", source_episodes=["ep_2026-05-01_001"], kept_on=["2026-08-01"])
    for n, eid in enumerate(("example-gadget", "bob-example", "two-talks", "said-once", "kept-tool"), start=1):
        _item(memory, f"inbox-00{n}", kind="decay", entity_id=eid, entity_name=eid)
    assert (_decide(memory, "inbox-001")[0].rule, _decide(memory, "inbox-001")[0].request) == ("one_off", {"action": "archive"})
    assert _decide(memory, "inbox-002") == (None, "needs_person")       # a person: theirs for 30 days
    assert _decide(memory, "inbox-003")[0].rule == "fading_archived"    # two conversations: archived all the same
    assert _decide(memory, "inbox-004")[0].rule == "fading_archived"    # the person's words on it: archived, undoable
    assert _decide(memory, "inbox-005") == (None, "needs_person")       # the person's keep wins


def _conflict_page(memory: Path, *, older_human: bool = False, same_day: bool = False) -> None:
    older = Claim(id="clm_old", text="Tool A runs on alpha-os", subject="tool-a", predicate="takes-place-in",
                  object="alpha-os", valid_from="2026-05-01", recorded_at="2026-05-01",
                  evidence=[Evidence(episode="ep_2026-05-01_001", kind="user")])
    if older_human:
        older.source_trust, older.origin = "user_stated", "clarification"
    newer = Claim(id="clm_new", text="Tool A runs on beta-os", subject="tool-a", predicate="takes-place-in",
                  object="beta-os", valid_from="2026-05-01", recorded_at="2026-05-01",
                  evidence=[Evidence(episode="ep_2026-05-01_002" if same_day else "ep_2026-08-03_001", kind="user")])
    _entity(memory, "tool-a", type="tool", status="active", body=write_claims("## Summary\nA tool.\n", [older, newer]))
    _item(memory, "inbox-001", kind="conflict", entity_id="tool-a", entity_name="Tool A", predicate="takes-place-in",
          question="What does Tool A run on?",
          options=[{"key": "a", "label": "alpha-os", "claim_id": "clm_old"},
                   {"key": "b", "label": "beta-os", "claim_id": "clm_new"},
                   {"key": "both", "label": "Both"}])


def test_conflict_newest_dated_statement(memory):
    _conflict_page(memory)
    d, _ = _decide(memory, "inbox-001")
    assert d.rule == "newest_evidence" and d.request["option_key"] == "b"


def test_conflict_same_day_or_over_a_human_stays(memory):
    _conflict_page(memory, same_day=True)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")
    _conflict_page(memory, older_human=True)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")   # never by rule; the judge may only keep theirs


def test_gone_undone_deferred_and_edits(memory):
    _item(memory, "inbox-001", kind="conflict", entity_id="merged-away", entity_name="Merged Away")
    _entity(memory, "tool-a", type="tool")
    _item(memory, "inbox-002", kind="decay", entity_id="tool-a", sleep_settle="undone")
    later = (date.today() + timedelta(days=5)).isoformat()
    _item(memory, "inbox-003", kind="decay", entity_id="tool-a", remind_after=later)
    _item(memory, "inbox-004", kind="page_edit", entity_id="tool-a")
    _item(memory, "inbox-005", kind="clarification", entity_id="tool-a", entity_name="Tool A")
    assert _decide(memory, "inbox-001")[0].rule == "subject_gone"
    assert _decide(memory, "inbox-002") == (None, "undone")
    assert _decide(memory, "inbox-003") == (None, "deferred")
    assert _decide(memory, "inbox-004") == (None, "person_only")
    assert _decide(memory, "inbox-005") == (None, "needs_person")


# --------------------------------------------------------------------------- the one writer, and its undo


def test_decay_settle_is_sleeps_commit_and_undo_takes_it_back(memory):
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    _item(memory, "inbox-001", kind="decay", entity_id="example-gadget", entity_name="Example Gadget")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert _settle(memory, d)
    page = markdown_parser.parse(memory / "entities" / "example-gadget.md").frontmatter
    assert page["status"] == "archived"
    assert not (memory / "inbox" / "inbox-001.md").exists()
    message = _head_message(memory)
    assert message.startswith(f"Inbox settled by Sleep (decay) {TODAY}")
    assert "trigger: inbox/decay/settled:archive" in message and "resolved:" not in message
    assert "Cicada-Author: cicada" in message and "Cicada-Author: user" not in message
    assert "inbox/settled/inbox-001.md: created" in message
    assert not _git(memory, "status", "--porcelain").strip()   # the record rode in the same commit
    # G147's reader of the person's decay answers never sees Sleep's.
    assert run(git_service.decay_verdicts(memory, since=date.today() - timedelta(days=1))) == {}
    rows = web_settle.list_settled(memory)
    assert [(r["group"], r["rule"], r["entity_id"]) for r in rows] == [("sleep", "one_off", "example-gadget")]
    assert rows[0]["reason"] == inbox_tend.RULES["one_off"]

    restored, paths, lines, rec = inbox_tend.undo(memory, "inbox-001")
    web_settle.commit_sync(memory, web_settle.commit_message("Sleep's settle undone", lines, authors=["user"]), paths)
    assert restored == "inbox-001"
    assert markdown_parser.parse(memory / "entities" / "example-gadget.md").frontmatter["status"] == "decaying"
    back = markdown_parser.parse(memory / "inbox" / "inbox-001.md").frontmatter
    assert back["sleep_settle"] == "undone" and back["kind"] == "decay"
    assert _decide(memory, "inbox-001") == (None, "undone")     # never settled by Sleep again
    assert web_settle.list_settled(memory) == []
    assert not _git(memory, "status", "--porcelain").strip()
    assert rec["rule"] == "one_off"


def test_undo_keeps_a_later_edit_elsewhere_and_refuses_an_overlapping_one(memory):
    body = "## Summary\nTool A line.\n\n## Notes\nfirst\nsecond\nthird\nfourth\nfifth\nsixth\n"
    _entity(memory, "tool-a", type="tool", name="Tool A", body=body, status="active")
    _entity(memory, "tool-a-2", type="tool", name="tool a")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-a-2", entity_name="tool a",
          merge_target_hint="tool-a", suggested_classification="tool")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert _settle(memory, d)
    target = memory / "entities" / "tool-a.md"
    assert "Resolved ambiguous mention" in target.read_text()
    # A later, unrelated edit near the top of the page survives the undo.
    target.write_text(target.read_text().replace("first\n", "first, edited later\n"))
    _commit(memory, "a later edit")
    _restored, paths, lines, _rec = inbox_tend.undo(memory, "inbox-001")
    text = target.read_text()
    assert "Resolved ambiguous mention" not in text and "first, edited later" in text
    web_settle.commit_sync(memory, web_settle.commit_message("Sleep's settle undone", lines, authors=["user"]), paths)

    # Settle again (a fresh question), then edit the very lines the settle wrote: the undo refuses, writing nothing.
    _item(memory, "inbox-002", kind="merge_suggestion", entity_id="tool-a-2", entity_name="tool a",
          merge_target_hint="tool-a", suggested_classification="tool")
    _commit(memory)
    d, _ = _decide(memory, "inbox-002")
    assert _settle(memory, d)
    target.write_text(target.read_text().replace("_Resolved ambiguous mention", "_Changed by hand: mention"))
    _commit(memory, "overlapping edit")
    before = target.read_bytes()
    with pytest.raises(inbox_tend.NotUndoable):
        inbox_tend.undo(memory, "inbox-002")
    assert target.read_bytes() == before
    assert (memory / "inbox" / "settled" / "inbox-002.md").exists()


def test_conflict_settle_closes_through_the_persons_writer_as_sleep(memory):
    _conflict_page(memory)
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert _settle(memory, d)
    claims = {c.id: c for c in parse_claims((memory / "entities" / "tool-a.md").read_text())}
    assert claims["clm_old"].valid_to == TODAY and claims["clm_new"].valid_to is None
    text = (memory / "entities" / "tool-a.md").read_text()
    assert "confirmed by Sleep" in text and "confirmed by user" not in text
    assert "inbox/conflict/settled:pick:b" in _head_message(memory)


def test_retire_a_dead_question(memory):
    _item(memory, "inbox-001", kind="conflict", entity_id="merged-away", entity_name="Merged Away")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert _settle(memory, d)
    assert not (memory / "inbox" / "inbox-001.md").exists()
    assert (memory / "inbox" / "settled" / "inbox-001.md").exists()
    assert _head_message(memory).startswith("Inbox settled by Sleep (conflict)")
    assert not _git(memory, "status", "--porcelain").strip()
    restored, _paths, _lines, _rec = inbox_tend.undo(memory, "inbox-001")
    assert (memory / "inbox" / f"{restored}.md").exists()


def test_a_changed_question_is_left_alone(memory):
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    path = _item(memory, "inbox-001", kind="decay", entity_id="example-gadget")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    d.fingerprint = path.read_bytes()
    path.write_text(path.read_text() + "\nedited\n")
    assert not run(inbox_tend.apply(memory, _Settings(memory), d))
    assert path.exists() and not (memory / "inbox" / "settled" / "inbox-001.md").exists()


def test_the_ledger_keeps_sleep_apart_from_the_persons_verdict(memory, monkeypatch):
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    _item(memory, "inbox-001", kind="decay", entity_id="example-gadget")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert _settle(memory, d)
    _restored, _p, _l, rec = inbox_tend.undo(memory, "inbox-001")
    inbox_tend.record_undo(memory, "inbox-001", rec)
    today = datetime.now().astimezone().date()  # the person's own day, like the routes
    data = run(consumption_stats.feedback(memory, range_="all", today=today))
    assert data["resolutions"] == 0                     # neither row is the person's verdict on the extractor
    assert data["sleep_settles"]["settled"] == 1 and data["sleep_settles"]["undone"] == 1
    assert data["sleep_settles"]["by_rule"]["one_off"] == {"settled": 1, "undone": 1}


def test_actor_unset_leaves_the_persons_answer_unchanged():
    assert inbox_actor.trigger("inbox/decay/resolved:archive") == "inbox/decay/resolved:archive"
    assert inbox_actor.claim_author() == "user" and inbox_actor.ledger_refs() == {}


# --------------------------------------------------------------------------- move 1: answered in conversation


#: The second look's replies for a line that does answer: who or what something is, and a picked option or a name.
IS_IT = {"says": "what_it_is", "same": True, "new": True}
STATES = {"of": "the subject", "same": True, "states": True}


def _fake(reply: dict, calls: list | None = None, model: str = "fake-model"):
    def fn(messages, **_kw):
        if calls is not None:
            calls.append(messages[0]["content"])
        import json

        return {"choices": [{"message": {"content": json.dumps(reply)}}], "model": model}
    return fn


def _tool_conflict(memory: Path) -> None:
    claims = [Claim(id="clm_h", text="Tool A is an agent harness", subject="tool-a", predicate="description",
                    object="agent harness", valid_from="2026-05-01", recorded_at="2026-05-01",
                    evidence=[Evidence(episode="ep_2026-05-01_001", kind="user")]),
              Claim(id="clm_g", text="Tool A is an AI agent", subject="tool-a", predicate="description",
                    object="AI agent", valid_from="2026-05-01", recorded_at="2026-05-01",
                    evidence=[Evidence(episode="ep_2026-05-01_001", kind="user")])]
    _entity(memory, "tool-a", type="tool", name="Tool A", status="active",
            body=write_claims("## Summary\nA tool.\n", claims))
    _item(memory, "inbox-001", kind="conflict", entity_id="tool-a", entity_name="Tool A", predicate="description",
          question="Is Tool A an agent harness or an AI agent?", source_episode="ep_2026-05-01_001",
          options=[{"key": "a", "label": "agent harness", "claim_id": "clm_h"},
                   {"key": "b", "label": "AI agent", "claim_id": "clm_g"}])


def test_the_persons_own_words_answer_a_question(memory):
    _tool_conflict(memory)
    ep = _episode(memory, "ep_2026-10-01_001",
                  "user: For the record, Tool A is an agent harness, not an agent itself.\n\n"
                  "assistant: Noted.")
    _commit(memory)
    calls: list = []
    fn = _fake({"answered": True, "option": "a", "quote": "Tool A is an agent harness, not an agent itself", **STATES}, calls)
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=False, llm_fn=fn))
    assert report.settled == 1 and report.read == 1
    assert "Noted." not in calls[0]          # only the person's turns reach the prompt
    claims = {c.id: c for c in parse_claims((memory / "entities" / "tool-a.md").read_text())}
    assert claims["clm_g"].valid_to == "2026-10-01"     # closed the day the person said it, never the day read
    spans = [e for e in claims["clm_h"].evidence if e.episode == "ep_2026-10-01_001"]
    assert spans and spans[0].kind == "user" and spans[0].is_span()
    message = _head_message(memory)
    assert "Cicada-Author: fake-model" in message and "settled:pick:a" in message
    row = web_settle.list_settled(memory)[0]
    assert row["rule"] == "said_in_conversation" and row["episode"] == "ep_2026-10-01_001"
    assert row["quote"] == "Tool A is an agent harness, not an agent itself"
    rec = markdown_parser.parse(memory / "inbox" / "settled" / "inbox-001.md").frontmatter["settled"]
    assert "quote" not in rec and rec["evidence"]["episode"] == "ep_2026-10-01_001"   # a span, never a copy


def test_words_not_the_persons_never_settle(memory):
    _tool_conflict(memory)
    ep = _episode(memory, "ep_2026-10-01_001",
                  "user: What is Tool A again? Is it an agent harness?\n\n"
                  "assistant: Tool A is an agent harness, according to its docs.")
    _commit(memory)
    fn = _fake({"answered": True, "option": "a", "quote": "Tool A is an agent harness, according to its docs"})
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=False, llm_fn=fn))
    assert report.settled == 0
    assert (memory / "inbox" / "inbox-001.md").exists()
    assert report.by_kind["conflict"] == {"conversation:quote_not_found": 1}


def test_the_conversation_that_raised_a_question_never_answers_it(memory):
    _tool_conflict(memory)
    ep = _episode(memory, "ep_2026-05-01_001", "user: Tool A is an agent harness, I think, or an AI agent.")
    _commit(memory)
    calls: list = []
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=False,
                                 llm_fn=_fake({"answered": True, "option": "a", "quote": "x"}, calls)))
    assert calls == [] and report.read == 0


def test_a_merge_of_two_people_needs_the_persons_words(memory):
    _entity(memory, "bob-example", type="person", name="Bob Example", status="active")
    _entity(memory, "robert-example", type="person", name="Robert Example", status="active")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="robert-example", entity_name="Robert Example",
          merge_target_hint="bob-example", suggested_classification="person")
    ep = _episode(memory, "ep_2026-10-02_001", "user: Robert Example is Bob, same guy, we call him Bob Example.")
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "person")
    fn = _fake({"answered": True, "option": "merge", "quote": "Robert Example is Bob, same guy", **STATES})
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=True, llm_fn=fn))
    assert report.settled == 1
    assert "Resolved ambiguous mention" in (memory / "entities" / "bob-example.md").read_text()


# --------------------------------------------------------------------------- the judge, the tidy, Sleep's hook


def test_the_judge_merges_only_what_it_is_sure_of(memory):
    _entity(memory, "tool-b", type="tool", name="Tool B")
    _entity(memory, "tool-bee", type="tool", name="Tool Bee")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-bee", entity_name="Tool Bee",
          merge_target_hint="tool-b", suggested_classification="tool")
    _entity(memory, "tool-c", type="tool", name="Tool C")
    _entity(memory, "tool-cee", type="tool", name="Tool Cee")
    _item(memory, "inbox-002", kind="merge_suggestion", entity_id="tool-cee", entity_name="Tool Cee",
          merge_target_hint="tool-c", suggested_classification="tool")
    _commit(memory)
    replies = iter([{"verdict": "different", "confidence": 0.95}, {"verdict": "same", "confidence": 0.6}])

    def fn(messages, **_kw):
        import json

        return {"choices": [{"message": {"content": json.dumps(next(replies))}}], "model": "fake-judge"}

    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[], run_policy=True, llm_fn=fn))
    assert report.judged == 2 and report.settled == 1
    assert (memory / "inbox" / "inbox-002.md").exists()                  # unsure stays for the person
    rejected = (memory / "_merge_rejected.yaml").read_text()
    assert "tool-b" in rejected and "tool-bee" in rejected               # "different" keeps them apart


def _judge(memory: Path, item_id: str, *replies: dict, calls: list | None = None):
    path = memory / "inbox" / f"{item_id}.md"
    parsed = markdown_parser.parse(path)
    left = iter(replies)

    def fn(messages, **_kw):
        import json

        if calls is not None:
            calls.append(messages[0]["content"])
        return {"choices": [{"message": {"content": json.dumps(next(left))}}], "model": "fake-judge"}

    return run(inbox_tend.judge_merge(memory, path, dict(parsed.frontmatter), parsed.body, fn))


def _hold(memory: Path, name: str, type_: str, text: str) -> None:
    from api.services import pending_store

    pending_store.upsert(memory, pending_store.PendingEntity(
        name=name, type=type_, description=text, source_episode="ep_2026-10-02_001", confidence=0.4, tags=[],
        aliases=[], summary=text, key_facts=[text], history_entries=[]))


def _held_feature(memory: Path) -> None:
    """A name held with no page ("Tool B exporter", a feature of Tool B) asked about against Tool B's page."""
    _entity(memory, "tool-b", type="tool", name="Tool B")
    _hold(memory, "Tool B exporter", "tool", "The export screen of Tool B.")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-b-exporter", entity_name="Tool B exporter",
          merge_target_hint="tool-b", suggested_classification="tool: could refer to the same entity as Tool B",
          source_episode="ep_2026-10-02_001", held_mention=True)
    _commit(memory)


PART = {"verdict": "related", "relation": "part_of", "confidence": 0.7, "reason": "B is a screen of A."}


def test_a_held_part_read_twice_as_two_things_is_retired_never_kept_apart(memory):
    """G21 (2026-12-06): told only "a part is different", the judge read a feature beside its product as unsure and the
    question stayed open for good. Two reads that say two things retire it; the held name keeps its lines and may land."""
    from api.services import pending_store

    _held_feature(memory)
    calls: list = []
    d, why = _judge(memory, "inbox-001", PART, {"verdict": "different", "confidence": 0.8}, calls=calls)
    assert "part_of" in calls[0] and "version_of" in calls[0]     # Stage 2's vocabulary, one source
    assert calls[0].index("ENTRY A:\nname: Tool B") < calls[0].index("ENTRY B:")   # A the page, B the asked name
    assert calls[1].startswith("You are the sceptical reader") and calls[1].endswith(calls[0])
    assert why == "" and d.rule == "judged_two" and d.request is None and d.answer == "Not the same as Tool B"
    lines_before = (memory / pending_store.PENDING_STORE_FILE).read_text()
    assert _settle(memory, d)
    assert not (memory / "inbox" / "inbox-001.md").exists()
    assert (memory / pending_store.PENDING_STORE_FILE).read_text() == lines_before   # held, never marked apart
    assert not pending_store.apart_of(memory, "Tool B exporter")
    assert not (memory / "_merge_rejected.yaml").exists()
    rows = web_settle.list_settled(memory)
    assert [(r["rule"], r["reason"]) for r in rows] == [("judged_two", "B is a screen of A.")]
    assert not _git(memory, "status", "--porcelain").strip()
    restored, paths, lines, _rec = inbox_tend.undo(memory, "inbox-001")
    web_settle.commit_sync(memory, web_settle.commit_message("Sleep's settle undone", lines, authors=["user"]), paths)
    assert restored == "inbox-001" and (memory / "inbox" / "inbox-001.md").exists()
    assert _decide(memory, "inbox-001") == (None, "undone")


@pytest.mark.parametrize("replies, why", [
    ((PART, {"verdict": "same", "confidence": 0.7}), "reads_disagree"),        # the sceptic found one thing
    ((PART, {"verdict": "unsure", "confidence": 0.9}), "reads_disagree"),
    ((PART, {"verdict": "related", "relation": "part_of", "confidence": 0.5}), "reads_disagree"),
    (({"verdict": "related", "relation": "has_part", "confidence": 0.95},), "unsure"),   # "Tool B" a part of "Tool B exporter"
    (({**PART, "confidence": 0.5},), "unsure"),                                # under the bar: no second read
    (({"verdict": "unsure", "confidence": 0.95},), "unsure"),
    (({"verdict": "same", "confidence": 0.8},), "unsure"),
])
def test_a_held_name_stays_open_unless_both_reads_say_two_things(memory, replies, why):
    _held_feature(memory)
    assert _judge(memory, "inbox-001", *replies) == (None, why)


def test_a_held_name_never_joins_a_faded_page(memory):
    _held_feature(memory)
    page = memory / "entities" / "tool-b.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, {**parsed.frontmatter, "status": "archived"}, parsed.body)
    _commit(memory)
    assert _judge(memory, "inbox-001", {"verdict": "same", "confidence": 0.99}) == (None, "unsure")


def test_two_related_pages_are_kept_apart_on_one_sure_read(memory):
    _entity(memory, "tool-b", type="tool", name="Tool B")
    _entity(memory, "tool-b-2", type="tool", name="Tool B 2")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-b-2", entity_name="Tool B 2",
          merge_target_hint="tool-b", suggested_classification="tool")
    _commit(memory)
    # Two pages kept apart is a write: the full bar and no second read.
    assert _judge(memory, "inbox-001", {"verdict": "related", "relation": "version_of", "confidence": 0.85}) == (None, "unsure")
    d, _ = _judge(memory, "inbox-001", {"verdict": "related", "relation": "version_of", "confidence": 0.92})
    assert d.rule == "judged_related" and d.request == {"action": "reject", "merge_target": "tool-b"}
    assert _settle(memory, d)
    assert "tool-b-2" in (memory / "_merge_rejected.yaml").read_text()


def test_two_types_are_judged_but_never_joined(memory):
    """42 of the owner's open questions paired a project name with a concept page and were never read (`judgement`)."""
    _entity(memory, "example-brief", type="concept", name="Example brief")
    _hold(memory, "Example brief PDF", "project", "The brief, sent as a PDF on request.")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="example-brief-pdf", entity_name="Example brief PDF",
          merge_target_hint="example-brief", suggested_classification="project: could refer to Example brief",
          held_mention=True)
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")
    assert _judge(memory, "inbox-001", {"verdict": "same", "confidence": 0.99}) == (None, "unsure")
    d, _ = _judge(memory, "inbox-001", {"verdict": "related", "relation": "part_of", "confidence": 0.95}, PART)
    assert d.rule == "judged_two" and d.request is None


def test_tidy_dry_run_writes_nothing_and_says_only_counts(memory):
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    _item(memory, "inbox-001", kind="decay", entity_id="example-gadget", entity_name="Example Gadget")
    _item(memory, "inbox-002", kind="clarification", entity_id="alice-example", entity_name="Alice Example")
    _item(memory, "inbox-003", kind="conflict", entity_id="merged-away")
    _commit(memory)
    head = _git(memory, "rev-parse", "HEAD")
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True))
    assert out["dry_run"] is True and out["settled"] == 2 and out["asked"] == 1
    # The clarification's raising conversation is not on disk: "passing" cannot be measured, so it stays.
    assert out["by_kind"] == {"clarification": {"ask:unmeasured": 1}, "conflict": {"subject_gone": 1},
                              "decay": {"one_off": 1}}
    assert "Alice" not in str(out) and "Gadget" not in str(out)
    assert _git(memory, "rev-parse", "HEAD") == head and not _git(memory, "status", "--porcelain").strip()


def test_tidy_applies_under_admission_one_commit_each(memory):
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    _item(memory, "inbox-001", kind="decay", entity_id="example-gadget")
    _item(memory, "inbox-002", kind="conflict", entity_id="merged-away")
    _commit(memory)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False))
    assert out["settled"] == 2
    log = _git(memory, "log", "--format=%s")
    assert log.count("Inbox settled by Sleep") == 2
    assert not list((memory / "inbox").glob("inbox-*.md"))


def test_tidy_stops_when_sleep_holds_the_pages(memory, monkeypatch):
    _item(memory, "inbox-001", kind="conflict", entity_id="merged-away")
    _commit(memory)
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: True)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False))
    assert out["stopped"] == "sleep_running" and out["settled"] == 0
    assert (memory / "inbox" / "inbox-001.md").exists()


def test_sleeps_hook_counts_and_never_raises(memory, monkeypatch):
    _item(memory, "inbox-001", kind="conflict", entity_id="merged-away")
    _commit(memory)
    monkeypatch.setattr(inbox_tend, "default_llm_fn", lambda settings, **_kw: None)
    run(sleep_cycle._tend_inbox_safely(memory, _Settings(memory), [], run_policy=True, engine=None))
    assert sleep_cycle.get_sleep_state().inbox_settled == 1

    async def boom(*_a, **_k):
        raise RuntimeError("x")

    monkeypatch.setattr(inbox_tend, "tend", boom)
    run(sleep_cycle._tend_inbox_safely(memory, _Settings(memory), [], run_policy=True, engine=None))


def test_the_inbox_routes_list_and_undo_sleeps_settles(memory):
    from api.routers import inbox as inbox_router

    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    _item(memory, "inbox-001", kind="decay", entity_id="example-gadget")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert _settle(memory, d)
    rows = run(inbox_router.list_settled(settings=_Settings(memory)))
    assert [(r.group, r.rule) for r in rows] == [("sleep", "one_off")]
    out = run(inbox_router.undo_settled("inbox-001", settings=_Settings(memory)))
    assert out == {"status": "reopened", "id": "inbox-001"}
    assert "Sleep's settle undone" in _git(memory, "log", "--format=%s")
    assert markdown_parser.parse(memory / "entities" / "example-gadget.md").frontmatter["status"] == "decaying"


def test_the_questions_and_the_policy_run_once_per_drain(tmp_path, monkeypatch):
    import drain_harness

    drain_harness.install(monkeypatch)
    root = tmp_path / "drain"
    root.mkdir()
    bank = drain_harness.seed_bank(root, drain_harness.episode_ids(5))
    seen: list[tuple[list[int], bool]] = []

    async def recorder(memory_path, settings, *, episodes, run_policy, llm_fn=None, engine=None, batches=()):
        seen.append(([len(ids) for ids in batches], run_policy))
        return inbox_tend.Report(run_read=True)

    monkeypatch.setattr(inbox_tend, "tend", recorder)
    state = sleep_cycle.get_sleep_state()
    state.status, state.drain, state.drain_run, state.cancel_requested = "idle", None, False, False
    run(sleep_cycle.run(drain_harness.settings(bank, sleep_max_episodes_per_cycle=2), "sleep_tend_0",
                        user_triggered=True, drain=True))
    assert seen == [([2, 2, 1], True)]   # the open questions once, over every batch, and the small stuff with them
    assert not run_finish.reads(bank, run_finish.QUESTIONS)
    state.status, state.drain, state.drain_run = "idle", None, False


def test_a_clarification_answered_in_conversation_is_sleeps_reading_not_the_persons_inbox_answer(memory):
    from api.services.claim_reconciler import is_human

    _entity(memory, "example-gadget", type="tool", name="Example Gadget", status="active")
    _item(memory, "inbox-001", kind="clarification", entity_id="example-gadget", entity_name="Example Gadget",
          title="Who or what is Example Gadget?", source_episode="ep_2026-09-01_001")
    ep = _episode(memory, "ep_2026-10-03_001", "user: Example Gadget is the soldering station on my desk.")
    _commit(memory)
    fn = _fake({"answered": True, "answer": "a soldering station", **IS_IT,
                "quote": "Example Gadget is the soldering station on my desk"})
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=False, llm_fn=fn))
    assert report.settled == 1
    claim = [c for c in parse_claims((memory / "entities" / "example-gadget.md").read_text())
             if c.object == "a soldering station"][0]
    assert claim.authored_by == "fake-model" and claim.origin == "inbox-tend"
    assert not is_human(claim), "Sleep's reading stands where an extraction would, never as the person's inbox answer"
    assert claim.evidence and claim.evidence[0].kind == "user" and claim.evidence[0].is_span()


@pytest.mark.parametrize("has_page", [True, False])
def test_a_question_asked_on_purpose_is_still_settled_by_the_persons_own_words(memory, has_page):
    """G239 keeps it from a mention, a lookup and the in-passing rule; ruling 29's located words are the person's answer."""
    if has_page:
        _entity(memory, "example-gadget", type="tool", name="Example Gadget", status="active")
    _item(memory, "inbox-001", kind="clarification", entity_id="example-gadget", entity_name="Example Gadget",
          title="Who or what is Example Gadget?", source_episode="ep_2026-09-01_001",
          why_asked="the repair depends on it")
    ep = _episode(memory, "ep_2026-10-03_001", "user: Example Gadget is the soldering station on my desk.")
    _commit(memory)
    fn = _fake({"answered": True, "answer": "a soldering station", **IS_IT,
                "quote": "Example Gadget is the soldering station on my desk"})
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=False, llm_fn=fn))
    assert report.settled == 1
    assert not (memory / "inbox" / "inbox-001.md").exists()
    assert (memory / "inbox" / "settled" / "inbox-001.md").exists()


# --------------------------------------------------------------------------- review blockers (2026-10-17)


def _judge_fn(*replies, model: str = "fake-judge", before=None):
    """A fake engine answering ``replies`` in turn; ``before(prompt)`` runs first (a change landing mid-judge)."""
    import json

    queue = list(replies)

    def fn(messages, **_kw):
        if before is not None:
            before(messages[0]["content"])
        return {"choices": [{"message": {"content": json.dumps(queue.pop(0))}}], "model": model}
    return fn


def _big_claims(eid: str, n: int = 170) -> str:
    claims = [Claim(id=f"clm_{eid}_{i:03d}", text=f"{eid} note {i} " + "x" * 380, subject=eid, predicate="mentions",
                    object=f"thing-{i}", valid_from="2026-05-01", recorded_at="2026-05-01") for i in range(n)]
    return write_claims("## Summary\nA tool.\n", claims)


def test_a_judged_same_really_merges_the_two_pages_and_undo_brings_the_duplicate_back(memory):
    _entity(memory, "tool-b", type="tool", name="Tool B", status="active")
    _entity(memory, "tool-bee", type="tool", name="Tool Bee", status="active", body=_big_claims("tool-bee"))
    ledger = memory / "entities" / "tool-bee.claims.jsonl"
    assert ledger.exists(), "the fixture page spills its claims to a ledger"
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-bee", entity_name="Tool Bee",
          merge_target_hint="tool-b", suggested_classification="tool")
    _commit(memory)
    before = {p: (memory / p).read_bytes() for p in ("entities/tool-b.md", "entities/tool-bee.md",
                                                       "entities/tool-bee.claims.jsonl")}
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[], run_policy=True,
                                 llm_fn=_judge_fn({"verdict": "same", "confidence": 0.97, "reason": "one tool"})))
    assert report.settled == 1
    assert not (memory / "entities" / "tool-bee.md").exists() and not ledger.exists(), "the duplicate page is gone"
    merged = parse_claims(markdown_parser.parse(memory / "entities" / "tool-b.md").body)
    assert any(c.id.startswith("clm_tool-bee_") for c in merged), "its claims followed it"
    assert web_settle.list_settled(memory)[0]["reason"] == "one tool"
    assert not _git(memory, "status", "--porcelain").strip()

    _r, paths, lines, _rec = inbox_tend.undo(memory, "inbox-001")
    web_settle.commit_sync(memory, web_settle.commit_message("Sleep's settle undone", lines, authors=["user"]), paths)
    assert {p: (memory / p).read_bytes() for p in before} == before, "both pages and the ledger, byte for byte"
    assert not _git(memory, "status", "--porcelain").strip()


def test_a_page_that_changed_since_the_decision_is_never_settled_on_the_stale_read(memory):
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    path = _item(memory, "inbox-001", kind="decay", entity_id="example-gadget")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert d.rule == "one_off"
    page = memory / "entities" / "example-gadget.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, {**parsed.frontmatter,
                                 "source_episodes": ["ep_2026-05-01_001", "ep_2026-10-01_001"]}, parsed.body)
    _commit(memory, "a second conversation")
    d.fingerprint = path.read_bytes()
    assert not run(inbox_tend.apply(memory, _Settings(memory), d))
    assert markdown_parser.parse(page).frontmatter["status"] == "decaying"
    assert path.exists()


def test_the_tidy_settles_each_question_right_after_judging_it_and_never_on_a_page_edited_meanwhile(memory):
    _tool_pairs(memory, 1)
    _commit(memory)
    page = memory / "entities" / "tool-bee1.md"

    def person_edits(_prompt):   # the person's edit lands while the judge reads
        page.write_text(page.read_text() + "\nStill using it daily.\n")

    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True,
                              llm_fn=_judge_fn({"verdict": "same", "confidence": 0.97}, before=person_edits)))
    assert out["settled"] == 0 and out["by_kind"]["merge_suggestion"] == {"left:changed": 1}
    assert page.exists()


def test_the_tidy_stops_before_a_judge_call_once_sleep_holds_the_pages(memory, monkeypatch):
    _tool_pairs(memory, 2)
    _commit(memory)
    calls: list = []

    def sleep_starts(_prompt):
        calls.append(1)
        monkeypatch.setattr(sleep_cycle, "is_writing", lambda: True)

    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True,
                              llm_fn=_judge_fn({"verdict": "same", "confidence": 0.97},
                                               {"verdict": "same", "confidence": 0.97}, before=sleep_starts)))
    assert out["stopped"] == "sleep_running" and out["settled"] == 0 and len(calls) == 1


def test_two_quick_tidies_never_run_at_once(memory):

    async def go():
        assert inbox_tend.start_tidy(memory, _Settings(memory))
        assert not inbox_tend.start_tidy(memory, _Settings(memory))
        await inbox_tend._TIDY["task"]
        assert not inbox_tend.tidy_status()["running"]
    run(go())


def test_a_deferred_question_is_never_answered_from_a_conversation(memory):
    _tool_conflict(memory)
    path = memory / "inbox" / "inbox-001.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, {**parsed.frontmatter,
                                 "remind_after": (date.today() + timedelta(days=9)).isoformat()}, parsed.body)
    ep = _episode(memory, "ep_2026-10-01_001", "user: Tool A is an agent harness, not an agent itself.")
    _commit(memory)
    calls: list = []
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=False,
                                 llm_fn=_fake({"answered": True, "option": "a", "quote": "x"}, calls)))
    assert calls == [] and report.read == 0


def test_undoing_a_kept_apart_pair_leaves_a_later_pair_alone(memory):
    for a, b in (("tool-b", "tool-bee"), ("tool-c", "tool-cee")):
        _entity(memory, a, type="tool", name=a.title())
        _entity(memory, b, type="tool", name=b.title())
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-bee", entity_name="Tool Bee",
          merge_target_hint="tool-b", suggested_classification="tool")
    _item(memory, "inbox-002", kind="merge_suggestion", entity_id="tool-cee", entity_name="Tool Cee",
          merge_target_hint="tool-c", suggested_classification="tool")
    _commit(memory)
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[], run_policy=True,
                                 llm_fn=_judge_fn({"verdict": "different", "confidence": 0.95},
                                                  {"verdict": "different", "confidence": 0.95})))
    assert report.settled == 2
    _r, paths, lines, _rec = inbox_tend.undo(memory, "inbox-001")
    from api.services import merge_rejections

    assert merge_rejections.load_rejected(memory) == {("tool-c", "tool-cee")}


# --------------------------------------------------------------------------- the judges (owner, 2026-10-17)


def test_the_conflict_judge_settles_a_clear_answer_with_its_reason(memory):
    _conflict_page(memory, same_day=True)
    _commit(memory)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True,
                              llm_fn=_judge_fn({"verdict": "b", "confidence": 0.93, "reason": "moved to beta-os"})))
    assert out["by_kind"]["conflict"] == {"judged_conflict": 1}
    row = web_settle.list_settled(memory)[0]
    assert (row["rule"], row["answer"], row["reason"]) == ("judged_conflict", "beta-os", "moved to beta-os")


def test_the_conflict_judges_why_and_model_stay_on_the_belief_it_closed(memory):
    """G118 slice 4: the closed belief keeps the judge's own line and its model id, apart from its evidence; the settled
    record keeps the same beside the rule's ``reason``; a rule settle names no model and keeps no why."""
    _conflict_page(memory, same_day=True)
    _commit(memory)
    run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True,
                        llm_fn=_judge_fn({"verdict": "b", "confidence": 0.93, "reason": "moved to beta-os"},
                                         model="judge-model-x")))
    claims = {c.id: c for c in parse_claims((memory / "entities" / "tool-a.md").read_text())}
    old = claims["clm_old"]
    assert old.valid_to and old.closed_why["why"] == "moved to beta-os"
    assert old.closed_why["by"] == "judge-model-x" and old.closed_why["rule"] == "judged_conflict"
    assert [e.episode for e in old.evidence] == ["ep_2026-05-01_001"]   # the why is never an evidence row
    assert claims["clm_new"].closed_why is None
    record = markdown_parser.parse(memory / "inbox" / "settled" / "inbox-001.md").frontmatter["settled"]
    assert record["why"]["why"] == "moved to beta-os" and record["why"]["by"] == "judge-model-x"


def test_a_rule_settle_keeps_no_model_why(memory):
    _conflict_page(memory)
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert _settle(memory, d)
    claims = {c.id: c for c in parse_claims((memory / "entities" / "tool-a.md").read_text())}
    assert claims["clm_old"].valid_to and claims["clm_old"].closed_why is None
    assert "why" not in markdown_parser.parse(memory / "inbox" / "settled" / "inbox-001.md").frontmatter["settled"]


def test_the_conflict_judge_never_lets_a_machine_claim_overrule_the_persons_own(memory):
    _conflict_page(memory, older_human=True)
    _commit(memory)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True,
                              llm_fn=_judge_fn({"verdict": "b", "confidence": 0.99})))
    assert out["by_kind"]["conflict"] == {"ask:person": 1}


def test_a_multi_valued_conflict_keeps_every_value_without_a_judge(memory):
    claims = [Claim(id=f"clm_{k}", text="x", subject="tool-a", predicate="uses", object=k, valid_from="2026-05-01",
                    recorded_at="2026-05-01") for k in ("alpha-lib", "beta-lib")]
    _entity(memory, "tool-a", type="tool", status="active", body=write_claims("## Summary\nA.\n", claims))
    _item(memory, "inbox-001", kind="conflict", entity_id="tool-a", predicate="uses",
          options=[{"key": "a", "label": "alpha-lib", "claim_id": "clm_alpha-lib"},
                   {"key": "b", "label": "beta-lib", "claim_id": "clm_beta-lib"}])
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert d.rule == "multi_valued"
    assert _settle(memory, d)
    after = parse_claims((memory / "entities" / "tool-a.md").read_text())
    assert all(c.valid_to is None for c in after), "nothing closed"


def test_the_fold_judge_folds_a_same_meaning_and_leaves_a_changed_one(memory):
    _entity(memory, "tool-a", type="tool")
    _item(memory, "inbox-001", kind="normalization", entity_id="tool-a", raw_predicate="powered by",
          canonical_predicate="uses", claim_id="clm_x")
    _item(memory, "inbox-002", kind="normalization", entity_id="tool-a", raw_predicate="competes with",
          canonical_predicate="related-to", claim_id="clm_y")
    _commit(memory)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True,
                              llm_fn=_judge_fn({"verdict": "same", "confidence": 0.95, "reason": "same relation"},
                                               {"verdict": "different", "confidence": 0.95})))
    assert out["by_kind"]["normalization"] == {"judged_fold": 1, "ask:meaning_changes": 1}
    assert (memory / "inbox" / "inbox-002.md").exists()


def test_the_judge_never_reads_a_fading_check(memory):
    """Ruling 105 (4): fading checks took 24 of the judge's 30 reads a night and it closed none. A rule settles them now,
    or they wait for the person: the judge is never called on one."""
    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    _item(memory, "inbox-001", kind="decay", entity_id="example-gadget")
    _entity(memory, "alpha-project", type="project", source_episodes=["ep_2026-05-01_001"])
    _item(memory, "inbox-002", kind="decay", entity_id="alpha-project")
    _commit(memory)
    calls: list = []
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True,
                              llm_fn=_judge_fn({"verdict": "keep", "confidence": 0.95}, before=calls.append)))
    assert calls == []
    assert out["by_kind"] == {"decay": {"fading_archived": 1, "ask:needs_person": 1}}
    assert "decay" not in inbox_tend.JUDGED_KINDS


def _tool_pairs(memory: Path, count: int) -> None:
    for n in range(1, count + 1):
        _entity(memory, f"tool-b{n}", type="tool", name=f"Tool B{n}", status="active")
        _entity(memory, f"tool-bee{n}", type="tool", name=f"Tool Bee{n}", status="active")
        _item(memory, f"inbox-00{n}", kind="merge_suggestion", entity_id=f"tool-bee{n}", entity_name=f"Tool Bee{n}",
              merge_target_hint=f"tool-b{n}", suggested_classification="tool")


def test_sleeps_capped_judge_moves_on_past_what_it_found_unclear_until_a_page_changes(memory):
    """G113 (2026-12-06): the first questions in the inbox took the judge's whole cap on every drain, unclear each time,
    and the rest were never judged. What the judge found unclear is remembered outside the bank until a page it read
    changes; the person's own tidy (no cap) still judges every one."""
    _tool_pairs(memory, 2)
    _commit(memory)
    prompts: list = []

    def drain():
        fn = _judge_fn(*[{"verdict": "unsure", "confidence": 0.4}] * 2, before=prompts.append)
        run(inbox_tend.policy_pass(memory, _Settings(memory), inbox_tend.Report(), llm_fn=fn, judge_cap=1))

    drain()
    drain()
    assert len(prompts) == 2 and "Tool Bee1" in prompts[0] and "Tool Bee2" in prompts[1]
    drain()
    assert len(prompts) == 2                                     # both read and unclear, nothing changed: no call
    stored = (memory.parent / "home").rglob("*.json")
    assert not any("Tool" in p.read_text() for p in stored)   # ids and a digest only
    _entity(memory, "tool-bee1", type="tool", name="Tool Bee1", status="active", last_referenced="2026-06-02")
    drain()
    assert len(prompts) == 3 and "Tool Bee1" in prompts[2]   # its page changed: judged again


def test_the_judges_never_see_the_owners_page_or_a_persons_identity(memory):
    claims = [Claim(id=f"clm_{k}", text="x", subject="owner-example", predicate="lives-in", object=k,
                    valid_from="2026-05-01", recorded_at="2026-05-01") for k in ("town-a", "town-b")]
    _entity(memory, "owner-example", type="person", owner=True, status="active",
            body=write_claims("## Summary\nO.\n", claims))
    _item(memory, "inbox-001", kind="conflict", entity_id="owner-example", predicate="lives-in",
          options=[{"key": "a", "label": "town-a", "claim_id": "clm_town-a"},
                   {"key": "b", "label": "town-b", "claim_id": "clm_town-b"}])
    _commit(memory)
    calls: list = []
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True,
                              llm_fn=_judge_fn({"verdict": "a", "confidence": 0.99}, before=calls.append)))
    assert calls == [] and out["by_kind"] == {"conflict": {"ask:person": 1}}


# --------------------------------------------------------------------------- re-review (2026-10-17)


def _words_conflict(memory: Path, *, newer_says_it_too: bool = False, newer_tracked: bool = False) -> None:
    ep_old = _episode(memory, "ep_2026-05-01_001", "user: Tool A runs on alpha-os for me.")["content"]
    ep_new = _episode(memory, "ep_2026-08-03_001", "user: Tool A moved to beta-os last week.")["content"]
    from api.services import evidence as ev

    def span(eid, text, quote):
        hit = ev.locate(text, quote)
        return Evidence(episode=eid, start=hit[0], end=hit[1], kind="user", hash=ev.body_hash(text))

    older = Claim(id="clm_old", text="Tool A runs on alpha-os", subject="tool-a", predicate="takes-place-in",
                  object="alpha-os", valid_from="2026-05-01", recorded_at="2026-05-01",
                  evidence=[span("ep_2026-05-01_001", ep_old, "Tool A runs on alpha-os")])
    newer = Claim(id="clm_new", text="Tool A runs on beta-os", subject="tool-a", predicate="takes-place-in",
                  object="beta-os", valid_from="2026-08-03", recorded_at="2026-08-03",
                  evidence=([span("ep_2026-08-03_001", ep_new, "Tool A moved to beta-os")] if newer_says_it_too
                            else [Evidence(episode="ep_2026-08-03_002", kind="assistant")]),
                  origin="source-refresh" if newer_tracked else None)
    _entity(memory, "tool-a", type="tool", status="active", body=write_claims("## Summary\nA tool.\n", [older, newer]))
    _item(memory, "inbox-001", kind="conflict", entity_id="tool-a", predicate="takes-place-in",
          options=[{"key": "a", "label": "alpha-os", "claim_id": "clm_old"},
                   {"key": "b", "label": "beta-os", "claim_id": "clm_new"}])
    _commit(memory)


def test_the_persons_own_words_are_never_closed_by_a_newer_claim_that_is_not(memory):
    _words_conflict(memory)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")   # no rule closes the person's words
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True,
                              llm_fn=_judge_fn({"verdict": "b", "confidence": 0.99})))
    assert out["by_kind"]["conflict"] == {"ask:person": 1}, "nor does the judge"


def test_newer_words_of_the_person_or_a_tracked_source_may_settle_it(tmp_path, memory):
    _words_conflict(memory, newer_says_it_too=True)
    d, _ = _decide(memory, "inbox-001")
    assert d.rule == "newest_evidence" and d.request["option_key"] == "b"


def test_a_tracked_sources_dated_recheck_still_wins(memory):
    _words_conflict(memory, newer_tracked=True)
    d, _ = _decide(memory, "inbox-001")
    assert d.rule == "newest_evidence"   # ruling 26: the newest evidence wins


def test_a_settle_holds_the_page_lock_from_its_first_read_through_its_commit(memory, monkeypatch):
    from api.services import inbox_service, page_lock

    _entity(memory, "tool-a", type="tool", name="Tool A", status="active")
    _entity(memory, "tool-a-2", type="tool", name="tool a")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tool-a-2", entity_name="tool a",
          merge_target_hint="tool-a", suggested_classification="tool")
    _commit(memory)
    seen: list[bool] = []
    real = inbox_service._resolve_clarification

    async def watching(*a, **k):
        seen.append(page_lock.held(memory))
        return await real(*a, **k)

    monkeypatch.setattr(inbox_service, "_resolve_clarification", watching)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False))
    assert out["settled"] == 1 and seen == [True]
    assert not (memory / "entities" / "tool-a-2.md").exists()


# --------------------------------------------------------------------------- part 2 (2026-10-17): what the first pass
# could not reach — label-only conflicts, gone pages, and answers anywhere in the record


def _label_conflict(memory: Path, *, human_beta: bool = False, labels=("Runs on alpha-os", "Runs on beta-os"),
                    predicate: str = "takes-place-in") -> None:
    """An older conflict: every option a label, no claim behind it. On a fact's predicate: the prose comparison's
    literal `description` (G98) is retired unless the person's newest words settle it (`prose_compare`)."""
    alpha = Claim(id="clm_alpha", text="Tool A runs on alpha-os", subject="tool-a", predicate="takes-place-in",
                  object="alpha-os", valid_from="2026-05-01", recorded_at="2026-05-01",
                  evidence=[Evidence(episode="ep_2026-05-01_001", kind="user")])
    beta = Claim(id="clm_beta", text="Tool A runs on beta-os", subject="tool-a", predicate="takes-place-in",
                 object="beta-os", valid_from="2026-08-03", recorded_at="2026-08-03",
                 evidence=[Evidence(episode="ep_2026-08-03_001", kind="user")])
    if human_beta:
        beta.source_trust, beta.origin = "user_stated", "clarification"
    _entity(memory, "tool-a", type="tool", name="Tool A", status="active",
            body=write_claims("## Summary\nA tool.\n", [alpha, beta]))
    _item(memory, "inbox-001", kind="conflict", entity_id="tool-a", entity_name="Tool A", predicate=predicate,
          question="What does Tool A run on?", created_date="2026-08-04",
          options=[{"key": "a", "label": labels[0], "claim_id": None},
                   {"key": "b", "label": labels[1], "claim_id": None},
                   {"key": "both", "label": "Both are true (different contexts)"}])


def test_a_label_is_tied_to_a_claim_by_folded_words_never_fuzzily():
    def claim(obj, text):
        return Claim(id=f"clm_{obj}", text=text, subject="x", predicate="takes-place-in", object=obj)

    assert inbox_tend.label_matches("Runs on alpha-os", claim("alpha-os", "Tool A runs on alpha-os"))
    assert inbox_tend.label_matches("ALPHA OS", claim("alpha-os", "x"))                     # case and separators
    assert inbox_tend.label_matches("runs on alpha", claim("alpha-system", "Tool A runs on alpha today"))
    assert not inbox_tend.label_matches("Runs on alpha-oss", claim("alpha-os", "Tool A runs on alpha-os"))
    assert not inbox_tend.label_matches("an os", claim("os", "x"))                            # too short to tie
    options = [{"key": "a", "label": "alpha-os"}, {"key": "b", "label": "beta-os"}]
    beta = claim("beta-os", "Tool A runs on beta-os")
    assert inbox_tend.label_claims(options, [beta], "takes-place-in") == {"a": [], "b": [beta]}
    both = claim("beta-os", "Tool A runs on beta-os or alpha-os")
    assert inbox_tend.label_claims(options, [both], "takes-place-in") == {"a": [], "b": []}   # tied to both: neither
    other = Claim(id="clm_o", text="Tool A uses alpha-os", subject="x", predicate="uses", object="alpha-os")
    assert inbox_tend.label_claims(options, [other], "takes-place-in") == {"a": [], "b": []}  # another predicate


def test_a_label_only_conflict_is_judged_and_settled_by_its_option_key(memory):
    _label_conflict(memory)
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")
    calls: list = []
    fn = _fake({"verdict": "b", "confidence": 0.95, "reason": "moved to beta-os"}, calls, model="fake-judge")
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["conflict"] == {"judged_conflict": 1}
    assert "option a: Runs on alpha-os" in calls[0] and "belief: Tool A runs on beta-os" in calls[0]
    assert not (memory / "inbox" / "inbox-001.md").exists()
    text = (memory / "entities" / "tool-a.md").read_text()
    assert "confirmed by Sleep" in text
    row = web_settle.list_settled(memory)[0]
    assert (row["rule"], row["answer"]) == ("judged_conflict", "Runs on beta-os")
    assert "settled:pick:b" in _head_message(memory)


def test_a_label_only_conflict_keeps_the_owners_words_and_never_picks_a_side_with_no_record(memory):
    _label_conflict(memory, human_beta=True)
    _commit(memory)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True,
                              llm_fn=_fake({"verdict": "a", "confidence": 0.99})))
    assert out["by_kind"]["conflict"] == {"ask:person": 1}          # a machine side never closes the person's own
    _label_conflict(memory, labels=("Runs on alpha-os", "Runs on gamma-os"))
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True,
                              llm_fn=_fake({"verdict": "b", "confidence": 0.99})))
    assert out["by_kind"]["conflict"] == {"ask:unsure": 1}          # gamma-os: nothing on the record says it
    _label_conflict(memory, labels=("Something else", "Another thing"))
    assert _decide(memory, "inbox-001") == (None, "labels_not_on_record")


def test_a_question_whose_page_is_gone_retires_and_an_unreadable_one_stays(memory):
    _item(memory, "inbox-001", kind="followup", entity_id="merged-away", predicate="happened", claim_id="clm_x")
    (memory / "entities" / "broken-page.md").write_text("---\nname: [unclosed\n---\nbody\n")
    _item(memory, "inbox-002", kind="conflict", entity_id="broken-page", entity_name="Broken Page",
          options=[{"key": "a", "label": "x"}, {"key": "b", "label": "y"}])
    assert _decide(memory, "inbox-001")[0].rule == "subject_gone"
    assert _decide(memory, "inbox-002") == (None, "unreadable_page")   # a read error is never "gone"


def _gadget_clarification(memory: Path) -> None:
    _entity(memory, "example-gadget", type="tool", name="Example Gadget", status="active",
            source_episodes=["ep_2026-09-01_001"])
    _item(memory, "inbox-001", kind="clarification", entity_id="example-gadget", entity_name="Example Gadget",
          title="Who or what is Example Gadget?", question="Who or what is Example Gadget?",
          source_episode="ep_2026-09-01_001")
    _episode(memory, "ep_2026-09-01_001", "user: I used Example Gadget again today.")


def test_a_clarification_answered_by_an_old_conversation_settles_from_the_whole_record(memory):
    _gadget_clarification(memory)
    _episode(memory, "ep_2026-03-02_001", "user: Example Gadget is the soldering station on my desk.\n\n"
                                          "assistant: Example Gadget sounds handy.")
    _episode(memory, "ep_2026-04-02_001", "user: Nothing about it here, only a different topic.")
    _commit(memory)
    calls: list = []
    fn = _fake({"answered": True, "answer": "a soldering station", "conversation": "C1", **IS_IT,
                "quote": "Example Gadget is the soldering station on my desk"}, calls)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["clarification"] == {"said_on_record": 1} and out["read"] == 1
    assert "[C1, 2026-03-02] Example Gadget is the soldering station" in calls[0]
    assert "sounds handy" not in calls[0] and "used Example Gadget again" not in calls[0]   # never the raising one
    claim = [c for c in parse_claims((memory / "entities" / "example-gadget.md").read_text())
             if c.object == "a soldering station"][0]
    assert claim.origin == "inbox-tend" and claim.authored_by == "fake-model"
    # Read on time: true from the day the person said it; only `recorded_at` is today.
    assert claim.valid_from == "2026-03-02" and claim.recorded_at == TODAY
    span = claim.evidence[0]
    assert span.kind == "user" and span.is_span() and span.episode == "ep_2026-03-02_001"
    row = web_settle.list_settled(memory)[0]
    assert row["rule"] == "said_on_record" and row["episode"] == "ep_2026-03-02_001"
    assert row["reason"] == inbox_tend.RULES["said_on_record"]


def _sister_clarification(memory: Path) -> None:
    _entity(memory, "lucia-example", type="person", name="Lucia Example", status="active",
            source_episodes=["ep_2026-09-01_001"])
    _item(memory, "inbox-001", kind="clarification", entity_id="lucia-example", entity_name="Lucia Example",
          title="Who or what is Lucia Example?", question="Who or what is Lucia Example?",
          source_episode="ep_2026-09-01_001")
    _episode(memory, "ep_2026-09-01_001", "user: Lucia Example found a flat today.")


def test_an_answer_in_the_persons_language_settles_when_a_second_read_agrees(memory):
    """Audit 2026-11-24: "Mi hermana Lucia …" was read right and the settle refused, the answer ("Their sister …") being
    in another language than its quote. The answer is now the line's own words, and a second read of the line alone
    decides that it states it."""
    _sister_clarification(memory)
    _episode(memory, "ep_2026-03-02_001", "user: Mi hermana Lucia Example se muda a Valencia.\n\n"
                                          "assistant: Que bien.")
    _commit(memory)
    seen: list[str] = []
    fn = _judge_fn({"answered": True, "answer": "Mi hermana Lucia Example", "conversation": "C1",
                    "quote": "Mi hermana Lucia Example se muda a Valencia."}, IS_IT, before=seen.append)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["clarification"] == {"said_on_record": 1}
    assert "copied character for character, in the person's own language" in seen[0]
    assert "Proposed answer: Mi hermana Lucia Example" in seen[1] and "Que bien" not in seen[1]
    row = web_settle.list_settled(memory)[0]
    assert row["rule"] == "said_on_record" and row["answer"] == "Mi hermana Lucia Example"


def test_a_line_that_only_names_the_subject_never_settles_who_it_is(memory):
    _sister_clarification(memory)
    _episode(memory, "ep_2026-03-02_001", "user: Lucia Example found a flat today and sent me a photo.")
    _commit(memory)
    fn = _judge_fn({"answered": True, "answer": "Lucia Example found a flat today", "conversation": "C1",
                    "quote": "Lucia Example found a flat today"}, {**IS_IT, "says": "what_happened"})
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["clarification"] == {"ask:needs_person+record:answer_not_stated": 1}
    assert (memory / "inbox" / "inbox-001.md").exists()


@pytest.mark.parametrize("second", [{**IS_IT, "says": "what_happened"}, {**IS_IT, "says": "its_name"}, {**IS_IT, "says": "mention"},
                                    {**IS_IT, "same": False}, {**IS_IT, "new": False}, {"states": True}, {}])
def test_who_somebody_is_is_closed_only_by_words_that_say_it_of_them_and_add_to_what_was_held(memory, second):
    """2026-12-25: "had a call with him, he sent me the exercise" was taken for who somebody is, and "let us call it X" for
    what X is: a yes to "does the line state the answer?" passed both."""
    _sister_clarification(memory)
    _episode(memory, "ep_2026-03-02_001", "user: I had a call with Lucia Example, she sent me the exercise.")
    _commit(memory)
    fn = _judge_fn({"answered": True, "answer": "she sent me the exercise", "conversation": "C1",
                    "quote": "I had a call with Lucia Example, she sent me the exercise"}, second)
    run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert (memory / "inbox" / "inbox-001.md").exists()


def test_words_that_do_not_say_the_name_never_say_who_it_is(memory):
    _sister_clarification(memory)
    _episode(memory, "ep_2026-03-02_001", "user: Lucia Example called. I met my sister later.")
    _commit(memory)
    calls: list = []
    fn = _fake({"answered": True, "answer": "my sister", "conversation": "C1", "quote": "I met my sister later", **IS_IT}, calls)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["clarification"] == {"ask:needs_person+record:subject_not_named": 1} and len(calls) == 1


def test_both_reads_are_told_what_was_held_when_it_was_asked_not_what_the_page_says_now(memory):
    """The run that hears the answer writes it on the page before it reads the question: held against that page, the line
    that answers would add nothing."""
    _sister_clarification(memory)
    item = memory / "inbox" / "inbox-001.md"
    markdown_parser.write(item, markdown_parser.parse(item).frontmatter, "A person who looked for a flat.")
    _entity(memory, "lucia-example", type="person", name="Lucia Example", status="active",
            source_episodes=["ep_2026-09-01_001"], body="## Summary\nLucia Example is the owner's sister.\n")
    _episode(memory, "ep_2026-03-02_001", "user: Lucia Example is my sister.")
    _commit(memory)
    seen: list[str] = []
    fn = _judge_fn({"answered": True, "answer": "my sister", "conversation": "C1", "quote": "Lucia Example is my sister"},
                   IS_IT, before=seen.append)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["clarification"] == {"said_on_record": 1}
    assert len(seen) == 2 and all("already holds about it: A person who looked for a flat." in p for p in seen)
    assert not any("the owner's sister" in p for p in seen)


@pytest.mark.parametrize("second, settled", [({"of": "Tool A", "same": True, "states": True}, True),
                                             ({"of": "another tool", "same": False, "states": True}, False),
                                             ({"of": "Tool A", "same": True, "states": False}, False), ({}, False)])
def test_a_picked_option_is_read_a_second_time_too(memory, second, settled):
    """2026-12-25: "theirs is off" closed what the state of another switch is. The words of an option were in the line, and
    that was all the code could check."""
    _tool_conflict(memory)
    _episode(memory, "ep_2026-10-01_001", "user: For the record, Tool A is an agent harness, not an agent itself.")
    _commit(memory)
    seen: list[str] = []
    fn = _judge_fn({"answered": True, "option": "a", "conversation": "C1",
                    "quote": "Tool A is an agent harness, not an agent itself"}, second, before=seen.append)
    d, why = run(inbox_tend.read_record_answer(memory, memory / "inbox" / "inbox-001.md", markdown_parser.parse(
        memory / "inbox" / "inbox-001.md").frontmatter, fn, memory=None))
    assert (d is not None) is settled and why == ("" if settled else "answer_not_stated")
    assert "Proposed answer: agent harness" in seen[1] and "- Tool A is an AI agent" in seen[1], "both facts are shown whole"


@pytest.mark.parametrize("predicate, label, quote, says", [
    ("value-of-switch-state", "off", "Heater says the van is yours (theirs is off till five)", False),
    ("value-of-switch-state", "off", "The timer switch of the heater is off now", True),
    ("value-of-shed-shelves", "7", "the heater has 7 fins", False),
    ("value-of-shed-shelves", "7", "I counted 7 shelves in the shed", True),
    ("value-of-status", "live", "the heater is live", True),                                # no matter to name
    ("value-of-plan", "one version with everything open", "we do one version with everything open", True),
    ("lives-in", "Porto", "Osric vive en Porto", True),                                       # a relation, not a value
])
def test_a_bare_option_counts_only_in_words_that_name_the_matter(predicate, label, quote, says):
    fm = {"kind": "conflict", "entity_id": "heater", "entity_name": "Heater", "predicate": predicate}
    assert inbox_tend._says_the_matter(fm, label, quote) is says


def test_two_of_one_name_are_never_joined_or_parted_by_words_of_that_name(memory):
    """"Alex is Alex" is true of any two."""
    _entity(memory, "alex-example", type="person", name="Alex", status="active")
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="alex", entity_name="Alex",
          merge_target_hint="alex-example", suggested_classification="person")
    _episode(memory, "ep_2026-10-02_001", "user: Alex is my neighbour, the one with the boat.")
    _commit(memory)
    path = memory / "inbox" / "inbox-001.md"
    fn = _judge_fn({"answered": True, "option": "merge", "conversation": "C1", "quote": "Alex is my neighbour"})
    d, why = run(inbox_tend.read_record_answer(memory, path, markdown_parser.parse(path).frontmatter, fn, memory=None,
                                               lines=[("C1", "ep_2026-10-02_001", "Alex is my neighbour, the one with the boat.")]))
    assert (d, why) == (None, "same_name")


def test_the_record_never_settles_on_an_agents_words_and_calls_no_engine_with_nothing_to_read(memory):
    _gadget_clarification(memory)
    _episode(memory, "ep_2026-03-02_001", "user: What is Example Gadget, remind me?\n\n"
                                          "assistant: Example Gadget is the soldering station on your desk.")
    _commit(memory)
    fn = _fake({"answered": True, "answer": "a soldering station", "conversation": "C1",
                "quote": "Example Gadget is the soldering station on your desk"})
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["settled"] == 0
    assert out["by_kind"]["clarification"] == {"ask:needs_person+record:quote_not_found": 1}
    assert (memory / "inbox" / "inbox-001.md").exists()

    # Without --judge the tidy never reads the record; with nothing on it, no engine call at all.
    calls: list = []
    (memory / "episodes" / "ep_2026-03-02_001.md").unlink()
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True, llm_fn=_fake({}, calls)))
    assert calls == [] and out["by_kind"]["clarification"] == {"ask:needs_person": 1}


def test_a_conflict_is_answered_on_the_record_only_by_words_newer_than_both_sides(memory):
    _tool_conflict(memory)       # both sides said 2026-05-01, raised by that conversation
    _episode(memory, "ep_2026-04-20_001", "user: Tool A is an AI agent, I read somewhere.")
    _episode(memory, "ep_2026-09-20_001", "user: To be clear, Tool A is an agent harness, not an agent.")
    _commit(memory)
    calls: list = []
    replies = iter([{"verdict": "unsure", "confidence": 0.3},
                    {"answered": True, "option": "a", "conversation": "C1",
                     "quote": "Tool A is an agent harness, not an agent"}, STATES])

    def fn(messages, **_kw):
        import json

        calls.append(messages[0]["content"])
        return {"choices": [{"message": {"content": json.dumps(next(replies))}}], "model": "fake-model"}

    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["conflict"] == {"said_on_record": 1}
    assert "I read somewhere" not in calls[1] and "[C1, 2026-09-20]" in calls[1]   # older words never answer it
    claims = {c.id: c for c in parse_claims((memory / "entities" / "tool-a.md").read_text())}
    assert claims["clm_g"].valid_to == "2026-09-20"    # read on time: the day it was said
    assert any(e.episode == "ep_2026-09-20_001" and e.kind == "user" for e in claims["clm_h"].evidence)


def test_a_followup_is_answered_from_the_record_dated_the_day_the_person_said_it(memory, monkeypatch):
    from api.services import handshake

    monkeypatch.setattr(handshake, "local_timezone", lambda: "UTC")
    thread = Claim(id="clm_thread", text="Started calibrating the example camera", subject="alpha-project",
                   predicate="happened", object="started calibrating the example camera", status="ongoing",
                   valid_from="2026-07-01", recorded_at="2026-07-01", observer="owner-example",
                   evidence=[Evidence(episode="ep_2026-07-01_001", kind="user")])
    _entity(memory, "alpha-project", type="project", name="Alpha Project", status="active",
            mine={"via": "app", "day": "2026-07-01", "by": "user"},   # ruling 56: a follow-up only on a started project
            body=write_claims("## Summary\nA project.\n", [thread]))
    _item(memory, "inbox-001", kind="followup", entity_id="alpha-project", entity_name="Alpha Project",
          predicate="happened", claim_id="clm_thread", created_date="2026-08-01")
    _episode(memory, "ep_2026-07-01_001", "user: On Alpha Project I started calibrating the example camera.")
    _episode(memory, "ep_2026-09-05_001", "user: Alpha Project news: the example camera calibration is finished.")
    _commit(memory)
    fn = _fake({"answered": True, "option": "done", "conversation": "C1",
                "quote": "the example camera calibration is finished", **STATES})
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["by_kind"]["followup"] == {"said_on_record": 1}
    claims = parse_claims((memory / "entities" / "alpha-project.md").read_text())
    done = [c for c in claims if c.predicate == "happened" and c.status == "done"]
    assert done and done[0].valid_from == "2026-09-05" and done[0].date_basis == "episode"
    assert done[0].authored_by == "fake-model" and done[0].origin == "inbox-tend"
    assert any(e.episode == "ep_2026-09-05_001" and e.kind == "user" and e.is_span() for e in done[0].evidence)
    assert "Inbox settled by Sleep (followup)" in _git(memory, "log", "--format=%s")


def test_sleep_reads_the_record_for_a_few_questions_per_drain(memory):
    _entity(memory, "example-gadget", type="tool", name="Example Gadget", status="active")
    for n in range(1, 7):
        _item(memory, f"inbox-00{n}", kind="clarification", entity_id="example-gadget",
              entity_name="Example Gadget", question="Who or what is Example Gadget?")
    _episode(memory, "ep_2026-03-02_001", "user: Example Gadget, I keep meaning to describe it.")
    _commit(memory)
    calls: list = []
    report = run(inbox_tend.tend(memory, _Settings(memory), episodes=[], run_policy=True,
                                 llm_fn=_fake({"answered": False}, calls)))
    assert len(calls) == inbox_tend.RECORD_CAP and report.read == inbox_tend.RECORD_CAP
    assert report.settled == 0
    # The next drain moves on: lines already read without an answer are never sent again.
    calls.clear()
    run(inbox_tend.tend(memory, _Settings(memory), episodes=[], run_policy=True,
                        llm_fn=_fake({"answered": False}, calls)))
    assert len(calls) == 2


def test_a_running_tidy_counts_as_busy_for_an_updater_and_its_counts_survive_a_restart(memory, monkeypatch):
    from api.routers import sleep as sleep_router

    _entity(memory, "example-gadget", type="tool", source_episodes=["ep_2026-05-01_001"])
    _item(memory, "inbox-001", kind="decay", entity_id="example-gadget")
    _entity(memory, "tool-a", type="tool", name="Tool A", status="active")
    _item(memory, "inbox-002", kind="clarification", entity_id="tool-a", entity_name="Tool A")
    _commit(memory)
    seen: list = []

    async def watch(*a, **kw):   # what /sleep/status and the saved file say while the tidy runs
        seen.append((sleep_router._tidy_running(), inbox_tend._load_tidy(memory)["running"]))
        return await real(*a, **kw)

    real = inbox_tend._settle_one
    monkeypatch.setattr(inbox_tend, "_settle_one", watch)
    monkeypatch.setattr(inbox_tend, "_TIDY", {"running": False, "report": None, "task": None, "bank": None,
                                              "started_at": None})
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False))
    assert seen == [(True, True)] and not inbox_tend.tidy_running()
    saved = inbox_tend._load_tidy(memory)
    assert saved["running"] is False and saved["report"]["settled"] == out["settled"] == 1
    assert saved["report"]["by_kind"] == {"clarification": {"ask:needs_person": 1}, "decay": {"one_off": 1}}
    assert "Tool A" not in str(saved) and "inbox-00" not in str(saved)      # counts only
    assert not str(inbox_tend._tidy_file(memory)).startswith(str(memory))   # outside the bank

    # A restart: the process forgets, the file remembers. One cut short mid-run says so.
    monkeypatch.setattr(inbox_tend, "_TIDY", {"running": False, "report": None, "task": None, "bank": None,
                                              "started_at": None})
    status = inbox_tend.tidy_status(memory)
    assert status["running"] is False and status["report"]["settled"] == 1 and "interrupted" not in status
    inbox_tend._save_tidy(memory, inbox_tend.Report(settled=285), running=True, started_at="2026-10-17T10:00:00Z")
    status = inbox_tend.tidy_status(memory)
    assert status["interrupted"] is True and status["report"]["settled"] == 285 and status["running"] is False


def test_sleep_status_says_when_a_tidy_runs(memory, monkeypatch):
    from api.config import Settings
    from api.routers import sleep as sleep_router

    settings = Settings().model_copy(update={"memory_path": memory})
    wire = run(sleep_router.sleep_status(settings=settings)).model_dump(mode="json")
    assert wire["inboxTidy"] is False
    monkeypatch.setitem(inbox_tend._TIDY, "running", True)
    wire = run(sleep_router.sleep_status(settings=settings)).model_dump(mode="json")
    assert wire["inboxTidy"] is True and wire["writing"] is False   # busy for an updater, never a write window


# --------------------------------------------------------------------------- review of #338 (2026-10-17)


def test_an_agents_saved_note_never_answers_as_the_persons_own_words(memory):
    _gadget_clarification(memory)
    _episode(memory, "ep_2026-03-02_001", "Example Gadget is the soldering station on the desk, per my reading.",
             source="mcp", origin="mcp")
    _commit(memory)
    calls: list = []
    fn = _fake({"answered": True, "answer": "a soldering station", "conversation": "C1",
                "quote": "Example Gadget is the soldering station on the desk"}, calls)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False, judge=True, llm_fn=fn))
    assert out["settled"] == 0 and calls == []             # the note never even reaches the engine
    assert (memory / "inbox" / "inbox-001.md").exists()
    # And were it quoted anyway, the quote is not the person's: an agent's note is never located as their words.
    assert inbox_tend.persons_span(memory, "ep_2026-03-02_001", "Example Gadget is the soldering station") is None
    # Move 1 too: a batch's saved note is no answer.
    ep = {"id": "ep_2026-03-02_001", "source": "mcp",
          "content": markdown_parser.parse(memory / "episodes" / "ep_2026-03-02_001.md").body}
    assert inbox_tend.person_turns(ep) == []


def test_a_negated_label_is_never_tied_to_the_value_it_denies():
    claim = Claim(id="clm_a", text="Tool A runs on alpha-os", subject="x", predicate="takes-place-in", object="alpha-os")
    assert inbox_tend.label_matches("Runs on alpha-os", claim)
    assert not inbox_tend.label_matches("No longer on alpha-os", claim)
    assert not inbox_tend.label_matches("Doesn't run on alpha-os", claim)


def test_a_conflict_side_with_no_date_is_never_answered_from_the_record(memory):
    claims = [Claim(id="clm_h", text="Tool A is an agent harness", subject="tool-a", predicate="description",
                    object="agent harness"),
              Claim(id="clm_g", text="Tool A is an AI agent", subject="tool-a", predicate="description",
                    object="AI agent", valid_from="2026-05-01")]
    _entity(memory, "tool-a", type="tool", name="Tool A", status="active",
            body=write_claims("## Summary\nA tool.\n", claims))
    path = _item(memory, "inbox-001", kind="conflict", entity_id="tool-a", entity_name="Tool A",
                 predicate="description", options=[{"key": "a", "label": "agent harness", "claim_id": "clm_h"},
                                                   {"key": "b", "label": "AI agent", "claim_id": "clm_g"}])
    assert inbox_tend._record_floor(memory, markdown_parser.parse(path).frontmatter) is None


def test_a_tidy_that_fails_never_stays_busy(memory, monkeypatch):
    _item(memory, "inbox-001", kind="conflict", entity_id="merged-away")
    _commit(memory)
    monkeypatch.setattr(inbox_tend, "_TIDY", {"running": False, "report": None, "task": None, "bank": None,
                                              "started_at": None})

    def boom(*_a, **_k):
        raise RuntimeError("disk")

    monkeypatch.setattr(inbox_tend, "_tidy_file", boom)          # the counts file cannot even be named
    monkeypatch.setattr(inbox_tend, "_inbox", boom)               # and the run itself fails
    with pytest.raises(RuntimeError):
        run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False))
    assert not inbox_tend.tidy_running()


# --------------------------------------------------------------------------- part 3: passing names, newest words


def _passing(memory: Path, item_id: str, name: str, episode: str, body: str, *, typ: str = "person", **fm) -> None:
    _episode(memory, episode, body, **fm.pop("episode_fm", {}))
    _item(memory, item_id, kind="clarification", entity_id=name.lower().replace(" ", "-").replace("_", "-"),
          entity_name=name, title=f"Who or what is {name}?", suggested_classification=typ,
          uncertainty_type="Unclear reference", source_episode=episode, **fm)


def test_a_name_said_once_in_passing_is_assumed_and_undo_brings_the_question_back(memory):
    _passing(memory, "inbox-001", "Example Striker", "ep_2026-06-01_001",
             "user: Who scores the most from distance this season?\n\n"
             "assistant: Example Striker leads that table.")
    _commit(memory)
    d, why = _decide(memory, "inbox-001")
    assert why == "" and d.rule == "in_passing" and d.request == {"action": "dismiss"}
    assert _settle(memory, d)
    assert not (memory / "inbox" / "inbox-001.md").exists()
    assert not list((memory / "entities").glob("example-striker*"))      # nothing written about who it is
    assert "Inbox settled by Sleep (clarification)" in _head_message(memory)
    row = web_settle.list_settled(memory)[0]
    assert (row["rule"], row["answer"]) == ("in_passing", "Mentioned in passing")
    assert row["reason"] == inbox_tend.RULES["in_passing"]
    inbox_tend.undo(memory, "inbox-001")
    back = markdown_parser.parse(memory / "inbox" / "inbox-001.md").frontmatter
    assert back[inbox_tend.UNDONE_KEY] == "undone"
    assert _decide(memory, "inbox-001") == (None, "undone")              # never assumed again


def test_a_passing_name_is_never_one_tied_to_the_persons_life(memory):
    said = "user: Who leads the scoring table?\n\nassistant: Bob Example does."
    cases = {
        "relation": ("person", "user: Gift ideas?\n\nassistant: A book, for your teammate Bob Example."),
        "about_self": ("company", "user: Example Works called back.\n\nuser: Tengo entrevista el lunes."),
        "own_type": ("project", said),
        "messages": ("person", said),
    }
    for n, (why, (typ, body)) in enumerate(cases.items(), start=1):
        extra = {"episode_fm": {"source": "imessage", "origin": "imessage"}} if why == "messages" else {}
        name = "Example Works" if why == "about_self" else "Bob Example"
        _passing(memory, f"inbox-00{n}", name, f"ep_2026-06-0{n}_001", body, typ=typ, **extra)
        _commit(memory)
        assert _decide(memory, f"inbox-00{n}") == (None, why), why
        (memory / "inbox" / f"inbox-00{n}.md").unlink()
    # The owner's page names it: part of their life.
    _entity(memory, "owner-example", type="person", owner=True, name="Owner Example", status="active",
            body="## Summary\nOwner Example trains with Bob Example on Sundays.\n")
    _passing(memory, "inbox-005", "Bob Example", "ep_2026-06-05_001", said)
    _commit(memory)
    assert _decide(memory, "inbox-005") == (None, "owners_page")
    # A relation question is the person's to answer, and a name with a page belongs to its page.
    _entity(memory, "sister", type="person", name="Sister", unnamed=True,
            source_episodes=["ep_2026-01-01_001", "ep_2026-01-02_001"])
    _item(memory, "inbox-006", kind="clarification", asks="name", entity_id="sister", entity_name="Sister",
          source_episode="ep_2026-06-05_001")
    _entity(memory, "example-song", type="media", name="Example Song")
    _passing(memory, "inbox-007", "Example Song", "ep_2026-06-07_001", "user: Example Song is on repeat.", typ="media")
    _commit(memory)
    assert _decide(memory, "inbox-006") == (None, "needs_person")
    assert _decide(memory, "inbox-007") == (None, "needs_person")


def test_a_name_said_again_or_at_length_stays_and_a_song_or_code_is_assumed(memory):
    _passing(memory, "inbox-001", "Example Tune", "ep_2026-06-01_001", "user: I love Example Tune, play it.",
             typ="media")
    _commit(memory)
    assert _decide(memory, "inbox-001")[0].rule == "in_passing"          # "I" about a song ties nothing
    _episode(memory, "ep_2026-07-01_001", "user: Example Tune again, still great.")
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "named_again")         # it came up again: Sleep may ask
    talk = "\n\n".join(f"user: Example Gizmo point {n}.\n\nassistant: Example Gizmo answer {n}." for n in range(3))
    _passing(memory, "inbox-002", "Example Gizmo", "ep_2026-06-02_001", talk, typ="tool")
    _commit(memory)
    assert _decide(memory, "inbox-002") == (None, "said_more")           # three exchanges: not in passing
    # A code identifier: who or what it is is the code, however many conversations name it.
    _passing(memory, "inbox-003", "row_field_id", "ep_2026-06-03_001", "user: Rename row_field_id in the loader.",
             typ="concept")
    _episode(memory, "ep_2026-06-04_001", "user: row_field_id is null again.")
    _commit(memory)
    d, _why = _decide(memory, "inbox-003")
    assert d.rule == "in_passing" and d.answer == "Code, mentioned in passing"
    assert inbox_tend.code_identifier("row_field_id") and inbox_tend.code_identifier("parse_rows()")
    assert not inbox_tend.code_identifier("GitHub") and not inbox_tend.code_identifier("Example Song")
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True))
    assert out["by_kind"]["clarification"] == {"ask:named_again": 1, "ask:said_more": 1, "in_passing": 1}


def _cluster_conflict(memory: Path, *, claims: list | None = None, predicate: str = "takes-place-in") -> None:
    """A label-only conflict on a fact's predicate. With the prose comparison's `description` (G98) what the person's
    newest words do not settle is retired (`prose_compare`), so the cases where they must NOT settle use a fact."""
    _entity(memory, "alpha-project", type="project", name="Alpha Project", status="active",
            body=write_claims("## Summary\nA project.\n", claims) if claims else "## Summary\nA project.\n")
    _item(memory, "inbox-001", kind="conflict", entity_id="alpha-project", entity_name="Alpha Project",
          predicate=predicate, question="Which cluster is Alpha Project running on now?",
          created_date="2026-10-01", source_episode="ep_2026-10-01_001",
          options=[{"key": "a", "label": "cluster-a", "claim_id": None},
                   {"key": "b", "label": "cluster-b", "claim_id": None},
                   {"key": "both", "label": "Both are true (different contexts)"}])


@pytest.mark.parametrize("predicate", ["takes-place-in", "description"])
def test_a_label_conflict_is_settled_by_the_persons_newest_words(memory, predicate):
    _cluster_conflict(memory, predicate=predicate)   # G98: a prose comparison too, before it would be retired
    _episode(memory, "ep_2026-03-01_001", "user: Alpha Project runs on cluster-a for the first runs.")
    _episode(memory, "ep_2026-08-01_001", "user: Alpha Project is on cluster-b these days.\n\n"
                                          "assistant: Noted, Alpha Project uses cluster-a too.")
    _commit(memory)
    d, why = _decide(memory, "inbox-001")
    assert why == "" and d.rule == "newest_words" and d.request == {"action": "resolve", "option_key": "b"}
    assert d.quote == {"episode": "ep_2026-08-01_001", "quote": "Alpha Project is on cluster-b these days."}
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=False))
    assert out["by_kind"]["conflict"] == {"newest_words": 1}
    assert "as said on 2026-08-01" in (memory / "entities" / "alpha-project.md").read_text()   # dated that day
    row = web_settle.list_settled(memory)[0]
    assert row["rule"] == "newest_words" and row["episode"] == "ep_2026-08-01_001"
    assert "cluster-b these days" in row["quote"]


def test_newest_words_never_read_an_agent_a_hedge_or_a_tie_mechanically(memory):
    _cluster_conflict(memory)
    _episode(memory, "ep_2026-03-01_001", "user: Alpha Project runs on cluster-a.")
    _episode(memory, "ep_2026-08-01_001", "user: What about Alpha Project?\n\nassistant: Alpha Project is on cluster-b.")
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")         # an agent's words state no side
    _episode(memory, "ep_2026-08-01_001", "user: Alpha Project is no longer on cluster-a.")
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")         # a negation: the judge may read it
    _episode(memory, "ep_2026-08-01_001", "user: Alpha Project is on cluster-b.\n\nuser: Alpha Project is on cluster-a.")
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")         # both sides the same day
    (memory / "episodes" / "ep_2026-08-01_001.md").unlink()
    (memory / "episodes" / "ep_2026-03-01_001.md").unlink()
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "labels_not_on_record")


def test_the_judge_reads_the_persons_lines_and_settles_only_on_a_located_newest_one(memory):
    _cluster_conflict(memory)
    _episode(memory, "ep_2026-03-01_001", "user: Alpha Project runs on cluster-a.")
    _episode(memory, "ep_2026-08-01_001", "user: We moved Alpha Project from cluster-a to cluster-b.")
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "needs_judge")
    calls: list = []
    fn = _fake({"verdict": "b", "confidence": 0.95, "reason": "moved", "conversation": "C1",
                "quote": "We moved Alpha Project from cluster-a to cluster-b."}, calls)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True, llm_fn=fn))
    assert out["by_kind"]["conflict"] == {"judged_conflict": 1}
    assert "[C1, 2026-08-01] We moved Alpha Project from cluster-a to cluster-b." in calls[0]
    # An older line for the picked side never wins over a newer one for the other.
    fn = _fake({"verdict": "a", "confidence": 0.95, "conversation": "C2", "quote": "Alpha Project runs on cluster-a."})
    _episode(memory, "ep_2026-08-01_001", "user: Alpha Project is on cluster-b.\n\nuser: Should Alpha Project use "
                                          "cluster-a or cluster-b?")
    _commit(memory)
    out = run(inbox_tend.tidy(memory, _Settings(memory), dry_run=True, judge=True, llm_fn=fn))
    assert out["by_kind"]["conflict"] == {"ask:unsure": 1}


def test_a_person_the_person_named_in_their_own_words_is_never_assumed_in_passing(memory):
    """Review B1: a relation a sentence away, a pronoun Spanish drops, or none at all — their own words about someone
    mean that someone may be in their life."""
    bodies = [
        "user: Alice Example came over yesterday. She is my sister.",
        "user: Dinner with my cousin tonight\nAlice Example is bringing dessert",
        "user: Hablé con Alice Example ayer sobre el viaje.",
        "user: Mañana tengo cena con Alice Example.",
        "user: Talked to Alice Example today about the move.",
        "user: Alice Example came over for dinner.",
    ]
    for n, body in enumerate(bodies, start=1):
        _passing(memory, f"inbox-00{n}", "Alice Example", f"ep_2026-06-0{n}_001", body)
        _commit(memory)
        assert _decide(memory, f"inbox-00{n}") == (None, "persons_words"), body
        (memory / "inbox" / f"inbox-00{n}.md").unlink()
    # Only an agent's words name them, with a relation the role list lacked: a relation still.
    _passing(memory, "inbox-009", "Alice Example", "ep_2026-06-09_001",
             "user: What should I get?\n\nassistant: A mug, for your teammate Alice Example.")
    _commit(memory)
    assert _decide(memory, "inbox-009") == (None, "relation")


def test_a_company_or_place_reads_the_whole_turn_and_its_neighbours(memory):
    _passing(memory, "inbox-001", "Example Works", "ep_2026-06-01_001",
             "user: Example Works is hiring. My cousin applied there.", typ="company")
    _passing(memory, "inbox-002", "Example Town", "ep_2026-06-02_001",
             "user: Example Town looks nice in the photos.\n\nassistant: It does.\n\nuser: Fui el año pasado.",
             typ="location")
    _passing(memory, "inbox-003", "Example Cafe", "ep_2026-06-03_001",
             "user: Example Cafe got a good review in the paper.", typ="company")
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "relation")
    assert _decide(memory, "inbox-002")[0].rule == "in_passing"          # "fui" two turns away: not beside it
    assert _decide(memory, "inbox-003")[0].rule == "in_passing"


def test_newest_words_never_settle_a_negated_avoided_or_other_subject_line(memory):
    """Review B2: "can't" split into "can t" by the fold; a sentence about another subject in the same turn."""
    _cluster_conflict(memory)
    _episode(memory, "ep_2026-03-01_001", "user: Alpha Project runs on cluster-a.")
    _commit(memory)
    for newest in ("Alpha Project can't use cluster-b, the queue is full.",
                   "Alpha Project can\u2019t use cluster-b, the queue is full.",
                   "Alpha Project cannot run on cluster-b.",
                   "Avoid cluster-b for Alpha Project, it keeps failing.",
                   "Alpha Project ya no corre en cluster-b.",
                   "Alpha Project is wrapped up for now. Beta Example moved to cluster-b."):
        _episode(memory, "ep_2026-08-01_001", f"user: {newest}")
        _commit(memory)
        d, why = _decide(memory, "inbox-001")
        assert d is None and why == "needs_judge", newest
    _episode(memory, "ep_2026-08-01_001", "user: Alpha Project is on cluster-b now.")
    _commit(memory)
    assert _decide(memory, "inbox-001")[0].rule == "newest_words"


def test_a_link_or_metadata_line_is_never_a_relation_and_a_relation_needs_someones(memory):
    """Re-review: `…&client=safari` in a saved search is no client; "a decades-old family spot" is no one's family."""
    _passing(memory, "inbox-001", "Example Film", "ep_2026-06-01_001",
             "Example Film - Search\nurl: https://www.example.com/search?q=example+film&client=safari",
             typ="media", episode_fm={"origin": "safari-history", "url": "https://www.example.com/search"})
    _passing(memory, "inbox-002", "Example Diner", "ep_2026-06-02_001",
             "user: Example Diner had a long queue.\n\nassistant: It is a decades-old family spot.", typ="company")
    _passing(memory, "inbox-003", "Example Bistro", "ep_2026-06-03_001",
             "user: Example Bistro had a long queue.\n\nassistant: Your older sister mentioned it.", typ="company")
    _commit(memory)
    assert _decide(memory, "inbox-001")[0].rule == "in_passing"
    assert _decide(memory, "inbox-002")[0].rule == "in_passing"
    assert _decide(memory, "inbox-003") == (None, "relation")            # "your older sister": someone's


def test_a_name_only_in_a_saved_pages_byline_is_not_the_persons_own_words(memory):
    page = "Example Article Title\nauthor: Alice Writer\nurl: https://example.com/article"
    _passing(memory, "inbox-001", "Alice Writer", "ep_2026-06-01_001", page,
             episode_fm={"origin": "chrome-bookmark", "url": "https://example.com/article"})
    _commit(memory)
    assert _decide(memory, "inbox-001")[0].rule == "in_passing"
    # The same words as the person's own note (no saving door, no link of its own): their words, so it stays.
    _passing(memory, "inbox-002", "Alice Writer", "ep_2026-06-02_001", "Lunch with Alice Writer went well.")
    _commit(memory)
    assert _decide(memory, "inbox-002") == (None, "persons_words")


def test_newest_words_settle_only_a_plain_placement(memory):
    """Re-review: verbs of leaving leaked through the blocklist; only a plain placement is mechanical."""
    _cluster_conflict(memory)
    _episode(memory, "ep_2026-03-01_001", "user: Alpha Project runs on cluster-a.")
    _commit(memory)
    for newest in ("We dropped cluster-b for Alpha Project.", "Alpha Project ditched cluster-b last week.",
                   "Alpha Project abandoned cluster-b.", "Shut down cluster-b for Alpha Project."):
        _episode(memory, "ep_2026-08-01_001", f"user: {newest}")
        _commit(memory)
        assert _decide(memory, "inbox-001") == (None, "needs_judge"), newest
    for newest in ("Alpha Project is on cluster-b these days.", "Alpha Project ahora corre en cluster-b."):
        _episode(memory, "ep_2026-08-01_001", f"user: {newest}")
        _commit(memory)
        d, why = _decide(memory, "inbox-001")
        assert why == "" and d.rule == "newest_words" and d.request["option_key"] == "b", newest


# --------------------------------------------------------------------------- ruling 74: two independent signals join


def _two_signal_pair(memory: Path, **tom_fm):
    # The name (an alias counts as the name) and the same account: two kinds (owner 2026-11-08).
    account = [{"ref": "https://example.com/u/tom-example"}]
    _entity(memory, "tomas", type="person", name="Tomás", status="active", source_episodes=["ep_2026-01-01_001"],
            sources=account)
    _entity(memory, "tom", type="person", name="Tom", status="active", aliases=["Tomás"],
            source_episodes=["ep_2026-01-03_001"], sources=account, **tom_fm)
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="tom", entity_name="Tom",
          merge_target_hint="tomas", suggested_classification="person", detected="person_duplicate")
    _commit(memory)


def test_two_independent_signals_settle_a_same_person_question_and_it_is_undoable(memory):
    _two_signal_pair(memory)
    d, _ = _decide(memory, "inbox-001")
    assert d.rule == "two_signals" and d.request == {"action": "merge", "merge_target": "tomas"}
    assert "independent signals" in d.reason and d.rule in inbox_tend.ENGINE_FREE and d.rule in inbox_tend.RULES
    assert _settle(memory, d)
    assert not (memory / "entities" / "tom.md").exists()
    restored, _paths, _lines, _rec = inbox_tend.undo(memory, "inbox-001")
    assert restored == "inbox-001" and (memory / "entities" / "tom.md").exists()
    _commit(memory)
    assert _decide(memory, "inbox-001") == (None, "undone")        # the person took it back: Sleep never settles it again


def test_a_split_pair_of_one_title_is_never_joined_by_two_signals_and_an_undecided_one_is(memory):
    """2026-11-23 (`same_name_people`): two pages under one title with the same account are the two-signal case unless
    Sleep (or the person) recorded them as two people."""
    from api.services import merge_rejections

    account = [{"ref": "https://example.com/u/marc-example"}]
    for pid, ep in (("marc", "ep_2026-01-01_001"), ("marc-person", "ep_2026-01-03_001")):
        _entity(memory, pid, type="person", name="Marc", status="active", source_episodes=[ep], sources=account)
    _item(memory, "inbox-001", kind="merge_suggestion", entity_id="marc-person", entity_name="Marc",
          merge_target_hint="marc", suggested_classification="person", detected="person_duplicate")
    _commit(memory)
    d, _ = _decide(memory, "inbox-001")
    assert d is not None and d.rule == "two_signals", "never split: the lead and the join still work, as on dev"
    merge_rejections.add_split(memory, "marc", "marc-person")
    _commit(memory)
    assert _decide(memory, "inbox-001")[0] is None


def test_one_signal_or_a_person_who_said_no_is_never_settled(memory):
    from api.services import merge_rejections

    _entity(memory, "texim", type="person", name="Texim", status="active")
    _entity(memory, "tikzim", type="person", name="Tikzim", status="active")
    _item(memory, "inbox-002", kind="merge_suggestion", entity_id="texim", entity_name="Texim",
          merge_target_hint="tikzim", suggested_classification="person", detected="person_duplicate")
    _two_signal_pair(memory)
    assert _decide(memory, "inbox-002") == (None, "person")
    merge_rejections.add_rejected(memory, "tom", "tomas")
    assert _decide(memory, "inbox-001") == (None, "person")


def test_tending_searches_and_parses_off_the_backends_loop(memory, monkeypatch):
    """2026-12-11: the rules, the judge's reading and the record search ran on the event loop, and an inbox of 400
    questions held every request for most of three minutes."""
    import threading

    _tool_conflict(memory)
    ep = _episode(memory, "ep_2026-10-02_001", "User: Tool A is the new one, I use it daily.\n")
    _commit(memory)
    seen: dict[str, set[int]] = {}
    for name in ("pending", "policy", "touched", "_judge_mark", "judge_item", "record_lines", "label_lines", "_page"):
        real = getattr(inbox_tend, name)

        def spy(*a, _real=real, _name=name, **k):
            seen.setdefault(_name, set()).add(threading.get_ident())
            return _real(*a, **k)
        monkeypatch.setattr(inbox_tend, name, spy)
    run(inbox_tend.tend(memory, _Settings(memory), episodes=[ep], run_policy=True,
                        llm_fn=_fake({"verdict": "unsure", "confidence": 0.2})))
    assert {"pending", "policy", "touched"} <= set(seen)
    on_loop = sorted(n for n, idents in seen.items() if threading.get_ident() in idents)
    assert on_loop == [], f"ran on the event loop: {on_loop}"
