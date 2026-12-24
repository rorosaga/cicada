"""Ruling 119 (5): Memories in full: people, pages, files and saves apart, the files of the project's own folder, and Take
out that can be taken back exactly. Synthetic data only."""
import base64
import hashlib

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank, _entity
from api import config, main
from api.services import (bank_index, episode_staging, folder_source, handshake, markdown_parser, project_ownership,
                          search_index)

ALPHA = "alpha-project"


@pytest.fixture
def client(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setattr(handshake, "local_timezone", lambda: "UTC")
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app), memory
    config.get_settings.cache_clear()


def _pages(c):
    bank_index.invalidate()
    r = c.get(f"/projects/{ALPHA}/timeline")
    assert r.status_code == 200, r.text
    return {p["id"]: p for p in r.json()["pages"]}


def _post(c, door, **body):
    r = c.post(f"/projects/{ALPHA}/{door}", json=body)
    assert r.status_code == 200, r.text
    bank_index.invalidate()
    return r.json()["action"]


def _fm(memory):
    return markdown_parser.parse(memory / "entities" / f"{ALPHA}.md").frontmatter


def _folder(memory, *names, project=ALPHA, label="Bench notes"):
    folder = folder_source.register(memory, label=label, path=f"/made-up/{label}", project_id=project)
    files = []
    for i, name in enumerate(names):
        raw = f"# {name}\nThe tray is {i + 12} cm wide.\n".encode()
        files.append(folder_source.IncomingFile(relpath=name, mtime=1_790_000_000.0 + i * 86_400,
                                                sha256=hashlib.sha256(raw).hexdigest(), content_b64=base64.b64encode(raw).decode()))
    folder_source.sync(memory, folder, files, [], preview=False)
    bank_index.invalidate()
    return folder


def test_every_memory_is_in_its_group(client):
    c, memory = client
    for eid, extra in {"dana-example": {"type": "person"},
                       "tray-example": {"type": "tool"},
                       "book-example": {"type": "media", "media": {"kind": "book"}},
                       "teardown-example": {"type": "media", "origin": "added-media", "media": {"kind": "file", "media_type": "video"}},
                       "talk-example": {"type": "media", "origin": "youtube-likes", "media": {"media_type": "youtube", "url": "https://example.com/v"}},
                       "post-example": {"type": "media", "origin": "chrome", "media": {"media_type": "link", "url": "https://example.com/p"}}}.items():
        _entity(memory, eid, name=eid.replace("-", " ").title(), **extra)
        _post(c, "pages", entity=eid)
    rows = _pages(c)
    assert {e: rows[e]["group"] for e in ("dana-example", "tray-example", "book-example", "teardown-example", "talk-example",
                                          "post-example")} == {
        "dana-example": "people", "tray-example": "pages", "book-example": "pages", "teardown-example": "files",
        "talk-example": "saves", "post-example": "saves"}
    assert rows["talk-example"]["origin"] == "youtube-likes" and rows["tray-example"]["origin"] is None


def test_a_folder_s_files_are_the_project_s_newest_first(client):
    c, memory = client
    _folder(memory, "tray-sizes.md", "notes/camera.md")
    _folder(memory, "elsewhere.md", project="beta-project", label="Other notes")
    files = [p for p in _pages(c).values() if p["group"] == "files"]
    assert [p["name"] for p in files] == ["camera.md", "tray-sizes.md"], "another project's folder shows nothing here"
    assert all(p["folder"] == "Bench notes" and p["episodeId"] == p["id"] and p["by"] is None for p in files)
    assert [p["lastSeen"] for p in files] == ["2026-09-22", "2026-09-21"]


def test_the_agent_whose_edit_the_words_are_is_named(client):
    c, memory = client
    _folder(memory, "tray-sizes.md")
    row = next(p for p in _pages(c).values() if p["group"] == "files")
    path = next((memory / "episodes").rglob(f"{row['id']}.md"))
    parsed = markdown_parser.parse(path)
    parsed.frontmatter[episode_staging.CONTRIBUTIONS_KEY] = [
        {"harness": "claude-code", "at": "2026-09-21T10:00:00Z", "content_hash": parsed.frontmatter["content_hash"]}]
    markdown_parser.write(path, parsed.frontmatter, parsed.body)
    assert _pages(c)[row["id"]]["by"] == "claude-code"


def test_a_file_taken_out_stays_out_and_comes_back(client):
    c, memory = client
    folder = _folder(memory, "tray-sizes.md", "camera.md")
    ep = next(p["id"] for p in _pages(c).values() if p["name"] == "tray-sizes.md")
    before = _fm(memory)
    assert _post(c, "conversations", episode=ep, remove=True) == "untied"
    assert [p["name"] for p in _pages(c).values() if p["group"] == "files"] == ["camera.md"]
    raw = b"# tray-sizes.md\nThe tray is 40 cm wide now.\n"
    folder_source.sync(memory, folder, [folder_source.IncomingFile(
        relpath="tray-sizes.md", mtime=1_791_000_000.0, sha256=hashlib.sha256(raw).hexdigest(),
        content_b64=base64.b64encode(raw).decode())], [], preview=False)
    assert ep not in _pages(c), "an edit of the file does not bring it back"
    assert _post(c, "conversations", episode=ep, undo=True) == "tied"
    assert ep in _pages(c)
    after = _fm(memory)
    assert [after.get(k) for k in ("conversations_added", "conversations_removed")] == [
        before.get(k) for k in ("conversations_added", "conversations_removed")], "Undo leaves no tie of the person's behind"


def test_undo_gives_an_agent_s_page_back_as_the_agent_s(client):
    c, memory = client
    _entity(memory, "tray-example", name="Tray Example", type="tool")
    project_ownership.tie_page(memory, ALPHA, "tray-example", by="claude-code", reason="It holds the parts.")
    before = _pages(c)["tray-example"]
    assert before["tie"] == "agent"
    assert _post(c, "pages", entity="tray-example", remove=True) == "removed"
    assert "tray-example" not in _pages(c)
    with pytest.raises(project_ownership.OwnershipError):
        project_ownership.tie_page(memory, ALPHA, "tray-example", by="claude-code")
    assert _post(c, "pages", entity="tray-example", undo=True) == "added"
    assert _pages(c)["tray-example"] == before
    assert _post(c, "pages", entity="tray-example", undo=True) == "unchanged", "nothing to take back"
    # The person's own tie comes back as theirs, and Add after Take out is still a plain Add.
    _post(c, "pages", entity="tray-example")
    assert _pages(c)["tray-example"]["tie"] == "user"
    _post(c, "pages", entity="tray-example", remove=True)
    _post(c, "pages", entity="tray-example", undo=True)
    assert _pages(c)["tray-example"]["tie"] == "user"
    _post(c, "pages", entity="tray-example", remove=True)
    _post(c, "pages", entity="tray-example")
    assert "entities_removed" not in _fm(memory)


def test_the_page_hears_of_a_folder_given_to_it(client):
    c, memory = client
    _folder(memory, "tray-sizes.md", project="beta-project")
    assert search_index.ensure_fresh(memory, wait=True, max_age_s=0) == "ready"   # no ETag while the word index builds
    etag = c.get(f"/projects/{ALPHA}/timeline").headers["etag"]
    folder_source.register(memory, label="Bench notes", path="/made-up/Bench notes", project_id=ALPHA)
    r = c.get(f"/projects/{ALPHA}/timeline", headers={"If-None-Match": etag})
    assert r.status_code == 200 and any(p["group"] == "files" for p in r.json()["pages"])
