"""A value that changed within one conversation (2026-12-07): the later word closes the earlier, no question.

Measured on the owner's bank (counts only): value conflicts were the largest share of new inbox questions, and most
paired two values from one conversation — a number that changed during a working session. The trust table supersedes
only on a newer day, so a same-day pair always asked, and the offered value was held only in the question, so nothing
could ever settle it. ``claim_reconciler.said_order`` now orders two values of one day by where each was last said in a
conversation both are spans of. Only the person's own turns order anything (owner 2026-12-08): a later value in an
assistant's turn closes nothing. Synthetic names only; no model, no network.
"""
from __future__ import annotations

import pytest

from api.services import predicates
from api.services.claim_reconciler import SAID_LATER, reconcile_stage3, said_order
from api.services.claims import Claim, Evidence, value_predicate

EP = "ep_2023-08-11_003"
DAY = "2023-08-11"


class _Settings:
    def __init__(self, memory_path):
        self.memory_path = memory_path
        self.litellm_model = "test-model"
        self.archive_threshold = 0.2
        self.decay_nudge_threshold = 0.4


def _value(cid, value, spans, *, kind="user", day=DAY, origin="claude-code", episode=EP, **kw):
    """A value of one attribute said at ``spans`` (start offsets) in ``episode``."""
    return Claim(id=cid, text=f"bench-example shelf height: {value}", subject="bench-example",
                 predicate=value_predicate("shelf height"), object=value, object_kind="literal", valid_from=day,
                 source_trust="agent_extracted", origin=origin, source_episodes=[episode],
                 evidence=[Evidence(episode=episode, start=s, end=s + 12, kind=kind, hash="h") for s in spans], **kw)


def _reconcile(tmp_path, incoming, existing):
    predicates.install_predicate_map(tmp_path)
    out: dict[str, list[Claim]] = {}
    for c in existing:
        out.setdefault(c.subject, []).append(c)
    reconciled, nudges, audit = reconcile_stage3(incoming, out, _Settings(tmp_path), cardinality_fn=lambda _p: False,
                                                 now_date="2023-08-12", decay=False)
    return {c.id: c for c in reconciled.get("bench-example", [])}, nudges, audit


def _asked(nudges):
    return [n for n in nudges if n.get("action") == "conflict_nudge"]


def test_the_later_value_in_one_conversation_closes_the_earlier(tmp_path):
    held = _value("clm_72", "72 cm", [100])
    later = _value("clm_80", "80 cm", [500])
    by_id, nudges, audit = _reconcile(tmp_path, [later], [held])
    assert by_id["clm_72"].superseded_by == "clm_80" and by_id["clm_72"].valid_to == DAY
    assert by_id["clm_80"].valid_to is None and by_id["clm_80"].supersedes == "clm_72"
    assert _asked(nudges) == []
    assert any(a["action"] == "supersede_said_later" and a["episode"] == EP for a in audit)
    why = by_id["clm_72"].closed_why
    assert why["rule"] == SAID_LATER and why["by"] == "cicada" and why["ref"] == EP


@pytest.mark.parametrize("kind", ["assistant", "speaker", "media", "reasoning", "page"])
def test_a_later_value_the_person_did_not_say_closes_nothing(tmp_path, kind):
    held = _value("clm_72", "72 cm", [100], kind="assistant")
    later = _value("clm_80", "80 cm", [500], kind=kind)
    by_id, nudges, audit = _reconcile(tmp_path, [later], [held])
    assert by_id["clm_72"].valid_to is None and "clm_80" not in by_id and _asked(nudges)
    assert not any(a["action"] in ("supersede_said_later", "superseded_said_earlier") for a in audit)


def test_the_persons_later_word_closes_the_assistants_earlier_value(tmp_path):
    held = _value("clm_72", "72 cm", [100], kind="assistant")
    by_id, nudges, _ = _reconcile(tmp_path, [_value("clm_80", "80 cm", [500])], [held])
    assert by_id["clm_72"].superseded_by == "clm_80" and _asked(nudges) == []


def test_an_assistants_later_return_to_a_value_is_not_the_persons_order(tmp_path):
    """The person said 80, the assistant then said 72 again: neither is the person's last word over the other."""
    held = _value("clm_72", "72 cm", [900], kind="assistant")
    by_id, nudges, _ = _reconcile(tmp_path, [_value("clm_80", "80 cm", [500])], [held])
    assert by_id["clm_72"].valid_to is None and _asked(nudges)


def test_a_value_read_after_but_said_before_is_history(tmp_path):
    held = _value("clm_80", "80 cm", [500])
    earlier = _value("clm_72", "72 cm", [100])
    by_id, nudges, audit = _reconcile(tmp_path, [earlier], [held])
    assert by_id["clm_80"].valid_to is None
    assert by_id["clm_72"].superseded_by == "clm_80" and by_id["clm_72"].valid_to == DAY
    assert _asked(nudges) == [] and any(a["action"] == "superseded_said_earlier" for a in audit)


def test_the_last_time_a_value_was_said_decides(tmp_path):
    """72, then 80, then 72 again: the page keeps 72, and 80 is history."""
    held = _value("clm_72", "72 cm", [100, 900])
    middle = _value("clm_80", "80 cm", [500])
    by_id, nudges, _ = _reconcile(tmp_path, [middle], [held])
    assert by_id["clm_72"].valid_to is None and by_id["clm_80"].superseded_by == "clm_72"
    assert _asked(nudges) == []


def test_the_persons_own_words_are_never_closed_by_the_assistants_later_ones(tmp_path):
    held = _value("clm_72", "72 cm", [100], kind="user")
    later = _value("clm_80", "80 cm", [500], kind="assistant")
    by_id, nudges, audit = _reconcile(tmp_path, [later], [held])
    assert by_id["clm_72"].valid_to is None and "clm_80" not in by_id
    assert _asked(nudges) and any(a["action"] == "value_kept_for_persons_words" for a in audit)


def test_the_persons_earlier_words_are_never_made_history_by_the_assistants(tmp_path):
    held = _value("clm_80", "80 cm", [500], kind="assistant")
    earlier = _value("clm_72", "72 cm", [100], kind="user")
    by_id, nudges, _ = _reconcile(tmp_path, [earlier], [held])
    assert "clm_72" not in by_id and by_id["clm_80"].valid_to is None
    assert _asked(nudges)


def test_the_persons_later_word_closes_their_earlier_one(tmp_path):
    """The same rail as a newer day: the person's own later word may close their own earlier one."""
    held = _value("clm_72", "72 cm", [100], kind="user")
    later = _value("clm_80", "80 cm", [500], kind="user")
    by_id, nudges, _ = _reconcile(tmp_path, [later], [held])
    assert by_id["clm_72"].superseded_by == "clm_80" and _asked(nudges) == []


def test_two_conversations_of_one_day_still_ask(tmp_path):
    held = _value("clm_72", "72 cm", [100], episode="ep_2023-08-11_001")
    other = _value("clm_80", "80 cm", [500], episode="ep_2023-08-11_002")
    by_id, nudges, _ = _reconcile(tmp_path, [other], [held])
    assert "clm_80" not in by_id and by_id["clm_72"].valid_to is None and _asked(nudges)


def test_a_value_with_no_span_still_asks(tmp_path):
    held = _value("clm_72", "72 cm", [100])
    bare = _value("clm_80", "80 cm", [])
    by_id, nudges, _ = _reconcile(tmp_path, [bare], [held])
    assert "clm_80" not in by_id and _asked(nudges)


def test_a_value_the_person_picked_is_never_ordered_away(tmp_path):
    held = _value("clm_72", "72 cm", [100], picked="2023-08-12")
    later = _value("clm_80", "80 cm", [500])
    by_id, nudges, _ = _reconcile(tmp_path, [later], [held])
    assert by_id["clm_72"].valid_to is None and _asked(nudges)


def test_the_persons_inbox_answer_is_untouched(tmp_path):
    """An answer (origin ``clarification``) is a human claim: an extraction only sits beside it, as before."""
    held = _value("clm_72", "72 cm", [100], kind="user", origin="clarification")
    held.source_trust = "user_stated"
    later = _value("clm_80", "80 cm", [500])
    by_id, nudges, _ = _reconcile(tmp_path, [later], [held])
    assert by_id["clm_72"].valid_to is None and by_id["clm_72"].superseded_by is None
    assert _asked(nudges) == []


def test_said_order_reads_the_latest_shared_conversation():
    a = _value("clm_a", "1", [900], episode="ep_2023-08-11_001")
    a.evidence.append(Evidence(episode="ep_2023-08-11_004", start=10, end=20, kind="user", hash="h"))
    b = _value("clm_b", "2", [50], episode="ep_2023-08-11_001")
    b.evidence.append(Evidence(episode="ep_2023-08-11_004", start=40, end=50, kind="user", hash="h"))
    assert said_order(b, a) == (1, "ep_2023-08-11_004")
    assert said_order(a, b) == (-1, "ep_2023-08-11_004")
    assert said_order(a, _value("clm_c", "3", [], episode="ep_2023-08-11_001")) == (0, "")
