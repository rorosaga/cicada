"""G253 (ruling 92): who is talking in a chat, as hashed marks, and the person's chats in one list. Invented values."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, chat_list, chat_marks, chat_shelf, markdown_parser, transcript_extract

BRIEF = "You are alpha-worker. Read the brief in the shared folder and follow it, then report back."
SALT = "0" * 32


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "inbox"):
        (memory / sub).mkdir(parents=True)
    monkeypatch.setattr(chat_marks, "_salt", lambda home=None, create=True: SALT)
    bank_index.invalidate()
    return memory


def _line(**kw):
    return json.dumps(kw)


def test_origins_and_marks_come_from_the_transcript_never_its_words():
    lines = [
        _line(type="user", sessionId="s1", promptSource="typed", turnOrigin="human",
              message={"role": "user", "content": BRIEF}),
        _line(type="assistant", sessionId="s1", message={"role": "assistant", "content": [
            {"type": "tool_use", "name": "Bash",
             "input": {"command": 'herdr agent prompt beta "Please check the alpha-project build and tell me what failed."'}},
            {"type": "text", "text": "Sent."}]}),
        _line(type="user", sessionId="s1", promptSource="sdk", turnOrigin="sdk",
              message={"role": "user", "content": "a headless run asks something long enough to count here"}),
        _line(type="user", sessionId="s1", turnOrigin="peer", origin={"kind": "peer"},
              message={"role": "user", "content": "another session says hello with a long enough message"}),
    ]
    import unittest.mock as mock

    with mock.patch.object(chat_marks, "_salt", lambda home=None, create=True: SALT):
        conv = transcript_extract.extract("claude-code", lines)
    assert conv.prompt_sources == {"typed": 1, "headless": 1, "peer": 1}
    assert conv.prompt_marks == [chat_marks.mark(BRIEF, SALT)]
    assert conv.sent_marks == [chat_marks.mark("Please check the alpha-project build and tell me what failed.", SALT)]
    assert all(len(m) == 16 and "alpha" not in m for m in conv.prompt_marks + conv.sent_marks)


def test_a_paste_wrapper_and_spacing_do_not_change_a_mark():
    wrapped = f'\n\n<pasted_content id="ab12">\n{BRIEF}\n</pasted_content>'
    assert chat_marks.mark(wrapped, SALT) == chat_marks.mark("  " + BRIEF.upper(), SALT)
    assert chat_marks.mark("too short", SALT) is None and chat_marks.mark(BRIEF, None) is None


def test_heredocs_and_tool_inputs_are_read_for_marks():
    cmd = "cat > /tmp/x <<'EOF'\n" + BRIEF + "\nEOF\nherdr agent prompt beta \"$(cat /tmp/x)\""
    assert BRIEF in chat_marks.sent_texts("Bash", {"command": cmd})
    assert chat_marks.sent_texts("SendMessage", {"to": "beta", "message": BRIEF}) == [BRIEF]
    assert chat_marks.sent_texts("Bash", None) == []


@pytest.mark.parametrize("sources, marks, sent, expected", [
    ({"typed": 3}, ["a", "b", "c"], {"a"}, "agent"),          # a third came from another session
    ({"typed": 10}, list("abcdefghij"), {"a"}, "person"),
    ({"headless": 2}, [], set(), "agent"),
    ({}, [], set(), None),                                     # no marks: an older capture
])
def test_role(sources, marks, sent, expected):
    assert chat_marks.role(sources, marks, sent) == expected


@pytest.mark.parametrize("by_record, expected", [(4, "person"), (5, "agent")])
def test_a_chat_is_an_agents_when_half_of_all_its_turns_are_marked_so(by_record, expected):
    """A chat the person leads can hold a third of agents' messages, and their own are often too short for a mark."""
    assert chat_marks.role({"typed": 10}, ["a", "b", "c"], set(), by_record) == expected


def _session(memory, eid, sid, *, title, when, prompt_marks=(), sent_marks=(), typed=0, reply="Done for now."):
    fm = {"id": eid, "timestamp": when, "last_turn_at": when, "source": "claude-code", "origin": "claude-code",
          "harness": "claude-code", "session_id": sid, "capture_kind": "transcript", "title": title,
          "processed": True, "project_dir": "/tmp/alpha"}
    if typed:
        fm["prompt_sources"] = {"typed": typed}
    if prompt_marks:
        fm["prompt_marks"] = list(prompt_marks)
    if sent_marks:
        fm["sent_marks"] = list(sent_marks)
    markdown_parser.write(memory / "episodes" / f"{eid}.md", fm, f"user: {title}\n\nassistant: {reply}\n")


def _two_sessions(memory):
    brief = chat_marks.mark(BRIEF, SALT)
    _session(memory, "ep_2026-12-01_001", "11111111-1111-4111-8111-111111111111", title="Plan the alpha launch",
             when="2026-12-01T09:00:00Z", typed=4, prompt_marks=["m1", "m2"], sent_marks=[brief],
             reply="Here is the launch plan.\nMore lines.")
    _session(memory, "ep_2026-12-01_002", "22222222-2222-4222-8222-222222222222", title=BRIEF,
             when="2026-12-01T10:00:00Z", typed=1, prompt_marks=[brief])


def test_the_list_splits_the_persons_chats_from_the_agents(bank):
    _two_sessions(bank)
    rows = chat_list.rows(bank)
    by = {r["title"]: r for r in rows}
    assert by["Plan the alpha launch"]["role"] == "person" and by[BRIEF]["role"] == "agent"
    assert by["Plan the alpha launch"]["preview"] == "Here is the launch plan."
    assert by["Plan the alpha launch"]["open"] == {"kind": "session", "value": "11111111-1111-4111-8111-111111111111"}
    assert [r["title"] for r in rows] == [BRIEF, "Plan the alpha launch"]        # newest first
    assert chat_list.counts(bank) == {"person": 1, "agent": 1, "people": 0, "archived": 0}


def test_the_persons_marks_win(bank):
    _two_sessions(bank)
    agent_id = "22222222-2222-4222-8222-222222222222"
    chat_shelf.set_marks(bank, agent_id, role="person", pinned=True, title="Worker I watch")
    chat_shelf.set_marks(bank, "11111111-1111-4111-8111-111111111111", archived=True)
    rows = chat_list.rows(bank)
    assert [(r["title"], r["role"], r["roleBy"], r["pinned"]) for r in rows] == [("Worker I watch", "person", "person", True)]
    assert [r["title"] for r in chat_list.rows(bank, archived=True)] == ["Plan the alpha launch"]
    with pytest.raises(ValueError):
        chat_shelf.set_marks(bank, agent_id, role="robot")


def test_the_routes(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    monkeypatch.setattr("api.routers.chats._backfill_once", lambda _m: None)
    _two_sessions(bank)
    client = TestClient(main.app)
    listed = client.get("/chats", params={"role": "person"}).json()
    assert [c["title"] for c in listed["chats"]] == ["Plan the alpha launch"] and listed["counts"]["agent"] == 1
    assert client.post("/chats/nope", json={"pinned": True}).status_code == 404
    ok = client.post("/chats/22222222-2222-4222-8222-222222222222", json={"role": "person"})
    assert ok.status_code == 200 and ok.json()["changed"] is True
    assert client.get("/chats").json()["counts"] == {"person": 2, "agent": 0, "people": 0, "archived": 0}
    config.get_settings.cache_clear()


def test_the_backfill_marks_older_sessions_once(bank, tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    sid = "33333333-3333-4333-8333-333333333333"
    _session(bank, "ep_2026-11-30_001", sid, title="older", when="2026-11-30T09:00:00Z")
    root = tmp_path / "projects"
    from api.services import session_stats

    (root / session_stats.project_slug("/tmp/alpha")).mkdir(parents=True)
    (root / session_stats.project_slug("/tmp/alpha") / f"{sid}.jsonl").write_text(
        _line(type="user", sessionId=sid, promptSource="typed", message={"role": "user", "content": BRIEF}) + "\n")
    assert chat_marks.backfill(bank, transcript_root=root, commit=False) == {"marked": 1, "missing": 0}
    fm = markdown_parser.parse(bank / "episodes" / "ep_2026-11-30_001.md").frontmatter
    assert fm["prompt_sources"] == {"typed": 1} and fm["prompt_marks"] == [chat_marks.mark(BRIEF, SALT)]
    assert chat_marks.backfill(bank, transcript_root=root, commit=False)["skipped"] == "done"


def _sitting(memory, eid, *, conversation, name, first, last, body, source="whatsapp"):
    fm = {"id": eid, "timestamp": first, "source": source, "origin": source, "service": "WhatsApp",
          "conversation": conversation, "source_id": f"{source}:{conversation}:{first}", "sitting_first_at": first,
          "sitting_last_at": last, "correspondent": {"kind": "person", "name": name, "decided_by": "rule"},
          "title": f"WhatsApp · {name} · {first[:10]}", "processed": True}
    markdown_parser.write(memory / "episodes" / f"{eid}.md", fm, body)


def test_chats_with_people_are_one_row_per_conversation(bank):
    """G253 slice 3: every sitting of one ticked chat is one row, titled by the person, its last message the preview."""
    _two_sessions(bank)
    _sitting(bank, "ep_2026-11-30_011", conversation="c0ffee", name="Bob Example", first="2026-11-30T18:00:00Z",
             last="2026-11-30T18:20:00Z", body="speaker:Bob Example: Are we still on for Friday?\n\nuser: Yes!\n")
    _sitting(bank, "ep_2026-12-01_012", conversation="c0ffee", name="Bob Example", first="2026-12-01T08:00:00Z",
             last="2026-12-01T08:05:00Z", body="user: Running late\n\nspeaker:Bob Example: No worries, see you soon\n")
    people = chat_list.rows(bank, kind="people")
    assert [(r["title"], r["provider"], r["kind"], r["role"]) for r in people] == [
        ("Bob Example", "whatsapp", "people", "person")]
    assert people[0]["preview"] == "No worries, see you soon" and people[0]["lastAt"] == "2026-12-01T08:05:00Z"
    assert people[0]["open"] is None and len(people[0]["episodes"]) == 2
    assert chat_list.counts(bank) == {"person": 1, "agent": 1, "people": 1, "archived": 0}
    assert {r["kind"] for r in chat_list.rows(bank, kind="ai")} == {"ai"}


@pytest.mark.parametrize("command", [
    "rex send -b 7 '{t}'; rex send-key -b 7 enter",
    'msg="{t}"; rex send -b 7 "$msg"',
    '(rex send -b 7 "{t}")&',
    'tool run --message="{t}"',
])
def test_a_text_sent_from_a_shell_is_the_text_the_other_session_got(command):
    """G253: a `;` against the quote or the variable it was put in was hashed with it, so the text matched nobody's turn."""
    text = "Orchestrator: run the small suite (twice) & report, then stop"
    assert text in chat_marks.sent_texts("Bash", {"command": command.format(t=text)})


def test_an_escaped_dollar_or_backtick_is_sent_plain():
    sent = chat_marks.sent_texts("Bash", {"command": 'rex send -b 7 "Orchestrator: run \\`make x\\` for \\$5 and report back"'})
    assert "Orchestrator: run `make x` for $5 and report back" in sent


def test_what_is_no_message_takes_no_room():
    assert chat_marks.sent_texts("Edit", {"old_string": BRIEF, "new_string": BRIEF}) == []
    assert chat_marks.sent_texts("Bash", {"command": "cat /a/very/long/path/to/some/file/that/is/no/message.md"}) == []
    assert chat_marks.sent_texts("Write", {"file_path": "/a/b.md", "content": BRIEF}) == [BRIEF]
