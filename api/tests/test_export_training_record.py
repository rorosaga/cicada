"""G283, ruling 115, slice 4: the training record written out as pairs. Invented values only."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from api.scripts import export_training_record as ex
from api.services import providers, training_record as tr
from api.tests._modes import has_mode
from api.tests.test_training_record import _settings, bank  # noqa: F401


@pytest.fixture
def record(bank):  # noqa: F811
    tr.turn_on()

    def call(words: str, reply: str, *, model: str = "model-a", stage: str = "extraction"):
        answer = SimpleNamespace(model=model, usage=SimpleNamespace(prompt_tokens=2, completion_tokens=1), choices=[
            SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=reply))])
        fn = providers.resolve_llm_fn(_settings(bank), completion=lambda **_: answer, stage=stage, sink=lambda _e: None)
        time.sleep(0.002)   # a tie in time goes whole to the test set
        fn(messages=[{"role": "system", "content": "Answer in JSON."}, {"role": "user", "content": words}])

    yield call
    tr.flush()


def _lines(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _run(bank, out, *more) -> int:  # noqa: F811
    return ex.main([str(out), "--memory", str(bank), *more])


def test_pairs_per_step_newest_last_and_the_model_on_every_line(bank, record, tmp_path):  # noqa: F811
    for n in range(10):
        record(f"line {n}", f'{{"n": {n}}}')
    record("a page", "prose", stage="merge", model="model-b")
    out = tmp_path / "out"
    assert _run(bank, out, "--test-share", "0.2", "--traces") == 0
    train, test = _lines(out / "extraction" / "train.jsonl"), _lines(out / "extraction" / "test.jsonl")
    assert (len(train), len(test)) == (8, 2) and max(r["at"] for r in train) <= min(r["at"] for r in test)
    assert train[0]["messages"] == [{"role": "system", "content": "Answer in JSON."}, {"role": "user", "content": "line 0"},
                                    {"role": "assistant", "content": '{"n": 0}'}]
    merge = _lines(out / "merge" / "train.jsonl")
    assert [r["written_by"] for r in merge] == ["model-b"] and {r["written_by"] for r in train} == {"model-a"}
    spans = _lines(out / "traces.jsonl")
    assert len(spans) == 11 and spans[0]["attributes"]["gen_ai.response.model"] == "model-a"
    assert all(has_mode(p, 0o600) for p in out.rglob("*.jsonl"))


def test_filters_by_the_model_that_wrote_it_and_by_step(bank, record, tmp_path):  # noqa: F811
    record("one", "1"), record("two", "2", model="model-b"), record("three", "3", model="model-b", stage="merge")
    assert _run(bank, tmp_path / "a", "--not-model", "MODEL-A", "--step", "extraction") == 0
    assert [r["messages"][1]["content"] for p in (tmp_path / "a").rglob("*.jsonl") for r in _lines(p)] == ["two"]
    assert _run(bank, tmp_path / "b", "--model", "model-a") == 0
    assert [r["messages"][1]["content"] for p in (tmp_path / "b").rglob("*.jsonl") for r in _lines(p)] == ["one"]


def test_it_writes_nowhere_that_is_shared_or_already_used(bank, record, tmp_path):  # noqa: F811
    record("one", "1")
    (bank / "inbox").mkdir(exist_ok=True)
    used, repo = tmp_path / "used", tmp_path / "repo"
    used.mkdir(), (used / "x").write_text("mine"), (repo / ".git").mkdir(parents=True)
    for folder in (bank / "out", repo / "deep" / "out", tr.folder().parent / "out", used):
        assert _run(bank, folder) == 2
    assert not (bank / "out").exists() and [p.name for p in used.iterdir()] == ["x"]
