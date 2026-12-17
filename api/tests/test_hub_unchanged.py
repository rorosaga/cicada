"""G171: a hub whose members and words are as they stand is not rewritten (synthetic bank).

Every batch rewrote all of a bank's hubs only to bump `version` (39 files in each batch's commit on a copy of a real
bank, 2026-12-07). A hub is now written only when what it lists or says changed; then its version moves on.
"""
from __future__ import annotations

from datetime import date

from api.config import Settings
from api.services import hub_builder, markdown_parser


def _person(memory, eid: str, confidence: float = 0.8) -> None:
    markdown_parser.write(memory / "entities" / f"{eid}.md",
                          {"id": eid, "name": eid.title(), "type": "person", "status": "active",
                           "confidence": confidence, "summary": f"{eid} example."}, "## Summary\nAn example.")


def _hub(memory):
    path = memory / "hubs" / "people.md"
    return path.stat().st_mtime_ns, markdown_parser.parse(path).frontmatter


def test_an_unchanged_hub_keeps_its_file_and_a_changed_one_moves_its_version(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    (memory / "entities").mkdir(parents=True)
    for eid in ("alpha-person", "beta-person"):
        _person(memory, eid)
    settings = Settings(_env_file=None)
    hub_builder.regenerate_hubs_and_index(memory, settings)
    stamp, fm = _hub(memory)
    assert fm["version"] == 1 and fm["member_count"] == 2

    # The next batch, the next day: nothing the hub shows changed, so neither its file, its version nor its date.
    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date(2099, 1, 2)

    monkeypatch.setattr(hub_builder, "date", Tomorrow)
    hub_builder.regenerate_hubs_and_index(memory, settings)
    assert _hub(memory) == (stamp, fm)

    _person(memory, "gamma-person")
    hub_builder.regenerate_hubs_and_index(memory, settings)
    _, fm = _hub(memory)
    assert fm["version"] == 2 and fm["member_count"] == 3 and fm["generated"] == "2099-01-02"
