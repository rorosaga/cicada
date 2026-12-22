"""G274 goal 2: a rule learned while a session runs is said to it once, at its next message. Synthetic notes only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import agent_memory_notes as amn
from api.services import bank_index, hook_recall, recall_text
from api.services import working_rules as wr
from api.tests._modes import has_mode

HOME_FOLDER, ALPHA = "-Users-example", "-Users-example-code-alpha-project"
CWD = "/Users/example/code/alpha-project"
OTHER = "0f8f1c2a-4b5d-4e6f-8a9b-0c1d2e3f4a5b"
LINE = "Use their own browser, never a separate one"


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources"):
        (memory / sub).mkdir(parents=True)
    bank_index.invalidate()
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    hook_recall.reset()
    # What is said is tested here, not how fast: a loaded Windows runner passed the prompt's 300 ms and the note came
    # back empty (dev CI, 21 Dec). `test_hook_context_route.py` holds the budget.
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 10.0)
    monkeypatch.setattr(hook_recall, "PRIMER_BUDGET_S", 10.0)
    yield memory
    config.get_settings.cache_clear()
    hook_recall.reset()


def capture(bank, *notes, complete=False):
    bank_index.invalidate()
    return amn.ingest(bank, list(notes), harness="claude-code", device=None, complete=complete)


def note(line=LINE, *, project=HOME_FOLDER, kind="feedback", file="browser.md", ago=timedelta(minutes=1), body="Body."):
    at = (datetime.now(timezone.utc) - ago).isoformat()
    return {"project": project, "file": file, "modified_at": at,
            "text": f"---\nname: n\ndescription: {line}\nmetadata:\n  type: {kind}\n  originSessionId: {OTHER}\n"
                    f"  modified: {at}\n---\n\n{body}\n"}


def ask(session="s-running", cwd=CWD, event="user_prompt_submit", prompt="please carry on with it"):
    body = {"event": event, "harness": "claude-code", "session_id": session, "cwd": cwd}
    if event == "user_prompt_submit":
        body["prompt"] = prompt
    data = TestClient(main.app).post("/capture/hook-context", json=body).json()
    return data["reason"], data["additionalContext"] or ""


def test_a_running_session_hears_it_once_and_a_later_one_not_at_all(bank):
    ask(event="session_start")
    assert LINE not in ask()[1]
    capture(bank, note())
    reason, text = ask()
    assert reason == "rule" and text.startswith(recall_text.RULE_HEADER)
    assert f"- {LINE} (Claude Code's note, `ep_" in text and len(text) // 4 < 100
    assert LINE not in ask()[1], "once"
    assert LINE not in ask("s-later")[1], "a session that starts after it has it in its primer or its own notes"


def test_the_session_that_wrote_it_is_not_told(bank):
    ask(OTHER, event="session_start")
    capture(bank, note())
    assert LINE not in ask(OTHER)[1]


@pytest.mark.parametrize("project, cwd, heard", [
    (HOME_FOLDER, CWD, True), (ALPHA, CWD, True), (ALPHA, "/Users/example/code/beta", False), (ALPHA, None, False),
    (HOME_FOLDER, None, True)])
def test_a_projects_rule_stays_with_its_project(bank, project, cwd, heard):
    ask(event="session_start", cwd=cwd)
    capture(bank, note(project=project))
    assert (LINE in ask(cwd=cwd)[1]) is heard


def test_what_is_no_news_is_not_said(bank):
    ask(event="session_start")
    capture(bank, note("Who they are", kind="user", file="a.md"), note("Where docs live", kind="reference", file="b.md"),
            note("An old rule", file="c.md", ago=timedelta(days=3)))
    assert wr.fresh(bank) == []
    capture(bank, note())
    ask()
    capture(bank, note(body="Only the body changed."))
    assert LINE not in ask()[1]
    capture(bank, note(LINE + " again"))
    assert LINE + " again" in ask()[1], "a reworded one is"


def test_a_deleted_or_removed_note_is_not_said(bank):
    ask(event="session_start")
    capture(bank, note(), note("Another", file="z.md", kind="project"))
    [row] = wr.fresh(bank)
    (bank / "_preferences.md").write_text(f"<!-- removed 2026-12-11: {row['id']} -->\n")
    assert LINE not in ask()[1]
    (bank / "_preferences.md").unlink()
    capture(bank, note("Another", file="z.md", kind="project"), complete=True)
    assert LINE not in ask()[1]
    assert wr.forget(bank, {row["id"]}) == 0 and wr.fresh(bank) == []


def test_the_persons_own_change_reaches_a_running_session(bank):
    (bank / "_preferences.md").write_text("- Run every test\n")
    ask(event="session_start")
    wr.change(bank, wr.rule_id(wr.rules(bank)[0]), "Run only the tests that matter", today="2026-12-11")
    assert "- Run only the tests that matter (their words; what they say now wins)" in ask()[1]


def test_no_room_waits_and_a_late_note_still_carries_it(bank, monkeypatch):
    ask(event="session_start")
    capture(bank, note())
    full = hook_recall.Injection("x" * 4 * hook_recall.MAX_TOKENS, ("alpha",), "injected")
    monkeypatch.setattr(hook_recall, "prompt_context", lambda *a, **k: full)
    assert LINE not in ask()[1]

    def slow(*a, **k):
        import time
        time.sleep(0.5)
        return full

    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 0.3)     # the product's own: this one is about running late
    monkeypatch.setattr(hook_recall, "prompt_context", slow)
    assert ask()[0] == "rule", "the page note ran out of time; the rule was ready"


def test_the_file_is_kept_short_and_private(bank):
    wr.learned(bank, [{"id": f"ep_{i}", "line": f"rule {i}"} for i in range(60)])
    wr.learned(bank, [{"id": "ep_x", "line": "one more"}])
    assert len(wr.fresh(bank)) == wr.FRESH_KEPT + 1
    assert has_mode(wr.fresh_path(bank), 0o600)
