"""One-time recapture of sessions cut before Sleep read them (G110, ruling 100): through the capture path, as a
revision of the same episode, one commit with trailers, a revert undoes it."""
from __future__ import annotations

import subprocess

import pytest

from api.services import (
    capture_commit, markdown_parser, session_recapture as sr, transcript_capture as tc, transcript_extract as tx,
    write_admission,
)
from api.tests.test_capture_retention import CWD, SID, lines


def git(mem, *args):
    return subprocess.run(["git", *args], cwd=mem, capture_output=True, text=True, check=True).stdout


def turns(n):
    return [("user" if i % 2 == 0 else "assistant", f"turn {i:03d} " + "word " * 290) for i in range(n)]


@pytest.fixture
def world(tmp_path, monkeypatch):
    root, mem = tmp_path / "transcripts", tmp_path / "memory"
    (root / "proj").mkdir(parents=True)
    (mem / "episodes").mkdir(parents=True)
    monkeypatch.setattr(tc, "harness_root", lambda h: root)
    monkeypatch.setattr(tc, "_episode_cache", {})
    monkeypatch.setattr(capture_commit, "AUTOSTART", False)
    for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        git(mem, *cmd)
    path = root / "proj" / f"{SID}.jsonl"

    def write(n):
        path.write_text("\n".join(lines("claude-code", turns(n))) + "\n")

    return mem, path, write


def old_capture(mem, path, write, monkeypatch):
    """An episode captured under the OLD caps: a gap where the middle was."""
    with monkeypatch.context() as m:
        m.setattr(tx, "SESSION_CAP_CHARS", 20_000)
        write(100)
        res = tc.capture_transcript(mem, harness="claude-code", session_id=SID, transcript_path=str(path), cwd=CWD,
                                    keep_assistant=True)
    doc = markdown_parser.parse(mem / "episodes" / f"{res.episode_id}.md")
    assert "capture_gap" in doc.frontmatter
    git(mem, "add", "-A")
    git(mem, "commit", "-qm", "before")
    return res.episode_id, doc


def test_a_cut_session_gets_its_middle_as_a_revision_in_one_commit(world, monkeypatch):
    mem, path, write = world
    eid, before = old_capture(mem, path, write, monkeypatch)
    rows, committed = sr.apply(mem)
    assert committed and len(rows) == 1
    row = rows[0]
    assert (row.episode_id, row.action, row.why) == (eid, "revision", "middle_added")
    assert row.stored_chars == len(before.body) and row.add_chars == row.disk_chars - row.stored_chars > 0
    after = markdown_parser.parse(mem / "episodes" / f"{eid}.md")
    assert after.frontmatter["id"] == eid and after.frontmatter["timestamp"] == before.frontmatter["timestamp"]
    assert "capture_gap" not in after.frontmatter and "turn 050 " in after.body
    assert after.frontmatter["processed"] is False
    assert git(mem, "status", "--porcelain").strip() == ""            # the commit holds exactly what was written
    log = git(mem, "log", "--format=%B", "-1")
    assert log.startswith("Recapture sessions") and "Cicada-Author: cicada" in log
    assert git(mem, "rev-list", "--count", "HEAD").strip() == "2"      # before + ONE recapture commit


def test_a_revert_of_the_commit_undoes_it(world, monkeypatch):
    mem, path, write = world
    eid, before = old_capture(mem, path, write, monkeypatch)
    old = (mem / "episodes" / f"{eid}.md").read_bytes()
    sr.apply(mem)
    assert (mem / "episodes" / f"{eid}.md").read_bytes() != old
    git(mem, "revert", "--no-edit", "HEAD")
    assert (mem / "episodes" / f"{eid}.md").read_bytes() == old


def test_a_second_run_changes_nothing(world, monkeypatch):
    mem, path, write = world
    old_capture(mem, path, write, monkeypatch)
    sr.apply(mem)
    rows, committed = sr.apply(mem)
    assert not committed and [(r.action, r.why) for r in rows] == [("skip", "body_whole_already")]


def test_a_transcript_that_is_gone_is_skipped_and_nothing_is_written(world, monkeypatch):
    mem, path, write = world
    old_capture(mem, path, write, monkeypatch)
    path.unlink()
    rows, committed = sr.apply(mem)
    assert not committed and [(r.action, r.why) for r in rows] == [("skip", "transcript_gone")]


def test_a_deleted_conversation_is_never_written(world, monkeypatch):
    mem, path, write = world
    eid, _ = old_capture(mem, path, write, monkeypatch)
    from api.services import episode_delete

    monkeypatch.setattr(episode_delete, "is_deleted", lambda fm: True)
    rows, committed = sr.apply(mem)
    assert not committed and rows[0].why == "deleted_by_owner"


def test_sleep_holding_the_pages_writes_nothing(world, monkeypatch):
    mem, path, write = world
    eid, _ = old_capture(mem, path, write, monkeypatch)
    old = (mem / "episodes" / f"{eid}.md").read_bytes()
    with pytest.raises(write_admission.SleepHolding):
        sr.apply(mem, sleep_is_idle=lambda: False)
    assert (mem / "episodes" / f"{eid}.md").read_bytes() == old


def test_the_capture_commit_record_is_off_for_the_run_and_restored(world, monkeypatch):
    mem, path, write = world
    old_capture(mem, path, write, monkeypatch)
    seen = []
    monkeypatch.setattr(capture_commit, "note_written", lambda *a, **k: seen.append(a))
    before = capture_commit.recording
    sr.apply(mem)
    assert not seen and capture_commit.recording is before


def test_a_row_carries_ids_and_numbers_never_words(world, monkeypatch):
    mem, path, write = world
    old_capture(mem, path, write, monkeypatch)
    rows, _ = sr.apply(mem)
    cells = " ".join(rows[0].cells())
    assert "turn 0" not in cells and "word" not in cells


def test_a_session_already_whole_is_left_byte_for_byte_even_when_its_metadata_moved(world):
    mem, path, write = world
    write(40)
    res = tc.capture_transcript(mem, harness="claude-code", session_id=SID, transcript_path=str(path), cwd=CWD,
                                keep_assistant=True)
    ep = mem / "episodes" / f"{res.episode_id}.md"
    ep.write_text(ep.read_text().replace("turn_count: 40\n", "turn_count: 39\n"))     # metadata moved, body the same
    git(mem, "add", "-A")
    git(mem, "commit", "-qm", "before")
    old = ep.read_bytes()
    rows, committed = sr.apply(mem)
    assert not committed and ep.read_bytes() == old
    assert [(r.action, r.why) for r in rows] == [("skip", "body_whole_already")]


def test_a_commit_that_lost_a_race_for_head_is_built_again_and_a_resume_commits_what_was_left(world, monkeypatch):
    from api.services import git_service

    mem, path, write = world
    eid, _ = old_capture(mem, path, write, monkeypatch)
    real, calls = git_service.commit_contents_sync, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise git_service.GitError("update-ref: HEAD moved")
        return real(*a, **k)

    monkeypatch.setattr(git_service, "commit_contents_sync", flaky)
    monkeypatch.setattr(sr.time, "sleep", lambda s: None)
    rows, written = sr.run(mem)
    assert sr.commit(mem, rows, written) and len(calls) == 2
    # resume: a run that wrote and never committed
    git(mem, "reset", "-q", "--hard", "HEAD~1")
    rows, written = sr.run(mem)
    assert sr.uncommitted(mem, {eid}) == written and sr.commit(mem, rows, sr.uncommitted(mem, {eid}))
    assert sr.uncommitted(mem, {eid}) == {}
