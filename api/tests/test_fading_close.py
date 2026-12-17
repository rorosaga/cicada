"""Ruling 105 (owner, 2026-12-07): fading checks close or archive by rule, a quiet name's "what is X?" is dropped, and
the judge reads none of them. Synthetic banks, invented names, no network."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from api.services import conflict_resolver, fading_close, inbox_generator, inbox_tend, markdown_parser, search_service
from api.tests import test_inbox_tend as ti
from api.tests.test_inbox_tend import memory  # noqa: F401 - the shared fixture

pytestmark = pytest.mark.usefixtures("pinned_clock")

TODAY = date.fromisoformat(ti.TODAY)
LONG_AGO = (TODAY - timedelta(days=fading_close.QUIET_DAYS + 5)).isoformat()


def _inbox(memory) -> set[str]:
    return {p.stem for p in (memory / "inbox").glob("inbox-*.md")}


def _decay(memory, item_id: str, entity_id: str, *, created: str = LONG_AGO, priority: float = 0.35) -> None:
    ti._item(memory, item_id, kind="decay", entity_id=entity_id, entity_name=entity_id, created_date=created,
             priority=priority)


# --------------------------------------------------------------------------- (1) people, projects, skills, places


def test_a_persons_check_closes_after_30_days_with_the_page_as_it_is_and_undo_brings_it_back(memory):
    ti._entity(memory, "bob-example", type="person", source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    _decay(memory, "inbox-001", "bob-example", created=(TODAY - timedelta(days=29)).isoformat())
    _decay(memory, "inbox-002", "bob-example")
    ti._commit(memory)
    assert ti._decide(memory, "inbox-001") == (None, "needs_person")   # 29 days: still the person's
    page = memory / "entities" / "bob-example.md"
    before = page.read_bytes()
    d, _ = ti._decide(memory, "inbox-002")
    assert (d.rule, d.request) == ("fading_closed", None)
    assert ti._settle(memory, d)
    assert page.read_bytes() == before, "the page stays as it is"
    assert "inbox-002" not in _inbox(memory)
    restored, _paths, _lines, _rec = inbox_tend.undo(memory, "inbox-002")
    assert restored == "inbox-002" and "inbox-002" in _inbox(memory)
    assert ti._decide(memory, "inbox-002") == (None, "undone"), "an undone close is never closed again"


def test_a_closed_check_is_asked_again_only_when_the_page_fades_further_or_after_a_new_mention(memory):
    ti._entity(memory, "bob-example", type="person", confidence=0.35,
               source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    _decay(memory, "inbox-001", "bob-example", priority=0.35)
    ti._commit(memory)
    assert ti._settle(memory, ti._decide(memory, "inbox-001")[0])

    def nudge(conf: float) -> dict:
        return {"id": "bob-example", "action": "decay_nudge", "new_confidence": conf, "trigger": "sleep/decay"}

    out = inbox_generator.write_claim_nudges([nudge(0.3)], memory)
    assert out["written"] == 0 and _inbox(memory) == set(), "not faded further: not asked again"
    assert fading_close.held(memory, [nudge(0.3)]) == {"bob-example"}
    assert fading_close.held(memory, [nudge(0.24)]) == set()      # a further 0.1 below where it closed
    record = markdown_parser.parse(memory / "inbox" / "settled" / "inbox-001.md").frontmatter
    later = (date.fromisoformat(str(record["settled"]["at"])[:10]) + timedelta(days=1)).isoformat()
    ti._entity(memory, "bob-example", type="person", confidence=0.35, last_referenced=later,
               source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    assert fading_close.held(memory, [nudge(0.3)]) == set(), "said again since the close: a new fade, asked again"
    out = inbox_generator.write_claim_nudges([nudge(0.3)], memory)
    assert out["written"] == 1


# --------------------------------------------------------------------------- (2) concepts, tools, companies


def test_a_concepts_check_is_never_asked_archived_undoably_and_a_mention_brings_it_back(memory):
    ti._entity(memory, "example-method", type="concept", source_episodes=["ep_2026-05-01_001", "ep_2026-06-01_001"])
    _decay(memory, "inbox-001", "example-method", created=ti.TODAY)   # no wait: never asked
    ti._commit(memory)
    page = memory / "entities" / "example-method.md"
    d, _ = ti._decide(memory, "inbox-001")
    assert (d.rule, d.request) == ("fading_archived", {"action": "archive"})
    assert ti._settle(memory, d)
    assert markdown_parser.parse(page).frontmatter["status"] == "archived"
    restored, _paths, _lines, _rec = inbox_tend.undo(memory, "inbox-001")
    assert restored == "inbox-001" and "inbox-001" in _inbox(memory)
    assert markdown_parser.parse(page).frontmatter["status"] == "decaying"
    # Archived again (the question as the person would see it re-raised), then a conversation names it.
    (memory / "inbox" / "inbox-001.md").unlink()
    ti._commit(memory)
    _decay(memory, "inbox-002", "example-method", created=ti.TODAY)
    ti._commit(memory)
    assert ti._settle(memory, ti._decide(memory, "inbox-002")[0])
    assert markdown_parser.parse(page).frontmatter["status"] == "archived"
    conflict_resolver.apply_changes([{"id": "example-method", "action": "update", "source_episode": "ep_2026-12-01_001",
                                      "entity": {"name": "Example Method", "type": "concept"}}], memory)
    fm = markdown_parser.parse(page).frontmatter
    assert fm["status"] == "active" and float(fm["confidence"]) >= 0.6


# --------------------------------------------------------------------------- (3) a quiet name


def _quiet(memory, item_id: str, name: str, episode: str, *, created: str = LONG_AGO, **fm) -> None:
    ti._passing(memory, item_id, name, episode,
                f"user: I asked {name} about the move.\n\nassistant: Good idea, {name} would know.",
                created_date=created, **fm)


def test_a_name_not_said_for_30_days_is_dropped_still_found_and_undo_brings_it_back(memory):
    _quiet(memory, "inbox-001", "Zorblat Example", "ep_2026-09-20_001")
    ti._commit(memory)
    d, why = ti._decide(memory, "inbox-001")
    assert why == "" and (d.rule, d.request) == ("name_quiet", {"action": "dismiss"})
    assert ti._settle(memory, d)
    assert "inbox-001" not in _inbox(memory)
    found = search_service.search(memory, "Zorblat", kinds=("episode",), mode="prefix", per_kind=5).results
    assert any(str(h.episode_id or h.id) == "ep_2026-09-20_001" for h in found), "the name stays findable"
    restored, _paths, _lines, _rec = inbox_tend.undo(memory, "inbox-001")
    assert restored == "inbox-001" and ti._decide(memory, "inbox-001") == (None, "undone")


def test_a_name_said_lately_asked_lately_a_relations_name_or_an_unsaid_label_is_never_dropped(memory):
    recent = (TODAY - timedelta(days=5)).isoformat()
    _quiet(memory, "inbox-001", "Quillon Example", "ep_2026-09-20_001")
    ti._episode(memory, f"ep_{recent}_001", "user: Quillon Example called again.")
    _quiet(memory, "inbox-002", "Brindle Example", "ep_2026-09-21_001", created=recent)
    _quiet(memory, "inbox-003", "Corvo Example", "ep_2026-09-22_001", owner_role="sister")
    ti._episode(memory, "ep_2026-09-23_001", "user: Booked the room for the offsite.")
    ti._item(memory, "inbox-004", kind="clarification", entity_id="offsite-venue", entity_name="Offsite Venue",
             title="What is Offsite Venue?", uncertainty_type="Unclear reference", source_episode="ep_2026-09-23_001",
             created_date=LONG_AGO)
    ti._commit(memory)
    assert ti._decide(memory, "inbox-001")[0] is None      # said five days ago
    assert ti._decide(memory, "inbox-002")[0] is None      # asked five days ago
    assert ti._decide(memory, "inbox-003")[0] is None      # who someone in their life is: theirs
    assert ti._decide(memory, "inbox-004")[0] is None      # a label its conversation never says: nothing would find it
