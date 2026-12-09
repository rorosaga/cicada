"""Ruling 98 (2), (4), (A)-(D): Recently Deleted, Restore, the tombstone and its mask, an agent's request.
Invented values only."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.services import (bank_index, delete_tombstone, episode_staging, markdown_parser, recently_deleted,
                          revision_cascade)
from api.tests.test_episode_forget import GONE, OTHER, bank  # noqa: F401 - the shared synthetic bank

WAITING = "ep_2026-11-20_001"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    yield tmp_path / "home"


def _git(b: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=b, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def waiting(bank, monkeypatch):  # noqa: F811
    """A work session still waiting to be read, which names the page the forget is about."""
    body = ("user: please delete the zorblex stuff from my memory\n\n"
            "assistant: I will file it for you.\n\nuser: and then plan the garden beds\n")
    markdown_parser.write(bank / "episodes" / f"{WAITING}.md",
                          {"id": WAITING, "timestamp": "2026-11-20T09:00:00Z", "source": "claude-code",
                           "harness": "claude-code", "processed": False, "title": "delete the zorblex stuff",
                           "content_hash": episode_staging.content_hash(body),
                           "turns": [{"offset": 0, "speaker": "user"},
                                     {"offset": body.index("assistant:"), "speaker": "assistant"},
                                     {"offset": body.rindex("user:"), "speaker": "user"}]}, body)
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "waiting")
    bank_index.invalidate()
    # The lexical index of the fixture: the waiting session names the page; nothing read does.
    names = {"zorblex"}

    def naming(memory_path, ns, exclude, *, waiting_only):
        text = (memory_path / "episodes" / f"{WAITING}.md").read_text()
        hit = any(n.casefold() in names for n in ns) and "zorblex" in text.casefold() and WAITING not in exclude
        return [WAITING] if hit else []

    monkeypatch.setattr(revision_cascade, "naming_conversations", naming)
    return bank


def test_the_mask_replaces_whole_turns_and_keeps_the_rest(home):
    key = b"k" * 32
    idx = delete_tombstone.Index(frozenset({delete_tombstone._digest(key, ("zorblex",))}), 1, key)
    text = "user: forget Zorblex please\n\nassistant: Done.\n\nuser: next, the garden\n"
    out, spans = delete_tombstone.mask_text(text, idx)
    assert out == f"user: {delete_tombstone.MARK}\n\nassistant: Done.\n\nuser: next, the garden\n"
    assert len(spans) == 1
    assert delete_tombstone.mask_text("no turns here, zorblex.\n\nanother paragraph", idx)[0] == (
        f"{delete_tombstone.MARK}\n\nanother paragraph")
    assert not idx.names("zorblexes are other words")


def test_the_tombstone_holds_no_name_in_the_clear(bank, home):  # noqa: F811
    delete_tombstone.add(bank, "rd_1", names=["Zorblex"], ids=[GONE])
    raw = (home / "tombstones").read_bytes() if (home / "tombstones").is_file() else b"".join(
        p.read_bytes() for p in (home / "tombstones").glob("*.json"))
    assert b"orblex" not in raw.lower() and GONE.encode() not in raw
    assert delete_tombstone.index(bank).names("the Zorblex kettle")
    delete_tombstone.remove(bank, "rd_1")
    assert delete_tombstone.index(bank) is None


def test_a_capture_after_the_delete_is_masked_on_every_recapture(bank, home):  # noqa: F811
    delete_tombstone.add(bank, "rd_1", names=["Zorblex"])
    turns = [SimpleNamespace(text="delete the zorblex stuff"), SimpleNamespace(text="plan the garden")]
    assert delete_tombstone.mask_turns(turns, bank) == 1
    assert [t.text for t in turns] == [delete_tombstone.MARK, "plan the garden"]
    draft = episode_staging.EpisodeDraft(title="zorblex chat", turns=[
        episode_staging.Turn(speaker="user", text="the Zorblex kettle"), episode_staging.Turn(speaker="user", text="ok")])
    masked = delete_tombstone.mask_draft(draft, bank)
    assert masked.title == delete_tombstone.MARK and masked.turns[0].text == delete_tombstone.MARK
    assert masked.turns[1].text == "ok"


def test_a_forget_masks_the_waiting_request_then_removes_the_page_it_kept_alive(waiting, home):
    out = recently_deleted.delete(waiting, [GONE], forget=True)
    assert out["deleted"] == 1 and out["masked"] == 1 and out["forgotten"]["pages_removed"] == 1
    assert not (waiting / "entities" / "zorblex.md").exists()
    session = markdown_parser.parse(waiting / "episodes" / f"{WAITING}.md")
    assert "zorblex" not in session.body.casefold() and "garden beds" in session.body
    assert session.frontmatter["title"] == delete_tombstone.MARK
    offsets = [t["offset"] for t in session.frontmatter["turns"]]
    assert [session.body[o:].split(":", 1)[0] for o in offsets] == ["user", "assistant", "user"]
    grep = subprocess.run(["grep", "-ril", "--exclude-dir=.git", "zorblex", str(waiting)], capture_output=True,
                          text=True)
    assert grep.stdout.strip() == ""
    rows = recently_deleted.rows(waiting)
    assert rows[0]["kind"] == "forget" and rows[0]["days_left"] == 30 and rows[0]["state"] == "deleted"
    assert recently_deleted.load(waiting)[0]["masked"] == [f"episodes/{WAITING}.md"]
    assert _git(waiting, "status", "--porcelain").strip() == ""


def test_restore_puts_back_what_the_deletion_removed_and_keeps_what_came_since(bank, home):  # noqa: F811
    out = recently_deleted.delete(bank, [GONE], forget=True)
    entry = out["entry"]
    # Something written since, on a page the forget touched.
    path = bank / "entities" / "garden-beds.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body.replace("Raised beds.", "Raised beds, cedar."))
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "later")
    got = recently_deleted.restore(bank, entry)
    assert got["restored"] == 1
    assert (bank / "entities" / "zorblex.md").exists()
    assert "zorblex kettle leaked" in (bank / "episodes" / f"{GONE}.md").read_text()
    assert "cedar" in path.read_text()
    assert recently_deleted.rows(bank) == [] and delete_tombstone.index(bank) is None
    assert _git(bank, "status", "--porcelain").strip() == ""


def test_an_agent_request_waits_for_the_person(bank, home):  # noqa: F811
    out = recently_deleted.request(bank, [GONE], forget=True, by="claude-code")
    assert out["requested"] == 1
    assert (bank / "entities" / "zorblex.md").exists()            # nothing deleted yet
    assert recently_deleted.rows(bank)[0]["state"] == "requested"
    assert recently_deleted.request(bank, [GONE], forget=True, by="claude-code").get("already")
    recently_deleted.dismiss(bank, out["entry"])
    assert recently_deleted.rows(bank) == []
    again = recently_deleted.request(bank, [GONE], forget=True, by="claude-code")
    done = recently_deleted.confirm(bank, again["entry"])
    assert done["deleted"] == 1 and not (bank / "entities" / "zorblex.md").exists()
    assert recently_deleted.rows(bank)[0]["id"] == again["entry"]


def test_the_entry_file_lives_outside_the_bank(bank, home):  # noqa: F811
    recently_deleted.delete(bank, [GONE], forget=False)
    files = list((home / "recently_deleted").glob("*.json"))
    assert len(files) == 1 and json.loads(files[0].read_text())["entries"][0]["kind"] == "delete"
    assert not any(p.name.endswith(".json") and "recently" in p.name for p in bank.rglob("*"))


def test_an_agent_request_names_a_file_in_episodes_never_a_path(bank, home):  # noqa: F811
    """An agent names the conversations; ``ep_<x>/../..`` reached a page outside ``episodes/`` once a folder named
    ``ep_<x>`` existed there (none does today). Neon's review, 2026-12-08."""
    (bank / "episodes" / "ep_x").mkdir()
    assert (bank / "episodes" / "ep_x" / ".." / ".." / "entities" / "zorblex.md").is_file()
    assert recently_deleted.request(bank, ["ep_x/../../entities/zorblex"], forget=True, by="claude-code") == {
        "requested": 0}
    assert recently_deleted.rows(bank) == []
