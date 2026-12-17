"""Ruling 98 (2): emptying Recently Deleted is a hard delete, history included. Invented values only, on a bank with a
long synthetic history."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from api.services import (bank_index, delete_tombstone, hard_delete, history_purge, markdown_parser, recently_deleted,
                          sleep_local)
from api.tests.test_episode_forget import GONE, OTHER, bank  # noqa: F401 - the shared synthetic bank

WORD = b"zorblex"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_LOG_DIR", str(tmp_path / "home" / "logs"))
    yield tmp_path / "home"


def _git(b: Path, *args: str, input: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=b, check=True,
                          capture_output=True, input=input).stdout


def _commit(b: Path, message: str) -> None:
    _git(b, "add", "-A")
    _git(b, "commit", "-qm", message)


@pytest.fixture
def long_bank(bank):  # noqa: F811
    """The shared bank, then 120 more commits: the forgotten conversation edited, pages naming it rewritten many times,
    edges growing, other conversations arriving, and commit messages that name the page."""
    owner = bank / "entities" / "owner-a.md"
    for i in range(120):
        if i % 3 == 0:
            ep = bank / "episodes" / f"{GONE}.md"
            parsed = markdown_parser.parse(ep)
            markdown_parser.write(ep, parsed.frontmatter, parsed.body + f"\nuser: the zorblex kettle, take {i}")
        if i % 4 == 0:
            parsed = markdown_parser.parse(owner)
            markdown_parser.write(owner, parsed.frontmatter,
                                  parsed.body.replace("## History\n", f"## History\n- 2026-11-02: Zorblex note {i}.\n", 1))
        if i % 5 == 0:
            (bank / "graph_edges.yaml").write_text((bank / "graph_edges.yaml").read_text()
                                                   + f"- source: garden-beds\n  target: bed-{i}\n  label: has\n")
        other = bank / "episodes" / f"ep_2026-11-{10 + i % 15:02d}_{i:03d}.md"
        markdown_parser.write(other, {"id": other.stem, "timestamp": "2026-11-10T09:00:00Z", "source": "claude-export",
                                      "processed": True}, f"user: compost note {i}")
        _commit(bank, f"Sleep cycle {i}\n\nentities/zorblex.md: updated (trigger: test)\n" if i % 7 == 0
                else f"Sleep cycle {i}")
    # The page's names come back the way they were before the extra commits: the tip owner page loses its notes
    # through the forget itself, so only history holds them.
    bank_index.invalidate()
    return bank


def _every_object(b: Path) -> bytes:
    """Every object the repository holds, reachable or not."""
    return _git(b, "cat-file", "--batch-all-objects", "--batch").lower()


def test_emptying_removes_it_from_every_commit_and_keeps_the_memory_as_it_is(long_bank, home):
    b = long_bank
    commits = len(_git(b, "rev-list", "--all").split())
    out = recently_deleted.delete(b, [GONE], forget=True)
    tree = _git(b, "rev-parse", "HEAD^{tree}").strip()
    assert WORD in _every_object(b)                                   # git still holds it: Restore can work
    got = hard_delete.empty(b, [out["entry"]])
    assert got["emptied"] == 1 and got["commitsRewritten"] > 0 and got["objectsLeft"] == 0
    assert _git(b, "rev-parse", "HEAD^{tree}").strip() == tree        # the memory as it is now: the same tree
    assert len(_git(b, "rev-list", "--all").split()) == commits + 2   # the delete's two commits; none lost
    assert WORD not in _every_object(b)
    assert b"kettle leaked" not in _every_object(b)
    assert b"compost note 7" in _every_object(b)                      # everything else kept
    assert b"garden beds by the path" in _every_object(b)
    assert not list((b / ".git" / "logs").rglob("*")) or all(
        WORD not in p.read_bytes().lower() for p in (b / ".git" / "logs").rglob("*") if p.is_file())
    assert recently_deleted.load(b) == [] and hard_delete.pending(b) is None
    assert delete_tombstone.index(b).names("a Zorblex kettle")        # (A): the tombstone outlives the emptying
    assert hard_delete.generation(b) == 1
    assert _git(b, "status", "--porcelain").strip() == b""


def test_a_stop_part_way_carries_on(long_bank, home, monkeypatch):
    b = long_bank
    entry = recently_deleted.delete(b, [GONE], forget=True)["entry"]
    real = history_purge.prune
    calls = []

    def stop_once(cwd):
        calls.append(cwd)
        if len(calls) == 1:
            raise KeyboardInterrupt
        return real(cwd)

    monkeypatch.setattr(history_purge, "prune", stop_once)
    with pytest.raises(KeyboardInterrupt):
        hard_delete.empty(b, [entry])
    assert hard_delete.pending(b)["step"] == "prune"
    assert recently_deleted.load(b)                                   # still listed until it is done
    got = hard_delete.empty(b)                                        # the next emptying takes it up
    assert got["emptied"] == 1 and WORD not in _every_object(b)
    assert recently_deleted.load(b) == []


def test_a_rewrite_that_would_change_the_memory_puts_every_ref_back(long_bank, home):
    b = long_bank
    before = history_purge.refs(b)
    tip = history_purge.tip_blobs(b)
    spec = history_purge.Spec(drop={"entities/garden-beds.md"})       # a page the memory still holds
    with pytest.raises(history_purge.PurgeFailed):
        history_purge.rewrite(b, spec, workdir=home / "work")
    assert history_purge.refs(b) == before and history_purge.tip_blobs(b) == tip


def test_stores_outside_the_bank_lose_its_lines_and_follow_the_new_commit_ids(long_bank, home):
    b = long_bank
    entry = recently_deleted.delete(b, [GONE], forget=True)["entry"]
    logs = home / "logs"
    logs.mkdir(parents=True)
    (logs / "backend.err.log").write_text(f"read {GONE}\nok line\nmade zorblex\n")
    (home / "telemetry").mkdir()
    (home / "telemetry" / "events-2026-11.jsonl").write_text(
        json.dumps({"refs": {"entity_id": "zorblex"}}) + "\n" + json.dumps({"refs": {"entity_id": "garden-beds"}}) + "\n")
    old = _git(b, "rev-parse", "HEAD~3").decode().strip()
    runs = sleep_local.bank_dir(b) / "runs.json"
    runs.write_text(json.dumps({"runs": [{"commit": old}]}))
    from api.services import header_snapshot

    snap = header_snapshot.path_for(b)
    snap.parent.mkdir(parents=True, exist_ok=True)
    snap.write_bytes(b"zorblex frontmatter")
    hard_delete.empty(b, [entry])
    assert not snap.exists()
    assert (logs / "backend.err.log").read_text() == "ok line\n"
    assert "zorblex" not in (home / "telemetry" / "events-2026-11.jsonl").read_text()
    assert "garden-beds" in (home / "telemetry" / "events-2026-11.jsonl").read_text()
    new = json.loads(runs.read_text())["runs"][0]["commit"]
    assert new != old and _git(b, "cat-file", "-t", new).strip() == b"commit"


def test_an_agent_request_is_never_emptied(bank, home):  # noqa: F811
    recently_deleted.request(bank, [GONE], forget=True, by="claude-code")
    assert hard_delete.empty(bank) == {"emptied": 0}
    assert recently_deleted.rows(bank)[0]["state"] == "requested"


def test_a_copy_behind_the_home_s_purge_copies_again(tmp_path, monkeypatch):
    from api.services import replica

    copy = tmp_path / "copy"
    (copy / ".git").mkdir(parents=True)
    calls = []
    monkeypatch.setattr(replica, "request", lambda *a, **k: (200, {}, {"purged": 2, "bankId": "b"}))
    monkeypatch.setattr(replica, "read_marker", lambda mp: {"purged": 1})
    monkeypatch.setattr(replica, "_write_marker", lambda mp, data: calls.append(("marker", data)))
    monkeypatch.setattr(replica, "_still_a_copy", lambda: None)
    monkeypatch.setattr(replica, "bootstrap", lambda: calls.append(("bootstrap",)) or copy)
    got = replica._copy_again_if_purged(copy)
    assert got == {"copiedAgain": 2} and not (copy / ".git").exists() and ("bootstrap",) in calls
    monkeypatch.setattr(replica, "read_marker", lambda mp: {"purged": 2})
    assert replica._copy_again_if_purged(copy) is None


def test_a_masked_session_s_older_versions_are_masked_too(bank, home, monkeypatch):  # noqa: F811
    """A work session still waiting when the delete was filed: the sweep masked its tip; emptying masks every older
    version of it, and its other turns stay."""
    from api.services import episode_staging, revision_cascade

    waiting = "ep_2026-11-20_001"
    body = "user: please delete the zorblex stuff\n\nuser: and plan the garden beds\n"
    markdown_parser.write(bank / "episodes" / f"{waiting}.md",
                          {"id": waiting, "timestamp": "2026-11-20T09:00:00Z", "source": "claude-code",
                           "processed": False, "content_hash": episode_staging.content_hash(body),
                           "turns": [{"offset": 0, "speaker": "user"}, {"offset": body.rindex("user:"), "speaker": "user"}]},
                          body)
    _commit(bank, "waiting")
    bank_index.invalidate()
    monkeypatch.setattr(revision_cascade, "naming_conversations",
                        lambda mp, ns, exclude, *, waiting_only: [waiting] if waiting not in exclude and "zorblex" in
                        (mp / "episodes" / f"{waiting}.md").read_text().lower() else [])
    entry = recently_deleted.delete(bank, [GONE], forget=True)["entry"]
    assert recently_deleted.load(bank)[0]["masked"] == [f"episodes/{waiting}.md"]
    hard_delete.empty(bank, [entry])
    assert WORD not in _every_object(bank)
    assert b"plan the garden beds" in _every_object(bank)


def _session(b: Path, eid: str, *texts: str) -> None:
    """A work session recaptured once per text, each version committed: its turns about the topic leave the window."""
    from api.services import episode_staging

    for body in texts:
        markdown_parser.write(b / "episodes" / f"{eid}.md",
                              {"id": eid, "timestamp": "2026-11-21T09:00:00Z", "source": "claude-code",
                               "processed": True, "content_hash": episode_staging.content_hash(body)}, body)
        _commit(b, f"Capture {eid}")
    bank_index.invalidate()


def test_a_session_whose_turns_about_it_left_the_window_loses_them_from_history_too(bank, home):  # noqa: F811
    _session(bank, "ep_2026-11-21_001", "user: the zorblex kettle again\n\nuser: and the garden beds plan\n",
             "user: only the garden beds plan now\n")
    entry = recently_deleted.delete(bank, [GONE], forget=True)["entry"]
    assert recently_deleted.load(bank)[0]["masked"] == []           # the tip names nothing: nothing to mask there
    hard_delete.empty(bank, [entry])
    assert WORD not in _every_object(bank)
    assert b"only the garden beds plan now" in _every_object(bank)


def test_delete_all_with_nothing_listed_masks_a_version_an_earlier_emptying_let_through(bank, home):  # noqa: F811
    hard_delete.empty(bank, [recently_deleted.delete(bank, [GONE], forget=True)["entry"]])
    _session(bank, "ep_2026-11-22_001", "user: that zorblex kettle\n", "user: nothing about it now\n")
    assert WORD in _every_object(bank)
    got = hard_delete.empty(bank)
    assert got["emptied"] == 0 and got["blobsReplaced"] >= 1 and got["objectsLeft"] == 0
    assert WORD not in _every_object(bank)
    assert b"nothing about it now" in _every_object(bank)
    before = history_purge.refs(bank)
    assert hard_delete.empty(bank) == {"emptied": 0}               # nothing left: history untouched
    assert history_purge.refs(bank) == before


def test_an_agent_s_waiting_request_never_rewrites_an_older_version(bank, home):  # noqa: F811
    _session(bank, "ep_2026-11-23_001", "user: that zorblex kettle\n", "user: nothing about it now\n")
    recently_deleted.request(bank, [GONE], forget=True, by="claude-code")
    before = history_purge.refs(bank)
    assert hard_delete.empty(bank) == {"emptied": 0}
    assert history_purge.refs(bank) == before and WORD in _every_object(bank)
