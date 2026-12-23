"""G283, ruling 115: what Cicada asked its models, kept sealed on this computer. Invented values only."""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.config import Settings
from api.services import (demo_guard, hard_delete, providers, recently_deleted, sensitive_flags, trace_seal,
                          training_record as tr)
from api.tests._modes import has_mode
from api.tests.test_episode_forget import GONE, OTHER, _git, bank  # noqa: F401

SAID = "the violet heron keeps nine ledgers under the stairs"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _clean():
    yield
    tr.flush()
    tr._recent.clear()
    tr._missed = 0


@pytest.fixture
def on():
    tr.turn_on()


def _settings(memory: Path) -> Settings:
    return Settings(_env_file=None, llm_mode="byok", litellm_model="gpt-5.4-mini", CICADA_MEMORY_ROOT=memory)


def _answer(content: str):
    return SimpleNamespace(model="gpt-5.4-mini", usage=SimpleNamespace(prompt_tokens=11, completion_tokens=3),
                           choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=content))])


def _call(memory: Path, words: str, reply: str = "{}", *, system: str = "Answer in JSON.", stage: str = "extraction", **kw):
    fn = providers.resolve_llm_fn(_settings(memory), completion=lambda **_: _answer(reply), stage=stage, sink=lambda _e: None)
    return fn(messages=[{"role": "system", "content": system}, {"role": "user", "content": words}], **kw)


def _kept(memory: Path) -> list[dict]:
    return list(tr.records(memory))


def _all_words(memory: Path) -> str:
    return json.dumps(_kept(memory), ensure_ascii=False)


def test_off_by_default_and_nothing_is_made(bank):  # noqa: F811
    _call(bank, SAID)
    tr.flush()
    assert not tr.folder().exists() and tr.status() == {
        "on": False, "records": 0, "since": None, "bytes": 0, "max_bytes": tr.MAX_BYTES, "stopped": None, "missed": 0}


def test_a_call_is_kept_whole_and_sealed(bank, on):  # noqa: F811
    with tr.about(episodes=[OTHER], pages=["owner-a"]):
        _call(bank, SAID, '{"a": 1}', response_format={"type": "json_object"}, temperature=0)
        _call(bank, "a second call", '{"b": 2}')
    first, second = _kept(bank)
    assert first["input"] == [{"role": "system", "content": "Answer in JSON."}, {"role": "user", "content": SAID}]
    assert first["output"] == {"content": '{"a": 1}', "finish_reason": "stop"}
    assert (first["stage"], first["model"], first["engine"]) == ("extraction", "gpt-5.4-mini", "litellm")
    assert first["about"] == {"episodes": [OTHER], "pages": ["owner-a"]}
    assert first["options"] == {"response_format": {"type": "json_object"}, "temperature": 0}
    assert first["tokens"]["input_tokens"] == 11 and first["duration_ms"] >= 0 and first["cicada"]["version"]
    assert first["prompt"] == second["prompt"]           # the same system text: one prompt version, stored once
    path = tr.bank_file(bank)
    # Windows keeps no mode bits: there the seal protects it, its key in Credential Manager (`trace_keys.provider`).
    assert has_mode(path, 0o600) and has_mode(tr.folder(), 0o700)
    raw = path.read_bytes()
    assert b"heron" not in raw and b"owner-a" not in raw and OTHER.encode() not in raw


def test_every_engine_family_is_kept(bank, on):  # noqa: F811
    async def acompletion(**_kw):
        return _answer("async")

    fn = providers.resolve_llm_fn(_settings(bank), completion=acompletion, stage="merge", sink=lambda _e: None)
    asyncio.run(fn(messages=[{"role": "user", "content": "x"}]))
    envelope = {"type": "result", "subtype": "success", "is_error": False, "result": "plan", "usage": {}, "modelUsage": {}}
    plan = Settings(_env_file=None, llm_mode="agent", agent_model="sonnet", CICADA_MEMORY_ROOT=bank)
    from api.services.connections.base import CliResult

    runner = lambda *_a, **_k: CliResult(0, json.dumps(envelope), "")  # noqa: E731
    providers.resolve_llm_fn(plan, stage="ask", runner=runner, sink=lambda _e: None, is_async=False)(
        messages=[{"role": "user", "content": "y"}])
    assert [(r["stage"], r["engine"], r["output"]["content"]) for r in _kept(bank)] == [
        ("merge", "litellm", "async"), ("ask", "claude-cli", "plan")]


def test_a_failed_call_keeps_no_words(bank, on):  # noqa: F811
    def boom(**_kw):
        raise TimeoutError

    with pytest.raises(TimeoutError):
        providers.resolve_llm_fn(_settings(bank), completion=boom, sink=lambda _e: None)(
            messages=[{"role": "user", "content": SAID}])
    (row,) = _kept(bank)
    assert row["error"] == "TimeoutError" and row["input"] is None and "heron" not in json.dumps(row)


def test_a_record_that_cannot_be_written_never_reaches_the_call(bank, on, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tr, "_write", lambda _batch: (_ for _ in ()).throw(OSError("disk")))
    assert _call(bank, SAID).choices[0].message.content == "{}"
    monkeypatch.setattr(tr, "_held", lambda _v: 1 / 0)
    assert _call(bank, SAID).choices[0].message.content == "{}"
    assert tr.status()["missed"] == 1


def test_a_slow_disk_never_holds_the_call(bank, on, monkeypatch):  # noqa: F811
    real = tr._write
    monkeypatch.setattr(tr, "_write", lambda batch: (time.sleep(0.5), real(batch)))
    began = time.perf_counter()
    for _ in range(5):
        _call(bank, SAID)
    assert time.perf_counter() - began < 0.4
    assert len(_kept(bank)) == 5


def test_full_says_so_and_keeps_what_it_has(bank, on, monkeypatch):  # noqa: F811
    _call(bank, "first")
    tr.flush()
    monkeypatch.setattr(tr, "MAX_BYTES", tr.size())
    _call(bank, "second")
    assert [r["input"][1]["content"] for r in _kept(bank)] == ["first"]
    assert tr.status()["stopped"] == "full" and tr.status()["missed"] == 1


def test_a_picture_is_a_size_and_a_hash(bank, on):  # noqa: F811
    _call(bank, [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + "QUJD" * 500}}])
    assert "QUJDQUJD" not in _all_words(bank) and "[picture," in _all_words(bank)


def test_never_a_demo_bank(bank, on):  # noqa: F811
    demo_guard.write_manifest(bank)
    _call(bank, SAID)
    tr.flush()
    assert not tr.bank_file(bank).exists()


def test_turning_it_off_keeps_and_wipe_removes_all_of_it(bank, on):  # noqa: F811
    _call(bank, SAID)
    tr.flush()
    tr.turn_off()
    _call(bank, "after")
    assert len(_kept(bank)) == 1
    tr.wipe()
    assert not tr.folder().exists() and tr.keys().load() is None


# --------------------------------------------------------------------------- deletes


def _fill(memory: Path) -> None:
    """Every way the forgotten conversation's words reach a call, and two calls that hold none of them."""
    with tr.about(episodes=[GONE]):
        _call(memory, "nothing that repeats it", '{"entities": []}')
    _call(memory, "Page: Zorblex. Type: company.", stage="merge")
    _call(memory, "What leaked?", json.dumps({"answer": "You said:\n\"the zorblex kettle leaked\" that day"}), stage="ask")
    _call(memory, "x", system="Known pages: Zorblex kettles", stage="in_short")
    _call(memory, "user: the garden beds by the path")
    with tr.about(episodes=[OTHER]):
        _call(memory, "tea", stage="ask")
    tr.flush()


def _clean_of_it(memory: Path) -> None:
    words = _all_words(memory).casefold()
    assert "zorblex" not in words and "leaked" not in words and GONE not in words
    db = tr.private_store.connect(str(tr.bank_file(memory)))
    key = tr._key()
    for pid, body in db.execute("SELECT id, body FROM prompts"):
        assert "zorblex" not in str(tr._open(key, body, f"prompt/{pid}")).casefold()
    assert db.execute("SELECT COUNT(*) FROM forgets").fetchone() == (0,)
    db.close()
    assert [r["input"][1]["content"] for r in _kept(memory)] == ["user: the garden beds by the path", "tea"]


def test_a_delete_reaches_it_at_once(bank, on):  # noqa: F811
    _fill(bank)
    recently_deleted.delete(bank, [GONE], forget=True)
    _clean_of_it(bank)


def test_a_hard_delete_leaves_none_of_the_words(bank, on):  # noqa: F811
    entry = recently_deleted.delete(bank, [GONE], forget=True)["entry"]
    _fill(bank)                                   # calls made after the Delete, before Recently Deleted was emptied
    tr._recent.clear()
    hard_delete.empty(bank, [entry])
    _clean_of_it(bank)


def test_a_plain_delete_takes_the_words_of_a_long_conversation_wherever_they_were_quoted(bank, on):  # noqa: F811
    path = bank / "episodes" / f"{OTHER}.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\nassistant: noted\nuser: {SAID} since May\n", encoding="utf-8")
    _git(bank, "commit", "-qam", "longer")
    _call(bank, "…heron keeps nine ledgers under the stairs since…", stage="inbox_tend")       # cut out of the middle
    _call(bank, json.dumps({"quote": f"line\n{SAID}"}), stage="merge")                         # as JSON inside a prompt
    _call(bank, "a heron stood under the stairs", stage="merge")                               # other words: stays
    tr.flush()
    recently_deleted.delete(bank, [OTHER], forget=False)
    assert [r["input"][1]["content"] for r in _kept(bank)] == ["a heron stood under the stairs"]


def test_a_prompt_of_cicadas_own_pasted_in_a_chat_does_not_take_every_call_made_with_it(bank, on):  # noqa: F811
    from api.services.entity_extractor import EXTRACTION_SYSTEM_PROMPT

    path = bank / "episodes" / f"{OTHER}.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\n{EXTRACTION_SYSTEM_PROMPT}\n", encoding="utf-8")
    _git(bank, "commit", "-qam", "pasted")
    _call(bank, "something else", system=EXTRACTION_SYSTEM_PROMPT)
    tr.flush()
    recently_deleted.delete(bank, [OTHER], forget=False)
    assert len(_kept(bank)) == 1


def test_a_call_still_open_when_the_delete_came_is_checked_too(bank, on):  # noqa: F811
    def slow(**_kw):
        recently_deleted.delete(bank, [GONE], forget=True)
        return _answer("the zorblex kettle leaked")

    providers.resolve_llm_fn(_settings(bank), completion=slow, stage="ask", sink=lambda _e: None)(
        messages=[{"role": "user", "content": "zorblex?"}])
    assert _kept(bank) == []


def test_a_delete_a_restart_cut_short_is_finished(bank, on, monkeypatch):  # noqa: F811
    _fill(bank)
    with monkeypatch.context() as m:
        m.setattr(tr, "_start", lambda: None)          # the process ended before the thread got to it
        m.setattr(tr, "_forgets_waiting", SimpleNamespace(set=lambda: None, is_set=lambda: False))
        recently_deleted.delete(bank, [GONE], forget=True)
    assert tr.private_store.connect(str(tr.bank_file(bank))).execute("SELECT COUNT(*) FROM forgets").fetchone() == (1,)
    tr.finish_if_present()
    _clean_of_it(bank)


def test_a_value_the_person_removed_leaves_it(bank, on):  # noqa: F811
    _call(bank, "token qX81-zorb-55201 here")
    _call(bank, "no token here")
    tr.flush()
    tr.forget(values={"qX81-zorb-55201": "[removed]"})
    assert [r["input"][1]["content"] for r in _kept(bank)] == ["no token here"]
    assert "training_record.forget(values=marks)" in Path(sensitive_flags.__file__).read_text(encoding="utf-8")


def test_no_key_means_nothing_is_kept_through_a_delete(bank, on):  # noqa: F811
    _fill(bank)
    tr.keys().destroy()
    assert tr.status()["stopped"] == "key"
    recently_deleted.delete(bank, [GONE], forget=True)
    assert not tr.bank_file(bank).exists()


def test_a_record_moved_to_another_id_does_not_open(bank, on):  # noqa: F811
    _call(bank, SAID)
    tr.flush()
    db = tr.private_store.connect(str(tr.bank_file(bank)))
    rid, body = db.execute("SELECT id, body FROM calls").fetchone()
    db.close()
    with pytest.raises(trace_seal.Tampered):
        tr._open(tr._key(), body, f"call/{rid[::-1]}")


# --------------------------------------------------------------------------- the doors it has not


def test_no_route_tool_backup_or_report_reads_a_record():
    """``records`` and the file are this module's; whoever else names them is listed here, with a reason to be."""
    readers = re.compile(r"training_record\.(records|bank_file|_open|_key|_db)\b|[\"']training-record[\"'/]")
    allowed = {"api/services/training_record.py", "api/services/home_areas.py",      # what the folder holds
               "api/services/forget_reach.py",                                      # what a deletion does with it, never opened
               "api/services/storage_usage.py",                                      # its size
               "api/scripts/export_training_record.py"}                              # the person's own export, by hand
    found = {p.relative_to(REPO).as_posix() for top in ("api", "mcp") for p in (REPO / top).rglob("*.py")
             if "/tests/" not in p.as_posix() and "/.venv/" not in p.as_posix() and readers.search(p.read_text(encoding="utf-8"))}
    assert found == allowed
    from api.services import home_areas

    assert not any("training" in name for name in home_areas.BACKUP)


def test_the_settings_route_switches_counts_and_deletes_and_is_this_computers_alone(bank):  # noqa: F811
    from fastapi.testclient import TestClient

    from api.main import app
    from api.services import auth

    client = TestClient(app, headers={"Authorization": f"Bearer {auth.get_token()}"})
    assert client.get("/settings/training-record").json()["on"] is False
    assert client.put("/settings/training-record", json={"on": True}).json()["on"] is True
    _call(bank, SAID)
    tr.flush()
    got = client.get("/settings/training-record")
    assert got.json()["records"] == 1 and got.json()["maxBytes"] == tr.MAX_BYTES and "heron" not in got.text
    gone = client.delete("/settings/training-record").json()
    assert (gone["on"], gone["records"], tr.folder().exists()) == (False, 0, False)
    assert "/settings/training-record" in auth.MASTER_ONLY_PREFIXES
