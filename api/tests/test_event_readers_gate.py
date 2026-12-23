"""R-PJ3 / M12: every module that reads closed claims says what an event is.

A module that calls `parse_claims(` (or reads the FTS claim payload) AND looks
at `valid_to`/`superseded_by` must call `is_event(` or `is_record(`, or be named
below with the reason it may not."""
import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
READS = re.compile(r"parse_claims\(|claims_about\(|_lexical_claims|claim_subject_hits")
CLOSED = re.compile(r"valid_to|superseded_by|\bis_current\(")
KNOWS = re.compile(r"\bis_event\(|\bis_record\(|_is_history\(")
EXEMPT = {
    "api/services/claims.py": "defines is_event/is_record",
    "api/services/agentic_write.py": "a writer; refuses event predicates (§5.1)",
    "api/services/progress.py": "the event writer",
    "api/services/claim_expiry.py": "a writer; never reads `target`, only expected_end/due",
    "api/services/claim_seeder.py": "a writer of fresh claims",
    "api/services/decay_watermark_migration.py": "one-shot migration over open claims",
    "api/services/graph_builder.py": "current-only: _claim_edge_row drops closed and literal claims",
    "api/services/transclusion_resolver.py": "current-only (_is_valid)",
    "api/services/vector_index.py": "indexes open claims only",
    "api/services/site_sources.py": "current-only: proposes a site from an OPEN `website` claim (valid_to unset); no event has that predicate",
    "api/services/papers.py": "writes its own external claims",
    "api/services/books.py": "a writer of its own reading-status/rated claims (closes only those, by the next record's "
                             "day); reads the open `started reading` thread only to settle it through progress.py",
    "api/services/book_marks.py": "a writer of its own marks: closes and draws only `is_mark` claims, which no event is; "
                                  "it reads other claims only to find the retraction records that name a mark",
    "api/services/book_said.py": "current-only: reads one page's open reading-status records to ask about a same-day "
                                 "clash; no event has that predicate",
    "api/services/page_read.py": "a writer; closes only the previous read's own `describes` claim by id (G166)",
    "api/services/link_enrichment.py": "a writer; closes only the page's own open `describes` claims when a reason re-read supersedes them (vision item 1)",
    "api/services/source_proposals.py": "current-only: reads open claims (valid_to unset) to find which saves a page rests on; no event is `about`",
    "api/services/reading_walls.py":"current-only: asks whether a live `describes` claim exists (valid_to unset)",
    "api/services/inbox_service.py": "a resolver: closes the claims a question names",
    "api/services/entity_merge.py": "a merge: carries every claim — events and records too — unchanged but its subject",
    "api/services/linkedin_people.py": "writes its own external:linkedin claims; reads only works-at/role/connected-on",
    "api/services/follows_people.py": "writes its own external:<site> followed-on claims; reads only that predicate, closing it when the account is gone",
    "api/services/same_name_tend.py": "reads what each conversation said about a name (G148): skips only a claim a later "
                                      "one superseded (`valid_to` with `superseded_by`); an event has no `superseded_by`, "
                                      "so a done happening is still what that conversation said — nothing here ranks by state",
    "api/services/value_sweep.py": "current-only: reads and closes only OPEN `value-of-` literal claims (`value_alignment._open_value`: "
                                   "no valid_to, no superseded_by); an event's predicate is never one",
    "api/services/arrival_join_write.py": "a writer: its undo closes, by id, only the claims its own join wrote (the LinkedIn "
                                          "observer's works-at/role/connected-on, `linkedin_people`); no event is among them",
    "api/services/entity_relations.py": "current-only: `known` reads open claims (valid_to unset) of relation predicates (RECORD_PREDICATES); no event has one",
    "api/services/which_one_reader.py": "current-only: reads a candidate page's OPEN claims (valid_to and superseded_by unset) for the "
                                        "employers and projects it links to, which tell candidates apart (ruling 83); a done happening is "
                                        "born closed, so none is among them, and nothing here ranks or settles by a claim's state",
    "api/services/fact_keep.py": "a writer: marks ONE open claim (valid_to unset) by id as the person's keep (ruling 94); "
                                 "a done happening is born closed, so it is never one, and nothing here ranks by state",
    "api/services/facts_rank.py": "current-only: ranks a long page's facts by its OPEN claims (valid_to unset) that carry a "
                                  "class (G290); a done happening is born closed, so none is among them",
    "api/services/question_revisit.py": "current-only: lists a page's OPEN claims (valid_to unset) as the lines shown to the reader "
                                        "of a question (ruling 82); a done happening is born closed, so none is among them, "
                                        "and nothing here ranks or settles by a claim's state",
}
HISTORY_READERS = ("api/services/mcp_tools.py", "api/routers/claims.py", "api/services/provenance.py",
                   "api/services/search_service.py", "api/services/search_index.py")


def _modules():
    for root in (REPO / "api", REPO / "mcp"):
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in {".venv", "tests", "__pycache__"}]
            for name in filenames:
                if name.endswith(".py"):
                    path = Path(dirpath) / name
                    yield path.relative_to(REPO).as_posix(), path.read_text(encoding="utf-8")


def test_every_closed_claim_reader_knows_events():
    offenders = [rel for rel, text in _modules()
                 if READS.search(text) and CLOSED.search(text) and not KNOWS.search(text) and rel not in EXEMPT]
    assert offenders == [], offenders


def test_the_named_history_readers_call_is_event():
    texts = dict(_modules())
    assert [r for r in HISTORY_READERS if "is_event(" not in texts[r] and "_is_history(" not in texts[r]] == []


def test_the_gate_found_what_it_exists_for():
    found = {rel for rel, text in _modules() if READS.search(text) and CLOSED.search(text)}
    assert set(HISTORY_READERS) <= found | {"api/services/search_index.py"}
