"""One definition of an inbox question's fields (`inbox_shape`, 2026-12-11): a value the inbox cannot show is never
saved, one saved before the rule still shows, and a question that cannot be read at all is counted and logged once."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, decisions, inbox_service, inbox_shape, markdown_parser

API = Path(__file__).resolve().parents[1]


@pytest.fixture
def bank(tmp_path):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "inbox"):
        (memory / sub).mkdir(parents=True)
    bank_index.invalidate()
    inbox_service.reset_built()
    return memory


def _ask(bank, **kw):
    rel, _created = decisions.ask(bank, question="Which colour should the alpha-project button be?", ref="script:1", **kw)
    return Path(rel).stem


def _old_word(bank, word="text", **extra) -> Path:
    """A decision as it was saved before 2026-12-11."""
    now = datetime.now(timezone.utc)
    path = bank / "inbox" / "inbox-007.md"
    fm = {"kind": "decision", "required_input": word, "status": "pending", "priority": 1.0, "title": "Which colour?",
          "question": "Which colour?", "options": [], "asked_at": decisions._iso(now),
          "expires_at": decisions._iso(now + timedelta(hours=5)), "asked_by": {"author": "api"}, **extra}
    path.write_bytes(markdown_parser._render(fm, "Which colour?\n"))
    return path


def test_a_decision_with_no_options_is_shown_to_the_person(bank):
    item = _ask(bank)
    [served] = inbox_service.load_inbox(bank)
    assert (served.id, served.required_input.value, served.decision["state"]) == (item, "freetext", "open")


def test_one_saved_with_the_old_word_shows_and_its_file_is_not_rewritten(bank):
    path = _old_word(bank)
    before = path.read_bytes()
    [served] = inbox_service.load_inbox(bank)
    assert served.required_input.value == "freetext" and inbox_service.unreadable(bank) == []
    assert inbox_service.served_counts(bank)[0] == 1
    assert path.read_bytes() == before


def test_an_unknown_word_asks_for_what_the_options_need(bank):
    _old_word(bank, "a-word-from-the-future", options=[{"key": "a", "label": "Blue"}, {"key": "b", "label": "Red"}])
    assert [i.required_input.value for i in inbox_service.load_inbox(bank)] == ["choice"]


@pytest.mark.parametrize("bad", [{"required_input": "text"}, {"kind": "a_new_kind"}])
def test_a_new_question_the_inbox_could_not_show_is_not_saved(bank, bad):
    fm = {"kind": "clarification", "required_input": "freetext", "status": "pending", "title": "T", **bad}
    path = bank / "inbox" / "inbox-001.md"
    for write in (markdown_parser.write_new, markdown_parser.write):
        with pytest.raises(inbox_shape.InboxShapeError, match=next(iter(bad))):
            write(path, fm, "Body.\n")
    assert not path.exists()


def test_an_old_file_may_still_be_written_again(bank):
    path = _old_word(bank)
    fm = dict(markdown_parser.parse(path).frontmatter)
    markdown_parser.write(path, {**fm, "remind_after": "2099-01-01"}, "Which colour?\n")
    assert "2099-01-01" in path.read_text(encoding="utf-8")


def test_every_writer_names_a_word_the_inbox_knows():
    """The benchmarks' banks too: they stand in for a real one."""
    said = set()
    for path in [*API.rglob("*.py"), *(API.parent / "benchmarks").rglob("*.py")]:
        if "tests" in path.parts or ".venv" in path.parts:
            continue
        said |= set(re.findall(r"""required_input(?:["']:\s*|=)["'](\w+)["']""", path.read_text(encoding="utf-8")))
    assert said and said <= inbox_shape.inputs()


def test_what_cannot_be_read_is_counted_and_logged_once(bank, caplog, monkeypatch):
    _ask(bank)
    (bank / "inbox" / "inbox-008.md").write_text("---\ntitle: a: b: secret words\n---\nBody.\n", encoding="utf-8")
    (bank / "inbox" / "inbox-009.md").write_text("---\nkind: a_new_kind\ntitle: secret words\n---\nB.\n", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            inbox_service.reset_built()
            assert len(inbox_service.load_inbox(bank)) == 1
    said = [r.getMessage() for r in caplog.records if "can't be shown" in r.getMessage()]
    assert len(said) == 2 and not any("secret" in s for s in said)
    assert inbox_service.served_counts(bank)[0] == 1

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    try:
        got = TestClient(main.app).get("/inbox/unreadable").json()
    finally:
        config.get_settings.cache_clear()
    assert got == {"count": 2, "items": [{"id": "inbox-008", "reason": "format"},
                                         {"id": "inbox-009", "reason": "value:kind"}]}


def test_a_question_answered_during_the_read_is_not_unreadable(bank, monkeypatch):
    _ask(bank)

    def gone(path, **kw):
        raise FileNotFoundError(path)

    monkeypatch.setattr(inbox_service, "_item_from_file", gone)
    assert inbox_service.unreadable(bank) == []
