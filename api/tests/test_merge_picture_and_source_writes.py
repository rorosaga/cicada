"""Three write-safety defects (G146, G61, G183).

1. A merge that raised part-way left a page naming an uploaded picture that was no longer at its id.
2. Removing a source by list index read the entry outside the page lock, and committed outside it.
3. The Contacts sync rewrote a page's sources without the page lock, so it could drop a source added meanwhile.
"""
from __future__ import annotations

import asyncio
import threading

import pytest
import yaml

from api.config import Settings
from api.routers import entities as entities_router
from api.services import (contacts_local, entity_merge, entity_picture, fact_sources, git_service,
                          markdown_parser, page_lock)

PNG = b"\x89PNG\r\n\x1a\n-made-up-picture-bytes"
MARK = {"kind": "upload", "sha": "3f9a1c0b2d4e", "ext": "png", "added": "2026-09-24"}


def _page(bank, eid: str, **extra) -> None:
    fm = {"name": eid.replace("-", " ").title(), "type": "person", "status": "active", "confidence": 0.8, **extra}
    (bank / "entities").mkdir(parents=True, exist_ok=True)
    (bank / "entities" / f"{eid}.md").write_text(
        f"---\n{yaml.safe_dump(fm, sort_keys=False)}---\n\n## Summary\nA made-up page.\n", encoding="utf-8")


def _upload(bank, eid: str, data: bytes = PNG) -> None:
    path = entity_picture.upload_path(bank, eid, "png")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _picture_ok(bank, eid: str) -> bool:
    """A page that names an upload has that file at its id."""
    path = bank / "entities" / f"{eid}.md"
    if not path.exists():
        return True
    mark = markdown_parser.parse(path).frontmatter.get("picture") or {}
    return mark.get("kind") != "upload" or entity_picture.upload_path(bank, eid, mark["ext"]).is_file()


def _boom(*_a, **_k):
    raise OSError("made-up failure")


# --------------------------------------------------------------------------- 1. the merge's picture


@pytest.mark.parametrize("raises_at", ["_carry_claims", "repoint_references"])
def test_a_merge_that_raises_part_way_leaves_no_page_naming_a_missing_picture(tmp_path, monkeypatch, raises_at):
    _page(tmp_path, "bob-example", picture=MARK)
    _page(tmp_path, "robert-example")
    _upload(tmp_path, "bob-example")
    monkeypatch.setattr(entity_merge, raises_at, _boom)

    with pytest.raises(OSError):
        entity_merge.merge_entities(tmp_path, loser_id="bob-example", winner_id="robert-example")

    assert _picture_ok(tmp_path, "bob-example")
    assert _picture_ok(tmp_path, "robert-example")


def test_a_failed_winner_write_leaves_no_stray_picture(tmp_path, monkeypatch):
    _page(tmp_path, "bob-example", picture=MARK)
    _page(tmp_path, "robert-example")
    _upload(tmp_path, "bob-example")
    monkeypatch.setattr(markdown_parser, "write", _boom)

    with pytest.raises(OSError):
        entity_merge.merge_entities(tmp_path, loser_id="bob-example", winner_id="robert-example")

    assert _picture_ok(tmp_path, "bob-example")
    assert not entity_picture.upload_path(tmp_path, "robert-example", "png").exists()


def test_an_outranked_picture_is_removed_only_with_its_page(tmp_path, monkeypatch):
    _page(tmp_path, "bob-example", picture=MARK)
    _page(tmp_path, "robert-example", picture={"kind": "initials", "added": "2026-09-24"})
    _upload(tmp_path, "bob-example")
    monkeypatch.setattr(entity_merge, "repoint_references", _boom)

    with pytest.raises(OSError):
        entity_merge.merge_entities(tmp_path, loser_id="bob-example", winner_id="robert-example")

    assert _picture_ok(tmp_path, "bob-example")


def test_a_whole_merge_still_moves_the_picture(tmp_path):
    _page(tmp_path, "bob-example", picture=MARK)
    _page(tmp_path, "robert-example")
    _upload(tmp_path, "bob-example")

    out = entity_merge.merge_entities(tmp_path, loser_id="bob-example", winner_id="robert-example")

    assert entity_picture.upload_path(tmp_path, "robert-example", "png").read_bytes() == PNG
    assert not entity_picture.upload_path(tmp_path, "bob-example", "png").exists()
    assert _picture_ok(tmp_path, "robert-example")
    assert {entity_picture.upload_rel("bob-example", "png"),
            entity_picture.upload_rel("robert-example", "png")} <= set(out["paths"])


# --------------------------------------------------------------------------- 2. removing a source


def _git_bank(tmp_path):
    bank = tmp_path / "bank"
    _page(bank, "alpha-project", sources=[
        {"ref": f"https://example.com/{n}", "kind": "url", "added_by": "user", "added_at": "2026-09-01"}
        for n in ("one", "two", "three")])
    git_service._git_sync(bank, "init", "-q")
    git_service._git_sync(bank, "config", "user.email", "test@example.com")
    git_service._git_sync(bank, "config", "user.name", "Test")
    git_service._git_sync(bank, "add", "-A")
    git_service._git_sync(bank, "commit", "-q", "-m", "seed")
    return bank


def _refs(bank) -> list[str]:
    return [s["ref"].rsplit("/", 1)[1] for s in fact_sources.list_sources(bank, "alpha-project")]


def _delete(bank, index: int):
    return asyncio.run(entities_router.delete_entity_source(
        "alpha-project", index, settings=Settings(CICADA_MEMORY_PATH=str(bank))))


def test_a_removal_takes_the_entry_it_read_while_another_removal_runs(tmp_path, monkeypatch):
    """The person removes "two"; another removal of "one" arrives between the route's read and its delete."""
    bank = _git_bank(tmp_path)
    real = fact_sources.delete_source
    other = threading.Thread(target=real, args=(bank, "alpha-project", 0))

    def racing(*args, **kwargs):
        if other.ident is None:
            other.start()
            other.join(0.5)   # it finishes here only if nothing holds the page lock
        return real(*args, **kwargs)

    monkeypatch.setattr(fact_sources, "delete_source", racing)
    _delete(bank, 1)
    other.join(5)

    assert _refs(bank) == ["three"]


def test_the_removal_is_committed_while_the_page_lock_is_held(tmp_path, monkeypatch):
    """Otherwise another page writer can commit the person's removal under its own name (G183)."""
    bank = _git_bank(tmp_path)
    held: list[bool] = []
    for name in ("commit_paths", "commit_touched_sync"):
        real = getattr(git_service, name)

        def seen(*args, _real=real, **kwargs):
            held.append(page_lock.held(bank))
            return _real(*args, **kwargs)

        monkeypatch.setattr(git_service, name, seen)

    _delete(bank, 0)

    assert held == [True]
    assert _refs(bank) == ["two", "three"]
    assert git_service._git_sync(bank, "status", "--porcelain").strip() == ""
    assert "Remove fact source" in git_service._git_sync(bank, "log", "-1", "--format=%B")


# --------------------------------------------------------------------------- 3. the Contacts sync's page write


def test_a_source_added_during_a_contacts_write_is_kept(tmp_path, monkeypatch):
    _page(tmp_path, "bob-example")
    real = contacts_local._apply_card
    other = threading.Thread(target=fact_sources.add_source,
                             args=(tmp_path, "bob-example", "https://example.com/added"))

    def racing(fm, *args, **kwargs):
        other.start()
        other.join(0.5)
        real(fm, *args, **kwargs)

    monkeypatch.setattr(contacts_local, "_apply_card", racing)
    contacts_local._write_page(tmp_path, "bob-example", {"id": "card-1", "has_email": True}, None,
                               bank="test", refused=set(), today="2026-09-01", counts=contacts_local._counts())
    other.join(5)

    refs = [s["ref"] for s in fact_sources.list_sources(tmp_path, "bob-example")]
    assert "https://example.com/added" in refs


def test_a_contacts_entry_removed_during_a_sync_stays_removed(tmp_path):
    _page(tmp_path, "bob-example")
    card = {"id": "card-1", "has_email": True}
    stale: set = set()   # what the sync read when it began, before the person's removal
    contacts_local.remember_removal(tmp_path, "bob-example", {
        "ref": "addressbook://card-1", "predicate": "email", "added_by": contacts_local.ADDED_BY})
    contacts_local._write_page(tmp_path, "bob-example", card, None, bank="test", refused=stale, today="2026-09-01",
                               counts=contacts_local._counts())
    assert fact_sources.list_sources(tmp_path, "bob-example") == []


# --------------------------------------------------------------------------- the rename


def test_a_renamed_pages_picture_follows_it_even_when_the_rename_raises(tmp_path):
    _page(tmp_path, "robert-example", picture=MARK)   # already moved from bob-example by the caller
    page = tmp_path / "entities" / "robert-example.md"
    page.write_text(page.read_text() + "\n```claims\n- [not: closed\n```\n", encoding="utf-8")
    _upload(tmp_path, "bob-example")

    with pytest.raises(Exception):
        entity_merge.rename_references(tmp_path, "bob-example", "Bob Example", "robert-example", "Robert Example")

    assert _picture_ok(tmp_path, "robert-example")
