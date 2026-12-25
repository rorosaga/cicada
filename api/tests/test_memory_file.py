"""G279 stage 2: a memory as one file, made on one Mac and opened on another. Two made-up computers, each with its own
home and its own memories, through the real routes. What a person could lose, and why they can't: something that stays
behind unsaid, a word they deleted that travels anyway, a memory changed by making or opening a file, a second memory
taken for the first, and a file made to do harm."""
from __future__ import annotations

import functools
import io
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import (bank_index, bank_registry, bring_in_apply, bring_in_remote, delete_tombstone, demo_guard,
                          home_move, memory_file, page_redirects, phone_numbers, recently_deleted, replica_guard,
                          sealed_memory, sleep_cycle, sleep_local)
from api.tests.bring_in_pair import make_pair

pyrage = pytest.importorskip("pyrage")
PASSWORD = "placeholder pass phrase é 1"
NUMBER = "+1 (202) 555-0143"
SAID = "the heron lamp stays in the attic"
LOOSE = "the kettle order is for thursday"


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def _everything(path: Path) -> bytes:
    return subprocess.run(["git", "-C", str(path), "cat-file", "--batch-all-objects", "--batch", "--unordered"],
                          capture_output=True, check=True).stdout


def _tree(folder: Path) -> dict[str, bytes]:
    """Every file but the indexes, which are made again: Windows lets nobody read one while it is open."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*"))
            if p.is_file() and ".git/" not in p.relative_to(folder).as_posix() and ".db" not in p.name}


class Macs:
    """``old`` holds a memory called *work* (the pair's B); ``new`` one called *main* (the pair's A), or none."""

    def __init__(self, tmp: Path, mp):
        self.tmp, self.mp = tmp, mp
        a, b, self.facts = make_pair(tmp / "pair")
        self.root = {"old": tmp / "old", "new": tmp / "new", "fresh": tmp / "fresh"}
        for who, name, source in (("old", "work", b), ("new", "main", a), ("fresh", "main", None)):
            self.be(who)
            bank_registry.create_bank(self.root[who], name, seed_owner=False)
            if source is not None:
                target = self.root[who] / "banks" / name
                shutil.rmtree(target)
                shutil.move(str(source), str(target))
            bank_registry.activate_bank(self.root[who], name)
            bank_registry.ensure_bank_ids(self.root[who])
        self.old, self.new = self.root["old"] / "banks" / "work", self.root["new"] / "banks" / "main"

    def be(self, who: str) -> TestClient:
        self.mp.setenv("CICADA_HOME", str(self.tmp / f"home-{who}"))
        self.mp.setenv("CICADA_MEMORY_PATH", str(self.root[who]))
        config.get_settings.cache_clear()
        home_move._CACHE.clear()   # noqa: SLF001
        bring_in_apply._WCACHE.clear()   # noqa: SLF001
        bank_index.invalidate()
        page_redirects.invalidate()
        return TestClient(main.app, client=("127.0.0.1", 50000))

    def home(self, who: str) -> Path:
        return self.tmp / f"home-{who}"

    def active(self, who: str) -> Path:
        self.be(who)
        return Path(bank_registry.resolve_active_bank_path(self.root[who]))


@pytest.fixture
def macs(tmp_path, monkeypatch):
    for var in ("CICADA_REPLICA_OF", "CICADA_API_BASE", "CICADA_SYNC_PUBLISH", "CICADA_DEVICE_URL"):
        monkeypatch.delenv(var, raising=False)
    replica_guard.thaw()
    monkeypatch.setattr(bring_in_remote, "_JOB", {})
    yield Macs(tmp_path, monkeypatch)
    config.get_settings.cache_clear()


def _lived_in(macs: Macs) -> dict:
    """The old Mac's memory with something of every kind: a number, a deleted thing, a deleted conversation, and words
    that aren't saved in the history yet."""
    macs.be("old")
    bank = macs.old
    tid = phone_numbers.mint_many(bank, [NUMBER])[NUMBER]
    for n, line in ((1, f"user: call me at [number:{tid}]"), (2, f"user: {SAID}")):
        (bank / "episodes" / f"ep_2025-03-01_{n:03d}.md").write_text(
            f"---\nid: ep_2025-03-01_{n:03d}\ntimestamp: '2025-03-01T10:00:00+00:00'\nsource: test\nsession_id: s-{n}\n"
            f"processed: true\n---\n{line}\n", encoding="utf-8")
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "more")
    recently_deleted.delete(bank, ["ep_2025-03-01_002"], forget=False)
    delete_tombstone.add(bank, "rd_one", names=["Quillon Placeholder"])
    (bank / "episodes" / "ep_2025-03-02_001.md").write_text(
        "---\nid: ep_2025-03-02_001\ntimestamp: '2025-03-02T10:00:00+00:00'\nsource: test\nsession_id: s-3\n"
        f"processed: false\n---\nuser: {LOOSE}\n", encoding="utf-8")
    (bank / "here_only.marker").write_text("this Mac's own")
    (bank / ".one_time_step_v1").write_text("done")
    return {"token": tid}


def _make(macs: Macs, **choices) -> bytes:
    resp = macs.be("old").post("/banks/work/export/for-my-mac", json={"password": PASSWORD, **choices})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-disposition"].endswith('.cicada"')
    return resp.content


def _open(client: TestClient, data: bytes, password: str = PASSWORD):
    took = client.post("/memory-files", content=data)
    assert took.status_code == 200, took.text
    return client.post(f"/memory-files/{took.json()['id']}/open", json={"password": password})


def _whole(macs: Macs, who: str) -> dict:
    """All a memory is: its files, its refs, its index and what git says of it."""
    bank = {"old": macs.old, "new": macs.new}[who]
    return {"files": _tree(bank), "refs": _git(bank, "for-each-ref"), "status": _git(bank, "status", "--porcelain"),
            "index": (bank / ".git" / "index").read_bytes()}


# ------------------------------------------------------------------------------------------------- a new Mac

def test_a_new_mac_opens_the_whole_memory_and_the_old_one_is_only_read(macs):
    held = _lived_in(macs)
    _git(macs.old, "status")
    before = _whole(macs, "old")
    data = _make(macs)
    assert _whole(macs, "old") == before, "making the file moved something in the memory"
    assert not list((macs.home("old") / "exports").iterdir()), "nothing is left behind"
    for secret in (b"555", SAID.encode(), LOOSE.encode(), b"entities/", b"work"):
        assert secret not in data, "readable without the password"

    client = macs.be("fresh")
    took = client.post("/memory-files", content=data).json()
    assert took["kind"] == "memory" and took["sealed"] and took["made"]
    wrong = client.post(f"/memory-files/{took['id']}/open", json={"password": PASSWORD + "x"})
    assert wrong.status_code == 422 and wrong.json()["code"] == "wrong_password"
    seen = client.post(f"/memory-files/{took['id']}/open", json={"password": PASSWORD}).json()
    assert seen["can"] == "open" and seen["name"] == "work" and seen["numbers"] == 1 and seen["recentlyDeleted"] == 1
    assert seen["conversations"] == len(list((macs.old / "episodes").glob("ep_*.md")))
    assert client.get("/banks").json()["active"] == "main", "nothing changes before the person says so"

    used = client.post(f"/memory-files/{took['id']}/use", json={"as": "memory"})
    assert used.status_code == 200 and used.json()["active"] == "work", used.text
    there = macs.active("fresh")
    mine = {rel: data_ for rel, data_ in _tree(macs.old).items()
            if rel != "here_only.marker" and rel.split("/")[0] not in bank_registry.DERIVED_ARTIFACTS}
    got = _tree(there)
    assert set(mine) <= set(got) and "here_only.marker" not in got
    assert got[".one_time_step_v1"] == b"done", "a one-time step it went through isn't run again"
    head = _git(there, "log", "--format=%H", "--grep", "Not saved in the history yet", "-1")
    for rel, data_ in mine.items():
        blob = subprocess.run(["git", "-C", str(there), "show", f"{head}:{rel}"], capture_output=True).stdout
        assert blob == data_ or rel == "_state.md", f"{rel}: every file arrives byte for byte"
    assert LOOSE.encode() in got["episodes/ep_2025-03-02_001.md"], "what Sleep had not saved yet came too"
    assert _git(macs.old, "rev-parse", "HEAD") in _git(there, "rev-list", "HEAD"), "the history came"
    assert phone_numbers.reveal(there, [held["token"]]) == {held["token"]: NUMBER}
    assert phone_numbers.mint_many(there, [NUMBER])[NUMBER] == held["token"], "the same key: a number said again matches"
    assert delete_tombstone.index(there).names("about Quillon Placeholder"), "deleted there stays deleted here"
    # Recently Deleted works there as it did here: put back, the words are whole.
    entry = recently_deleted.load(there)[0]
    recently_deleted.restore(there, entry["id"])
    assert SAID in (there / "episodes" / "ep_2025-03-01_002.md").read_text()
    ids = {bank_registry.bank_id(macs.root[w], n) for w, n in (("old", "work"), ("fresh", "work"))}
    assert len(ids) == 2, "two memories from here on"
    assert not list((macs.home("fresh") / "incoming").iterdir())


def test_unticked_means_gone_from_the_file_not_only_from_its_lists(macs):
    held = _lived_in(macs)
    assert SAID.encode() in _everything(macs.old), "the deleted words wait in the history"
    data = _make(macs, numbers=False, recentlyDeleted=False)
    assert SAID.encode() in _everything(macs.old), "and still do on this Mac"
    client = macs.be("fresh")
    seen = _open(client, data).json()
    assert seen["numbers"] == 0 and seen["recentlyDeleted"] == 0
    assert client.post(f"/memory-files/{seen['id']}/use", json={"as": "memory"}).status_code == 200
    there = macs.active("fresh")
    assert SAID.encode() not in _everything(there)
    assert LOOSE.encode() in _everything(there)
    assert recently_deleted.load(there) == [] and phone_numbers.reveal(there, [held["token"]]) == {}


# ------------------------------------------------------------------------------------- a Mac that has a memory

def _follow(client: TestClient) -> dict:
    for thread in list(__import__("threading").enumerate()):
        if thread.name.startswith("bring-in-"):
            thread.join(60)
    return client.get("/sync/bring-in").json()


def test_a_mac_with_a_memory_reviews_it_and_undo_gives_back_the_same_files(macs):
    _lived_in(macs)
    data = _make(macs)
    client = macs.be("new")
    _git(macs.new, "status")
    before = _tree(macs.new)
    seen = _open(client, data).json()
    assert seen["can"] == "bring_in"
    assert client.post(f"/memory-files/{seen['id']}/use", json={"as": "bring_in"}).status_code == 202
    job = _follow(client)
    assert job["state"] == "done", job
    review = job["result"]
    assert review["file"] and review["name"] == "work" and review["device"] is None and review["pairs"]
    assert _tree(macs.new) == before, "a review writes nothing"
    merge = review["mergeId"]
    assert client.post(f"/sync/bring-in/{merge}/apply", json={}).status_code == 202
    job = _follow(client)
    assert job["state"] == "done" and job["result"] == {"state": "done", "followed": None}, job
    texts = b"".join(_tree(macs.new).values())
    assert LOOSE.encode() in texts and b"b-only topic 0" in texts
    assert any(NUMBER in v for v in phone_numbers.reveal(
        macs.new, phone_numbers._read(macs.new.name)["numbers"]).values())   # noqa: SLF001
    assert not (macs.home("new") / "merge" / merge / "b").exists(), "no second copy of the memory stays"

    # The same memory again, newer or not: never brought in twice.
    again = _open(client, data).json()
    assert again["can"] == "beside" and again["why"] == memory_file.SAME

    row = client.get("/sync/bring-in/history").json()["rows"][0]
    assert row["name"] == "work" and row["undoUntil"]
    assert client.post(f"/sync/bring-in/{merge}/undo").status_code == 202
    job = _follow(client)
    assert job["state"] == "done" and job["result"]["sourceRestored"] is None, job
    assert _tree(macs.new) == before
    assert bring_in_remote.retry_pending(macs.new) == 0, "no other computer to tell"
    assert _open(client, data).json()["can"] == "bring_in", "undone: it can come in again"


def test_closing_the_review_leaves_nothing(macs):
    data = _make(macs)
    client = macs.be("new")
    seen = _open(client, data).json()
    client.post(f"/memory-files/{seen['id']}/use", json={"as": "bring_in"})
    merge = _follow(client)["result"]["mergeId"]
    assert client.post(f"/sync/bring-in/{merge}/cancel").json() == {"cancelled": True}
    assert not (macs.home("new") / "merge" / merge).exists()
    other = _open(client, data).json()
    assert client.delete(f"/memory-files/{other['id']}").status_code == 200
    assert client.post(f"/memory-files/{other['id']}/use", json={"as": "memory"}).status_code == 404
    assert not list((macs.home("new") / "incoming").iterdir())


def test_a_copy_of_this_memory_opens_only_beside_it(macs):
    data = _make(macs)
    client = macs.be("old")
    seen = _open(client, data).json()
    assert seen["can"] == "beside" and seen["why"] == memory_file.SAME
    used = client.post(f"/memory-files/{seen['id']}/use", json={"as": "memory"}).json()
    assert used["active"] == "work-2" and {b["name"] for b in used["banks"]} >= {"work", "work-2"}


# --------------------------------------------------------------------------------------------- refusals

def test_a_file_is_made_and_opened_only_on_this_computer_and_never_during_sleep(macs, monkeypatch):
    client = macs.be("old")
    assert client.post("/banks/work/export/for-my-mac", json={}).status_code == 400
    assert client.post("/banks/work/export/for-my-mac", json={"password": "short"}).status_code == 400
    assert client.post("/banks/ghost/export/for-my-mac", json={"password": PASSWORD}).status_code == 404
    away = TestClient(main.app, client=("100.64.0.9", 50000))
    for method, path in (("POST", "/banks/work/export/for-my-mac"), ("POST", "/memory-files"),
                         ("POST", "/memory-files/0123456789abcdef/open"), ("POST", "/memory-files/0123456789abcdef/use"),
                         ("DELETE", "/memory-files/0123456789abcdef")):
        assert away.request(method, path, json={"password": PASSWORD}).status_code == 403, path
    data = _make(macs)
    seen = _open(client, data).json()
    monkeypatch.setattr(sleep_cycle, "get_sleep_state", lambda: SimpleNamespace(status="running"))
    assert client.post("/banks/work/export/for-my-mac", json={"password": PASSWORD}).status_code == 409
    assert client.post(f"/memory-files/{seen['id']}/use", json={"as": "memory"}).status_code == 409


def test_the_demo_memory_neither_goes_nor_takes_one_in(macs, monkeypatch):
    data = _make(macs)
    monkeypatch.setattr(demo_guard, "is_demo", lambda p: p is not None and Path(p).name in ("main", "work"))
    assert macs.be("old").post("/banks/work/export/for-my-mac", json={"password": PASSWORD}).status_code == 409
    assert _open(macs.be("new"), data).json()["can"] == "open", "beside the demo, never into it"


def _outer(**header) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("cicada.json", json.dumps({"cicada_memory": 1, "for": "own_mac", **header}))
        zf.writestr("key.age", b"x")
        zf.writestr("memory.age", b"x")
    return out.getvalue()


@pytest.mark.parametrize("data,code", [
    (b"", "not_ours"), (b"hello", "not_ours"), (b"PK\x03\x04" + b"\0" * 80, "not_ours"),
    (_outer(cicada_memory=2), "newer"), (_outer(**{"for": "a group"}), "newer"), (_outer(cicada_memory="1"), "not_ours"),
], ids=["empty", "words", "cut-zip", "newer", "for-a-group", "no-number"])      # a zip's own bytes hold the second it was made
def test_what_is_not_one_is_refused_before_a_password(macs, data, code):
    client = macs.be("new")
    resp = client.post("/memory-files", content=data)
    assert resp.status_code >= 400 and resp.json()["code"] == code, resp.text
    assert not list((macs.home("new") / "incoming").iterdir())


# ------------------------------------------------------------------------------------------ a file made to do harm

@functools.cache
def _one_key():
    """A file's own key behind the password, made once: the password's cost is the library's second, not what is tested."""
    key = pyrage.x25519.Identity.generate()
    return key.to_public(), pyrage.passphrase.encrypt(str(key).encode(), PASSWORD)


def _seal(inner: bytes) -> bytes:
    to, key = _one_key()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr(sealed_memory.HEADER, json.dumps({"cicada_memory": 1, "for": "own_mac"}))
        zf.writestr(sealed_memory.KEY, key)
        zf.writestr(sealed_memory.MEMORY, pyrage.encrypt(inner, [to]))
    return out.getvalue()


def _inner(repo: Path, outside: dict | None = None, **changes) -> bytes:
    import hashlib

    bundle = subprocess.run(["git", "-C", str(repo), "bundle", "create", "-q", "-", "HEAD"], capture_output=True,
                            check=True).stdout
    beside = json.dumps(outside or {}).encode()
    parts = {n: {"size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in
             (("history.bundle", bundle), ("outside.json", beside))}
    contents = {"format": 1, "for": "own_mac", "memory": {"name": "work", "id": "ab" * 16},
                "head": _git(repo, "rev-parse", "HEAD"), "parts": parts, **changes}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("history.bundle", bundle)
        zf.writestr("outside.json", beside)
        zf.writestr("contents.json", json.dumps(contents))
        zf.writestr("later-part.bin", b"from a newer Cicada")
    return out.getvalue()


def _repo(tmp: Path) -> Path:
    repo = tmp / f"repo-{os.urandom(4).hex()}"
    (repo / "entities").mkdir(parents=True)
    (repo / "entities" / "alpha-project.md").write_text("---\ntype: project\nname: Alpha\n---\nx\n")
    _git(tmp, "init", "-q", "-b", "main", str(repo))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "seed")
    return repo


def test_a_part_it_does_not_know_is_named(macs, tmp_path):
    seen = _open(macs.be("new"), _seal(_inner(_repo(tmp_path)))).json()
    assert seen["unknown"] == ["later-part.bin"] and seen["pages"] == 1


def test_links_nested_repositories_wrong_sums_and_cut_files_open_nothing(macs, tmp_path):
    client = macs.be("new")
    secret = tmp_path / "secret.txt"
    secret.write_text("not for a memory")
    before = _tree(macs.new)

    linked = _repo(tmp_path)
    os.symlink(secret, linked / "entities" / "linked.md")
    _git(linked, "add", "-A")
    _git(linked, "commit", "-qm", "link")
    nested = _repo(tmp_path)
    _git(nested, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},entities/inner")
    _git(nested, "commit", "-qm", "nested")
    good = _repo(tmp_path)
    whole = _seal(_inner(good))
    bad = {
        "a link": _seal(_inner(linked)),
        "a nested repository": _seal(_inner(nested)),
        "another head": _seal(_inner(good, head="2" * 40)),
        "a wrong sum": _seal(_inner(good, parts={
            "history.bundle": {"size": 1, "sha256": "0" * 64}, "outside.json": {"size": 2, "sha256": "0" * 64}})),
        "no list of parts": _seal(_inner(good, parts=None)),
        "not a zip inside": _seal(b"hello"),
    }
    cut = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(whole)) as src, zipfile.ZipFile(cut, "w") as dst:
        for n in src.namelist():
            dst.writestr(n, src.read(n)[:-40] if n == "memory.age" else src.read(n))
    bad["cut short"] = cut.getvalue()
    for what, data in bad.items():
        resp = _open(client, data)
        assert resp.status_code == 422 and resp.json()["code"] != "wrong_password", (what, resp.text)
        assert str(tmp_path) not in resp.text
        assert not list((macs.home("new") / "incoming").iterdir()), what
    assert _tree(macs.new) == before and client.get("/banks").json()["active"] == "main"


def test_a_key_that_would_eat_the_computers_memory_is_not_tried(macs, tmp_path):
    data = _seal(b"x")
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for n in src.namelist():
            raw = src.read(n)
            if n == "key.age":
                cost = sealed_memory.cost(raw)
                raw = raw.replace(f" {cost}\n".encode(), b" 30\n", 1)
            dst.writestr(n, raw)
    resp = _open(macs.be("new"), out.getvalue())
    assert resp.status_code == 422 and resp.json()["code"] == "damaged"


def test_what_travels_beside_the_memory_is_held_to_its_shape(tmp_path):
    good = {"id": "rd_0123456789ab", "state": "deleted", "expires": "2026-12-30", "episodes": ["ep_2025-03-01_002"],
            "commits": ["a" * 40]}
    clean = memory_file._clean_outside({   # noqa: SLF001
        "numbers": {"key": "QUFB", "numbers": {"abcdefghij": {"forms": [NUMBER]}}},
        "deletedList": {"key": "no", "items": [{"h": "x"}]},
        "recentlyDeleted": [good, {**good, "episodes": ["../../secret"]}, {**good, "id": "../x"},
                            {**good, "commits": ["--output=x"]}, "x"]})
    assert clean == {"numbers": None, "deletedList": None, "recentlyDeleted": [good]}


# --------------------------------------------------------------------------------- exports from before this file

@pytest.mark.parametrize("protected", [False, True])
@pytest.mark.parametrize("history", [False, True])
def test_an_older_export_opens_too(macs, history, protected):
    _lived_in(macs)
    client = macs.be("old")
    data = (client.post("/banks/work/export", json={"password": PASSWORD, "history": history}) if protected
            else client.get(f"/banks/work/export?history={str(history).lower()}")).content
    client = macs.be("fresh")
    seen = _open(client, data, PASSWORD if protected else "").json()
    assert seen["can"] == "open" and seen["name"] == "work", seen
    assert client.post(f"/memory-files/{seen['id']}/use", json={"as": "memory"}).status_code == 200
    there = macs.active("fresh")
    assert LOOSE.encode() in b"".join(_tree(there).values())
    head = _git(macs.old, "rev-parse", "HEAD")
    assert (head in _git(there, "rev-list", "HEAD")) is history


def test_an_older_export_brings_no_settings_hooks_or_paths_outside(macs, tmp_path):
    ran = tmp_path / "ran"
    repo = _repo(tmp_path)
    (repo / ".git" / "hooks").mkdir(exist_ok=True)
    for hook in ("post-checkout", "post-commit", "pre-commit", "reference-transaction"):
        (repo / ".git" / "hooks" / hook).write_text(f"#!/bin/sh\ntouch {ran}\n")
        (repo / ".git" / "hooks" / hook).chmod(0o755)
    with (repo / ".git" / "config").open("a") as fh:
        fh.write(f'[core]\n\tfsmonitor = "touch {ran}"\n\tsshCommand = "touch {ran}"\n[uploadpack]\n'
                 f'\tpackObjectsHook = "touch {ran}"\n')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for p in sorted(repo.rglob("*")):
            if p.is_file():
                zf.write(p, f"work/{p.relative_to(repo).as_posix()}")
        zf.writestr("work/../../outside.md", "x")
        zf.writestr("work/entities/../../../outside.md", "x")
        zf.writestr("work/.GIT/config", "x")
        zf.writestr("work/.git/objects/info/alternates", "/tmp\n")
        link = zipfile.ZipInfo("work/entities/link.md")
        link.external_attr = 0o120777 << 16
        zf.writestr(link, "/etc/hosts")
    client = macs.be("fresh")
    seen = _open(client, out.getvalue(), "").json()
    assert client.post(f"/memory-files/{seen['id']}/use", json={"as": "memory"}).status_code == 200
    there = macs.active("fresh")
    assert not ran.exists(), "nothing in the file ran"
    assert not list(tmp_path.rglob("outside.md")) and not (there / "entities" / "link.md").exists()
    config_text = (there / ".git" / "config").read_text()
    assert "fsmonitor" not in config_text and "packObjectsHook" not in config_text
    assert not (there / ".git" / "objects" / "info" / "alternates").exists()


def test_a_file_nobody_answered_goes_within_a_day(macs):
    macs.be("new")
    file_id, path = memory_file.begin()
    path.write_bytes(b"x")
    memory_file.sweep()
    assert path.exists()
    os.utime(path.parent, (0, 0))
    assert memory_file.sweep() == 1 and not path.parent.exists()
    assert sleep_local.bank_key(macs.new)   # the memory itself is where it was
