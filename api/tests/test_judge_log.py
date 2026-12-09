"""Ruling 107: the private judge-verdict log. Ids, a score band and a verdict, never text; nothing Sleep decides moves."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
from types import SimpleNamespace

import pytest

from api.services import entity_resolver as er
from api.services import hook_recall, judge_log, providers, value_alignment
from api.services.claims import Claim, value_predicate

#: Planted in every text a judge reads or writes; it must be in no row.
SENTENCE = "the heron keeps a violet ledger under the stairs"


@pytest.fixture
def bank(tmp_path):
    bank = tmp_path / "bank"
    (bank / "entities").mkdir(parents=True)
    for page in ("alpha-project", "shop-example"):
        (bank / "entities" / f"{page}.md").write_text(f"---\nname: {page}\n---\n{SENTENCE}\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=bank, check=True)
    subprocess.run(["git", "add", "-A"], cwd=bank, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "seed"],
                   cwd=bank, check=True)
    return bank


@pytest.fixture
def switched_on():
    path = judge_log.switch_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


@pytest.fixture
def screen(monkeypatch):
    """A search model already loaded: every text on one axis or the other."""
    def embed(texts, *, is_query=False):
        return [[1.0, 0.0] if "alpha" in t.lower() or "price" in t.lower() else [0.6, 0.8] for t in texts]

    monkeypatch.setattr(hook_recall, "_recorded_model", lambda _path: "local-model")
    monkeypatch.setattr(providers, "warm_local_embed_fn", lambda _model: embed)


def _answers(monkeypatch, content):
    async def llm(**_kwargs):
        if isinstance(content, Exception):
            raise content
        return SimpleNamespace(model="m", choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(providers, "resolve_llm_fn", lambda *a, **k: llm)


def _rows(bank):
    path = judge_log.log_path(bank)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def _judge(bank, pages=("alpha-project",), new_type="project"):
    entity = {"name": "Bob Example", "type": new_type, "summary": SENTENCE}
    candidates = [{"source": "existing", "id": page,
                   "data": {"id": page, "frontmatter": {"name": page, "type": "project"}, "body": SENTENCE}}
                  for page in pages]
    return asyncio.run(er._judge_candidates(entity, candidates, {}, SimpleNamespace(
        memory_path=bank, litellm_model="m", litellm_disambiguation_model="")))


def test_off_until_the_switch(bank, monkeypatch):
    _answers(monkeypatch, json.dumps({"decision": "different"}))
    _judge(bank)
    assert not judge_log.log_path(bank).exists()


def test_one_call_is_one_row_of_ids_bands_and_verdicts_with_no_text(bank, monkeypatch, switched_on, screen):
    _answers(monkeypatch, json.dumps({"decision": "same", "reason": SENTENCE}))
    judged = _judge(bank)
    assert [str(d) for _, d in judged] == ["same"]
    (row,) = _rows(bank)
    assert row["judge"] == "pair" and row["screen"] == "local-model"
    assert row["mention"] == judge_log.hashed("bob-example")  # no page of that name: never the name
    assert row["pairs"] == [{"page": "alpha-project", "band": 0.6, "verdict": "same"}]
    raw = judge_log.log_path(bank).read_text(encoding="utf-8")
    assert not any(word in raw.lower() for word in ("heron", "violet", "ledger", "stairs", "bob"))


def test_a_batched_call_is_still_one_row_and_a_pair_no_model_read_is_not_in_it(bank, monkeypatch, switched_on):
    _answers(monkeypatch, json.dumps({"decisions": [{"entry": 1, "decision": "related", "relation": "part_of"},
                                                    {"entry": 2, "decision": "unsure"}]}))
    _judge(bank, pages=("alpha-project", "shop-example"))
    (row,) = _rows(bank)
    assert [(p["page"], p["verdict"], p["band"]) for p in row["pairs"]] == [
        ("alpha-project", "related", None), ("shop-example", "unsure", None)]  # no model loaded: no score
    _judge(bank, new_type="person")  # the types disagree: no call, so no row
    assert len(_rows(bank)) == 1


def test_a_failed_call_is_logged_as_failed_and_read_as_unsure(bank, monkeypatch, switched_on):
    _answers(monkeypatch, RuntimeError(SENTENCE))
    assert [str(d) for _, d in _judge(bank)] == ["unsure"]
    assert _rows(bank)[0]["pairs"][0]["verdict"] == "failed"


def _value(cid, attribute, value, day, episode):
    return Claim(id=cid, text=f"shop-example {attribute}: {value}, {SENTENCE}", subject="shop-example",
                 predicate=value_predicate(attribute), object=value, object_kind="literal", valid_from=day,
                 source_episodes=[episode], source_trust="agent_extracted", origin="benchmark")


def _align(bank, calls):
    old = _value("c1", "price", "10", "2026-01-01", "ep_a")
    new = _value("c2", "cost", "12", "2026-02-01", "ep_b")

    def judge(text):
        calls.append(text)
        return {"answers": [{"line": 1, "same_as": 2}]} if "LINES:" in text else {"same_attribute": True}

    audit = value_alignment.align([new], {"shop-example": [old]}, judge, bank)
    return audit, new, old


def test_every_value_call_is_one_row_and_the_join_is_unchanged(bank, switched_on, screen):
    calls: list[str] = []
    audit, new, old = _align(bank, calls)
    assert audit and new.predicate == old.predicate
    rows = _rows(bank)
    assert len(rows) == len(calls) == 2
    assert [r["reading"] for r in rows] == ["first", "first_check"]
    assert all(r["page"] == "shop-example" and r["pairs"][0]["verdict"] == "same" for r in rows)
    assert all(r["pairs"][0]["band"] is not None for r in rows)
    assert "violet" not in judge_log.log_path(bank).read_text(encoding="utf-8")


def test_the_log_is_outside_the_bank_and_its_git(bank, monkeypatch, switched_on):
    _answers(monkeypatch, json.dumps({"decision": "different"}))
    _judge(bank)
    path = judge_log.log_path(bank)
    assert path.is_file() and bank.resolve() not in path.resolve().parents
    assert os.name == "nt" or path.stat().st_mode & 0o077 == 0
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all", "--ignored"], cwd=bank,
                            check=True, capture_output=True, text=True).stdout
    assert status == ""


def test_a_write_that_fails_never_reaches_sleep(bank, monkeypatch, switched_on):
    judge_log.log_path(bank, create=True).mkdir()  # a folder where the file goes: every write fails
    _answers(monkeypatch, json.dumps({"decision": "same"}))
    assert [str(d) for _, d in _judge(bank)] == ["same"]
    audit, new, old = _align(bank, [])
    assert audit and new.predicate == old.predicate


def test_a_hard_delete_takes_the_rows_naming_its_pages(bank, monkeypatch, switched_on):
    _answers(monkeypatch, json.dumps({"decision": "different"}))
    _judge(bank)
    _judge(bank, pages=("shop-example",))
    assert judge_log.forget_pages(bank, {"alpha-project"}) == 1
    assert [r["pairs"][0]["page"] for r in _rows(bank)] == ["shop-example"]
    assert judge_log.forget_pages(bank, {"bob-example"}) == 1  # a name with no page, matched by its hash
    assert _rows(bank) == []
