"""One commit per Sleep pass for the questions it retires (G113, 2026-12-07).

A drain's inbox pass settled ~500 questions one at a time: a commit, a `git status` and a re-parse of every page header
for each, 8 of the last batch's 10 minutes. The retires, archives and dismissals of one pass now share one commit; any
other settle (a merge, a judged one, one that writes a file the batch holds) lands the batch first, then commits alone;
one question's undo takes back only that question; a batch whose commit does not land puts back every file it wrote.

Synthetic banks only (tool-a, example-gadget, gone-a, …); git is real; the engine is a fake that is never called."""
from __future__ import annotations

from pathlib import Path

import pytest

from api.services import bank_index, git_service, inbox_tend, markdown_parser, web_settle
from api.tests.test_inbox_tend import _Settings, _commit, _entity, _git, _item, memory, run  # noqa: F401

pytestmark = pytest.mark.usefixtures("pinned_clock")


def _no_engine(*_a, **_k):
    raise AssertionError("no question here needs the engine")


def _tend(memory: Path) -> inbox_tend.Report:
    return run(inbox_tend.tend(memory, _Settings(memory), episodes=[], run_policy=True, llm_fn=_no_engine))


def _settle_subjects(memory: Path) -> list[str]:
    out = _git(memory, "log", "--reverse", "--fixed-strings", "--grep=Inbox settled by Sleep", "--format=%s")
    return [line.rsplit(" ", 1)[0] for line in out.splitlines()]


def _gone(memory: Path, *ids: str) -> None:
    for n, item_id in enumerate(ids):
        _item(memory, item_id, kind="conflict", entity_id=f"gone-{n}", entity_name=f"Gone {n}")


def _gadget(memory: Path, eid: str, item_id: str) -> None:
    _entity(memory, eid, type="tool", source_episodes=["ep_2026-05-01_001"])
    _item(memory, item_id, kind="decay", entity_id=eid, entity_name=eid.replace("-", " ").title())


def test_a_pass_settles_in_one_commit_and_a_merge_lands_the_batch_first(memory):
    _gone(memory, "inbox-001")
    _gadget(memory, "example-gadget", "inbox-002")
    _entity(memory, "tool-a", type="tool", name="Tool A", aliases=["ToolA"])
    _entity(memory, "tool-a-2", type="tool", name="tool-A")
    _item(memory, "inbox-003", kind="merge_suggestion", entity_id="tool-a-2", entity_name="tool-A",
          merge_target_hint="tool-a", suggested_classification="tool — could refer to the same entity as Tool A")
    _item(memory, "inbox-004", kind="conflict", entity_id="gone-4", entity_name="Gone 4")
    _commit(memory)

    report = _tend(memory)

    assert report.settled == 4
    # The retire and the archive together; the merge (two pages) lands that batch first and commits alone; the last alone.
    assert _settle_subjects(memory) == ["Inbox settled by Sleep (2 questions)", "Inbox settled by Sleep (merge_suggestion)",
                                        "Inbox settled by Sleep (conflict)"]
    message = _git(memory, "log", "-1", "--fixed-strings", "--grep=(2 questions)", "--format=%B")
    assert "inbox/inbox-001.md: settled (source: inbox-001, trigger: sleep/inbox-tend:subject_gone)" in message
    assert "inbox/settled/inbox-001.md: created (source: inbox-001," in message
    assert "entities/example-gadget.md: status archived (source: inbox-002, trigger: " in message
    assert "inbox/settled/inbox-002.md: created (source: inbox-002," in message
    assert "Cicada-Author: cicada" in message
    assert markdown_parser.parse(memory / "entities" / "example-gadget.md").frontmatter["status"] == "archived"
    assert "kept apart" not in _git(memory, "log", "--format=%s")
    assert not _git(memory, "status", "--porcelain").strip()
    assert {r["entity_id"] for r in web_settle.list_settled(memory)} >= {"gone-0", "example-gadget", "gone-4"}


def test_undoing_one_question_of_a_batch_takes_back_only_that_question(memory):
    _gone(memory, "inbox-001")
    _gadget(memory, "example-gadget", "inbox-002")
    _item(memory, "inbox-003", kind="conflict", entity_id="gone-3", entity_name="Gone 3")
    _commit(memory)
    _tend(memory)
    assert _settle_subjects(memory) == ["Inbox settled by Sleep (3 questions)"]

    restored, paths, lines, rec = inbox_tend.undo(memory, "inbox-003")
    web_settle.commit_sync(memory, web_settle.commit_message("Sleep's settle undone", lines, authors=["user"]), paths)

    assert restored == "inbox-003" and rec["rule"] == "subject_gone"
    assert sorted(paths) == ["inbox/inbox-003.md", "inbox/settled/inbox-003.md"]
    assert markdown_parser.parse(memory / "inbox" / "inbox-003.md").frontmatter["sleep_settle"] == "undone"
    assert markdown_parser.parse(memory / "entities" / "example-gadget.md").frontmatter["status"] == "archived"
    for other in ("inbox-001", "inbox-002"):   # the others stay settled
        assert not (memory / "inbox" / f"{other}.md").exists()
        assert (memory / "inbox" / "settled" / f"{other}.md").exists()
    assert not _git(memory, "status", "--porcelain").strip()
    # The archive undoes as cleanly from the same commit: its page comes back, nothing of the retire's.
    restored, paths, lines, _rec = inbox_tend.undo(memory, "inbox-002")
    assert restored == "inbox-002"
    assert sorted(paths) == ["entities/example-gadget.md", "inbox/inbox-002.md", "inbox/settled/inbox-002.md"]
    assert markdown_parser.parse(memory / "entities" / "example-gadget.md").frontmatter["status"] == "decaying"
    assert (memory / "inbox" / "settled" / "inbox-001.md").exists()


def test_a_settle_that_writes_a_file_the_batch_holds_commits_alone(memory, monkeypatch):
    """A resolver that touches a file an earlier settle of the batch wrote is put back, the batch lands, and it settles
    alone: one commit never carries two questions' changes to one file, so each undo stays its own."""
    from api.services import inbox_service

    _gadget(memory, "gadget-a", "inbox-001")
    _gadget(memory, "gadget-b", "inbox-002")
    _commit(memory)
    real = inbox_service._resolve_admitted
    tries = []

    async def also_touch_a(item_id, request, settings, synthesis=None):
        tries.append(item_id)
        if item_id == "inbox-002" and tries.count(item_id) == 1:   # only inside the batch: alone, it writes its own page
            page = memory / "entities" / "gadget-a.md"
            parsed = markdown_parser.parse(page)
            markdown_parser.write(page, dict(parsed.frontmatter), parsed.body + "One more line.\n")
        return await real(item_id, request, settings, synthesis)

    monkeypatch.setattr(inbox_service, "_resolve_admitted", also_touch_a)
    report = _tend(memory)

    assert report.settled == 2
    assert tries == ["inbox-001", "inbox-002", "inbox-002"]
    assert _settle_subjects(memory) == ["Inbox settled by Sleep (decay)", "Inbox settled by Sleep (decay)"]
    assert _git(memory, "show", "--name-only", "--format=", "HEAD").split() == [
        "entities/gadget-b.md", "inbox/inbox-002.md", "inbox/settled/inbox-002.md"]
    assert "One more line." not in (memory / "entities" / "gadget-a.md").read_text()   # its stray write was put back
    assert not _git(memory, "status", "--porcelain").strip()


def test_a_batch_whose_commit_does_not_land_puts_every_file_back(memory, monkeypatch):
    _gone(memory, "inbox-001")
    _gadget(memory, "example-gadget", "inbox-002")
    _item(memory, "inbox-003", kind="conflict", entity_id="gone-3", entity_name="Gone 3")
    _commit(memory)
    before = {p.name: p.read_bytes() for p in (memory / "inbox").glob("inbox-*.md")}
    page = (memory / "entities" / "example-gadget.md").read_bytes()
    real = git_service.commit_touched_sync

    def refuse(memory_path, message, paths, **kw):
        if "(3 questions)" in message:
            raise RuntimeError("index locked")
        return real(memory_path, message, paths, **kw)

    monkeypatch.setattr(git_service, "commit_touched_sync", refuse)
    report = _tend(memory)

    assert report.settled == 0 and report.asked == 3
    assert report.by_kind["conflict"].get("left:changed") == 2 and not report.by_kind["conflict"].get("subject_gone")
    assert report.by_kind["decay"].get("left:changed") == 1
    assert {p.name: p.read_bytes() for p in (memory / "inbox").glob("inbox-*.md")} == before
    assert (memory / "entities" / "example-gadget.md").read_bytes() == page
    assert not (memory / "inbox" / "settled").exists() or not any((memory / "inbox" / "settled").iterdir())
    assert not _git(memory, "status", "--porcelain").strip()
    assert _settle_subjects(memory) == []


def test_a_retire_leaves_the_page_headers_cached(memory):
    for n in range(40):   # past the cold-parse threshold, so a forgotten folder would be parsed again whole
        _entity(memory, f"tool-{n}", type="tool")
    _gone(memory, "inbox-001", "inbox-002")
    _commit(memory)
    bank_index.files(memory, "entities")
    parsed = bank_index.parse_count

    _tend(memory)

    bank_index.files(memory, "entities")
    assert bank_index.parse_count == parsed
    assert _settle_subjects(memory) == ["Inbox settled by Sleep (2 questions)"]


def test_the_tidy_still_commits_each_settle_alone(memory):
    """The person's tidy runs between Sleeps, admitted one question at a time: no batch there."""
    _gone(memory, "inbox-001", "inbox-002")
    _commit(memory)
    report = inbox_tend.Report()
    run(inbox_tend.policy_pass(memory, _Settings(memory), report, llm_fn=None, admitted=True))
    assert report.settled == 2
    assert _settle_subjects(memory) == ["Inbox settled by Sleep (conflict)"] * 2
