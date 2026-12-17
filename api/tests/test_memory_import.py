"""Bring another AI app's memory in (owner 2026-12-01; `memory_import`). Made-up people only; no network."""
from __future__ import annotations

from datetime import datetime, timezone

from api import config
from api.services import bank_registry, entity_extractor, episode_actor, episode_time, markdown_parser, memory_import

ANSWER = """Here is everything:

```
## profile: Profile
- [stated] Works as a ceramics teacher in Example Town (2025-03)
- [inferred] Prefers short answers

## person: Bob Example
- [stated] Bob Example is their older brother
- [stated] Bob Example runs a bakery (2024)

## project: alpha-project
- [stated] Building a kiln controller called alpha-project (2025-06-02)

## topic: Interests
- [inferred] Enjoys trail running
- Reads science fiction
## more: not finished
```
"""
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def _bank(tmp_path):
    bank_registry.scaffold_bank(tmp_path, git_init=False)
    return tmp_path


def _client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import main
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    bank_registry.scaffold_bank(tmp_path, git_init=False)
    return TestClient(main.app)


def _imports(bank):
    return [markdown_parser.parse(p) for p in sorted((bank / "episodes").glob("*.md"))
            if (markdown_parser.parse(p).frontmatter or {}).get("source") == memory_import.SOURCE]


# --- The prompts ----------------------------------------------------------------------------------------------------

def test_every_provider_prompt_asks_for_the_one_parseable_format():
    for p in memory_import.PROVIDERS.values():
        assert memory_import.FORMAT in p.prompt
        assert "Never invent" in p.prompt
    assert "memory file" in memory_import.PROVIDERS["claude"].prompt
    assert "saved memory" in memory_import.PROVIDERS["chatgpt"].prompt
    assert "custom instructions" in memory_import.PROVIDERS["chatgpt"].prompt
    assert "saved info" in memory_import.PROVIDERS["gemini"].prompt


# --- Reading the answer ---------------------------------------------------------------------------------------------

def test_the_answer_reads_as_sections_of_marked_dated_facts():
    parsed = memory_import.parse(ANSWER)
    assert [(s.kind, s.title) for s in parsed.sections] == [
        ("profile", "Profile"), ("person", "Bob Example"), ("project", "alpha-project"),
        ("topic", "Interests")]
    profile = parsed.sections[0].items
    assert (profile[0].basis, profile[0].date, profile[0].text) == (
        "stated", "2025-03", "Works as a ceramics teacher in Example Town")
    assert profile[1].basis == "inferred" and profile[1].date is None
    assert parsed.sections[3].items[1].basis == "unmarked"
    assert parsed.truncated is True


def test_a_paste_that_ignored_the_format_still_reads_line_by_line():
    parsed = memory_import.parse("**Saved memories**\n1. Likes tea\n2) [user] Lives near a lake [2023]\n\nrandom line")
    assert [i.text for i in parsed.items] == ["Likes tea", "Lives near a lake", "random line"]
    assert parsed.items[1].basis == "stated" and parsed.items[1].date == "2023"
    assert memory_import.parse("").sections == []
    assert [s.kind for s in memory_import.parse("Before\n- loose fact").sections] == ["summary"]


def test_a_kind_word_alone_or_an_alias_reads_as_its_kind():
    parsed = memory_import.parse("## Preferences\n- a\n## People: Ann Example\n- b\n## Something odd\n- c")
    assert [s.kind for s in parsed.sections] == ["preferences", "person", "topic"]


def test_one_fact_two_wordings_of_case_and_punctuation_is_one_key():
    assert memory_import.item_key("Likes tea.") == memory_import.item_key("  likes TEA ")
    assert memory_import.item_key("Likes tea") != memory_import.item_key("Likes green tea")


# --- What is new ----------------------------------------------------------------------------------------------------

def test_counts_and_pages_already_held(tmp_path):
    bank = _bank(tmp_path)
    (bank / "entities").mkdir(exist_ok=True)
    (bank / "entities" / "bob-example.md").write_text("---\nname: Bob Example\ntype: person\n---\nA baker.\n")
    parsed = memory_import.mark_known(memory_import.parse(ANSWER), bank)
    c = memory_import.counts(parsed)
    assert (c.facts, c.new, c.known, c.inferred, c.people, c.projects, c.topics) == (7, 7, 0, 2, 1, 1, 1)
    assert parsed.sections[1].page == "bob-example"
    assert parsed.sections[2].page is None


def test_a_fact_the_answer_repeats_is_added_once_and_never_called_already_in_memory(tmp_path):
    """The 2026-12-03 rehearsal: an empty memory's preview said "4 already in your memory" for lines the answer repeated."""
    bank = _bank(tmp_path)
    answer = "## profile: Profile\n- [stated] Lives in Alpha City\n- [stated] Lives in Alpha City.\n- [stated] Bakes bread\n"
    c = memory_import.counts(memory_import.mark_known(memory_import.parse(answer), bank))
    assert (c.facts, c.new, c.known, c.repeated) == (3, 2, 0, 1)
    memory_import.add(bank, memory_import.PROVIDERS["claude"], memory_import.parse(answer))
    c = memory_import.counts(memory_import.mark_known(memory_import.parse(answer), bank))
    assert (c.new, c.known, c.repeated) == (0, 2, 1)


def test_an_import_is_one_untimed_episode_in_the_providers_words(tmp_path):
    bank = _bank(tmp_path)
    added = memory_import.add(bank, memory_import.PROVIDERS["chatgpt"], memory_import.parse(ANSWER), now=NOW)
    assert added.facts == 7 and added.episode_id
    [ep] = _imports(bank)
    fm = ep.frontmatter
    assert fm["origin"] == "ai-memory" and fm["evidence_kind"] == "assistant"
    assert fm["memory_provider"] == "chatgpt" and len(fm["memory_items"]) == 7
    assert fm["processed"] is False
    assert "model" not in fm   # no model can be known
    assert ep.body.startswith("ChatGPT memory, as ChatGPT gave it on 2026-12-01.")
    assert "## person: Bob Example\n- [stated] Bob Example is their older brother" in ep.body
    assert not episode_time.counts_as_activity(fm)


def test_a_number_in_an_imported_memory_is_redacted_like_a_chats(tmp_path):
    """Owner 2026-12-03 (D2): recall served a phone number from an import in clear; the import scrubs like a chat."""
    bank = _bank(tmp_path)
    answer = "## profile: Verify Person\n- [stated] Their phone number is +1 555 010 1234\n- [stated] Bakes bread\n"
    added = memory_import.add(bank, memory_import.PROVIDERS["claude"], memory_import.parse(answer), now=NOW)
    assert added.facts == 2
    [ep] = _imports(bank)
    assert "555" not in ep.body and "Their phone number is [redacted]" in ep.body
    again = memory_import.add(bank, memory_import.PROVIDERS["claude"], memory_import.parse(answer), now=NOW)
    assert again.facts == 0 and len(_imports(bank)) == 1   # the same answer again is still known


def test_a_dated_range_is_read_as_a_start_and_an_end_and_kept_as_written():
    """Owner 2026-12-03: Gemini dates a line by a range, "(2025-12 to 2026-03)"; the range left the text undated."""
    parsed = memory_import.parse("## profile: Pat\n- [stated] Studies data science (2025-12 to 2026-03)\n"
                                 "- [stated] Works at Acme Example (2024 – present)\n- [stated] Bakes (2026-01)\n")
    a, b, c = parsed.sections[0].items
    assert (a.text, a.date, a.until) == ("Studies data science", "2025-12", "2026-03")
    assert (b.text, b.date, b.until) == ("Works at Acme Example", "2024", "present")
    assert (c.date, c.until) == ("2026-01", None)
    body, _keys = memory_import.render(memory_import.PROVIDERS["gemini"], parsed, on="2026-12-03")
    assert "- [stated] Studies data science (2025-12 to 2026-03)" in body and "(2026-01)" in body


def test_pasting_again_adds_only_what_is_new(tmp_path):
    bank = _bank(tmp_path)
    p = memory_import.PROVIDERS["claude"]
    memory_import.add(bank, p, memory_import.parse(ANSWER), now=NOW)
    again = memory_import.add(bank, p, memory_import.parse(ANSWER), now=NOW)
    assert again.episode_id is None and again.facts == 0 and again.counts.known == 7
    more = memory_import.add(bank, memory_import.PROVIDERS["gemini"],
                             memory_import.parse(ANSWER.replace("## more", "## topic: Food\n- [stated] Bakes bread on Sundays\n## more")),
                             now=NOW)
    assert more.facts == 1
    assert len(_imports(bank)) == 2


def test_guesses_can_be_left_out(tmp_path):
    bank = _bank(tmp_path)
    added = memory_import.add(bank, memory_import.PROVIDERS["claude"], memory_import.parse(ANSWER), now=NOW,
                              include_inferred=False)
    assert added.facts == 5
    assert "[inferred]" not in _imports(bank)[0].body.split("\n", 1)[1]


def test_undo_takes_an_unread_import_out_of_the_queue_and_frees_its_facts(tmp_path):
    bank = _bank(tmp_path)
    p = memory_import.PROVIDERS["claude"]
    added = memory_import.add(bank, p, memory_import.parse(ANSWER), now=NOW)
    assert memory_import.undo(bank, added.episode_id) == "unread"
    fm = markdown_parser.parse(bank / "episodes" / f"{added.episode_id}.md").frontmatter
    assert fm["source_deleted_at"] and fm["processed"] is True
    assert memory_import.imports(bank) == []
    assert memory_import.undo(bank, added.episode_id) is None
    assert memory_import.add(bank, p, memory_import.parse(ANSWER), now=NOW).facts == 7


def test_undo_refuses_anything_but_a_standing_import(tmp_path):
    bank = _bank(tmp_path)
    assert memory_import.undo(bank, "ep_2026-12-01_001") is None
    assert memory_import.undo(bank, "../etc/passwd") is None


# --- Whose words ----------------------------------------------------------------------------------------------------

def test_sleep_reads_it_as_the_providers_account_never_the_persons(tmp_path):
    episode = {"source": "memory_import", "memory_provider": "chatgpt", "evidence_kind": "assistant",
               "origin": "ai-memory"}
    assert entity_extractor.assistant_observer(episode) == "external:chatgpt"
    note = entity_extractor.memory_import_note(episode)
    assert "ChatGPT's own summary" in note and "never the person's own words" in note
    assert entity_extractor.memory_import_note({"source": "claude_memory"}) is None
    assert episode_actor.actor(episode) == "ChatGPT, from the memory it gave when asked"


# --- The routes -----------------------------------------------------------------------------------------------------

def test_the_routes_preview_add_list_and_undo(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    providers = client.get("/memory-import/providers").json()
    assert [p["id"] for p in providers][:3] == ["claude", "chatgpt", "gemini"]
    body = {"provider": "claude", "answer": ANSWER}
    preview = client.post("/memory-import/preview", json=body).json()
    assert preview["counts"]["new"] == 7 and preview["truncated"] is True
    assert list((tmp_path / "episodes").glob("*.md")) == []   # a preview writes nothing
    added = client.post("/memory-import", json=body).json()
    assert added["facts"] == 7
    listed = client.get("/memory-import").json()
    assert [r["episode_id"] for r in listed] == [added["episode_id"]]
    assert client.post("/memory-import/preview", json=body).json()["counts"]["known"] == 7
    assert client.delete(f"/memory-import/{added['episode_id']}").json()["was"] == "unread"
    assert client.delete(f"/memory-import/{added['episode_id']}").status_code == 404
    assert client.post("/memory-import/preview", json={"provider": "nope", "answer": "x"}).status_code == 422


def test_sleep_hands_the_provider_to_stage_one(tmp_path):
    from api.services import sleep_cycle

    bank = _bank(tmp_path)
    memory_import.add(bank, memory_import.PROVIDERS["gemini"], memory_import.parse(ANSWER), now=NOW)
    [episode] = sleep_cycle._get_unprocessed_episodes(bank)
    assert episode["memory_provider"] == "gemini" and episode["source"] == "memory_import"
    assert entity_extractor.assistant_observer(episode) == "external:gemini"
