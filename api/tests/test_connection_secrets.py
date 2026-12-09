from __future__ import annotations

import os
import stat

import pytest

from api.services.connections import secrets as sec


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps the keys in Credential Manager: the tests below")
def test_set_secret_writes_0600_and_exports(home):
    sec.set_secret("OPENAI_API_KEY", "sk-test")
    path = home / sec.SECRETS_FILE_NAME
    assert path.read_text() == "OPENAI_API_KEY=sk-test\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert os.environ["OPENAI_API_KEY"] == "sk-test"
    assert sec.has_secret("OPENAI_API_KEY")


def test_set_secret_replaces_existing_line(home):
    sec.set_secret("OPENAI_API_KEY", "one")
    sec.set_secret("ANTHROPIC_API_KEY", "two")
    sec.set_secret("OPENAI_API_KEY", "three")
    assert sec.load_secrets() == {"OPENAI_API_KEY": "three", "ANTHROPIC_API_KEY": "two"}
    assert os.environ["OPENAI_API_KEY"] == "three"


def test_remove_secret_drops_line_and_env(home):
    sec.set_secret("OPENAI_API_KEY", "one")
    sec.remove_secret("OPENAI_API_KEY")
    assert sec.load_secrets() == {}
    assert "OPENAI_API_KEY" not in os.environ
    assert not sec.has_secret("OPENAI_API_KEY")


def test_load_does_not_override_shell_export(home, monkeypatch):
    (home / sec.SECRETS_FILE_NAME).write_text("OPENAI_API_KEY=from-file\n")
    monkeypatch.setenv("OPENAI_API_KEY", "from-shell")
    sec.load_secrets()
    assert os.environ["OPENAI_API_KEY"] == "from-shell"
    sec.load_secrets(override=True)
    assert os.environ["OPENAI_API_KEY"] == "from-file"


def test_rejects_bad_names_and_newlines(home):
    with pytest.raises(ValueError):
        sec.set_secret("bad name", "x")
    with pytest.raises(ValueError):
        sec.set_secret("OPENAI_API_KEY", "x\ny")


# --- Windows (G187 W5): Credential Manager is the store, secrets.env only with CICADA_SECRETS_STORE=file ---------------

windows = pytest.mark.skipif(os.name != "nt", reason="Credential Manager is Windows'")


@windows
def test_on_windows_a_key_goes_to_credential_manager_and_no_file_is_written(home):
    from api.services import wincred

    sec.set_secret("OPENAI_API_KEY", "sk-test")
    assert not (home / sec.SECRETS_FILE_NAME).exists()
    assert wincred.read(wincred.prefix(home, "env") + "OPENAI_API_KEY") == b"sk-test"
    assert sec.stored() == {"OPENAI_API_KEY": "sk-test"} and os.environ["OPENAI_API_KEY"] == "sk-test"
    assert sec.where("OPENAI_API_KEY") == "file" and sec.location() == "Windows Credential Manager"
    sec.remove_secret("OPENAI_API_KEY")
    assert sec.stored() == {} and wincred.names(wincred.prefix(home, "env")) == []


@windows
def test_on_windows_a_hand_written_secrets_env_is_read_and_moves_in_at_the_next_write(home):
    (home / sec.SECRETS_FILE_NAME).write_text("ANTHROPIC_API_KEY=by-hand\n", encoding="utf-8")
    assert sec.load_secrets() == {"ANTHROPIC_API_KEY": "by-hand"}
    sec.set_secret("OPENAI_API_KEY", "sk-test")
    assert not (home / sec.SECRETS_FILE_NAME).exists()
    assert sec.stored() == {"ANTHROPIC_API_KEY": "by-hand", "OPENAI_API_KEY": "sk-test"}


@windows
def test_on_windows_two_homes_never_read_each_others_keys_and_a_long_value_round_trips(home, tmp_path, monkeypatch):
    token = "x" * 6000 + "end"                      # past one credential's 2,560 bytes: kept in parts
    sec.set_secret("OPENAI_API_KEY", token)
    assert sec.stored()["OPENAI_API_KEY"] == token
    sec.set_secret("OPENAI_API_KEY", "short")       # the parts the shorter value no longer needs go
    from api.services import wincred
    assert wincred.names(wincred.prefix(home, "env")) == ["OPENAI_API_KEY"]
    assert sec.stored()["OPENAI_API_KEY"] == "short"
    other = tmp_path / "other-home"
    other.mkdir()
    monkeypatch.setenv("CICADA_HOME", str(other))
    assert sec.stored() == {}


@windows
def test_on_windows_the_file_store_stays_for_a_server(home, monkeypatch):
    monkeypatch.setenv(sec.STORE_ENV, "file")
    sec.set_secret("OPENAI_API_KEY", "sk-test")
    assert (home / sec.SECRETS_FILE_NAME).read_text(encoding="utf-8") == "OPENAI_API_KEY=sk-test\n"
    assert sec.location().endswith("(0600)")
