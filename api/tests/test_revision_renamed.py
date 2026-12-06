"""G104 shape 1 (2026-12-06): an edit that changes which thing a line's words name ("Dr. Halvo" became "Dr. Imrie",
and "she was recommended by Lia Prueba" stayed) replaces the first read's claim of those words, on two readings.

Through real Sleep passes on a scratch bank with the story harness of `test_revision_pairs`; the extractor and both
readers are scripted."""
from __future__ import annotations

import re

import pytest

from api.services import episode_revision as er, markdown_parser, revision_pairs
from api.services.claims import is_record
from api.tests.test_revision_cascade_sleep import _bank, _claims_of, _commit, _git, _revise, _run, _write
from api.tests.test_revision_pairs import EP, Readers, always

DOC = ("Date: 2026-11-07\nuser: I booked a dentist appointment with Dr. Halvo for next month.\nassistant: Ok.\n"
       "user: She was recommended by my sister Lia Prueba.\nuser: Lia Prueba plays the piano.\nuser: Fin.")
FIXED = DOC.replace("Dr. Halvo", "Dr. Imrie")
BOTH = DOC.replace("with Dr. Halvo", "with Dr. Imrie (Dr. Halvo was full)")


def _pages(memory):
    for page, name in (("lia-prueba", "Lia Prueba"), ("dr-halvo", "Dr. Halvo"), ("dr-imrie", "Dr. Imrie")):
        markdown_parser.write(memory / "entities" / f"{page}.md",
                              {"name": name, "type": "person", "status": "active", "confidence": 0.9}, "## Summary\nX.\n")


def reader(label="recommended", reread_label="recommended", reread=True):
    """Each read writes "Lia Prueba <label> <the dentist the first line names>" from the third line's words."""
    def answer(chunk: str) -> dict:
        is_reread = "[Revision:" in chunk
        doc = re.search(r"with (Dr\. \w+)", chunk)
        rels = []
        if doc and "recommended by my sister" in chunk and (reread or not is_reread):
            rels.append({"source": "Lia Prueba", "target": doc[1], "label": reread_label if is_reread else label,
                         "evidence_quote": "She was recommended by my sister Lia Prueba"})
        ents = [{"name": "Lia Prueba", "type": "person", "confidence": 0.9, "summary": "A person."}]
        if doc:
            ents.append({"name": doc[1], "type": "person", "confidence": 0.9, "summary": "A dentist."})
        return {"entities": ents, "relationships": rels, "values": []}
    return answer


def story(tmp_path, monkeypatch, second, answer=None, *, small=always("same"), main=always("same")):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    _pages(memory)
    _write(memory, EP, DOC)
    _git(memory, "init", "-q")
    _commit(memory, "capture")
    readers = Readers(monkeypatch, small, main)
    _run(memory, monkeypatch, answer or reader())
    _commit(memory, "Sleep cycle")
    _revise(memory, EP, DOC, second)
    _run(memory, monkeypatch, answer or reader())
    _commit(memory, "Sleep cycle")
    return memory, readers


def _rows(memory):
    return sorted((c.object, c.valid_to is None, c.superseded_by, c.id) for c in _claims_of(memory, "lia-prueba")
                  if c.object in ("dr-halvo", "dr-imrie") and not is_record(c))


def _open(memory):
    return sorted(obj for obj, is_open, _s, _i in _rows(memory) if is_open)


def test_the_same_words_naming_the_corrected_thing_replace_the_first_reads_claim(tmp_path, monkeypatch):
    memory, readers = story(tmp_path, monkeypatch, FIXED)
    assert _open(memory) == ["dr-imrie"]
    rows = {obj: (is_open, sup, cid) for obj, is_open, sup, cid in _rows(memory)}
    assert rows["dr-halvo"][1] == rows["dr-imrie"][2]                  # superseded by the re-read's own claim
    assert len(readers.small_calls) == 1 and len(readers.main_calls) == 1
    assert "same fact, another name?" in readers.small_calls[0]


def test_another_wording_of_the_relationship_is_still_a_pair(tmp_path, monkeypatch):
    memory, _ = story(tmp_path, monkeypatch, FIXED, reader(reread_label="was recommended to me by"))
    assert _open(memory) == ["dr-imrie"]


@pytest.mark.parametrize("small,main", [(always("different"), always("same")), (always("same"), always("different"))])
def test_a_different_at_either_reading_leaves_the_first_read_and_writes_nothing_from_unchanged_words(
        tmp_path, monkeypatch, small, main):
    memory, _ = story(tmp_path, monkeypatch, FIXED, small=small, main=main)
    # origin/dev's end: the first read's claim stays and the unchanged line's re-read is the first read's, unwritten.
    assert _open(memory) == ["dr-halvo"]


def test_an_old_name_the_conversation_still_says_is_never_a_pair(tmp_path, monkeypatch):
    memory, readers = story(tmp_path, monkeypatch, BOTH)
    assert "dr-halvo" in _open(memory) and readers.small_calls == []


def test_no_reread_of_the_unchanged_words_leaves_everything_as_it_was(tmp_path, monkeypatch):
    memory, readers = story(tmp_path, monkeypatch, FIXED, reader(reread=False))
    assert _open(memory) == ["dr-halvo"] and readers.small_calls == []


# ---- unit: the candidate rule and its drop ----

def test_keep_changed_tags_a_relationship_from_unchanged_words_naming_a_thing_the_changed_lines_name():
    rev = er.build({"id": EP, "content": FIXED}, DOC)
    at = FIXED.index("She was recommended")
    span = {"episode": EP, "start": at, "end": at + 40, "kind": "user", "hash": rev.hash}
    rel = {"source": "Lia Prueba", "target": "Dr. Imrie", "label": "recommended", "evidence": [span]}
    plays = {"source": "Lia Prueba", "target": "piano", "label": "plays", "evidence": [span]}
    ents, rels, _vals, _left = er.keep_changed(rev, [{"name": "Lia Prueba"}], [rel, plays], [])
    assert rels == [rel] and rel[er.NAME_KEY] is True and er.NAME_KEY not in plays
    assert ents == []        # a candidate's names never count as named here (no second chance at a page)
    extracted = [{"episode_id": EP, "relationships": [rel]}]
    assert revision_pairs.keep_paired(extracted) == 1 and extracted[0]["relationships"] == []
    rel[er.PAIRED_KEY] = True
    extracted = [{"episode_id": EP, "relationships": [rel]}]
    assert revision_pairs.keep_paired(extracted) == 0 and extracted[0]["relationships"] == [rel]


def test_an_object_the_reread_tied_to_the_changed_lines_is_the_edits_though_no_line_spells_it():
    # "a cabin ... in Skarvik" read as "Skarvik cabin": no line says those two words together, but the changed line's
    # own relationship has it as an endpoint, so the unchanged line's "Oskarsen owns Skarvik cabin" is a candidate.
    prior = "user: We rented a cabin in Skarholm.\nassistant: Nice.\nuser: The cabin belongs to Oskarsen."
    body = prior.replace("Skarholm", "Skarvik")
    rev = er.build({"id": EP, "content": body}, prior)

    def span(text):
        at = body.index(text)
        return [{"episode": EP, "start": at, "end": at + len(text), "kind": "user", "hash": rev.hash}]

    rented = {"source": "Wren", "target": "Skarvik cabin", "label": "rented", "evidence": span("We rented a cabin")}
    owns = {"source": "Oskarsen", "target": "Skarvik cabin", "label": "owns", "evidence": span("The cabin belongs")}
    other = {"source": "Oskarsen", "target": "Tromso", "label": "lives in", "evidence": span("The cabin belongs")}
    _e, rels, _v, _l = er.keep_changed(rev, [], [rented, owns, other], [])
    assert rels == [rented, owns] and owns[er.NAME_KEY] is True and er.NAME_KEY not in rented
