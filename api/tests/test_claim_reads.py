"""Stage 5.56 parses each page's claims once per version of the page, across batches (`claim_reads`, 2026-12-07).

The claim pipeline reconciles a batch against every page's claims, and parsed every page again for it in every batch
(~20 s a batch on the owner's 10,700 pages, live log 6 Dec). Each page's claims are now kept per page stamp (and its
ledger's); the reconciler still sees every page, so its output is a full read's.
"""
from __future__ import annotations

import os

from api.services import claim_pipeline, claim_reads, claims_ledger, markdown_parser
from api.services.claims import Claim, parse_claims, write_claims


def _claims(stem, n, *, pad=0):
    return [Claim(id=f"clm_{stem}_{i:04d}", text=f"{stem} fact {i}. " + "x" * pad, subject=stem, predicate="runs-on",
                  object=f"machine-{i}", observer="agent", valid_from="2026-09-01") for i in range(n)]


def _page(entities, stem, n, *, pad=0):
    path = entities / f"{stem}.md"
    markdown_parser.write(path, {"id": stem, "name": stem.title(), "type": "tool"},
                          write_claims("## Summary\nSynthetic.", _claims(stem, n, pad=pad)))
    return path


def _bank(tmp_path):
    entities = tmp_path / "entities"
    entities.mkdir()
    claim_reads.clear()
    return entities


def _fresh(memory):
    """What a parse of every page gives, with nothing kept."""
    out = {}
    for path in sorted((memory / "entities").glob("*.md")):
        out[path.stem] = [c.to_dict() for c in parse_claims(markdown_parser.parse(path).body)]
    return out


def _as_dicts(by_subject):
    return {k: [c.to_dict() for c in v] for k, v in by_subject.items()}


def test_an_unchanged_page_is_not_parsed_again_and_a_written_one_is(tmp_path):
    entities = _bank(tmp_path)
    alpha = _page(entities, "alpha-tool", 3)
    _page(entities, "beta-tool", 2)
    (entities / "no-fence.md").write_text("---\nid: no-fence\nname: No Fence\n---\nProse only.\n")

    before = claim_reads.reads
    first = claim_pipeline._load_existing_claims_by_subject(tmp_path)
    assert claim_reads.reads - before == 3
    assert _as_dicts(first) == _fresh(tmp_path) and first["no-fence"] == []

    before = claim_reads.reads
    assert _as_dicts(claim_pipeline._load_existing_claims_by_subject(tmp_path)) == _fresh(tmp_path)
    assert claim_reads.reads == before   # nothing changed: nothing parsed

    parsed = markdown_parser.parse(alpha)
    markdown_parser.write(alpha, parsed.frontmatter, write_claims(parsed.body, _claims("alpha-tool", 5)))
    before = claim_reads.reads
    again = claim_pipeline._load_existing_claims_by_subject(tmp_path)
    assert claim_reads.reads - before == 1   # only the page written since
    assert len(again["alpha-tool"]) == 5 and _as_dicts(again) == _fresh(tmp_path)


def test_every_caller_gets_its_own_claims(tmp_path):
    """Stage 3 edits the claims it is handed in place (decay, supersede): never what the next batch reads."""
    entities = _bank(tmp_path)
    _page(entities, "alpha-tool", 2)
    first = claim_reads.bank_claims(tmp_path)
    first["alpha-tool"][0].confidence = 0.01
    first["alpha-tool"][1].valid_to = "2026-12-01"
    second = claim_reads.bank_claims(tmp_path)
    assert _as_dicts(second) == _fresh(tmp_path)
    assert second["alpha-tool"][0].confidence != 0.01 and not second["alpha-tool"][1].valid_to


def test_a_ledger_changed_on_its_own_is_read_again(tmp_path):
    """A page whose claims overflow into a ledger serves its kept claims only while the ledger is unchanged too."""
    entities = _bank(tmp_path)
    page = _page(entities, "alpha-tool", 300, pad=300)
    ledger = claims_ledger.path_for(page)
    assert ledger.exists()
    first = claim_reads.bank_claims(tmp_path)
    assert _as_dicts(first) == _fresh(tmp_path)

    lines = ledger.read_text(encoding="utf-8").splitlines()
    ledger.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")   # the page file itself does not move
    os.utime(ledger, ns=(1, 1))
    before = claim_reads.reads
    second = claim_reads.bank_claims(tmp_path)
    assert claim_reads.reads - before == 1
    assert _as_dicts(second) == _fresh(tmp_path) and len(second["alpha-tool"]) == len(first["alpha-tool"]) - 1


def test_a_full_read_parses_every_page_once(tmp_path):
    """The first batch of a drain reads every page afresh, once: a change no stamp shows is read at least nightly."""
    entities = _bank(tmp_path)
    _page(entities, "alpha-tool", 2)
    _page(entities, "beta-tool", 2)
    claim_reads.bank_claims(tmp_path)
    before = claim_reads.reads
    with claim_reads.full_read():
        claim_reads.bank_claims(tmp_path)
        claim_reads.bank_claims(tmp_path)
        assert claim_pipeline.claims_on_demand(tmp_path).get("alpha-tool")
    assert claim_reads.reads - before == 2


def test_unchanged_tells_an_untouched_page_from_an_edited_one(tmp_path):
    entities = _bank(tmp_path)
    _page(entities, "alpha-tool", 3)
    versions: dict = {}
    by_subject = claim_reads.bank_claims(tmp_path, versions=versions)
    claims = by_subject["alpha-tool"]
    assert claim_reads.unchanged(claims, versions["alpha-tool"])
    claims[2].confidence = 0.3
    assert not claim_reads.unchanged(claims, versions["alpha-tool"])
    assert claim_reads.as_read(versions["alpha-tool"]) == _fresh(tmp_path)["alpha-tool"]
    assert not claim_reads.unchanged(claims, None) and claim_reads.as_read(None) is None


def test_the_question_refresh_reads_through_the_same_store(tmp_path):
    entities = _bank(tmp_path)
    _page(entities, "alpha-tool", 2)
    claim_reads.bank_claims(tmp_path)
    before = claim_reads.reads
    lazy = claim_pipeline.claims_on_demand(tmp_path)
    assert [c.to_dict() for c in lazy.get("alpha-tool")] == _fresh(tmp_path)["alpha-tool"]
    assert claim_reads.reads == before
