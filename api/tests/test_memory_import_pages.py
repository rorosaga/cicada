"""Owner 2026-12-03 (D1): a person or project section of a memory pasted from another AI app is enough for a page,
quiet until the person mentions it (`memory_import.heads_section`, `quiet_pages`). Made-up names only."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from api.services import entity_resolver, memory_import, pending_store, quiet_pages
from api.tests.test_sleep_cycle_hold import _bank, _entity, _settings

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
ANSWER = """## person: Dana Example
- [stated] Dana Example is their climbing partner
- [stated] Works with Casey Sample on Sundays

## project: Lanternbook
- [stated] Building a shelf scanner app
"""


def _import(memory) -> str:
    added = memory_import.add(memory, memory_import.PROVIDERS["claude"], memory_import.parse(ANSWER), now=NOW)
    return added.episode_id


def _resolve(memory, episode_id, *entities, monkeypatch):
    monkeypatch.setattr(entity_resolver.SqliteVecIndexer, "_rebuild_pending_index", lambda self, entries: None)
    ts = "2026-12-01T09:00:00+00:00"
    return asyncio.run(entity_resolver.resolve(
        [{"episode_id": episode_id, "entities": [_entity(n, k, episode_id, ts) for n, k in entities],
          "relationships": []}], [], _settings(memory)))


def test_a_section_heading_names_a_page_and_a_name_inside_a_fact_waits(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    ep = _import(memory)
    out = _resolve(memory, ep, ("Dana Example", "person"), ("Casey Sample", "person"), monkeypatch=monkeypatch)
    assert [(c["action"], c["id"]) for c in out["changes"] if c["action"] == "create"] == [("create", "dana-example")]
    assert [line.name for line in pending_store.load(memory)] == ["Casey Sample"], "one mention in a fact still waits"


def test_the_section_kind_has_to_fit_and_a_chat_never_counts(tmp_path):
    memory = _bank(tmp_path)
    ep = _import(memory)
    assert memory_import.heads_section(memory, {ep}, {"name": "Lanternbook", "type": "concept"})
    assert not memory_import.heads_section(memory, {ep}, {"name": "Lanternbook", "type": "person"})
    assert not memory_import.heads_section(memory, {ep}, {"name": "Dana Example", "type": "concept"})
    assert memory_import.heads_section(memory, {ep}, {"name": "dana  EXAMPLE", "type": "person"})   # folded
    assert not memory_import.heads_section(memory, {ep}, {"name": "Dana", "type": "person"}), "never a first name alone"
    assert not memory_import.heads_section(memory, {"ep_2026-12-01_999"}, {"name": "Dana Example", "type": "person"})
    assert not memory_import.heads_section(None, {ep}, {"name": "Dana Example", "type": "person"})


def test_a_page_only_an_import_made_is_quiet_until_the_person_mentions_it():
    assert quiet_pages.episode_kind({"source": memory_import.SOURCE, "origin": memory_import.ORIGIN}) == quiet_pages.IMPORT
    kinds = {"ep_i": quiet_pages.IMPORT, "ep_c": quiet_pages.CONVERSATION}
    assert quiet_pages.is_quiet({"source_episodes": ["ep_i"]}, [], kinds.get)
    assert not quiet_pages.is_quiet({"source_episodes": ["ep_i", "ep_c"]}, [], kinds.get)
