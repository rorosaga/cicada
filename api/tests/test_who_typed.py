"""A turn another agent typed is never the person's own words (`who_typed`; the rail "an agent's words are never the
person's").

A harness records a prompt another agent types into it exactly as it records the person typing, so a brief ("I am
Claude, working for <owner>") was stored as a ``user:`` turn and settled a question as "you answered this". Synthetic
banks only: made-up names, sessions and words; no engine and no network."""
from __future__ import annotations

import json

import pytest

from api.services import (authorship, bank_index, chat_marks, evidence, inbox_tend, markdown_parser, transcript_extract,
                          who_typed)
from api.tests.test_inbox_tend import (  # noqa: F401 — `memory` is a fixture
    _Settings, _commit, _entity, _episode, _fake, _tool_conflict, memory, run)

BRIEF = ("You are a second opinion in a design discussion. I am Claude, working for Owner Example. "
         "For the record, Tool A is an agent harness, not an agent itself.")
QUOTE = "Tool A is an agent harness, not an agent itself"
WORKER = "22222222-2222-4222-8222-222222222222"


@pytest.fixture(autouse=True)
def salt(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(chat_marks, "_salt_cache", {})
    return chat_marks._salt()


def _session(memory, eid, turns, *, sid, harness="antigravity", start=None, **fm):
    """A captured session: ``turns`` are (role, text), a minute apart from ``start``."""
    start = start or f"{eid[3:13]}T09:00:00+00:00"
    offsets, body = [], ""
    for i, (role, text) in enumerate(turns):
        body += "\n" if body else ""
        offsets.append({"offset": len(body), "ts": start.replace(":00:00+", f":{i:02d}:00+"), "speaker": role})
        body += f"{role}: {text}"
    return _episode(memory, eid, body, session_id=sid, harness=harness, source=harness, origin=harness,
                    capture_kind="transcript", content_hash="h", timestamp=start, **fm, turns=offsets)


def _fm(memory, eid):
    return markdown_parser.parse(memory / "episodes" / f"{eid}.md").frontmatter


# --------------------------------------------------------------------------- which turns

@pytest.mark.parametrize("text, agent", [
    ("I am Claude, working for Owner Example. Read the notes.", True),
    ("I'm Claude Code, acting for Owner Example in this folder.", True),
    ("You are a reviewer of plans. Be brief. I am Claude, working for Owner Example.", True),
    ('<pasted_content id="1">\nI am Claude, working for Owner Example.\n</pasted_content>', True),
    ('<pasted_content id="1">\nI am Claude, working for Owner Example.\n</pasted_content>\nwhat do you think?', False),
    ("it wrote me this. I am Claude, working for Owner Example. is that right?", False),
    ("Hi, I am Codex (an AI agent) and I need a review.", True),
    ("look what it told me: I am Claude, working for you", False),
    ("I am Claude Code's biggest fan, working on a plugin", False),
    ("Is this Claude? I am working for the lab today", False),
    ("I'm using Claude, working for the lab this week", False),
])
def test_only_a_plain_introduction_counts(text, agent):
    assert who_typed.introduces_an_agent(text) is agent


def test_a_person_who_has_an_agents_name_may_say_it(memory):
    from types import SimpleNamespace as NS

    conv = NS(gap=None, turns=[NS(role="user", origin="", text="I am Claude, working for a small lab this year.")])
    assert who_typed.at_capture(conv, [0], None, memory) == [0]
    _entity(memory, "owner-example", type="person", owner=True, name="Claude Example", status="active")
    bank_index.invalidate()
    assert who_typed.at_capture(conv, [0], None, memory) == []


# --------------------------------------------------------------------------- at capture

def _claude_line(text, **extra):
    return json.dumps({"type": "user", "sessionId": WORKER, "cwd": "/x", "timestamp": "2026-10-01T09:00:00Z",
                       "message": {"role": "user", "content": text}, **extra})


def test_capture_marks_a_peers_turn_and_an_introduction_and_never_an_sdk_hosts():
    """An app that hosts the harness (the Claude desktop app) records the person's typing as ``sdk``: never a sign."""
    from api.services import transcript_capture

    conv = transcript_extract.extract("claude-code", [
        _claude_line("hello there"), _claude_line("status of the migration?", turnOrigin="peer"),
        _claude_line("my own question from the desktop app", promptSource="sdk"), _claude_line(BRIEF)])
    offsets = transcript_capture._turn_offsets(conv)
    assert who_typed.at_capture(conv, offsets, None) == [offsets[1], offsets[3]]


def test_the_next_firing_keeps_what_sleep_found():
    from api.services import transcript_capture

    conv = transcript_extract.extract("claude-code", [_claude_line("one"), _claude_line("two")])
    offsets = transcript_capture._turn_offsets(conv)
    assert who_typed.at_capture(conv, offsets, {who_typed.KEY: who_typed.rows([0, 999])}) == [0]


def test_an_antigravity_or_codex_capture_carries_marks_too(salt):
    step = json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-01T09:00:00Z",
                       "content": f"<USER_REQUEST>\n{BRIEF}\n</USER_REQUEST>"})
    line = json.dumps({"type": "response_item", "payload": {
        "type": "message", "role": "user", "content": [{"type": "input_text", "text": BRIEF}]}})
    for harness, raw in (("antigravity", step), ("codex", line)):
        assert transcript_extract.extract(harness, [raw]).prompt_marks == [chat_marks.mark(BRIEF, salt)], harness


# --------------------------------------------------------------------------- every "the person said so" path

@pytest.fixture
def briefed(memory, salt):
    _tool_conflict(memory)
    _session(memory, "ep_2026-10-01_002", [("user", BRIEF), ("assistant", "Noted.")], sid=WORKER,
             **{who_typed.KEY: who_typed.rows([0])})
    _commit(memory)
    return memory


def _ep(memory, eid="ep_2026-10-01_002"):
    fm, text = evidence.source_document(memory, eid)
    return {"id": eid, "content": text, authorship.KEY: authorship.of(fm)}


def test_an_agents_brief_never_answers_a_question(briefed):
    fn = _fake({"answered": True, "option": "a", "quote": QUOTE})
    report = run(inbox_tend.tend(briefed, _Settings(briefed), episodes=[_ep(briefed)], run_policy=False, llm_fn=fn))
    assert report.settled == 0 and (briefed / "inbox" / "inbox-001.md").exists()
    assert inbox_tend.persons_span(briefed, "ep_2026-10-01_002", QUOTE) is None
    assert inbox_tend.person_turns(_ep(briefed)) == []


def test_every_reader_gives_one_answer(briefed):
    from api.services import promotion, search_index

    fm, text = evidence.source_document(briefed, "ep_2026-10-01_002")
    override, at = authorship.of(fm), text.index(QUOTE)
    assert evidence.kind_for("ep_2026-10-01_002", text, at, override) == "assistant"
    assert evidence.verify(briefed, "ep_2026-10-01_002", QUOTE).kind == "assistant"
    assert promotion.exchanges(text, override=override) == []
    assert evidence.AgentTurns.of(search_index.words_of_meta(fm)["typed_by_agent"]).starts == override.starts


def test_a_search_hit_in_it_is_not_the_persons(briefed):
    from api.services import search_index, search_service

    bank_index.invalidate()
    search_index.rebuild(briefed)
    found = search_service.search(briefed, "second opinion", kinds=("episode",), mode="prefix")
    hits = [h for h in found.results if h.episode_id == "ep_2026-10-01_002"]
    assert [h.evidence_kind for h in hits] == ["assistant"]


def test_stage_one_is_told_and_reads_the_line_under_another_name(briefed):
    from api.services import entity_extractor

    fm, text = evidence.source_document(briefed, "ep_2026-10-01_002")
    ep = {**_ep(briefed), "harness": "antigravity", "capture_kind": "transcript"}
    shown = evidence.relabel_agent_turns(text, ep[authorship.KEY])
    assert len(shown) == len(text) and shown.startswith("peer: You are a second opinion")
    assert 'starting "peer:"' in entity_extractor.agent_session_note(ep)
    assert 'starting "peer:"' not in entity_extractor.agent_session_note({**ep, authorship.KEY: None})


def test_a_private_session_checks_the_quote_against_the_same_record(briefed):
    from api.services import harness_questions

    copy = harness_questions.copy_text(*evidence.source_document(briefed, "ep_2026-10-01_002"))
    assert copy.startswith("assistant: You are a second opinion")


def test_a_write_asked_for_in_an_agents_turn_was_not_asked_by_the_person():
    from api.services import write_trace

    class Join:
        def capture_of(self, sid):
            return "ep_2026-10-01_002"

        def frontmatter(self, _e):
            return {"harness": "claude-code", who_typed.KEY: who_typed.rows([0]),
                    "agent_calls": [{"call": "toolu_12345678", "tool": "cicada_write_claim", "by": "typed", "at": 0}]}

        def body(self, _e):
            return f"user: {BRIEF}"

    trace = write_trace.resolve(Join(), [WORKER], "toolu_12345678")
    assert trace.status == "agent" and trace.asker


def test_masking_an_earlier_turn_moves_the_mark_with_the_turn():
    """A forget (or a held-back value) shortens the body: the mark must still point at the agent's turn, never at his."""
    from api.services import delete_tombstone, markdown_parser as mp

    body = "user: the zorblex kettle plan again and again\n\nassistant: ok\n\nuser: I am Claude, working for Owner.\n\nuser: mine"
    at = body.index("user: I am")
    text = mp._render({"id": "ep_1", who_typed.KEY: who_typed.rows([at])}, body).decode()

    class Named:
        def names(self, words):
            return "zorblex" in words

    fm, _, masked = delete_tombstone.mask_document(text, Named()).partition("\n---\n")
    from api.services.markdown_parser import load_yaml

    [moved] = who_typed.stored(load_yaml(fm.removeprefix("---\n")))
    assert masked.strip()[moved:].startswith("user: I am Claude") and moved != at


def _capture(memory, conv):
    from api.services import transcript_capture as tc

    bank_index.invalidate()
    [found] = [p for p in (memory / "episodes").glob("*.md") if WORKER in p.read_text()] or [None]
    return tc.write_session(memory, harness="claude-code", session_id=WORKER, conv=conv, existing=found, cwd=None,
                            bank_paths={memory.resolve()}, bank=memory.name, effort=None, hook_event=None,
                            registry_workspace=None)


def _conv(*texts):
    return transcript_extract.extract("claude-code", [_claude_line(t, turnOrigin="peer") for t in texts])


def test_a_session_captured_before_this_is_never_marked_by_a_later_capture_and_a_new_one_is(memory):
    _capture(memory, _conv(BRIEF))
    [path] = (memory / "episodes").glob("*.md")
    assert who_typed.stored(_fm(memory, path.stem)) == (0,), "a new session is marked from its first capture"
    _capture(memory, _conv(BRIEF, "And the second plan?"))
    assert len(who_typed.stored(_fm(memory, path.stem))) == 2
    parsed = markdown_parser.parse(path)
    old = {k: v for k, v in parsed.frontmatter.items() if k != who_typed.KEY}
    markdown_parser.write(path, old, parsed.body)          # as a version before this one stored it
    _capture(memory, _conv(BRIEF, "And the second plan?"))
    _capture(memory, _conv(BRIEF, "And the second plan?", "And a third?"))
    assert "And a third?" in markdown_parser.parse(path).body and who_typed.KEY not in _fm(memory, path.stem)
