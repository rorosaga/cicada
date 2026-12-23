"""Before Sleep reads, the turns of already captured sessions that another agent typed are marked (`who_typed.mark`).
Synthetic banks only; no engine and no network."""
from __future__ import annotations

import subprocess

from api.services import authorship, bank_index, chat_marks, evidence, markdown_parser, who_typed
from api.tests.test_inbox_tend import _commit, _entity, _git, memory, run  # noqa: F401
from api.tests.test_who_typed import BRIEF, WORKER, _fm, salt  # noqa: F401 (`salt` is autouse)
from api.tests.test_who_typed import _session as _stored

PLAIN_BRIEF = "Second opinion wanted on the plan below. For the record, Tool A is an agent harness, not an agent itself."
SENDER = "11111111-1111-4111-8111-111111111111"


def _session(memory, eid, turns, **fm):
    """A session captured since the record exists (it carries the key from birth, empty) that Sleep has not read."""
    return _stored(memory, eid, turns, **{who_typed.KEY: [], "processed": False, **fm})


def _sender(memory, salt, *texts, eid="ep_2026-10-01_001", start=None, sid=SENDER):
    return _session(memory, eid, [("user", "get a second opinion"), ("assistant", "Done.")], sid=sid,
                    harness="claude-code", start=start or "2026-10-01T08:00:00+00:00",
                    sent_marks=[chat_marks.mark(t, salt) for t in texts],
                    sent_whole=[chat_marks.whole(t, salt) for t in texts])


def _mark(memory):
    bank_index.invalidate()
    changed = who_typed.mark(memory)
    bank_index.invalidate()
    return changed


def test_a_turn_another_session_sent_is_marked_and_the_persons_own_is_not(memory, salt):
    _sender(memory, salt, PLAIN_BRIEF)
    own = "what do you think about the second option, honestly"
    _session(memory, "ep_2026-10-01_002", [("user", PLAIN_BRIEF), ("assistant", "Noted."), ("user", own)], sid=WORKER)
    assert _mark(memory) == ["episodes/ep_2026-10-01_002.md"]
    fm = _fm(memory, "ep_2026-10-01_002")
    assert fm[who_typed.KEY] == [{"offset": 0}] and list(fm)[-1] == "turns"
    assert (fm["content_hash"], fm["processed"]) == ("h", False), "metadata only: nothing is read again"
    doc = evidence.source_document(memory, "ep_2026-10-01_002")
    assert [t.role for t in evidence.turns(doc[1], override=authorship.of(fm))] == ["assistant", "assistant", "user"]
    assert _mark(memory) == [], "a second pass finds nothing to do"


def test_a_prompt_typed_after_a_slash_command_is_still_the_agents(memory, salt):
    _sender(memory, salt, PLAIN_BRIEF)
    _session(memory, "ep_2026-10-01_002", [("user", f"/plan {PLAIN_BRIEF}")], sid=WORKER)
    _mark(memory)
    assert _fm(memory, "ep_2026-10-01_002")[who_typed.KEY] == [{"offset": 0}]


def test_words_the_person_typed_first_and_an_agent_passed_on_later_stay_theirs(memory, salt):
    said = "please move the whole demo to the small cluster before friday, and tell the others"
    _session(memory, "ep_2026-10-01_002", [("user", said)], sid=WORKER, harness="claude-code",
             prompt_marks=[chat_marks.mark(said, salt)])
    _sender(memory, salt, said, eid="ep_2026-10-02_001", start="2026-10-02T09:00:00+00:00")
    assert _mark(memory) == []


def test_a_session_already_running_that_was_handed_the_persons_words_never_makes_them_an_agents(memory, salt):
    said = "please move the whole demo to the small cluster before friday, and tell the others"
    m = chat_marks.mark(said, salt)
    _session(memory, "ep_2026-10-01_002", [("user", said)], sid=WORKER, harness="claude-code", prompt_marks=[m])
    # The other session began earlier, got the same words an hour later, and passed them on.
    _session(memory, "ep_2026-10-01_001", [("user", "start the day"), ("assistant", "ok"), ("user", said)], sid=SENDER,
             harness="claude-code", start="2026-10-01T08:00:00+00:00",
             prompt_marks=[m], sent_marks=[m])
    path = memory / "episodes" / "ep_2026-10-01_001.md"
    parsed = markdown_parser.parse(path)
    parsed.frontmatter["turns"][2]["ts"] = "2026-10-01T10:00:00+00:00"
    markdown_parser.write(path, parsed.frontmatter, parsed.body)
    _mark(memory)
    assert who_typed.stored(_fm(memory, "ep_2026-10-01_002")) == ()


def test_an_agent_that_says_who_it_is_is_marked_with_no_sender_on_record(memory):
    _session(memory, "ep_2026-10-01_002", [("user", BRIEF), ("assistant", "Noted.")], sid=WORKER)
    _mark(memory)
    assert _fm(memory, "ep_2026-10-01_002")[who_typed.KEY] == [{"offset": 0}]


def test_a_person_who_has_an_agents_name_may_say_it(memory):
    _entity(memory, "owner-example", type="person", owner=True, name="Claude Example", status="active")
    _session(memory, "ep_2026-10-01_002", [("user", "I am Claude, working for a small lab this year.")], sid=WORKER)
    assert _mark(memory) == []


def test_a_chat_the_person_said_is_theirs_is_left_alone(memory, salt):
    from api.services import chat_shelf

    _sender(memory, salt, PLAIN_BRIEF)
    _session(memory, "ep_2026-10-01_002", [("user", PLAIN_BRIEF)], sid=WORKER)
    chat_shelf.set_marks(memory, WORKER, role="person")
    assert _mark(memory) == []


def test_sleep_marks_the_sessions_before_it_reads_them_in_a_commit_of_its_own(memory, salt):
    from api.services import sleep_cycle

    _sender(memory, salt, PLAIN_BRIEF)
    _session(memory, "ep_2026-10-01_002", [("user", PLAIN_BRIEF)], sid=WORKER)
    _commit(memory)
    run(sleep_cycle._index_without_model_safely(memory))
    message = _git(memory, "log", "-1", "--format=%B", "--", "episodes/ep_2026-10-01_002.md")
    assert "Cicada-Author: cicada" in message and "sleep/who-typed" in message
    assert _changed_in_head(memory) == {"episodes/ep_2026-10-01_002.md"}
    bank_index.invalidate()
    assert authorship.of(_fm(memory, "ep_2026-10-01_002")).starts == {0}


def _changed_in_head(memory):
    return set(_git(memory, "show", "--name-only", "--format=", "HEAD").split())


def test_a_deleted_conversation_leaves_the_marking_commit_too(memory, salt, monkeypatch, tmp_path):
    """The mark sits in the episode's own header and the commit names the episode like a capture does: "delete for good"
    reaches both."""
    from api.services import hard_delete, recently_deleted

    monkeypatch.setenv("CICADA_LOG_DIR", str(tmp_path / "home" / "logs"))
    gone = "ep_2026-10-01_002"
    _session(memory, gone, [("user", BRIEF), ("user", "the zorblex kettle leaked")], sid=WORKER)
    _commit(memory)
    changed = _mark(memory)
    assert changed == [f"episodes/{gone}.md"]
    page = memory / "episodes" / f"{gone}.md"
    read = markdown_parser.parse(page)
    markdown_parser.write(page, {**read.frontmatter, "processed": True}, read.body)    # Sleep read it since
    bank_index.invalidate()
    _git(memory, "add", "-A")
    _git(memory, "commit", "-qm", who_typed.commit_message(changed, "2026-10-02"))
    entry = recently_deleted.delete(memory, [gone], forget=True)["entry"]
    hard_delete.empty(memory, [entry])
    left = subprocess.run(["git", "cat-file", "--batch-all-objects", "--batch"], cwd=memory, check=True,
                          capture_output=True).stdout
    assert b"zorblex" not in left and b"I am Claude, working for" not in left


LONG = "Second opinion wanted on the plan below. " + "Keep the list short and say what you would drop first. " * 4


def test_a_turn_is_the_agents_only_when_the_whole_of_it_was_sent(memory, salt):
    _sender(memory, salt, LONG)
    _session(memory, "ep_2026-10-01_002", [("user", LONG + "and tell me what it costs, I only have an hour")], sid=WORKER)
    _session(memory, "ep_2026-10-01_003", [("user", LONG[:47] + "\n</pasted_content>" + LONG[47:])],
             sid="33333333-3333-4333-8333-333333333333")
    assert _mark(memory) == ["episodes/ep_2026-10-01_003.md"], "a terminal may split a message inside a word"


def test_a_sender_captured_before_whole_marks_proves_only_a_short_turn(memory, salt):
    _session(memory, "ep_2026-10-01_001", [("user", "ask around")], sid=SENDER, harness="claude-code",
             start="2026-10-01T08:00:00+00:00", sent_marks=[chat_marks.mark(t, salt) for t in (LONG, LONG[:80])])
    _session(memory, "ep_2026-10-01_002", [("user", LONG), ("user", LONG[:80])], sid=WORKER)
    _mark(memory)
    [at] = who_typed.stored(_fm(memory, "ep_2026-10-01_002"))
    assert at > 0


def test_words_the_person_typed_anywhere_first_stay_theirs_when_an_agent_passes_them_on(memory, salt):
    _session(memory, "ep_2026-09-30_001", [("user", PLAIN_BRIEF)], sid="33333333-3333-4333-8333-333333333333",
             prompt_marks=[chat_marks.mark(PLAIN_BRIEF, salt)])
    _sender(memory, salt, PLAIN_BRIEF)
    _session(memory, "ep_2026-10-01_002", [("user", PLAIN_BRIEF)], sid=WORKER)
    assert _mark(memory) == []


def test_a_stored_label_reads_as_the_agents_once_its_turn_is_marked(memory, salt):
    """A fact saved before the mark keeps ``kind: user`` in the file; every reader of it says what the record says now."""
    from api.services import explore_plan, provenance
    from api.services.claims import parse_claims

    eid = "ep_2026-10-01_002"
    path = _session(memory, eid, [("user", BRIEF), ("user", "Tool A saves me an hour a day")], sid=WORKER)
    body = markdown_parser.parse(memory / "episodes" / f"{eid}.md").body
    his = body.index("Tool A saves")

    def fact(cid, start, text):
        return (f"- id: {cid}\n  text: {text}\n  subject: tool-a\n  predicate: is\n  object: x\n  observer: agent\n"
                f"  source_episodes: [{eid}]\n  evidence:\n  - {{kind: user, episode: {eid}, start: {start}, end: {start + 12}, "
                f"hash: {evidence.body_hash(body)}}}\n")

    _entity(memory, "tool-a", type="tool", name="Tool A", status="active", source_episodes=[eid],
            body="## Summary\nA tool.\n\n```claims\n" + fact("clm_a", body.index("Tool A is an"), "Tool A is a harness")
            + fact("clm_b", his, "Tool A saves time") + "```\n")
    bank_index.invalidate()
    assert len(explore_plan.said_in_conversations(memory, "tool-a")) == 2
    _mark(memory)
    assert explore_plan.said_in_conversations(memory, "tool-a") == ["Tool A saves time"]
    override = authorship.of(_fm(memory, eid))
    assert evidence.kind_now("user", body, his, override) == "user"
    kinds = {}
    for row in provenance.episode_citations(memory, eid).citations:
        kinds[row.claim_id] = row.kind
    assert kinds == {"clm_a": "assistant", "clm_b": "user"} and path is not None
    assert {c.evidence[0].kind for c in parse_claims(markdown_parser.parse(memory / "entities" / "tool-a.md").body)} == {"user"}


def test_a_session_from_before_the_record_is_never_marked_and_no_transcript_is_read_again(memory, salt):
    from api.services import transcript_capture as tc

    _sender(memory, salt, PLAIN_BRIEF)
    path = _session(memory, "ep_2026-10-01_002", [("user", PLAIN_BRIEF)], sid=WORKER)
    parsed = markdown_parser.parse(memory / "episodes" / "ep_2026-10-01_002.md")
    old = {k: v for k, v in parsed.frontmatter.items() if k != who_typed.KEY}
    markdown_parser.write(memory / "episodes" / "ep_2026-10-01_002.md", old, parsed.body)
    assert _mark(memory) == [] and path is not None and "sent_whole" in tc.META_KEYS
    assert "sent_whole" not in chat_marks.MARK_KEYS, "the one backfill stays as it was"


def test_briefs_that_open_alike_are_told_apart(memory, salt):
    """The first 100 characters of two briefs are the same: one nobody can prove does not make the next one the person's."""
    opening = "Read the worker page and the team page, then your brief in the folder of this week, and do the brief. " * 2
    one, two = opening + "It is brief one.", opening + "It is brief two."
    _session(memory, "ep_2026-09-30_001", [("user", one)], sid="33333333-3333-4333-8333-333333333333",
             prompt_marks=[chat_marks.mark(one, salt)])
    _sender(memory, salt, two)
    _session(memory, "ep_2026-10-01_002", [("user", two)], sid=WORKER)
    assert _mark(memory) == ["episodes/ep_2026-10-01_002.md"]


def test_a_real_capture_records_the_whole_text_and_the_next_pass_marks_the_receiver(memory, salt):
    """End to end: both sessions captured by the capture code, the sender last, then the pass before Sleep reads."""
    import json

    from api.services import transcript_capture as tc, transcript_extract

    def line(role, content, sid, minute):
        return json.dumps({"type": role, "sessionId": sid, "cwd": "/x", "timestamp": f"2026-10-01T09:{minute:02d}:00Z",
                           "message": {"role": role, "content": content}})

    def capture(sid, lines):
        bank_index.invalidate()
        conv = transcript_extract.extract("claude-code", lines, keep_assistant=True)
        return tc.write_session(memory, harness="claude-code", session_id=sid, conv=conv, existing=None, cwd=None,
                                bank_paths={memory.resolve()}, bank=memory.name, effort=None, hook_event=None,
                                registry_workspace=None).episode_id

    call = {"type": "tool_use", "id": "t1", "name": "SendMessage", "input": {"to": "worker", "message": LONG}}
    got = capture(WORKER, [line("user", LONG, WORKER, 5), line("user", LONG + "and a line of my own", WORKER, 6)])
    assert _fm(memory, got)[who_typed.KEY] == [], "nothing at capture says who typed it"
    sent = capture(SENDER, [line("user", "ask around", SENDER, 1), line("assistant", [call], SENDER, 4)])
    fm = _fm(memory, sent)
    assert chat_marks.whole(LONG, salt) in fm["sent_whole"] and LONG[:30] not in str(fm)
    assert _mark(memory) == [f"episodes/{got}.md"] and who_typed.stored(_fm(memory, got)) == (0,)


def test_what_sleep_has_already_read_stays_as_it_was_read(memory, salt):
    _sender(memory, salt, PLAIN_BRIEF)
    _session(memory, "ep_2026-10-01_002", [("user", PLAIN_BRIEF)], sid=WORKER, processed=True)
    assert _mark(memory) == []
