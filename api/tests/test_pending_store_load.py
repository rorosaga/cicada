"""The pending-name store is parsed once per version of its file (`pending_store.load`, 2026-12-07).

A Sleep batch loads the store several times (release, hold, the waiting count): ~0.9 s each on the owner's
7,000-line store. Unchanged since the last load, a load is one copy, and every caller still gets lines of its own.
"""
from __future__ import annotations

from api.services import pending_store
from api.services.pending_store import PendingEntity


def _line(name):
    return PendingEntity(name=name, type="person", description="A synthetic name.", source_episode="ep_2026-12-01_001",
                         confidence=0.5, tags=[], history_entries=[])


def test_an_unchanged_store_is_one_copy_and_a_saved_one_is_read_again(tmp_path, monkeypatch):
    pending_store.save(tmp_path, [_line("Alpha Example"), _line("Beta Example")])
    first = pending_store.load(tmp_path)
    parsed = []
    real = PendingEntity.from_dict
    monkeypatch.setattr(PendingEntity, "from_dict", staticmethod(lambda d: parsed.append(d) or real(d)))
    second = pending_store.load(tmp_path)
    assert not parsed                                     # nothing parsed again
    assert [e.name for e in second] == ["Alpha Example", "Beta Example"]
    second[0].name = "Changed Example"                    # a caller's lines are its own
    assert pending_store.load(tmp_path)[0].name == "Alpha Example"

    pending_store.save(tmp_path, first[:1])
    assert [e.name for e in pending_store.load(tmp_path)] == ["Alpha Example"] and parsed
