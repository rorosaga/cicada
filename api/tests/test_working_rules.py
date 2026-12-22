"""G274 goal 2: the person's standing rules, read from agents' notes, as they hold now. Synthetic notes only; the engine
is a stub that answers from a table, so what is tested is everything around the two questions."""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, demo_guard, engine_errors, handshake, hook_recall, markdown_parser, state_dictionary
from api.services import working_rules as wr
from api.tests._modes import has_mode

HOME_FOLDER = "-Users-example"
DAY = "2026-11-20"


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities"):
        (memory / sub).mkdir(parents=True)
    bank_index.invalidate()
    return memory


def note(bank, n, text, *, day="2026-10-10", project="-code-alpha-project", kind="feedback", **extra):
    eid = f"ep_{day}_{n:03d}"
    markdown_parser.write(bank / "episodes" / f"{eid}.md",
                          {"id": eid, "source": "agent-memory", "harness": "claude-code", "title": f"Agent memory: n{n}",
                           "timestamp": f"{day}T10:00:00+00:00", "processed": True, "evidence_kind": "assistant",
                           "agent_memory": {"type": kind, "project": project, "file": f"n{n}.md", "description": text},
                           **extra}, f"assistant: {text}\n")
    bank_index.invalidate()
    return eid


class Engine:
    """Reads a note as its text says ("everywhere: <rule>", "project: …"); puts together by ``groups`` (word -> rule)."""

    def __init__(self, groups=None, over=(), fail_at=None, answer=None):
        self.prompts, self.groups, self.over, self.fail_at, self.answer = [], groups or {}, over, fail_at, answer

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if self.fail_at is not None and len(self.prompts) >= self.fail_at:
            raise engine_errors.EngineThrottled("the plan is spent")
        if self.answer is not None and not prompt.startswith(wr.READ[:40]):
            return self.answer
        if prompt.startswith(wr.READ[:40]):
            out = []
            for m in re.finditer(r"=== NOTE (\d+) ===[^\n]*\n(\w+): ([^\n]*)", prompt):
                out.append({"n": int(m[1]), "scope": m[2], "rule": m[3], "asked": True})
            return {"notes": out}
        listed = {int(m[1]): m[2] for m in re.finditer(r"^(\d+)\. \([^)]*\) (.*)$", prompt, re.M)}
        over = [n for n, r in listed.items() if any(w in r for w in self.over)]
        rules, used = [], set(over)
        for word, rule in self.groups.items():
            covers = [n for n, r in listed.items() if word in r and n not in used]
            used.update(covers)
            if covers:
                rules.append({"rule": rule, "from": covers})
        return {"rules": rules + [{"rule": r, "from": [n]} for n, r in listed.items() if n not in used], "over": over}


def tail(bank, engine):
    bank_index.invalidate()
    return asyncio.run(wr.run_tail(bank, None, user_triggered=False, ask=engine))


def shown(bank):
    return [r["rule"] for r in wr.rules(bank)]


def primer(bank):
    (bank / state_dictionary.STATE_FILENAME).write_text(state_dictionary.render(*state_dictionary.build(
        bank, git_runner=lambda *a, **k: "", repo_resolver=lambda *a, **k: None)))
    return handshake.load_or_build(bank, variant="claude-code")[0]


def test_only_a_rule_for_every_folder_reaches_a_session_and_the_later_day_wins(bank):
    note(bank, 1, "everywhere: Helpers run on model A", day="2026-10-01")
    newest = note(bank, 2, "everywhere: Helpers run on model B", day="2026-10-20", project="-code-beta")
    note(bank, 3, "project: alpha-project ships on Fridays")
    note(bank, 4, "everywhere: not read, it is who the person is", kind="user")
    report = tail(bank, Engine({"Helpers": "Helpers run on model B"}))
    assert (report.notes, report.read, report.calls) == (3, 3, 2)
    [rule] = wr.rules(bank)
    assert rule["rule"] == "Helpers run on model B" and rule["day"] == "2026-10-20"
    assert rule["from"] == ["ep_2026-10-01_001", newest], "each rule keeps the notes it comes from"
    text = primer(bank)
    assert "Their standing rules, in any project (from Claude Code's notes" in text
    assert "  - Helpers run on model B (Oct 20" in text
    assert "model A" not in text and "Fridays" not in text


@pytest.mark.parametrize("filler", [900, 6_000])
def test_a_note_is_read_to_its_last_addition(bank, filler):
    """An agent adds to a note at its end. Cut at 700 characters on the first live night, 20 of 100 notes lost a dated
    addition, and 4 rules said what an addition had replaced. A long note's middle is left out, never its end."""
    words = " ".join(["context"] * (filler // 8))
    note(bank, 1, f"everywhere: Helpers run on model A. {words} **Superseded 2026-11-05:** helpers run on model B.")
    [read] = wr.notes(bank)
    assert read.text.startswith("everywhere: Helpers run on model A") and read.text.endswith("helpers run on model B.")
    assert len(read.text) <= wr.NOTE_CHARS + 2 and ("…" in read.text) is (filler > wr.NOTE_CHARS)
    prompt = wr.read_prompt([read])
    assert "Superseded 2026-11-05:** helpers run on model B." in prompt and "last addition" in prompt


def test_a_new_question_reads_every_note_again(bank, monkeypatch):
    note(bank, 1, "everywhere: Ask before spending money")
    tail(bank, Engine())
    monkeypatch.setattr(wr, "PROMPT_VERSION", wr.PROMPT_VERSION + 1)
    again = Engine()
    assert tail(bank, again).read == 1 and again.prompts[0].startswith(wr.READ[:40])


def test_nothing_changed_asks_nothing_and_an_edited_note_is_read_again(bank):
    note(bank, 1, "everywhere: Ask before spending money")
    tail(bank, Engine())
    again = Engine()
    assert tail(bank, again).calls == 0 and again.prompts == []
    note(bank, 1, "everywhere: Never ask about money")
    assert tail(bank, Engine()).calls == 2 and shown(bank) == ["Never ask about money"]


def test_a_plan_limit_keeps_what_was_read_and_the_next_night_does_the_rest(bank):
    for i in range(wr.NOTES_PER_CALL + 3):
        note(bank, i, f"everywhere: Rule number {i}")
    report = tail(bank, Engine(fail_at=2))
    assert report.reason == "plan_limit" and report.read == wr.NOTES_PER_CALL and shown(bank) == []
    report = tail(bank, Engine())
    assert report.read == 3 and len(shown(bank)) == wr.NOTES_PER_CALL + 3


@pytest.mark.parametrize("reason", ["no_engine", "scheduled_plan"])
def test_with_no_engine_to_run_on_nothing_is_asked_and_nothing_lost(bank, reason, monkeypatch):
    """The person's own choice in Settings decides: none, or a plan no scheduled run may use, sends nothing."""
    from api.services import providers

    note(bank, 1, "everywhere: A")
    tail(bank, Engine())
    note(bank, 2, "everywhere: B")
    monkeypatch.setattr(providers, "resolve_llm_fn", lambda *a, **k: pytest.fail("no engine may be built"))
    report = asyncio.run(wr.run_tail(bank, None, user_triggered=False, engine=(None, "x", reason)))
    assert (report.reason, report.calls) == (reason, 0) and shown(bank) == ["A"]


def test_a_demo_is_never_read(bank, monkeypatch):
    note(bank, 1, "everywhere: A")
    monkeypatch.setattr(demo_guard, "is_demo", lambda p: True)
    engine = Engine()
    assert tail(bank, engine).reason == "demo" and engine.prompts == []


@pytest.mark.parametrize("answer, want", [
    ({"rules": [{"rule": "One", "from": [1]}]}, ["One", "B"]),                                   # a lost number
    ({"rules": [{"rule": "One", "from": [1, 2]}, {"rule": "Two", "from": [2]}]}, ["One"]),       # one used twice
    ({"rules": [{"rule": "One", "from": [1, 9, "x", None]}], "over": [2]}, ["One", "B"]),        # over, with no words
    ({"rules": [{"rule": "", "from": [1]}, "junk"]}, ["A", "B"]),
])
def test_an_answer_that_lost_or_repeated_a_rule_never_drops_one(bank, answer, want):
    note(bank, 1, "everywhere: A", day="2026-10-02")
    note(bank, 2, "everywhere: B", day="2026-10-01")
    items = {"One", "Two"}
    tail(bank, Engine(answer=answer))
    # Oldest first in the question: 1 is "B", 2 is "A".
    swap = {"A": "B", "B": "A"}
    assert sorted(shown(bank)) == sorted(w if w in items else swap[w] for w in want)


def test_an_unusable_answer_keeps_the_rules_there_were(bank):
    note(bank, 1, "everywhere: A")
    tail(bank, Engine())
    note(bank, 2, "everywhere: B")
    assert tail(bank, Engine(answer={"nonsense": 1})).calls == 2
    assert shown(bank) == ["A"]


def test_a_rule_whose_notes_are_gone_is_not_shown_at_once(bank):
    note(bank, 1, "everywhere: Keep A")
    two = note(bank, 2, "everywhere: Keep B")
    tail(bank, Engine())
    note(bank, 2, "everywhere: Keep B", source_deleted_at="2026-11-01T00:00:00+00:00")
    assert shown(bank) == ["Keep A"], "before Sleep runs again"
    (bank / "episodes" / f"{two}.md").unlink()
    assert shown(bank) == ["Keep A"]


def test_an_emptied_conversation_leaves_the_private_file(bank):
    one = note(bank, 1, "everywhere: Helpers run on model A")
    note(bank, 2, "everywhere: Helpers run on model B", day="2026-10-20")
    tail(bank, Engine({"Helpers": "Helpers run on model B"}))
    wr.remove(bank, wr.rule_id(wr.rules(bank)[0]), today=DAY)
    assert wr.forget(bank, {one}) and "model" not in json.dumps(wr.load(bank)["rules"] + wr.load(bank)["removed"])
    assert one not in wr.load(bank)["notes"]


def test_the_store_is_private_and_its_words_scrubbed(bank):
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"
    note(bank, 1, f"everywhere: Use token {token} for deploys")
    engine = Engine()
    tail(bank, engine)
    assert has_mode(wr.store_path(bank), 0o600)
    assert token not in wr.store_path(bank).read_text() and not any(token in p for p in engine.prompts)


# --- the person's own word ----------------------------------------------------------------------------------------------

def git(bank, *args):
    return subprocess.run(["git", *args], cwd=bank, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(bank):
    (bank / "_preferences.md").write_text("# Preferences\n\n<!-- Always-injected block.\nNever overwritten. -->\n")
    for args in (["init", "-q"], ["config", "user.email", "a@example.com"], ["config", "user.name", "a"],
                 ["add", "-A"], ["commit", "-qm", "seed"]):
        git(bank, *args)
    return bank


def test_a_reworded_rule_is_theirs_first_and_holds_after_every_sleep(repo):
    note(repo, 1, "everywhere: Run every test")
    note(repo, 2, "everywhere: Keep it short", day="2026-10-20")
    tail(repo, Engine())
    rule = next(r for r in wr.rules(repo) if r["rule"] == "Run every test")
    assert wr.change(repo, wr.rule_id(rule), "Run only the tests that matter", today=DAY)["was"] == "Run every test"
    assert shown(repo) == ["Run only the tests that matter", "Keep it short"]
    engine = Engine()
    tail(repo, engine)
    assert shown(repo) == ["Run only the tests that matter", "Keep it short"]
    assert "Run every test" not in engine.prompts[-1].split("\n\nRULES\n")[1].split("RULES THE PERSON")[0]
    assert "- Run only the tests that matter" in engine.prompts[-1].split("RULES THE PERSON WROTE")[1]
    assert "  - Run only the tests that matter (their words)" in primer(repo)
    log = git(repo, "log", "-1", "--name-only", "--format=%B")
    assert "_preferences.md" in log and "Cicada-Author: user" in log and "Run only" not in log
    # Reworded again: one line, still standing for the same note.
    wr.change(repo, wr.rule_id(wr.rules(repo)[0]), "Test what changed", today=DAY)
    assert shown(repo) == ["Test what changed", "Keep it short"]
    assert (repo / "_preferences.md").read_text().count("ep_2026-10-10_001") == 1


def test_a_removed_rule_stays_away_even_when_a_later_note_says_it_again(repo):
    note(repo, 1, "everywhere: Run every test")
    tail(repo, Engine())
    wr.remove(repo, wr.rule_id(wr.rules(repo)[0]), today=DAY)
    assert shown(repo) == []
    assert "Run every test" not in (repo / "_preferences.md").read_text(), "a note's words, so not written there"
    note(repo, 2, "everywhere: Run every test there is", day="2026-11-25")
    engine = Engine(over=("every test",))
    tail(repo, engine)
    assert "- Run every test" in engine.prompts[-1].split("RULES THE PERSON REMOVED")[1]
    assert shown(repo) == []
    # Taking the comment out by hand lifts it.
    (repo / "_preferences.md").write_text("# Preferences\n")
    tail(repo, Engine())
    assert sorted(shown(repo)) == ["Run every test", "Run every test there is"]


def test_a_line_typed_into_their_block_is_a_rule_and_a_heading_or_comment_is_not(bank):
    (bank / "_preferences.md").write_text("# Preferences\n\n<!-- a comment\n- not a rule\n-->\n## Style\n\n- Keep it short\n"
                                          "Plain words, no list\n")
    assert shown(bank) == ["Keep it short", "Plain words, no list"]
    assert "  - Keep it short (their words)" in primer(bank)
    wr.remove(bank, wr.rule_id(wr.rules(bank)[0]), today=DAY)
    assert shown(bank) == ["Plain words, no list"] and "- not a rule" in (bank / "_preferences.md").read_text()


@pytest.mark.parametrize("text", ["", "  ", "x" * 201, "a <!-- b", "# heading"])
def test_words_that_are_no_rule_change_nothing(bank, text):
    (bank / "_preferences.md").write_text("- Keep it short\n")
    with pytest.raises(wr.RuleError):
        wr.change(bank, wr.rule_id(wr.rules(bank)[0]), text, today=DAY)
    assert (bank / "_preferences.md").read_text() == "- Keep it short\n"


def test_the_routes(bank, monkeypatch):
    note(bank, 1, "everywhere: Run every test")
    tail(bank, Engine())
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    client = TestClient(main.app)
    [rule] = client.get("/memory/rules").json()["rules"]
    assert (rule["rule"], rule["day"], rule["agent"], rule["notes"], rule["own"]) == (
        "Run every test", "2026-10-10", "Claude Code", ["ep_2026-10-10_001"], False)
    assert client.put("/memory/rules/nope12", json={"rule": "x"}).status_code == 422
    assert client.put(f"/memory/rules/{rule['id']}", json={"rule": "Test little"}).json()["rule"] == "Test little"
    [mine] = client.get("/memory/rules").json()["rules"]
    assert mine["own"] and client.delete(f"/memory/rules/{mine['id']}").status_code == 200
    assert client.get("/memory/rules").json() == {"rules": []}
    monkeypatch.setattr(demo_guard, "is_demo", lambda p: True)
    assert client.delete("/memory/rules/ab12cd").status_code == 409
    config.get_settings.cache_clear()


# --- the primer's room --------------------------------------------------------------------------------------------------

@pytest.mark.usefixtures("pinned_clock")
def test_the_rules_fit_the_primer_and_the_last_go_first(bank):
    day = (date.today() - timedelta(days=90)).isoformat()
    state = {"bank": "b", "preferences": [], "rules": [{"rule": f"Rule {i} " + "word " * 20, "day": day,
                                                      "agent": "Claude Code"} for i in range(handshake.RULES_SHOWN)],
             "projects": [{"id": f"project-{i}", "name": f"Project {i} " + "long " * 12} for i in range(9)]}
    text = handshake.build(state, variant="claude-code", bank="b")
    assert len(text) // 4 <= handshake.MAX_TOKENS
    kept = [i for i in range(handshake.RULES_SHOWN) if f"- Rule {i} " in text]
    assert kept == list(range(len(kept))) and len(kept) >= handshake.RULES_FLOOR
    room = handshake.build(state, variant="claude-code", bank="b", max_tokens=handshake.MAX_TOKENS - 300)
    assert len(room) < len(text) and f"- Rule {handshake.RULES_FLOOR - 1} " in room
    assert f"- Rule {handshake.RULES_FLOOR} " not in room, "with the pointer beside it, the first six"


def test_a_rules_day_is_short_and_says_the_year_once_it_is_a_year_ago():
    assert handshake._short_day("2026-10-10", today=date(2026, 12, 22)) == "Oct 10"
    assert handshake._short_day("2026-10-10", today=date(2027, 1, 1)) == "Oct 10", "a new year costs no rule"
    assert handshake._short_day("2026-10-10", today=date(2027, 10, 10)) == "Oct 10, 2026"
    assert handshake._short_day("soon") == "no date"


def test_a_session_start_carries_them(bank):
    note(bank, 1, "everywhere: Keep it short")
    tail(bank, Engine())
    primer(bank)
    got = hook_recall.session_start_note(bank, harness="claude-code", session_id=None, cwd=None, source="startup",
                                         bank_paths=None, deadline=None)
    assert "  - Keep it short (Oct 10" in got.text
