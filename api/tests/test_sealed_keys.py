"""G281 (ruling 111d): the saved keys sealed on this computer. The chip is a stand-in here (a script that only opens
what the same "chip" locked), so every system runs these; the last test uses a real Secure Enclave where there is one."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.services.connections import enclave, sealed_keys, secrets

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows keeps the keys in Credential Manager")

REPO = Path(__file__).resolve().parents[2]
NAMES = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "CICADA_NOTION_TOKEN")
CHIP = '''#!{python}
import base64, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
chip = open(os.path.join(here, "chip")).read()
data = sys.stdin.buffer.read() if sys.argv[1] != "available" else b""
if chip == "none": sys.exit(6)
if sys.argv[1] == "make":
    if chip == "broken": sys.exit(4)
    print(json.dumps({{"v": 1, "chip": chip, "sealed": base64.b64encode(data[::-1]).decode()}}))
elif sys.argv[1] == "open":
    locked = json.loads(data)
    open(os.path.join(here, "opens"), "a").write("x")
    if locked["chip"] != chip: sys.exit(4)
    sys.stdout.buffer.write(base64.b64decode(locked["sealed"])[::-1])
'''


class Rig:
    def __init__(self, root: Path):
        self.home, self.tools = root / "home", root / "tools"
        self.home.mkdir(), self.tools.mkdir()
        self.helper = self.tools / "cicada-enclave"
        self.helper.write_text(CHIP.format(python=sys.executable))
        self.helper.chmod(0o755)
        self.chip("this-mac")

    def chip(self, name: str) -> None:
        (self.tools / "chip").write_text(name)
        self.restart()

    def restart(self) -> None:
        sealed_keys.reset_for_tests()
        secrets._kept_names(())      # a new process knows nothing until it reads the keys, as at a start
        for name in NAMES:
            os.environ.pop(name, None)

    def files(self) -> set[str]:
        return {p.name for p in self.home.iterdir() if p.name != ".secrets.lock"}

    def words(self) -> bytes:
        return b"".join(p.read_bytes() for p in self.home.rglob("*") if p.is_file())


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(enclave.BIN_ENV, str(tmp_path / "tools" / "cicada-enclave"))
    for name in NAMES:
        monkeypatch.setenv(name, "x")      # so the suite puts back whatever a test leaves
        monkeypatch.delenv(name)
    yield Rig(tmp_path)
    sealed_keys.reset_for_tests()


KEYS = {"OPENAI_API_KEY": "sk-made-up-one", "CICADA_NOTION_TOKEN": "made-up-token"}


def sealed(rig) -> Rig:
    for name, value in KEYS.items():
        secrets.set_secret(name, value)
    secrets.set_sealed(True)
    rig.restart()
    return rig


def test_off_until_the_person_turns_it_on(rig):
    secrets.set_secret("OPENAI_API_KEY", "sk-made-up-one")
    secrets.settle()
    assert rig.files() == {"secrets.env"}
    assert secrets.seal_state() == {"available": True, "on": False, "problem": None, "names": []}


def test_sealed_no_file_holds_a_key_and_every_reader_finds_it(rig):
    sealed(rig)
    assert rig.files() == {"secrets.age", "secrets.lock.json"}
    assert not any(v.encode() in rig.words() for v in KEYS.values())
    assert all(stat.S_IMODE((rig.home / f).stat().st_mode) == 0o600 for f in rig.files())
    assert secrets.load_secrets() == KEYS and os.environ["OPENAI_API_KEY"] == "sk-made-up-one"
    secrets.set_secret("GEMINI_API_KEY", "g-made-up")
    secrets.remove_secret("OPENAI_API_KEY")
    rig.restart()
    assert secrets.load_secrets() == {"CICADA_NOTION_TOKEN": "made-up-token", "GEMINI_API_KEY": "g-made-up"}
    assert rig.files() == {"secrets.age", "secrets.lock.json"}


def test_neither_child_is_handed_the_opened_keys(rig, monkeypatch):
    seen = []
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (seen.append(k.get("env") or {}), real(*a, **k))[1])
    sealed(rig)
    secrets.load_secrets()
    sealed_keys.reset_for_tests()
    secrets.load_secrets()
    assert len(seen) >= 3 and not any(name in env for env in seen for name in KEYS)


def test_one_process_asks_the_chip_once(rig):
    sealed(rig)
    (rig.tools / "opens").unlink()
    for _ in range(20):
        secrets.load_secrets()
    assert (rig.tools / "opens").read_text() == "x"


def test_off_again_puts_every_key_back(rig):
    sealed(rig)
    assert secrets.set_sealed(False)["on"] is False
    assert rig.files() == {"secrets.env"} and secrets.load_secrets() == KEYS


@pytest.mark.parametrize("chip", ["none", "broken"])
def test_a_chip_that_can_not_seal_changes_nothing(rig, chip):
    secrets.set_secret("OPENAI_API_KEY", "sk-made-up-one")
    before = (rig.home / "secrets.env").read_bytes()
    rig.chip(chip)
    with pytest.raises(sealed_keys.CantSeal):
        secrets.set_sealed(True)
    assert rig.files() == {"secrets.env"} and (rig.home / "secrets.env").read_bytes() == before


def test_the_plain_file_stays_when_another_process_does_not_find_the_same_keys(rig, monkeypatch):
    secrets.set_secret("OPENAI_API_KEY", "sk-made-up-one")
    real = sealed_keys.put

    def torn(path, data):
        real(path, data[:-1] + bytes([data[-1] ^ 1]) if path.name == sealed_keys.SEALED else data)

    monkeypatch.setattr(sealed_keys, "put", torn)
    with pytest.raises(sealed_keys.CantSeal):
        secrets.set_sealed(True)
    assert rig.files() == {"secrets.env"} and secrets.load_secrets() == {"OPENAI_API_KEY": "sk-made-up-one"}


class Crash(BaseException):
    pass


@pytest.mark.parametrize("to", [True, False])
def test_a_crash_at_any_step_of_either_switch_loses_no_key(rig, monkeypatch, to):
    """Stop before the n-th change to a file, for every n, then start again: the keys are all there each time, and the
    switch ends where the person put it or where it was, never with both files."""
    real_put, real_unlink = sealed_keys.put, Path.unlink
    step = 0
    while True:
        for f in rig.home.iterdir():
            real_unlink(f)
        rig.restart()
        for name, value in KEYS.items():
            secrets.set_secret(name, value)
        if not to:
            secrets.set_sealed(True)
        left = [step]

        def due():
            if left[0] == 0:
                raise Crash
            left[0] -= 1

        with monkeypatch.context() as m:
            m.setattr(sealed_keys, "put", lambda p, d: (due(), real_put(p, d))[1])
            m.setattr(Path, "unlink", lambda p, missing_ok=False: (due(), real_unlink(p, missing_ok=missing_ok))[1])
            try:
                secrets.set_sealed(to)
                crashed = False
            except Crash:
                crashed = True
        rig.restart()
        assert secrets.load_secrets() == KEYS, f"step {step}, before the start's clean-up"
        rig.restart()
        secrets.settle()
        assert secrets.load_secrets() == KEYS, f"step {step}"
        assert rig.files() in ({"secrets.env"}, {"secrets.age", "secrets.lock.json"}), f"step {step}"
        if not crashed:
            break
        step += 1
    assert step >= 3


def test_a_file_written_by_hand_beside_the_sealed_one_is_taken_in_at_the_next_start(rig):
    sealed(rig)
    (rig.home / "secrets.env").write_text("GEMINI_API_KEY=g-made-up\nOPENAI_API_KEY=sk-newer\n")
    secrets.settle()
    assert rig.files() == {"secrets.age", "secrets.lock.json"}
    assert secrets.load_secrets() == {**KEYS, "GEMINI_API_KEY": "g-made-up", "OPENAI_API_KEY": "sk-newer"}


# --- they can't be opened ----------------------------------------------------------------------------------------------

def test_on_another_computer_nothing_is_read_as_no_keys_or_written_over(rig):
    sealed(rig)
    before = rig.words()
    rig.chip("another-mac")
    assert secrets.load_secrets() == {} and secrets.locked()
    assert not secrets.has_secret("OPENAI_API_KEY") and secrets.sealed_away("OPENAI_API_KEY")
    assert not secrets.sealed_away("GEMINI_API_KEY")       # never given: an ordinary missing key
    state = secrets.seal_state()
    assert state["problem"] == sealed_keys.LOCKED and state["names"] == sorted(KEYS)
    with pytest.raises(sealed_keys.KeysLocked):
        secrets.set_sealed(False)
    secrets.settle()
    assert rig.words() == before


def test_a_key_pasted_then_works_and_the_old_ones_come_back_if_they_open(rig):
    sealed(rig)
    rig.chip("another-mac")
    secrets.set_secret("OPENAI_API_KEY", "sk-pasted")
    rig.restart()
    secrets.settle()
    assert secrets.load_secrets() == {"OPENAI_API_KEY": "sk-pasted"}
    assert secrets.sealed_away("CICADA_NOTION_TOKEN") and not secrets.sealed_away("OPENAI_API_KEY")
    assert b"sk-pasted" not in rig.words()
    aside = [f for f in rig.files() if f.startswith(sealed_keys.ASIDE)]
    assert len(aside) == 2
    # The chip was only not ready: the keys set aside are the person's again, and the pasted one stays.
    for f in aside:
        shutil.copy(rig.home / f, rig.tools / f)
    rig.chip("this-mac")
    for f in rig.home.iterdir():
        f.unlink()
    secrets.set_secret("OPENAI_API_KEY", "sk-pasted")
    secrets.set_sealed(True)
    for f in aside:
        shutil.copy(rig.tools / f, rig.home / f)
    rig.restart()
    secrets.settle()
    assert secrets.load_secrets() == {"OPENAI_API_KEY": "sk-pasted", "CICADA_NOTION_TOKEN": "made-up-token"}
    assert rig.files() == {"secrets.age", "secrets.lock.json"}


def test_a_key_removed_while_out_of_reach_stays_removed(rig):
    sealed(rig)
    rig.chip("another-mac")
    secrets.remove_secret("CICADA_NOTION_TOKEN")
    assert not secrets.sealed_away("CICADA_NOTION_TOKEN")
    rig.chip("this-mac")
    assert secrets.load_secrets() == {"OPENAI_API_KEY": "sk-made-up-one"}


@pytest.mark.parametrize("damage", ["secrets.age", "secrets.lock.json"])
def test_a_damaged_or_missing_file_is_said_not_read_as_no_keys(rig, damage):
    sealed(rig)
    (rig.home / damage).write_bytes(b"not it")
    assert secrets.load_secrets() == {} and secrets.locked()
    (rig.home / damage).unlink()
    rig.restart()
    assert secrets.load_secrets() == {} and secrets.locked()
    assert secrets.seal_state()["problem"] == sealed_keys.LOCKED


def test_keys_that_open_later_reach_a_running_cicada(rig):
    """A start before the chip is ready: a read due at night finds the key without a restart."""
    sealed(rig)
    (rig.tools / "chip").write_text("not-ready")
    rig.restart()
    assert secrets.load_secrets() == {}
    (rig.tools / "chip").write_text("this-mac")
    sealed_keys._refused.clear()
    thread = secrets.keep_trying(every=0.01)
    thread.join(20)
    assert not thread.is_alive() and os.environ["OPENAI_API_KEY"] == "sk-made-up-one"


# --- the engine and the index -----------------------------------------------------------------------------------------

def test_a_key_out_of_reach_stops_the_read_in_words_and_nothing_reads_instead(rig, monkeypatch):
    from api.config import Settings
    from api.services import engine_readiness, engine_select

    sealed(rig)
    rig.chip("another-mac")
    secrets.load_secrets()                 # as every start does
    monkeypatch.setenv("GEMINI_API_KEY", "g-another-key-he-holds")
    settings = Settings(llm_mode="byok", litellm_model="openai/gpt-5.4-mini")
    resolved, _ = asyncio.run(engine_select.resolve_settings(settings))
    assert resolved.no_engine_reason == engine_select.KEY_LOCKED and engine_select.no_engine(resolved)
    problem = asyncio.run(engine_readiness.scheduled_problem(settings))
    assert problem.code == engine_readiness.KEY_LOCKED and "can't be opened" in problem.with_cli_fix()
    # A plan he chose needs no key, so it reads as before.
    plan, _ = asyncio.run(engine_select.resolve_settings(Settings(llm_mode="agent")))
    assert not engine_select.no_engine(plan)


def test_a_key_out_of_reach_never_changes_the_model_a_memory_is_indexed_with(rig):
    from api.config import Settings
    from api.services import embedding_models

    sealed(rig)
    settings = Settings(embedding_mode="openai")
    secrets.load_secrets()
    with_key = settings.resolved_embedding_model
    rig.chip("another-mac")
    secrets.load_secrets()
    assert settings.resolved_embedding_mode == "openai" and settings.resolved_embedding_model == with_key
    assert embedding_models.is_available(with_key)


# --- the routes -------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(rig, tmp_path, monkeypatch):
    from api.config import get_settings
    from api.main import app

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path / "memory"))
    get_settings.cache_clear()
    yield TestClient(app)
    get_settings.cache_clear()


def test_the_switch_and_the_key_cards_say_it(rig, client):
    secrets.set_secret("OPENAI_API_KEY", "sk-made-up-one")
    assert client.get("/connections/sealed-keys").json() == {"available": True, "on": False, "problem": None, "names": []}
    assert client.put("/connections/sealed-keys", json={"on": True}).json()["on"] is True
    card = client.get("/connections/byok-openai").json()
    assert card["connected"] and card["keyStore"] == "sealed" and "sealed" in card["how"] and "sk-made-up" not in json.dumps(card)
    rig.chip("another-mac")
    state = client.get("/connections/sealed-keys").json()
    assert state["problem"] and state["names"] == ["OpenAI API key"]
    card = client.get("/connections/byok-openai?fresh=true").json()
    assert not card["connected"] and card["detail"].startswith(sealed_keys.LOCKED) and card["keyStore"] == "unopened"
    refused = client.put("/connections/sealed-keys", json={"on": False})
    assert refused.status_code == 409 and refused.json() == {"code": "keys_sealed", "detail": sealed_keys.LOCKED}


def test_a_connection_out_of_reach_asks_to_connect_again(rig, client):
    sealed(rig)
    rig.chip("another-mac")
    rows = {c["id"]: c for c in client.get("/sources/connectors").json()["connectors"]}
    row = next(r for r in rows.values() if r["label"] == "Notion")
    assert row["lastError"] == "The saved sign-in can't be opened on this computer. Connect it again."


def test_another_device_can_not_change_this_computers_seal(rig, client, monkeypatch):
    from api.routers import connections

    monkeypatch.setattr(connections, "request_device", lambda request: "dev_phone")
    assert client.get("/connections/sealed-keys").status_code == 403
    assert client.put("/connections/sealed-keys", json={"on": True}).status_code == 403


def test_only_the_key_module_touches_the_sealed_files():
    users = [p.name for p in (REPO / "api").rglob("*.py") if "tests" not in p.parts and ".venv" not in p.parts
             and "sealed_keys" in p.read_text(encoding="utf-8")]
    assert sorted(users) == ["connections.py", "main.py", "sealed_keys.py", "secrets.py"]


# --- a real chip ------------------------------------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs a Mac with Swift")
def test_the_real_helper_seals_for_this_chip(tmp_path, rig, monkeypatch):
    built = tmp_path / "cicada-enclave"
    subprocess.run(["swiftc", "-o", str(built), str(REPO / "enclave" / "main.swift")], check=True, capture_output=True)
    if subprocess.run([str(built), "available"]).returncode == 6:
        pytest.skip("no Secure Enclave here (a virtual machine)")
    monkeypatch.setenv(enclave.BIN_ENV, str(built))
    sealed(rig)
    assert secrets.load_secrets() == KEYS
    lock = json.loads((rig.home / "secrets.lock.json").read_text())
    assert set(lock["key"]) == {"v", "key", "enc", "sealed"} and lock["names"] == sorted(KEYS)
