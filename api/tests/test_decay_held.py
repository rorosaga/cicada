"""A decay pass that moves a page's confidence by less than the percent it shows leaves the page alone (`decay_held`).

On the owner's bank 761 of a decay night's 1,680 page writes (5 Dec) moved nothing a reader is shown. The exact state now
goes to one bank-root file, and every parse of the page reads it back while the page holds the values it was made from.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

from api.services import claim_reads, claim_watermarks, conflict_resolver, decay_held, markdown_parser
from api.services.sleep_cycle import _load_existing_entities


class _Settings:
    memory_path = None
    archive_threshold = 0.2
    decay_nudge_threshold = 0.4


def _page(bank, stem, **fm):
    base = {"name": stem.title(), "type": "concept", "status": "active", "confidence": 0.7,
            "last_referenced": "2026-11-01", "learned_on": "2026-11-01", "decayed_through": "2026-11-20",
            "source_episodes": ["ep_2026-11-01_001"]}
    base.update(fm)
    (bank / "entities").mkdir(parents=True, exist_ok=True)
    markdown_parser.write(bank / "entities" / f"{stem}.md", base, "## Summary\n\nA thing.")


def _night(bank, day: str, extra=()):
    existing = _load_existing_entities(bank)
    changes = asyncio.run(conflict_resolver.resolve_and_prune([], existing, _Settings(),
                                                              now=datetime.fromisoformat(f"{day}T03:00:00")))
    changes = [*changes, *extra]
    conflict_resolver.apply_changes(changes, bank)
    return changes


def _state(bank):
    """Every page as a reader gets it: the parse, with the held state folded in."""
    out = {}
    for path in sorted((bank / "entities").glob("*.md")):
        fm = markdown_parser.parse(path).frontmatter
        out[path.stem] = {k: fm.get(k) for k in ("confidence", "decayed_through", "status", "faded_by_age",
                                                 "confidence_before_mention", "kept_on")}
    return out


def _fresh(bank):
    decay_held._CACHE.clear()
    claim_watermarks._CACHE.clear()
    claim_reads.clear()


def test_a_page_whose_shown_percent_did_not_move_is_not_written(tmp_path):
    _fresh(tmp_path)
    # durable pages fade slowly: one night moves them well under a point
    _page(tmp_path, "slow", decay_class="durable", confidence=0.7, decayed_through="2026-11-29")
    _page(tmp_path, "fast", decay_class="volatile", confidence=0.7, decayed_through="2026-11-29")
    before = {p.stem: p.read_bytes() for p in (tmp_path / "entities").glob("*.md")}
    changes = _night(tmp_path, "2026-11-30")
    after = {p.stem: p.read_bytes() for p in (tmp_path / "entities").glob("*.md")}
    assert after["slow"] == before["slow"]
    assert after["fast"] != before["fast"]
    assert [c["id"] for c in changes if c.get("held")] == ["slow"]
    held = decay_held.load(tmp_path)["slow"]
    assert held[:2] == (0.7, "2026-11-29") and held[3] == "2026-11-30" and held[2] < 0.7
    fm = markdown_parser.parse(tmp_path / "entities" / "slow.md").frontmatter
    assert (fm["confidence"], fm["decayed_through"]) == (held[2], "2026-11-30")
    raw = markdown_parser.parse(tmp_path / "entities" / "slow.md", held=False).frontmatter
    assert (raw["confidence"], raw["decayed_through"]) == (0.7, "2026-11-29")
    # one line per page, readable as JSON
    assert set(json.loads(decay_held.path_for(tmp_path).read_text())["pages"]) == {"slow"}


def test_an_entry_holds_only_while_the_page_holds_its_base(tmp_path):
    _fresh(tmp_path)
    _page(tmp_path, "slow", decay_class="durable", confidence=0.7, decayed_through="2026-11-29")
    _night(tmp_path, "2026-11-30")
    path = tmp_path / "entities" / "slow.md"
    # Another writer (the person's keep) writes the page as it parsed it: the folded values land, the entry stops holding.
    parsed = markdown_parser.parse(path)
    exact = parsed.frontmatter["confidence"]
    parsed.frontmatter["status"] = "active"
    markdown_parser.write(path, parsed.frontmatter, parsed.body)
    assert markdown_parser.parse(path, held=False).frontmatter["confidence"] == exact
    # A page holding some other value keeps its own.
    raw = markdown_parser.parse(path, held=False)
    raw.frontmatter["confidence"] = 0.9
    markdown_parser.write(path, raw.frontmatter, raw.body)
    assert markdown_parser.parse(path).frontmatter["confidence"] == 0.9
    # The next pass drops the entry that no longer holds.
    _night(tmp_path, "2026-11-30")
    assert "slow" not in decay_held.load(tmp_path)


def test_a_status_change_or_a_visible_move_is_always_written(tmp_path):
    _fresh(tmp_path)
    # just above the question line: one night takes it under 0.4 while it still shows 40%
    _page(tmp_path, "edge", decay_class="durable", confidence=0.4004, decayed_through="2026-11-29")
    _night(tmp_path, "2026-11-30")
    fm = markdown_parser.parse(tmp_path / "entities" / "edge.md", held=False).frontmatter
    assert fm["status"] == "decaying" and fm["confidence"] < 0.4
    assert "edge" not in decay_held.load(tmp_path)


def test_other_files_are_never_folded(tmp_path):
    _fresh(tmp_path)
    _page(tmp_path, "slow", decay_class="durable", confidence=0.7, decayed_through="2026-11-29")
    _night(tmp_path, "2026-11-30")
    other = tmp_path / "inbox" / "slow.md"
    other.parent.mkdir()
    markdown_parser.write(other, {"confidence": 0.7, "decayed_through": "2026-11-29"}, "x")
    assert markdown_parser.parse(other).frontmatter["confidence"] == 0.7


def _bank_of_pages(bank):
    # Durable, active and volatile pages; one heard in two conversations (the repeat floor); one near each line.
    _page(bank, "durable-a", decay_class="durable", confidence=0.83, decayed_through="2026-11-25")
    _page(bank, "durable-b", decay_class="durable", confidence=0.4121, decayed_through="2026-11-25")
    _page(bank, "active-a", confidence=0.66, decayed_through="2026-11-27",
          source_episodes=["ep_2026-10-01_001", "ep_2026-10-20_002", "ep_2026-11-01_001"])
    _page(bank, "active-b", confidence=0.2051, status="decaying", decayed_through="2026-11-27")
    _page(bank, "volatile-a", decay_class="volatile", confidence=0.9, decayed_through="2026-11-27")
    _page(bank, "kept", decay_class="durable", confidence=0.61, decayed_through="2026-11-25",
          kept_on=["2026-10-05", "2026-10-19"])
    _page(bank, "evergreen", decay_class="evergreen", confidence=0.5, decayed_through="2026-11-25")


def _revive(stem, day):
    return {"id": stem, "action": "update", "entity": {"name": stem.title(), "type": "concept"},
            "source_episode": f"ep_{day}_009", "learned_on": day}


def test_the_same_pages_as_writing_every_page(tmp_path, monkeypatch):
    """Nightly passes with the held state reach exactly the pages of passes that write every page they move: the same
    confidence to the last bit, watermark, status and marks, through a revival and a gap past ruling 1's cap."""
    nights = ["2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-14", "2026-12-15"]
    revivals = {"2026-12-01": ["durable-b"], "2026-12-14": ["kept"]}
    held_bank, written_bank = tmp_path / "held", tmp_path / "written"
    for bank in (held_bank, written_bank):
        _bank_of_pages(bank)
    held_writes = written_writes = 0
    for day in nights:
        for bank in (held_bank, written_bank):
            _fresh(bank)
            if bank is written_bank:
                monkeypatch.setattr(conflict_resolver, "_only_held", lambda on_page, fm: False)
            else:
                monkeypatch.undo()
            before = {p.stem: p.read_bytes() for p in (bank / "entities").glob("*.md")}
            _night(bank, day, [_revive(stem, day) for stem in revivals.get(day, ())])
            moved = sum(before[p.stem] != p.read_bytes() for p in (bank / "entities").glob("*.md"))
            if bank is held_bank:
                held_writes += moved
            else:
                written_writes += moved
        monkeypatch.undo()
        _fresh(held_bank)
        assert _state(held_bank) == _state(written_bank), day
    assert held_writes < written_writes
    assert not (written_bank / decay_held.FILENAME).exists()
