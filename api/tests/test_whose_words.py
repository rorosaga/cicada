"""Whose words a stored span holds is judged when a rule asks, never read off the claim (G253): the label there is from the
night it was written. Synthetic banks only; no engine and no network."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from api.services import bank_index, claim_reconciler, evidence, inbox_tend, markdown_parser, who_typed
from api.services.claims import Claim, Evidence
from api.tests.test_inbox_tend import memory  # noqa: F401
from api.tests.test_who_typed import WORKER, _session

SAID = "the pump runs at 40 bar"
LATER = "the pump runs at 55 bar"


def _doc(memory, eid, body, **fm):
    markdown_parser.write(memory / "episodes" / f"{eid}.md", {"id": eid, "timestamp": f"{eid[3:13]}T09:00:00+00:00", **fm}, body)
    bank_index.invalidate()


def _own(memory, eid, words):
    _session(memory, eid, [("user", words), ("assistant", "Noted.")], sid=WORKER)
    bank_index.invalidate()


def _typed(memory, eid, words):
    _session(memory, eid, [("user", words), ("user", "thanks")], sid=WORKER, **{who_typed.KEY: [{"offset": 0}]})
    bank_index.invalidate()


def _note(memory, eid, words):
    _doc(memory, eid, f"{words}\n", source="mcp", harness="claude-code")


def _save(memory, eid, words):
    _doc(memory, eid, f"# A page\n\n{words}\n", source="bookmark", url="https://example.com/a")


def _why(memory, eid, words):
    _doc(memory, eid, f"# A page\n\nIts description.\n\n## Why it was saved\n{words}\n", source="bookmark",
         url="https://example.com/a")


def _paste(memory, eid, words):
    _own(memory, eid, f'look at this\n<pasted_content id="1">\n{words}\n</pasted_content>\nwhat do you think?')


NOT_THEIRS = [_typed, _note, _save, _paste]


def _claim(memory, cid, eid, words, value, *, origin="", hash=None):  # noqa: A002
    """A claim labelled ``user`` on the night it was written, whatever its conversation's record says now."""
    text = evidence.source_document(memory, eid)[1]
    at = text.index(words)
    return Claim(id=cid, text=words, subject="pump", predicate="value-of-pressure", object=value, object_kind="literal",
                 observer="agent", source_trust="agent_extracted", origin=origin, valid_from=eid[3:13], source_episodes=[eid],
                 evidence=[Evidence(eid, at, at + len(words), "user", hash or evidence.body_hash(text))])


@pytest.mark.parametrize("write, theirs", [(_own, True), (_why, True), *[(w, False) for w in NOT_THEIRS]])
def test_a_stored_label_counts_only_while_the_conversation_still_says_so(memory, write, theirs):  # noqa: F811
    write(memory, "ep_2026-10-01_001", SAID)
    claim = _claim(memory, "clm_a", "ep_2026-10-01_001", SAID, "40 bar")
    assert inbox_tend.persons_words(claim, memory) is theirs
    assert claim.evidence[0].kind == "user", "judged, never rewritten"


@pytest.mark.parametrize("write", NOT_THEIRS)
def test_the_persons_words_are_never_closed_by_a_claim_with_an_old_label(memory, write):  # noqa: F811
    _own(memory, "ep_2026-10-01_001", SAID)
    write(memory, "ep_2026-10-02_001", LATER)
    theirs = _claim(memory, "clm_a", "ep_2026-10-01_001", SAID, "40 bar")
    other = _claim(memory, "clm_b", "ep_2026-10-02_001", LATER, "55 bar")
    assert not inbox_tend.may_close(other, [theirs], memory)
    assert inbox_tend.may_close(theirs, [other], memory)


@pytest.mark.parametrize("write", NOT_THEIRS)
def test_an_old_label_no_longer_shields_a_claim_when_sleep_reads_a_newer_value(memory, write):  # noqa: F811
    write(memory, "ep_2026-10-01_001", SAID)
    _doc(memory, "ep_2026-10-02_001", f"user: how is it?\nassistant: {LATER}\n")
    held = _claim(memory, "clm_a", "ep_2026-10-01_001", SAID, "40 bar")
    new = _claim(memory, "clm_b", "ep_2026-10-02_001", LATER, "55 bar")
    new.evidence[0].kind = "assistant"
    after, asked, _audit = claim_reconciler.reconcile_stage3(
        [new], {"pump": [held]}, SimpleNamespace(memory_path=memory), now_date="2026-10-03", decay=False)
    pump = {c.id: c for c in after["pump"]}
    assert (pump["clm_a"].superseded_by, asked) == ("clm_b", [])
    assert pump["clm_a"].evidence[0].kind == "user"


def test_the_label_stands_when_nothing_can_be_read_against_it(memory):  # noqa: F811
    _typed(memory, "ep_2026-10-01_001", SAID)
    claim = _claim(memory, "clm_a", "ep_2026-10-01_001", SAID, "40 bar", hash="0" * 12)
    assert inbox_tend.persons_words(claim, memory), "its text moved: the offsets say nothing about today's turns"
    assert inbox_tend.persons_words(claim, None)
    (memory / "episodes" / "ep_2026-10-01_001.md").unlink()
    bank_index.invalidate()
    assert inbox_tend.persons_words(claim, memory)
    _note(memory, "ep_2026-10-01_002", SAID)
    whole = _claim(memory, "clm_b", "ep_2026-10-01_002", SAID, "40 bar", hash="0" * 12)
    assert not inbox_tend.persons_words(whole, memory), "all of an agent's note is the agent's, wherever the span stands"


def test_words_typed_around_a_paste_stay_the_persons(memory):  # noqa: F811
    _own(memory, "ep_2026-10-01_001", f'<pasted_content id="1">\nthe manual\n</pasted_content>\n{SAID}')
    assert inbox_tend.persons_words(_claim(memory, "clm_a", "ep_2026-10-01_001", SAID, "40 bar"), memory)


@pytest.mark.parametrize("write, confirms", [(_own, True), *[(w, False) for w in NOT_THEIRS]])
def test_a_value_silence_kept_is_confirmed_by_the_persons_words_as_they_read_now(memory, write, confirms):  # noqa: F811
    """A paste, or another agent's turn, is labelled theirs and still confirms nothing (ruling 105)."""
    _own(memory, "ep_2026-10-01_001", SAID)
    kept = _claim(memory, "clm_a", "ep_2026-10-01_001", SAID, "40 bar")
    kept.unsure = "2026-10-02"
    write(memory, "ep_2026-10-03_001", SAID)
    again = _claim(memory, "clm_b", "ep_2026-10-03_001", SAID, "40 bar")
    claim_reconciler._reinforce(kept, again, memory)
    assert bool(kept.unsure) is not confirms
