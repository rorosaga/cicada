"""Ask is told whose memory it answers from, on both of its prompts, and its own words carry exact days (G248, G257).

A new person's first question, "What do you know about me?", was refused 3 of 3 (2026-12-22): the only thing in the
memory was what ChatGPT had kept on them, and nothing told the engine that the name in it was theirs. Made-up people.
"""
from __future__ import annotations

import json

import pytest

from api.services import ask_loop, ask_service, bank_index, day_words, markdown_parser, memory_import, owner_identity


@pytest.fixture
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    bank = tmp_path / "bank"
    for folder in ("entities", "episodes"):
        (bank / folder).mkdir(parents=True)
    bank_index.invalidate()
    yield bank
    bank_index.invalidate()


def _owner(bank, name: str, *, reader: str | None = None) -> None:
    entity_id, _ = owner_identity.ensure_owner_entity(bank, name)
    owner_identity.save_owner({"name": name if reader is None else reader, "entity_id": entity_id})
    bank_index.invalidate()


def test_the_persons_own_memory_without_another_apps_notes_adds_nothing(memory):
    """Said to every memory, the line was never shown to be free (LoCoMo-200), so such a prompt stays as it was."""
    _owner(memory, "Maya")
    markdown_parser.write(memory / "entities" / "maya-ortiz.md", {"type": "person", "name": "Maya Ortiz"}, "x\n")
    bank_index.invalidate()
    assert owner_identity.whose_memory(memory) == ""


def test_the_person_asking_is_the_owner_by_name(memory):
    _owner(memory, "Maya")
    _notes(memory, NOTES)
    said = owner_identity.whose_memory(memory)
    assert "belongs to Maya, the person asking" in said
    assert "Notes another AI app kept" in said and "never as something Maya said" in said


def _notes(bank, text: str) -> None:
    memory_import.add(bank, memory_import.provider("chatgpt"), memory_import.parse(text))
    bank_index.invalidate()


NOTES = """## profile: About Maya
- [stated] Maya Example is a landscape architect
## person: Maya Ortiz
- [stated] Maya Ortiz plays the cello
## person: Leo Example
- [stated] Leo Example is her brother
## person: Maya Example
- [stated] filed twice by the app
"""


def test_a_namesake_the_notes_list_is_named_as_somebody_else(memory):
    """With only "Maya" saved, "Maya Ortiz plays the cello" was answered as the owner's (3 of 5)."""
    _owner(memory, "Maya")
    _notes(memory, NOTES)
    said = owner_identity.whose_memory(memory)
    assert "never about Maya: Maya Ortiz. " in said   # not the brother, and not the name the profile itself uses


def test_the_fuller_name_in_the_notes_profile_is_the_owners(memory):
    """ "It names 'Maya Example', so it may not be you" (1 of 3), with "Maya" saved."""
    _owner(memory, "Maya")
    _notes(memory, NOTES)
    assert "Maya Example is Maya's own fuller name" in owner_identity.whose_memory(memory)


@pytest.mark.parametrize("line", ["Works with Maya Ortiz", "Maya is a landscape architect", "Mayan History is a hobby"])
def test_a_name_inside_a_profile_line_is_not_taken_for_the_owners(memory, line):
    _owner(memory, "Maya")
    _notes(memory, f"## profile: About me\n- [stated] {line}\n## person: Maya Ortiz\n- [stated] an engineer\n")
    said = owner_identity.whose_memory(memory)
    assert "fuller name" not in said and "never about Maya: Maya Ortiz. " in said


def test_a_namesake_with_a_page_is_named_and_the_owners_alias_is_not(memory):
    _owner(memory, "Maya")
    page = markdown_parser.parse(memory / "entities" / "maya.md")
    markdown_parser.write(memory / "entities" / "maya.md", {**page.frontmatter, "aliases": ["Maya Example"]}, page.body)
    for slug, fm in {"maya-ortiz": {"name": "Maya Ortiz"}, "maya-example": {"name": "Maya Example"},
                     "maya-gone": {"name": "Maya Gone", "status": "archived"}, "leo": {"name": "Leo Ortiz"}}.items():
        markdown_parser.write(memory / "entities" / f"{slug}.md", {"type": "person", **fm}, "x\n")
    _notes(memory, "## profile: About me\n- [stated] a landscape architect\n")
    assert "never about Maya: Maya Ortiz. " in owner_identity.whose_memory(memory)


def test_notes_taken_back_name_nobody(memory):
    _owner(memory, "Maya")
    _notes(memory, NOTES)
    for entry in memory_import.imports(memory):
        memory_import.undo(memory, entry["episode_id"])
    bank_index.invalidate()
    assert owner_identity.whose_memory(memory) == ""


def test_a_name_said_shorter_or_longer_is_still_the_same_person(memory):
    _owner(memory, "Maya Example", reader="maya")
    _notes(memory, NOTES)
    assert "belongs to Maya Example, the person asking" in owner_identity.whose_memory(memory)


def test_somebody_elses_memory_is_not_the_readers(memory):
    _owner(memory, "Maya Example", reader="Nora Example")
    said = owner_identity.whose_memory(memory)
    assert "belongs to Maya Example. The person asking is Nora Example, somebody else" in said
    assert "Maya Example, the person asking" not in said


def test_no_saved_name_says_so_and_names_nobody(memory):
    owner_identity.ensure_default_owner(memory)
    bank_index.invalidate()
    assert owner_identity.whose_memory(memory) == ""   # nothing to add: Ask's prompt is as it was
    _notes(memory, NOTES)
    said = owner_identity.whose_memory(memory)
    assert "has not saved their name" in said and owner_identity.PLACEHOLDER_NAME not in said


def test_a_name_cannot_break_out_of_its_line(memory):
    markdown_parser.write(memory / "entities" / "owner.md",
                          {"name": 'Maya\n\nTOOLS "x"' + "y" * 200, "type": "person", "owner": True}, "x\n")
    _notes(memory, NOTES)
    said = owner_identity.whose_memory(memory)
    assert "WHOSE MEMORY: it belongs to Maya" in said
    assert "\n" not in said and "y" * 100 not in said


def test_an_unreadable_owner_never_fails_an_answer(memory, monkeypatch):
    monkeypatch.setattr(owner_identity, "owner_name", lambda *a, **k: 1 / 0)
    assert owner_identity.whose_memory(memory) == ""


@pytest.mark.parametrize("source_words", [True, False])
def test_both_prompts_carry_the_same_line(memory, source_words):
    _owner(memory, "Maya")
    _notes(memory, NOTES)
    said, seen = owner_identity.whose_memory(memory), []

    def llm(system, user, timeout=None):
        seen.append(user)
        return json.dumps({"answer": "x", "confidence": 0.5, "used_entities": [], "gaps": []})

    ask_loop.answer(memory, "What do you know about me?", llm_call=llm, single_llm_fn=lambda p: "", source_words=source_words)
    ask_service.answer_query(memory, "What do you know about me?", source_words=source_words, retrieve_fn=lambda q, k: [],
                             llm_fn=lambda prompt: seen.append(prompt) or json.dumps({"answer": "x"}))
    assert said and len(seen) == 2 and all(p.count(said) == 1 for p in seen)


@pytest.mark.parametrize("written, exact", [
    ("It opens on 14 March 2027.", "It opens on 2027-03-14."),
    ("It opens on the 14th of March, 2027.", "It opens on 2027-03-14."),
    ("It opens March 14, 2027, he said.", "It opens 2027-03-14, he said."),
    ("From 3 May 2026 to 5 Sept 2026", "From 2026-05-03 to 2026-09-05"),
])
def test_a_whole_date_in_prose_becomes_exact(written, exact):
    assert day_words.exact(written) == exact


@pytest.mark.parametrize("kept", [
    'The note says "opens on 14 March 2027".', "The note says \u201copens on 14 March 2027\u201d.", "> 14 March 2027",
    "`14 March 2027`", "https://example.com/14 March", "Report 14 March 2027.pdf", "14 to 16 March 2027",
    "14\u201316 March 2027", "14 and 16 March 2027", "31 February 2027", "March 2027", "14 de marzo de 2027", "on 2027-03-14",
])
def test_a_quote_a_name_a_range_and_another_language_stay(kept):
    assert day_words.exact(kept) == kept


def test_a_person_reads_the_date_their_way(pinned_clock):
    assert day_words.in_words(day_words.exact("It opens on 14 March 2099.")) == "It opens on March 14th, 2099."


@pytest.mark.parametrize("loops", [True, False])
def test_every_door_gets_exact_days(memory, monkeypatch, loops):
    raw = {"answer": 'Opens 14 March 2027; "by 14 March 2027".', "gaps": ["Nothing after 1 May 2026"], "confidence": 0.5}
    monkeypatch.setattr(ask_loop, "loops_on", lambda s: loops)
    monkeypatch.setattr(ask_loop, "step_llm_fn", lambda s: None)
    monkeypatch.setattr(ask_service, "scoped_llm_fn", lambda s: None)
    monkeypatch.setattr(ask_loop, "answer", lambda *a, **k: dict(raw))
    monkeypatch.setattr(ask_service, "answer_query", lambda *a, **k: dict(raw))
    out = ask_loop.ask(memory, "q", resolved=object())
    assert out["answer"] == 'Opens 2027-03-14; "by 14 March 2027".' and out["gaps"] == ["Nothing after 2026-05-01"]
