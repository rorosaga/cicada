"""Ruling 128 (owner, 2026-12-25): Cicada never asks for, keeps or fills in a password for a site.

The Reddit form that did is gone, and what it kept goes at the first start, by name. Telegram's two-step password (typed
once while linking, passed on, never kept) is the one named exception. Every value here is made up; no network."""
from __future__ import annotations

import ast
import os
import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from loguru import logger

from api import config, main
from api.services import channel_registry, reading_settings, sync_state, ways_in
from api.services.connections import enclave, sealed_keys, secrets
from api.services.connectors import ADAPTERS, reddit

from test_sealed_keys import NAMES, Rig

API = Path(__file__).resolve().parents[1]
MADE_UP = "made-up-Passw0rd-7731"
FORM = {"REDDIT_CLIENT_ID": "made-up-app-id", "REDDIT_CLIENT_SECRET": "made-up-app-secret",
        "REDDIT_USERNAME": "example_user", "REDDIT_PASSWORD": MADE_UP}
OTHER = {"OPENAI_API_KEY": "sk-made-up-one", "CICADA_NOTION_TOKEN": "made-up-token"}
SITE_PASSWORD = re.compile(r"pass[\s_-]*(word|code|phrase|wd)|\bpwd\b|contrase|passwort|kennwort|senha", re.I)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(enclave.BIN_ENV, str(tmp_path / "tools" / "cicada-enclave"))
    for name in (*NAMES, *secrets.RETIRED, *reddit.SECRET_NAMES, reddit.APP_CLIENT_ID_ENV):
        monkeypatch.setenv(name, "x")      # so the suite puts back whatever a test leaves
        monkeypatch.delenv(name)
    yield Rig(tmp_path)
    sealed_keys.reset_for_tests()


@pytest.fixture
def memory(rig, tmp_path, monkeypatch):
    root = tmp_path / "memory"
    (root / "episodes").mkdir(parents=True)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    config.get_settings.cache_clear()
    yield root
    config.get_settings.cache_clear()


@pytest.fixture
def log():
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(str(m)), level=0, backtrace=True, diagnose=True)
    yield lines
    logger.remove(sink)


def _kept(values: dict[str, str]) -> None:
    """What an older version left in the plain file, as its form wrote it."""
    sealed_keys.put(secrets.secrets_path(), sealed_keys.render(values).encode())


def _row(memory: Path) -> dict:
    return {c["id"]: c for c in channel_registry.build_channels(
        memory, telegram_enabled=False, connectors_connected={"reddit": reddit.is_connected()})}["reddit"]


# --- what an older version kept ---------------------------------------------------------------------------------------

def test_the_first_start_removes_the_kept_password_and_nothing_else(memory, rig, log, caplog):
    _kept({**FORM, **OTHER})
    sync_state.record_sync(memory, "reddit", count=7)
    sync_state.record_error(memory, "reddit", "Reddit refused the sign-in.", kind="sign-in")
    with TestClient(main.app) as client:
        assert not any(name in os.environ for name in secrets.RETIRED)
        assert os.environ["OPENAI_API_KEY"] == OTHER["OPENAI_API_KEY"]
        rows = client.get("/sources/channels")
        row = next(c for c in rows.json()["channels"] if c["id"] == "reddit")
        assert row["connected"] is False and row["actions"] == []
        assert row["lastError"] == row["detail"] == reddit.ENDED_WORDS and row["lastErrorCode"] == "other"
        assert row["count"] == 7, "what it brought in stays"
        status = client.get("/sources/connectors/reddit").json()
        assert status["connected"] is False and status["fields"] == [] and status["lastError"] == reddit.ENDED_WORDS
    kept = secrets.stored()
    assert {k: kept[k] for k in OTHER} == OTHER and not set(kept).intersection(FORM)
    assert not any(value.encode() in rig.words() for value in FORM.values())
    said = "".join(log) + caplog.text
    assert "removed what the old form kept" in said and not any(value in said for value in FORM.values())
    # The next start finds nothing to do, and the row still says it.
    log.clear()
    reddit.retire_form()
    assert not log and _row(memory)["last_error"] == reddit.ENDED_WORDS


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps the keys in Credential Manager")
def test_sealed_keys_lose_it_too_at_once_or_as_soon_as_they_open(rig):
    def sealed_with_the_form():
        _kept({**FORM, **OTHER})
        secrets.set_sealed(True)
        rig.restart()

    sealed_with_the_form()
    reddit.retire_form()
    assert not set(secrets.stored()).intersection(FORM) and secrets.stored()["OPENAI_API_KEY"] == OTHER["OPENAI_API_KEY"]
    assert not sealed_keys.names().intersection(FORM) and reddit.ended_words() == reddit.ENDED_WORDS

    secrets.set_sealed(False)
    secrets.remove_secret(reddit.HOW_ENV)
    sealed_with_the_form()
    rig.chip("not-ready")
    reddit.retire_form()
    assert secrets.load_secrets() == {}, "nothing opens, so nothing reads it"
    (rig.tools / "chip").write_text("this-mac")
    sealed_keys._refused.clear()
    thread = secrets.keep_trying(every=0.01, then=reddit.retire_form)
    thread.join(20)
    assert not thread.is_alive() and not set(secrets.stored()).intersection(FORM)
    assert "REDDIT_PASSWORD" not in os.environ and reddit.ended_words() == reddit.ENDED_WORDS


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps the keys in Credential Manager")
def test_a_sealed_pair_set_aside_never_brings_it_back(rig):
    _kept({**FORM, **OTHER})
    secrets.set_sealed(True)
    rig.chip("another-mac")
    secrets.set_secret("GEMINI_API_KEY", "made-up-new")       # the old pair is set aside, unopened
    reddit.retire_form()
    assert not sealed_keys.names().intersection(FORM)
    rig.chip("this-mac")
    assert all(not set(values or {}).intersection(FORM) for _path, values in sealed_keys.set_aside())


def test_a_write_that_was_killed_leaves_no_copy_of_it(rig):
    _kept(OTHER)
    left = rig.home / ".secrets-abc123"
    left.write_text(sealed_keys.render({**FORM, **OTHER}))
    reddit.retire_form()
    assert MADE_UP.encode() not in rig.words() and sealed_keys.parse(left.read_text()) == OTHER


def test_a_store_that_refuses_the_write_never_stops_a_start_or_hands_the_password_on(rig, monkeypatch, log):
    _kept({**FORM, **OTHER})
    monkeypatch.setattr(secrets, "_write", lambda values: (_ for _ in ()).throw(OSError("disk full")))
    reddit.retire_form()
    assert "REDDIT_PASSWORD" not in secrets.load_secrets() and "REDDIT_PASSWORD" not in os.environ
    assert "could not be removed yet" in "".join(log) and MADE_UP not in "".join(log)
    monkeypatch.undo()
    monkeypatch.setenv("CICADA_HOME", str(rig.home))
    reddit.retire_form()
    assert not set(secrets.stored()).intersection(FORM)


def test_a_half_filled_form_goes_with_no_sentence_and_a_reddit_sign_in_outlives_it(rig):
    _kept({"REDDIT_CLIENT_ID": "made-up-app-id"})
    reddit.retire_form()
    assert secrets.stored() == {} and reddit.ended_words() is None

    _kept({**FORM, reddit.HOW_ENV: reddit.HOW_APP, reddit.REFRESH_ENV: "made-up-refresh"})
    reddit.retire_form()
    assert reddit.is_connected() and reddit.ended_words() is None and not set(secrets.stored()).intersection(FORM)


def test_the_row_offers_the_way_that_works_and_the_sentence_ends_with_it(memory, monkeypatch):
    _kept(FORM)
    reddit.retire_form()
    area = ways_in.describe("reddit", memory)
    assert area["line"] == reddit.ENDED_WORDS and area["lineIsAttention"] is True
    assert area["primary"] is None and area["recommended"] == "browser" and {w["kind"] for w in area["ways"]} == {"browser", "file"}
    assert ": " in reddit.ENDED_WORDS and len(reddit.ENDED_WORDS.split(": ")[0]) <= 42, "the row shows its first clause whole"

    monkeypatch.setenv(reddit.APP_CLIENT_ID_ENV, "app-client-id-placeholder")      # a build that can connect Reddit
    row, area = _row(memory), ways_in.describe("reddit", memory)
    assert row["actions"] == ["connect"] and row["last_error"] == reddit.ENDED_CONNECT_WORDS
    assert area["primary"]["action"] == "connect" and area["line"] == reddit.ENDED_CONNECT_WORDS
    secrets.set_secret(reddit.REFRESH_ENV, "made-up-refresh")
    secrets.set_secret(reddit.HOW_ENV, reddit.HOW_APP)
    assert _row(memory)["last_error"] is None and _row(memory)["connected"] is True


@pytest.mark.parametrize("way", ["reddit", "reddit-upvoted", "file", "file again"])
def test_the_sentence_goes_for_good_once_reddit_comes_in_another_way(memory, rig, way):
    client = TestClient(main.app)
    export = {"file": ("reddit-export.csv", b"id,permalink\nabc1,https://www.reddit.com/r/example/comments/abc1/a_post/\n")}
    if way == "file again":
        assert client.post("/sources/upload", files=export).status_code == 200      # all of it is held already
    _kept({**FORM, **OTHER})
    reddit.retire_form()

    def line():
        got = client.get("/sources/channels")
        return next(c for c in got.json()["channels"] if c["id"] == "reddit")["lastError"], got.headers["etag"]

    said, etag = line()
    assert said == reddit.ENDED_WORDS
    # Looking at a file, or turning on another site's list, changes nothing.
    client.put("/reading/settings", json={"savedLists": {"x": True}, "acknowledge": True, "agentEnabled": True})
    client.post("/sources/upload?preview=true", files=export)
    assert line()[0] == reddit.ENDED_WORDS
    before = (memory / "sync_state.json").stat().st_mtime_ns if (memory / "sync_state.json").exists() else 0
    if way.startswith("file"):
        assert client.post("/sources/upload", files=export).status_code == 200
    else:
        assert client.put("/reading/settings", json={"savedLists": {way: True}}).status_code == 200
    now, moved = line()
    assert now is None and moved != etag
    assert (memory / "sync_state.json").stat().st_mtime_ns > before, "an open page is told"
    client.put("/reading/settings", json={"savedLists": {"reddit": False, "reddit-upvoted": False}})
    assert line()[0] is None, "turned off again, it does not come back"
    assert {k: secrets.stored()[k] for k in OTHER} == OTHER


def test_a_list_already_on_never_shows_it_and_it_ends_by_itself(memory, monkeypatch):
    _kept(FORM)
    reddit.retire_form()
    note, _, day = secrets.stored()[reddit.HOW_ENV].partition(" ")
    for age, shown in ((reddit.ENDED_DAYS - 1, True), (reddit.ENDED_DAYS, False)):
        secrets.set_secret(reddit.HOW_ENV, f"{note} {date.fromisoformat(day) - timedelta(days=age)}")
        assert (reddit.ended_words() is not None) is shown
    secrets.set_secret(reddit.HOW_ENV, f"{note} {day}")
    assert reddit.ended_words() == reddit.ENDED_WORDS
    reading_settings.update(agent_enabled_=True, acknowledge=True, saved_lists_={"reddit-upvoted": True})
    assert reddit.ended_words() is None and _row(memory)["last_error"] is None


# --- nothing takes one ------------------------------------------------------------------------------------------------

def test_an_old_client_is_refused_in_words_and_nothing_it_sent_is_kept_or_logged(memory, rig, log, caplog):
    client = TestClient(main.app)
    for body in ({"fields": FORM}, {"fields": {"REDDIT_PASSWORD": MADE_UP}}, {"fields": {"REDDIT_PASSWORD": [MADE_UP]}}):
        got = client.put("/sources/connectors/reddit/credentials", json=body)
        assert got.status_code == 422 and MADE_UP not in got.text, got.text
    assert client.put("/sources/connectors/reddit/credentials", json={"fields": FORM}).json()["detail"] == reddit.REFUSED_WORDS
    # Through another connector's door, and through the store's own.
    assert client.put("/sources/connectors/pinterest/credentials", json={"fields": FORM}).status_code == 422
    with pytest.raises(ValueError) as refused:
        secrets.set_secret("REDDIT_PASSWORD", MADE_UP)
    assert MADE_UP not in str(refused.value)
    assert not set(secrets.stored()).intersection(FORM) and MADE_UP.encode() not in rig.words()
    assert MADE_UP not in "".join(log) + caplog.text


def test_no_connector_declares_a_password_field():
    declared = {f"{cid}: {field['name']} ({field['label']})" for cid, adapter in ADAPTERS.items() for field in adapter.FIELDS
                if SITE_PASSWORD.search(field["name"]) or SITE_PASSWORD.search(field["label"])}
    assert not declared, f"ruling 128: a site is reached by its own sign-in, a token or a file, never its password: {declared}"
    kept = {name for adapter in ADAPTERS.values() for name in adapter.SECRET_NAMES if SITE_PASSWORD.search(name)}
    assert not kept, f"ruling 128: no connector keeps a site's password: {kept}"
    # And none signs in with one: OAuth's password grant.
    grants = [p.name for p in (API / "services").rglob("*.py") if re.search(r"""grant_type["']\s*:\s*["']password""", p.read_text("utf-8"))]
    assert not grants, grants


#: The routes that take a password, and whose it is. Telegram's is the one exception ruling 128 names; the others open a
#: file Cicada made. A new name here is the owner's to add.
PASSWORD_ROUTES = {"chat_sources.py": "Telegram's two-step password, typed once while linking, never kept",
                   "banks.py": "a password-protected export", "memory_file.py": "a .cicada file"}


def test_only_the_named_doors_take_a_password():
    def takes(path: Path) -> bool:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, (ast.arg, ast.Name, ast.Constant)):
                word = node.arg if isinstance(node, ast.arg) else node.id if isinstance(node, ast.Name) else node.value
                if isinstance(word, str) and re.fullmatch(r"\w*(password|passwd|passphrase)\w*", word, re.I):
                    return True
        return False

    assert {p.name for p in (API / "routers").glob("*.py") if takes(p)} == set(PASSWORD_ROUTES)
    # The commands and the tools an agent calls name none at all.
    doors = (API / "cli.py", API / "cli_app.py", API / "services" / "mcp_tools.py", API.parent / "mcp" / "server.py")
    assert not [p.name for p in doors if SITE_PASSWORD.search(p.read_text("utf-8"))]
