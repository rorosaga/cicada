"""A decay pass that moves only claim watermarks leaves the page alone (`claim_watermarks`, 2026-12-07).

On the owner's memory the drain's decay batch rewrote ~1,700 pages a night whose claims, already at confidence 0, only
had ``decayed_through`` move, each re-related and committed. Those dates now go to one bank-root file; every reader
takes a claim's watermark from it while its page still holds the date the entry was made from.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from api.services import claim_pipeline, claim_reads, claim_watermarks, markdown_parser
from api.services.claim_reconciler import reconcile_stage3
from api.services.claims import Claim, parse_claims, write_claims


def _settings(memory_path):
    return SimpleNamespace(memory_path=memory_path, litellm_model="x", litellm_disambiguation_model="x",
                           archive_threshold=0.2, decay_nudge_threshold=0.4, sleep_promotion_threshold=2,
                           link_enrich_enabled=False, inbox_stale_after_days=30, decay_inbox_cap_per_cycle=10)


def _claim(stem, i, confidence, *, through="2026-12-01"):
    return Claim(id=f"clm_{stem}_{i}", text=f"{stem} fact {i}.", subject=stem, predicate="runs-on",
                 object=f"machine-{i}", observer="agent", valid_from="2026-09-01", confidence=confidence,
                 source_episodes=["ep_2026-09-01_001"], recorded_at="2026-09-01", decayed_through=through)


def _bank(tmp_path):
    (tmp_path / "entities").mkdir()
    claim_reads.clear()
    claim_watermarks._CACHE.clear()
    # spent: every claim already at 0; live: one claim still fading; mixed: one of each
    pages = {"spent-tool": [_claim("spent-tool", 0, 0.0), _claim("spent-tool", 1, 0.0)],
             "live-tool": [_claim("live-tool", 0, 0.9)],
             "mixed-tool": [_claim("mixed-tool", 0, 0.0), _claim("mixed-tool", 1, 0.8)]}
    for stem, claims in pages.items():
        markdown_parser.write(tmp_path / "entities" / f"{stem}.md", {"id": stem, "name": stem, "type": "tool"},
                              write_claims("## Summary\nSynthetic.", claims))
    return {stem: (tmp_path / "entities" / f"{stem}.md").read_bytes() for stem in pages}


def _run(tmp_path, day, *, decay=True):
    return claim_pipeline.run_claim_pipeline([], [], tmp_path, _settings(tmp_path), now_date=day, decay=decay)


def _on_page(tmp_path, stem):
    return {c.id: c for c in parse_claims(markdown_parser.parse(tmp_path / "entities" / f"{stem}.md").body)}


def test_a_page_whose_claims_only_moved_a_watermark_is_not_written(tmp_path):
    before = _bank(tmp_path)
    _run(tmp_path, "2026-12-04")
    after = {stem: (tmp_path / "entities" / f"{stem}.md").read_bytes() for stem in before}
    assert after["spent-tool"] == before["spent-tool"]          # nothing a reader sees changed
    assert after["live-tool"] != before["live-tool"]            # a confidence moved: written as before
    assert after["mixed-tool"] != before["mixed-tool"]
    mixed = _on_page(tmp_path, "mixed-tool")
    # G171 (2026-12-07): on a page written for its other claim, the claim that only moved its date keeps its line;
    # the date goes to the file, as for a page left alone. The fading claim's line holds its own new date.
    assert mixed["clm_mixed-tool_0"].decayed_through == "2026-12-01"
    assert mixed["clm_mixed-tool_1"].decayed_through == "2026-12-04"
    entries = claim_watermarks.load(tmp_path)
    assert entries == {"clm_spent-tool_0": ("2026-12-01", "2026-12-04"),
                       "clm_spent-tool_1": ("2026-12-01", "2026-12-04"),
                       "clm_mixed-tool_0": ("2026-12-01", "2026-12-04")}
    loaded = claim_pipeline._load_existing_claims_by_subject(tmp_path)
    assert {c.id: c.decayed_through for c in loaded["mixed-tool"]} == {"clm_mixed-tool_0": "2026-12-04",
                                                                        "clm_mixed-tool_1": "2026-12-04"}


def test_every_reader_gets_the_kept_watermark_and_the_next_pass_charges_from_it(tmp_path):
    _bank(tmp_path)
    _run(tmp_path, "2026-12-04")
    loaded = claim_pipeline._load_existing_claims_by_subject(tmp_path)
    assert {c.decayed_through for c in loaded["spent-tool"]} == {"2026-12-04"}
    # Another door (an agent's write, a progress write) reconciles against the same date.
    page = _on_page(tmp_path, "spent-tool")
    reconcile_stage3([], {"spent-tool": list(page.values())}, _settings(tmp_path), now_date="2026-12-05", decay=False)
    assert {c.decayed_through for c in page.values()} == {"2026-12-04"}
    _run(tmp_path, "2026-12-05")
    assert claim_watermarks.load(tmp_path)["clm_spent-tool_0"] == ("2026-12-01", "2026-12-05")
    data = json.loads(claim_watermarks.path_for(tmp_path).read_text())
    assert [(g["through"], g["base"], g["ids"]) for g in data["groups"]] == [
        ("2026-12-05", "2026-12-01", ["clm_mixed-tool_0", "clm_spent-tool_0", "clm_spent-tool_1"])]


def test_a_page_written_for_another_reason_takes_its_dates_back(tmp_path):
    _bank(tmp_path)
    _run(tmp_path, "2026-12-04")
    # A writer that renders the claims as the pipeline hands them writes the kept date onto the page.
    path = tmp_path / "entities" / "spent-tool.md"
    claims = claim_pipeline._load_existing_claims_by_subject(tmp_path)["spent-tool"]
    claims[0].text = "spent-tool fact 0, said again."
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, write_claims(parsed.body, claims))
    assert {c.decayed_through for c in _on_page(tmp_path, "spent-tool").values()} == {"2026-12-04"}
    _run(tmp_path, "2026-12-04", decay=False)
    assert claim_watermarks.load(tmp_path) == {"clm_mixed-tool_0": ("2026-12-01", "2026-12-04")}   # another page's


def test_a_page_whose_date_changed_since_keeps_its_own(tmp_path):
    """An entry holds only while the page holds the date it was made from: any other date is the page's newer word."""
    entries = {"clm_a": ("2026-12-01", "2026-12-04")}
    assert claim_watermarks.watermark(entries, "clm_a", "2026-12-01") == "2026-12-04"
    assert claim_watermarks.watermark(entries, "clm_a", "2026-11-20") == "2026-11-20"
    assert claim_watermarks.watermark(entries, "clm_b", "2026-12-01") == "2026-12-01"
    raw = {"id": "clm_a", "decayed_through": "2026-12-01"}
    claim_watermarks.apply_raw(entries, raw)
    assert raw["decayed_through"] == "2026-12-04"


def test_the_same_result_as_writing_every_page(tmp_path, monkeypatch):
    """Nightly passes with the kept dates reach exactly the claims of passes that write every page they move."""
    days = ("2026-12-04", "2026-12-05", "2026-12-06", "2026-12-20")   # the last after a gap past ruling 1's cap
    kept_bank, written_bank = tmp_path / "kept", tmp_path / "written"
    for bank in (kept_bank, written_bank):
        bank.mkdir()
    _bank(kept_bank)
    for day in days:
        _run(kept_bank, day)
    _bank(written_bank)
    monkeypatch.setattr(claim_pipeline, "_only_watermarks", lambda now, on_page: False)   # as before: every page written
    monkeypatch.setattr(claim_pipeline, "_hold_watermarks", lambda claims, on_page, w: claims)   # with every date
    for day in days:
        _run(written_bank, day)
    monkeypatch.undo()
    assert not claim_watermarks.path_for(written_bank).exists()

    def effective(bank):
        claim_reads.clear()
        claim_watermarks._CACHE.clear()
        return {stem: [c.to_dict() for c in claims]
                for stem, claims in claim_pipeline._load_existing_claims_by_subject(bank).items()}

    assert effective(kept_bank) == effective(written_bank)
    assert claim_watermarks.load(kept_bank)["clm_spent-tool_0"] == ("2026-12-01", "2026-12-13")
