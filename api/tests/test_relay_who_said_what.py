"""2026-12-11: a chat an app's model relayed, and the notes it saved in it, are read as one conversation with two speakers
(rulings 32, 50). Before, nothing told Stage 1 the person's lines from the app's, and one sentence of the person's became
two claims: the transcript's and the note's."""
from __future__ import annotations

from api.services import authorship, entity_extractor, evidence, markdown_parser, note_conversation

SID = "rc_ab12cd34_2026-12-10_0a1b2c3d"
CHAT = ("assistant: The renewal window opens on 2027-01-15. Take the beta-grant as a backup.\n"
        "user: I still need to apply to the alpha-fellowship.\n"
        "assistant: Then do that first.\n"
        "user: My password is hunter2-Alpha-99, keep that out.")
CHAT_FM = {"id": "ep_2026-12-10_001", "source": "claude-web", "origin": "claude-web", "harness": "claude-web",
           "session_id": SID, "capture_kind": "transcript", "evidence_kind": "assistant",
           "relay": {"app": "claude", "connector": "ab12cd34", "channel": "remote", "first": "x"}}
NOTE = "The person still needs to apply to the alpha-fellowship. The lease they showed me names bob-example."
NOTE_FM = {"id": "ep_2026-12-10_002", "source": "mcp-remote", "origin": "mcp", "harness": "claude-web",
           "session_id": SID, "timestamp": "2026-12-10T10:05:00+00:00"}


def _bank(tmp_path, chat_fm=CHAT_FM, body=CHAT):
    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    markdown_parser.write(memory / "episodes" / "ep_2026-12-10_001.md", chat_fm, body)
    markdown_parser.write(memory / "episodes" / "ep_2026-12-10_002.md", NOTE_FM, NOTE)
    return memory


def _claim(quote):
    return {"evidence": [evidence.verify(None, CHAT_FM["id"], quote, text=CHAT,
                                         kind_override=authorship.of(CHAT_FM)).to_dict()]}


def test_stage_one_is_told_who_speaks_in_a_relayed_chat():
    note = entity_extractor.relay_note(CHAT_FM)
    assert "between the person and Claude" in note and "never something the person decided" in note
    upgraded = {**CHAT_FM, "relay": {**CHAT_FM["relay"], "upgraded_at": "2026-12-11T00:00:00+00:00"}}
    assert entity_extractor.relay_note(upgraded) is None                        # the export's words: the person's own
    assert entity_extractor.relay_note({**CHAT_FM, "relay": None}) is None


def test_a_claim_on_the_apps_own_line_is_the_apps():
    of = entity_extractor.relay_observer
    assert of(_claim("Take the beta-grant as a backup"), CHAT_FM, CHAT) == "external:claude-web"
    theirs = _claim("I still need to apply to the alpha-fellowship")
    assert of(theirs, CHAT_FM, CHAT) is None
    assert theirs["evidence"][0]["kind"] == "assistant"      # ruling 32: relayed, still never the person's own words
    both = {"evidence": theirs["evidence"] + _claim("Then do that first")["evidence"]}
    assert of(both, CHAT_FM, CHAT) is None and of({"evidence": []}, CHAT_FM, CHAT) is None


def test_a_note_is_read_beside_the_conversation_it_was_saved_in(tmp_path):
    memory = _bank(tmp_path)
    block = note_conversation.prompt_note(memory, {**NOTE_FM, "content": NOTE})
    assert "| user: I still need to apply to the alpha-fellowship." in block and "only what the note adds" in block
    assert "hunter2-Alpha-99" not in block                   # held back here as from any engine
    assert not any(line.startswith(("user:", "assistant:")) for line in block.splitlines())
    # Not a note, a note with no conversation here, and a deleted one are read as before.
    assert note_conversation.prompt_note(memory, {**CHAT_FM, "content": CHAT}) is None
    assert note_conversation.prompt_note(memory, {**NOTE_FM, "session_id": "rc_other_2026-12-10_00000000"}) is None
    assert note_conversation.prompt_note(None, NOTE_FM) is None


def test_only_what_was_said_up_to_the_note_is_shown_and_never_too_much(tmp_path):
    later = CHAT.index("assistant: Then do")
    turns = [{"offset": 0, "ts": "2026-12-10T10:00:00+00:00", "speaker": "assistant"},
             {"offset": later, "ts": "2026-12-10T11:00:00+00:00", "speaker": "assistant"}]
    memory = _bank(tmp_path, {**CHAT_FM, "turns": turns})
    said = note_conversation.said_before(memory, NOTE_FM)
    assert "alpha-fellowship" in said and "Then do that first" not in said
    long = _bank(tmp_path / "long", CHAT_FM, "\n".join(f"user: line {i} about alpha-project" for i in range(2000)))
    said = note_conversation.said_before(long, NOTE_FM)
    assert len(said) <= note_conversation.SHOWN_CHARS and said.startswith("user: line") and "line 1999" in said
