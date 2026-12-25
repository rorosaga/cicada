"""What an agent types through a script is marked although no hash of the whole turn fits (`who_typed._typed_by_scripts`,
G253), and what the person types beside it stays theirs. Synthetic banks only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from api.services import bank_index, chat_marks, markdown_parser, who_typed
from api.tests.test_inbox_tend import _episode, memory  # noqa: F401
from api.tests.test_who_typed import salt  # noqa: F401 (autouse)

NOON = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
ORDERS = [f"part {n} of the alpha-project is merged now, so take it in before you go on with yours ({'x' * n})" for n in range(1, 9)]


def _chat(memory, n, turns, **fm):
    """Session ``n``; ``turns``: ``(seconds after noon, words)`` typed into it."""
    sid = f"{n:08d}-0000-4000-8000-000000000000"
    body, rows = "", []
    for after, text in turns:
        body += "\n" if body else ""
        rows.append({"offset": len(body), "ts": (NOON + timedelta(seconds=after)).isoformat(), "speaker": "user"})
        body += f"user: {text}"
    fields = {"processed": False, who_typed.KEY: [], **fm}
    _episode(memory, f"ep_2026-10-02_{n:03d}", body, session_id=sid, harness="claude-code", source="claude-code",
             origin="claude-code", capture_kind="transcript", content_hash="h", timestamp=rows[0]["ts"],
             last_turn_at=rows[-1]["ts"], prompt_marks=[m for _a, t in turns if (m := chat_marks.mark(t, chat_marks._salt()))],
             **fields, turns=rows)


def _lead(memory, *texts):
    """The session whose agent sent ``texts``, running since the morning."""
    salt = chat_marks._salt()
    _chat(memory, 900, [(-9000, "please keep the others going")],
          sent_marks=[chat_marks.mark(t, salt) for t in texts], sent_whole=[chat_marks.whole(t, salt) for t in texts])


def _found(memory, **kw):
    """``{session: [rule of each marked turn]}``."""
    bank_index.invalidate()
    return {int(path.stem[-3:]): list(rules.values()) for path, _rel, rules in who_typed.find(memory, **kw)}


def test_a_sent_text_behind_the_words_a_script_adds_is_the_agents(memory):
    _lead(memory, *ORDERS[:3])
    for n in range(3):
        _chat(memory, n + 1, [(100 * n, f"Word from upstairs: {ORDERS[n]}"), (100 * n + 50, "wait, show me first")])
    assert _found(memory) == {1: ["headed"], 2: ["headed"], 3: ["headed"]}


@pytest.mark.parametrize("typed", [
    "ok do this one now: {}",                                              # once: nothing shows a script
    'look at this\n<pasted_content id="1">\n{}\n</pasted_content>',        # words around a paste
])
def test_the_persons_words_before_an_agents_text_stay_theirs(memory, typed):
    _lead(memory, *ORDERS[:4])
    for n in range(3):
        _chat(memory, n + 1, [(100 * n, f"Word from upstairs: {ORDERS[n]}")])
    _chat(memory, 4, [(500, typed.format(ORDERS[3]))])
    assert 4 not in _found(memory)


@pytest.mark.parametrize("apart, proven, rules", [
    (1, True, {1: ["sent", "burst"], 2: ["burst"], 3: ["burst"]}),
    (20, True, {1: ["sent"]}),       # hands can do that
    (1, False, {}),                  # no agent is known to type into any of them
])
def test_one_text_in_several_sessions_within_seconds_is_a_loops(memory, apart, proven, rules):
    said = "the machine restarts at ten, so commit what you have and write down where you stopped"
    _lead(memory, *(ORDERS[:1] if proven else []))
    _chat(memory, 1, [(0, ORDERS[0]), (100, said)])
    _chat(memory, 2, [(100 + apart, said)])
    _chat(memory, 3, [(100 + 2 * apart, said)])
    assert _found(memory) == rules


def _team(memory, opening="Word from upstairs:"):
    """Five proven turns in three sessions that open alike."""
    _lead(memory, *(f"{opening} {o}" for o in ORDERS[:5]))
    for n in range(5):
        _chat(memory, n + 1, [(100 * n, f"{opening} {ORDERS[n]}")])


def test_an_opening_most_of_whose_turns_are_proven_marks_the_rest(memory):
    _team(memory)
    _chat(memory, 6, [(700, "Word from upstairs: the slot is yours"), (800, "word is the slot is yours, is it?")])
    assert _found(memory)[6] == ["opening"]


def test_what_was_typed_before_any_agent_opened_so_stays_the_persons(memory):
    _team(memory)
    _chat(memory, 6, [(-700, "Word from upstairs: the slot is yours")])
    assert 6 not in _found(memory)


def test_the_persons_own_way_to_open_is_never_learned_from_a_few_agents(memory):
    _team(memory, "can you check whether")
    for n in range(6, 12):
        _chat(memory, n, [(100 * n, f"can you check whether the lamp {n} is on")])
    assert not set(_found(memory)) & set(range(6, 12))


def test_a_stored_mark_nothing_proves_teaches_nothing(memory):
    for n in range(1, 7):
        _chat(memory, n, [(100 * n, f"Word from upstairs: {ORDERS[n]}")], **{who_typed.KEY: [{"offset": 0}]})
    _chat(memory, 7, [(900, "Word from upstairs: the slot is yours")])
    assert _found(memory) == {}


def test_what_sleep_read_is_only_counted_for_a_repair(memory):
    _team(memory)
    _chat(memory, 6, [(700, "Word from upstairs: the slot is yours")], processed=True)
    assert 6 not in _found(memory) and _found(memory, already_read=True)[6] == ["opening"]
    bank_index.invalidate()
    held = memory / "episodes" / "ep_2026-10-02_006.md"
    who_typed.mark(memory)
    before = markdown_parser.parse(held)
    assert before.frontmatter[who_typed.KEY] == []
    bank_index.invalidate()
    assert who_typed.mark(memory, already_read=True) == ["episodes/ep_2026-10-02_006.md"]
    after = markdown_parser.parse(held)
    assert after.frontmatter == {**before.frontmatter, who_typed.KEY: [{"offset": 0}]} and after.body == before.body
