"""Ruling 111d, stage 1: the password-protected export. What a person could lose, and why they can't: a file that does
not open (it is opened and compared before it is handed over), a password that leaks (never in a log, an argument, an
answer or a file), and a plain zip left behind (it is never on disk)."""
from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from loguru import logger

from api import config
from api.services import sealed_export, sleep_cycle
from api.tests.test_episode_forget import GONE, bank  # noqa: F401 - the shared synthetic bank
from test_bank_trash_export import _client

pyrage = pytest.importorskip("pyrage")
PASSWORD = "placeholder pass phrase é 1"
#: The fixture's number however it is written. Its last four digits alone are also four hex characters, which an export
#: full of git ids holds by chance (dev CI, a0dc93668).
NUMBER = re.compile(rb"555[ ().-]{0,2}0143")


def _files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*"))
            if p.is_file() and not p.is_symlink()}


def _exports(tmp_path) -> list[Path]:
    return list((tmp_path / "_default_cicada_home" / "exports").glob("*"))


def test_the_export_opens_with_the_password_and_holds_every_file(tmp_path, monkeypatch):
    client, root = _client(tmp_path, monkeypatch)
    for i in range(40):
        (root / "banks" / "scratch" / "entities" / f"page-{i}.md").write_text(f"---\ntype: topic\n---\npage {i}\n" * 50)
    before = _files(root / "banks" / "scratch")
    resp = client.post("/banks/scratch/export", json={"password": PASSWORD, "history": True})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-disposition"].endswith('.zip.age"')
    assert resp.content.startswith(b"age-encryption.org/v1\n-> scrypt ")
    assert sealed_export.work_factor(resp.content) >= sealed_export.MIN_LOG_N
    assert b"entities/" not in resp.content, "no file name is readable"

    opened = pyrage.passphrase.decrypt(resp.content, PASSWORD)
    home = tmp_path / "another-home"
    zipfile.ZipFile(io.BytesIO(opened)).extractall(home)
    assert before and _files(home / "scratch") == before, "every file, byte for byte"
    assert not _exports(tmp_path), "neither the zip nor the protected file stays"
    with pytest.raises(pyrage.DecryptError):
        pyrage.passphrase.decrypt(resp.content, PASSWORD + "x")
    with pytest.raises(pyrage.DecryptError):
        pyrage.passphrase.decrypt(resp.content[:-20], PASSWORD)
    config.get_settings.cache_clear()


def test_the_password_is_never_answered_logged_or_put_in_an_argument(tmp_path, monkeypatch, caplog):
    client, _ = _client(tmp_path, monkeypatch)
    lines: list[str] = []
    sink = logger.add(lines.append, level=0)
    caplog.set_level(logging.DEBUG)
    ran: list[tuple] = []
    real = subprocess.Popen
    monkeypatch.setattr(sealed_export.subprocess, "Popen", lambda *a, **k: ran.append((a, k)) or real(*a, **k))
    try:
        assert client.post("/banks/scratch/export", json={"password": PASSWORD}).status_code == 200
        for bad in ("secret-1", "two\nlines of text", "x" * 2000):
            resp = client.post("/banks/scratch/export", json={"password": bad})
            assert resp.status_code == 400 and bad not in resp.text
        for body in (b"secret-2", b'["secret-3"]', b'{"password": 12345678901234}', b""):
            resp = client.post("/banks/scratch/export", content=body)
            assert resp.status_code == 400 and "secret" not in resp.text and "1234" not in resp.text
    finally:
        logger.remove(sink)
    said = "".join(lines) + caplog.text
    assert PASSWORD not in said and "secret-1" not in said
    (args, kwargs), = [(a, k) for a, k in ran if "sealed_export.py" in repr(a)]
    assert PASSWORD not in repr(args) and PASSWORD not in repr(kwargs) and "env" not in kwargs
    config.get_settings.cache_clear()


def test_the_password_is_asked_for_on_this_computer_only(tmp_path, monkeypatch):
    client, _ = _client(tmp_path, monkeypatch)
    resp = client.post("/banks/scratch/export", json={"password": PASSWORD},
                       headers={"Tailscale-User-Login": "bob@example.com"})
    assert resp.status_code == 403 and "computer that keeps" in resp.json()["detail"]
    from api.services import auth

    monkeypatch.setattr(auth, "request_device", lambda request: SimpleNamespace(id="abcd1234"))
    assert client.post("/banks/scratch/export", json={"password": PASSWORD}).status_code == 403
    config.get_settings.cache_clear()


def _program(tmp_path, monkeypatch, body: str) -> None:
    """A stand-in for the child: it writes half a file where the export goes, then does ``body``."""
    script = tmp_path / "child.py"
    script.write_text("import sys\nopen(sys.argv[1], 'wb').write(b'half a file')\n" + body)
    monkeypatch.setattr(sealed_export, "__file__", str(script))


def test_a_failure_says_so_and_leaves_nothing_behind(tmp_path, monkeypatch):
    client, _ = _client(tmp_path, monkeypatch)
    ask = lambda: client.post("/banks/scratch/export", json={"password": PASSWORD})  # noqa: E731
    read = "sys.stdin.buffer.read()\n"
    for body, status, words in (
            (read + "sys.exit(1)", 500, sealed_export.FAILED), (read + "sys.exit(4)", 409, sealed_export.MISSING),
            ("sys.exit(4)", 409, sealed_export.MISSING),                  # gone before it was sent anything
            (read, 500, sealed_export.FAILED),                            # says nothing of what the file holds
            (read + "print('0' * 64)", 500, sealed_export.FAILED)):       # holds something else, or not all of it
        _program(tmp_path, monkeypatch, body)
        resp = ask()
        assert (resp.status_code, resp.json()["detail"]) == (status, words), body
        assert not _exports(tmp_path)
    monkeypatch.setattr(sealed_export, "MAX_BYTES", 100)
    resp = ask()
    assert (resp.status_code, resp.json()["detail"]) == (409, sealed_export.TOO_BIG) and not _exports(tmp_path)
    monkeypatch.setattr(sleep_cycle, "get_sleep_state", lambda: SimpleNamespace(status="running"))
    assert ask().status_code == 409
    config.get_settings.cache_clear()


def test_the_plain_zip_is_never_on_disk(tmp_path, monkeypatch):
    """Not while it is made, and not after a stop in the middle: there is nothing to delete, so nothing a Windows
    program holding a file open could keep there."""
    import tempfile

    from api.services import bank_registry

    client, root = _client(tmp_path, monkeypatch)
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (root / "banks" / "scratch" / "entities" / "big.md").write_bytes(os.urandom(3_000_000))
    real, seen = bank_registry.write_zip, []

    def zips() -> list[Path]:
        return [p for p in tmp_path.rglob("*") if p.is_file() and p.read_bytes()[:2] == b"PK"]

    def watched(root_, name, out, **choice):
        class Out:
            def write(self, data):
                done = out.write(data)
                if len(data) > 1000:
                    seen.append(zips())
                return done

            def flush(self):
                out.flush()
        real(root_, name, Out(), **choice)
        seen.append(zips())

    monkeypatch.setattr(bank_registry, "write_zip", watched)
    assert client.post("/banks/scratch/export", json={"password": PASSWORD}).status_code == 200
    assert len(seen) > 2 and not any(seen) and not zips()

    def stops(root_, name, out, **choice):
        real(root_, name, out, **choice)                      # a whole zip went, and then a page could not be read
        raise PermissionError("held open")

    monkeypatch.setattr(bank_registry, "write_zip", stops)
    resp = client.post("/banks/scratch/export", json={"password": PASSWORD})
    assert (resp.status_code, resp.json()["detail"]) == (500, sealed_export.FAILED)
    assert not zips() and not _exports(tmp_path)
    # The plain export, stopped the same way, leaves no half of itself either.
    with pytest.raises(PermissionError):
        bank_registry.export_zip(root, "scratch", tmp_path / "plain")
    assert not list((tmp_path / "plain").iterdir())
    config.get_settings.cache_clear()


def test_a_file_that_does_not_open_or_costs_too_little_is_never_handed_over(tmp_path, monkeypatch, capsys):
    def sent():
        monkeypatch.setattr(sealed_export.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(PASSWORD.encode() + b"\nzip\nbytes")))

    sent()
    assert sealed_export._child(str(tmp_path / "a.age")) == 0                      # noqa: SLF001
    assert capsys.readouterr().out == hashlib.sha256(b"zip\nbytes").hexdigest()
    assert pyrage.passphrase.decrypt((tmp_path / "a.age").read_bytes(), PASSWORD) == b"zip\nbytes"
    sent()
    monkeypatch.setattr(pyrage.passphrase, "decrypt", lambda data, secret: b"other bytes")
    sealed_export._child(str(tmp_path / "b.age"))                                  # noqa: SLF001
    assert capsys.readouterr().out == hashlib.sha256(b"other bytes").hexdigest(), "which the parent compares"
    cheap = []
    monkeypatch.setattr(pyrage.passphrase, "encrypt",
                        lambda data, secret: cheap.append(1) or b"age-encryption.org/v1\n-> scrypt c2FsdA 12\nx\n")
    sent()
    assert sealed_export._child(str(tmp_path / "c.age")) == 1                      # noqa: SLF001
    assert len(cheap) == sealed_export.ATTEMPTS and not (tmp_path / "c.age").exists()


def test_accents_are_one_password_however_they_were_typed():
    assert sealed_export.clean_password("café placeholder") == sealed_export.clean_password("café placeholder")


def test_the_child_runs_alone_with_this_python(tmp_path):
    """The program needs the standard library and the age library only: no Cicada import, so nothing else is loaded."""
    code = ("import sys; sys.argv=['x']; import runpy; runpy.run_path(%r); "
            "print(any(m == 'api' or m.startswith('api.') for m in sys.modules))" % sealed_export.__file__)
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_the_protected_file_holds_what_the_plain_one_holds_deleted_words_and_numbers_included(
        tmp_path, monkeypatch, bank):  # noqa: F811
    """Neither export is a way round a deletion or a hidden number, and neither differs from the other. A conversation
    deleted in the last 30 days is still in the history (Restore needs it), which the app says; once emptied it is in
    neither. A hidden number's digits are in neither: the bank holds a token."""
    import shutil

    from _modes import rmtree

    from api.services import bank_index, hard_delete, phone_numbers, recently_deleted

    client, root = _client(tmp_path, monkeypatch)
    home = tmp_path / "_default_cicada_home"
    there = root / "banks" / "scratch"
    rmtree(there)                                   # git's objects are read-only, which Windows won't delete
    shutil.copytree(bank, there)
    phone_numbers.set_enabled(True)
    token = next(iter(phone_numbers.mint_many(there, ["+1 202 555 0143"]).values()))
    page = there / "entities" / "bob-example.md"
    page.write_text(f"---\ntype: person\n---\nHis number is {phone_numbers.token(token)}.\n")
    git = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-C", str(there)]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "a page"], check=True)
    bank_index.invalidate()

    def both(at: str) -> tuple[dict, bytes]:
        plain = client.get("/banks/scratch/export?history=true")
        sealed = client.post("/banks/scratch/export", json={"password": PASSWORD, "history": True})
        assert (plain.status_code, sealed.status_code) == (200, 200), (plain.text[:200], sealed.text[:200])
        found = []
        for name, raw in (("plain", plain.content), ("sealed", pyrage.passphrase.decrypt(sealed.content, PASSWORD))):
            out = tmp_path / at / name
            zipfile.ZipFile(io.BytesIO(raw)).extractall(out)
            found.append(_files(out / "scratch"))
        assert found[0] == found[1], "the two exports hold the same files"
        objects = subprocess.run(["git", "-C", str(tmp_path / at / "sealed" / "scratch"), "cat-file",
                                  "--batch-all-objects", "--batch"], capture_output=True, check=True).stdout
        return found[0], objects.lower() + b"".join(found[0].values()).lower()

    entry = recently_deleted.delete(there, [GONE], forget=True)["entry"]
    files, held = both("before")
    assert b"zorblex" in held, "Restore needs it, in the history"
    assert [k for k, v in files.items() if b"zorblex" in v.lower() and not k.startswith(".git/")] == []
    vault = next(home.rglob(phone_numbers.VAULT_FILE))
    assert NUMBER.search(vault.read_bytes()), "the digits are kept, outside the bank"
    assert not NUMBER.search(held) and b"bob-example" in held
    hard_delete.empty(there, [entry])
    _, held = both("after")
    assert b"zorblex" not in held and not NUMBER.search(held)
    config.get_settings.cache_clear()
