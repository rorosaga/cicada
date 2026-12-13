"""G257 (rec #2, 2026-12-04): the raw-log door — ``cicada_search_conversations`` and ``cicada_sources``' turn window.

Synthetic banks only; no model, no embedding, no network. The meaning leg is a stub where a test needs one, so every
exclusion is checked on both legs: a row the word index never holds can still come back from the vector index.
"""
from __future__ import annotations

import time

import pytest

from _stdio_server import stdio_server
from api.remote import catalog
from api.services import (bank_index, cli_map, conversation_search, delete_tombstone, evidence, markdown_parser,
                          mcp_tools, search_index, source_spans)

mcp = stdio_server()


def _episode(memory, ep_id: str, turns: list[str], *, processed: bool = True, **fm) -> None:
    body = "\n".join(turns) + "\n"
    meta = {"id": ep_id, "timestamp": f"{ep_id[3:13]}T10:00:00+00:00", "processed": processed, "source": "claude-code",
            "content_hash": evidence.body_hash(body), **fm}
    markdown_parser.write(memory / "episodes" / f"{ep_id}.md", meta, body)


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (memory / sub).mkdir(parents=True)
    _episode(memory, "ep_2026-11-02_001", [
        "user: what should we name the boat",
        "assistant: some ideas for the boat name: Heron, Kestrel",
        "user: I decided the sailboat is called Kestrel, final answer",
        "assistant: noted, Kestrel it is",
    ])
    _episode(memory, "ep_2026-11-20_001", [
        "user: the garden needs a new trellis for the beans",
        "assistant: a cedar trellis lasts longest",
    ], source="chatgpt-export")
    monkeypatch.setattr(conversation_search, "_meaning_leg", lambda *a, **k: [])
    yield memory
    bank_index.invalidate()


def _reindex(memory) -> None:
    search_index.ensure_fresh(memory, wait=True, max_age_s=0)
    bank_index.invalidate()


def _ctx(memory, **kw) -> mcp_tools.ToolContext:
    return mcp_tools.ToolContext(memory_path=lambda: memory, session_id="s", harness="claude-code", **kw)


def _remote_ctx(memory) -> mcp_tools.ToolContext:
    return _ctx(memory, connector_id="c1", raw_excerpts=True, sources_limit=(3, 1000))


# --------------------------------------------------------------------------- search


def test_hits_carry_id_turn_date_source_speaker(bank):
    _reindex(bank)
    hits = conversation_search.search(bank, "sailboat Kestrel")
    assert hits, "the turn that says it is found"
    top = hits[0]
    assert (top.id, top.turn, top.date, top.source, top.speaker) == ("ep_2026-11-02_001", 3, "2026-11-02",
                                                                     "claude-code", "person")
    assert "Kestrel" in top.text and len(top.text) <= conversation_search.SNIPPET_CHARS + 2
    # Several turns of one conversation are separate hits.
    assert {(h.id, h.turn) for h in hits} >= {("ep_2026-11-02_001", 3), ("ep_2026-11-02_001", 4)}


def test_filters_speaker_source_and_days(bank):
    _reindex(bank)
    assert {h.speaker for h in conversation_search.search(bank, "Kestrel", speaker="agent")} == {"agent"}
    assert [h.id for h in conversation_search.search(bank, "trellis", source="ChatGPT-export")] == \
        ["ep_2026-11-20_001", "ep_2026-11-20_001"]
    assert conversation_search.search(bank, "trellis", source="claude-code") == []
    assert conversation_search.search(bank, "Kestrel", since="2026-11-03") == []
    assert conversation_search.search(bank, "trellis", until="2026-11-19") == []
    assert conversation_search.search(bank, "trellis", since="2026-11-20", until="2026-11-20")


def test_the_tool_reply_is_fenced_lines_and_structured_hits(bank):
    _reindex(bank)
    reply = mcp_tools.search_conversations(_ctx(bank), "Kestrel", limit=2)
    assert reply.code is None
    assert len(reply.data["hits"]) == 2
    assert set(reply.data["hits"][0]) == {"id", "turn", "date", "source", "speaker", "text"}
    assert "- ep_2026-11-02_001 · turn 3 · 2026-11-02 · claude-code · person:" in reply
    assert [k for k, _ in reply.segments] == ["own", "data", "own"]
    assert "from_turn" in reply.segments[-1][1]


@pytest.mark.parametrize("args, word", [
    ({"query": ""}, "query"), ({"query": "x", "limit": 0}, "limit"), ({"query": "x", "limit": 51}, "limit"),
    ({"query": "x", "since": "last week"}, "since"),
    ({"query": "x", "since": "2026-11-05", "until": "2026-11-01"}, "until"),
])
def test_bad_arguments_are_refused(bank, args, word):
    reply = mcp_tools.search_conversations(_ctx(bank), **args)
    assert reply.code == "invalid_arguments" and word in reply


@pytest.mark.parametrize("given, kind", [("person", "person"), ("User", "person"), ("assistant", "agent"),
                                         (" Other ", "other"), ("Marisol", None), ("", None), (None, None)])
def test_a_speaker_word_is_read_and_a_name_never_costs_the_search(bank, monkeypatch, given, kind):
    # Ask's loop lost 4 of 10 searches that named a speaker: it wrote a person's name or a chat role (G274).
    asked = []
    real = conversation_search.search
    monkeypatch.setattr(conversation_search, "search", lambda *a, **k: asked.append(k["speaker"]) or real(*a, **k))
    _episode(bank, "ep_2026-11-03_050", ["user: the trellis is cedar", "assistant: cedar lasts"])
    _reindex(bank)
    reply = mcp_tools.search_conversations(_ctx(bank), "cedar", speaker=given)
    assert asked == [kind] and reply.code is None and (reply.data["hits"] or kind == "other")
    unread = given == "Marisol"
    assert (conversation_search.SPEAKER_NOT_USED in reply) is unread and ("note" in reply.data) is unread
    assert "Marisol" not in reply          # the caller's own word is not echoed outside the fence


def test_both_doors_pass_a_speakers_name_to_the_body_and_still_want_a_string():
    from api.services import tool_contract

    schema = next(t for t in mcp.TOOLS if t["name"] == "cicada_search_conversations")["inputSchema"]
    assert schema["properties"]["speaker"]["enum"] == list(conversation_search.SPEAKERS)   # still advertised
    ok = tool_contract.check("cicada_search_conversations", schema, {"query": "x", "speaker": "Marisol"})
    assert ok.error is None and ok.arguments["speaker"] == "Marisol"
    assert "speaker" in tool_contract.check("cicada_search_conversations", schema, {"query": "x", "speaker": ["a"]}).error


def test_remote_is_capped(bank):
    for i in range(30):
        _episode(bank, f"ep_2026-11-0{1 + i % 9}_{100 + i}", [f"user: the lighthouse visit number {i}"])
    _reindex(bank)
    assert len(mcp_tools.search_conversations(_ctx(bank), "lighthouse", limit=50).data["hits"]) == 30
    assert len(mcp_tools.search_conversations(_remote_ctx(bank), "lighthouse", limit=50).data["hits"]) == \
        conversation_search.REMOTE_MAX_LIMIT


# --------------------------------------------------------------------------- exclusions, on both legs


EXCLUDED = {
    "locked": {evidence.LOCKED_NOTE_KEY: True},
    "history": {"source": "watch-history", "source_id": "watch-history:2026-11-05"},
    "feed": {"origin": "rss", "published_at": "2026-11-05T08:00:00+00:00"},
    "saved": {"origin": "chrome-bookmark", "url": "https://example.com/a"},
    "book-scan": {"origin": "book-scan"},
}


@pytest.mark.parametrize("why", sorted(EXCLUDED))
def test_an_excluded_row_is_never_a_hit_nor_a_window(bank, monkeypatch, why):
    ep = "ep_2026-11-05_009"
    _episode(bank, ep, ["user: the zeppelin hangar on the quiet field"], **EXCLUDED[why])
    _reindex(bank)
    monkeypatch.setattr(conversation_search, "_meaning_leg", lambda *a, **k: [(ep, 0, 20)])
    assert conversation_search.excluded(markdown_parser.parse(bank / "episodes" / f"{ep}.md").frontmatter) == why
    assert conversation_search.search(bank, "zeppelin hangar") == []
    window = mcp_tools.sources(_ctx(bank), ep, from_turn=1)
    assert "zeppelin" not in window


def test_a_deleted_conversation_is_never_a_hit_nor_a_window(bank, monkeypatch):
    ep = "ep_2026-11-05_010"
    _episode(bank, ep, ["user: the zeppelin hangar"])
    from api.services import episode_delete

    fm = markdown_parser.parse(bank / "episodes" / f"{ep}.md").frontmatter
    markdown_parser.write(bank / "episodes" / f"{ep}.md", episode_delete.emptied(fm, at="2026-12-04T10:00:00Z",
                                                                                 by="person"), "")
    _reindex(bank)
    monkeypatch.setattr(conversation_search, "_meaning_leg", lambda *a, **k: [(ep, 0, 1)])
    assert conversation_search.search(bank, "zeppelin") == []
    assert "deleted" in mcp_tools.sources(_ctx(bank), ep, from_turn=1)


def test_a_tombstone_masked_turn_is_never_a_hit(bank, monkeypatch):
    ep = "ep_2026-11-05_011"
    _episode(bank, ep, ["user: the zeppelin hangar", f"assistant: {delete_tombstone.MARK}"])
    _reindex(bank)
    # The meaning leg points at the masked turn: the mark is never served as a hit.
    body = (bank / "episodes" / f"{ep}.md").read_text()
    monkeypatch.setattr(conversation_search, "_meaning_leg",
                        lambda *a, **k: [(ep, len("user: the zeppelin hangar\n") + 3, len(body))])
    hits = conversation_search.search(bank, "deleted something")
    assert all(delete_tombstone.MARK not in h.text for h in hits)
    assert body  # the window shows the turn as stored: the mark, never the words it replaced
    assert delete_tombstone.MARK in mcp_tools.sources(_ctx(bank), ep, from_turn=2)


def test_a_held_value_is_read_as_stored_and_a_removed_one_is_gone(bank):
    """Ruling 60: G235's hold is for the engines Cicada runs; an agent the person talks to reads the record as stored
    until they remove it (recall and `cicada_sources` alike). Remove takes the value out of the body and the indexes."""
    ep = "ep_2026-11-05_012"
    _episode(bank, ep, ["user: the wifi password is hunter2zebra"],
             sensitive={"read": [{"at": "2026-11-05T10:00:00Z", "kinds": ["password"], "held": True}]})
    _reindex(bank)
    assert [h.id for h in conversation_search.search(bank, "wifi password")] == [ep]
    _episode(bank, ep, ["user: the wifi password is [removed]"])
    _reindex(bank)
    assert all("hunter2zebra" not in h.text for h in conversation_search.search(bank, "wifi password"))
    assert conversation_search.search(bank, "hunter2zebra") == []


# --------------------------------------------------------------------------- the window


def test_default_reply_is_unchanged(bank):
    ctx = _ctx(bank)
    assert str(mcp_tools.sources(ctx, "ep_2026-11-02_001")) == str(mcp_tools._episode_read(ctx, "ep_2026-11-02_001"))
    assert "Turns" not in mcp_tools.sources(ctx, "ep_2026-11-02_001")


def test_window_numbers_turns_as_the_search_does(bank):
    _reindex(bank)
    hit = conversation_search.search(bank, "sailboat Kestrel")[0]
    reply = mcp_tools.sources(_ctx(bank), hit.id, from_turn=hit.turn, to_turn=hit.turn)
    assert f"[{hit.turn}] person · 2026-11-02: I decided the sailboat is called Kestrel" in reply
    assert "Turns 3–3 of 4." in reply
    assert "[2]" not in reply and "[4]" not in reply
    assert "from_turn=4" in reply   # Cicada's own pointer to the rest


def test_window_one_end_and_past_the_end(bank):
    ctx = _ctx(bank)
    assert "Turns 1–2 of 4." in mcp_tools.sources(ctx, "ep_2026-11-02_001", to_turn=2)
    assert "Turns 3–4 of 4." in mcp_tools.sources(ctx, "ep_2026-11-02_001", from_turn=3)
    assert "past the last" in mcp_tools.sources(ctx, "ep_2026-11-02_001", from_turn=9)


@pytest.mark.parametrize("kw", [{"from_turn": 0}, {"to_turn": -1}, {"from_turn": "x"}, {"from_turn": 3, "to_turn": 2},
                                {"from_turn": True}])
def test_window_bad_arguments(bank, kw):
    assert mcp_tools.sources(_ctx(bank), "ep_2026-11-02_001", **kw).code == "invalid_arguments"


def test_window_needs_an_episode_id(bank):
    markdown_parser.write(bank / "entities" / "boat.md", {"name": "Boat", "type": "concept", "status": "active"},
                          "## Summary\nA boat.\n")
    assert mcp_tools.sources(_ctx(bank), "boat", from_turn=1).code == "invalid_arguments"


def test_window_remote_keeps_r_r28_characters(bank):
    _episode(bank, "ep_2026-11-03_001", [f"user: {'long words ' * 200}", "assistant: short"])
    reply = mcp_tools.sources(_remote_ctx(bank), "ep_2026-11-03_001", from_turn=1, to_turn=2)
    assert len(reply.split("\n\n", 1)[1]) <= 1_200
    assert "[2]" not in reply.split("\n\n", 1)[1].split("_Turn")[0]


# --------------------------------------------------------------------------- doors


def test_every_door_carries_it():
    names = {t["name"] for t in mcp.TOOLS}
    assert "cicada_search_conversations" in names
    sources = next(t for t in mcp.TOOLS if t["name"] == "cicada_sources")["inputSchema"]["properties"]
    assert {"from_turn", "to_turn"} <= set(sources)
    assert catalog.TOOL_SCOPE["cicada_search_conversations"] == "sources"
    assert "cicada_search_conversations" in catalog.READ_TOOLS
    assert cli_map.by_tool()["cicada_search_conversations"].name == "conversation search"


def test_stdio_dispatch(bank, monkeypatch):
    _reindex(bank)
    monkeypatch.setattr(mcp, "get_memory_path", lambda: bank)
    out = mcp.handle_tool("cicada_search_conversations", {"query": "trellis"})
    assert "ep_2026-11-20_001 · turn 1" in out
    out = mcp.handle_tool("cicada_sources", {"entity_id": "ep_2026-11-20_001", "from_turn": 2})
    assert "[2] agent" in out


def test_a_conversation_past_utc_midnight_is_dated_by_the_persons_day_everywhere(bank, monkeypatch):
    """Ruling 34: 23:30 UTC on the 2nd is 00:30 on the 3rd in Madrid, and the header, the window's header, the turns,
    the search hit, recall's unread label and the removed line all say the 3rd."""
    monkeypatch.setenv("TZ", "Europe/Madrid")
    time.tzset()
    try:
        ep, late = "ep_2026-11-02_002", "2026-11-02T23:30:00+00:00"
        _episode(bank, ep, ["user: the pergola gets painted blue"], processed=False, timestamp=late,
                 source_deleted_at=late)
        _reindex(bank)
        for reply in (mcp_tools.sources(_ctx(bank), ep), mcp_tools.sources(_ctx(bank), ep, from_turn=1)):
            assert f"**Conversation `{ep}`** · 2026-11-03" in reply
            assert "Removed from its source on 2026-11-03" in reply
            assert "2026-11-02T" not in reply and "· 2026-11-02" not in reply and "on 2026-11-02" not in reply
        assert "[1] person · 2026-11-03:" in mcp_tools.sources(_ctx(bank), ep, from_turn=1)
        assert conversation_search.search(bank, "pergola")[0].date == "2026-11-03"
        assert "(2026-11-03, not yet read by Sleep)" in mcp_tools._unread_label(bank, ep)
        assert source_spans.removed_at({"deleted": {"at": late}}) == "2026-11-03"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_idf_turn_scoring_prefers_rare_term_over_repeated_common_terms(bank):
    """Inside a multi-turn passage, a rare query word outweighs two common words repeated across most turns."""
    turns = [
        "user: planning the garden project for spring",
        "assistant: let us outline the garden project milestones",
        "user: the garden project needs new compost beds",
        "assistant: we can schedule the garden project tasks",
        "user: another note on the garden project budget",
        "assistant: checking the garden project timeline",
        "user: reviewing the garden project supplies list",
        "assistant: finalizing the garden project drawings",
        "user: we decided to stain the pergola cedar red",
        "assistant: the garden project looks ready",
    ]
    _episode(bank, "ep_2026-11-05_001", turns)
    _reindex(bank)
    hits = conversation_search.search(bank, "garden project pergola", limit=5)
    assert hits, "search should return matching turns"
    assert hits[0].id == "ep_2026-11-05_001" and hits[0].turn == 9
    assert "pergola" in hits[0].text


def test_tail_episode_diversity_surfaces_unseen_episodes(bank):
    """Top half stays in pure RRF order; the second half brings in unseen episodes before repeating one chatty chat."""
    chatty_turns = [
        f"user: pottery kiln glaze batch number {i} details" if i % 2 == 0
        else f"assistant: pottery kiln glaze temperature notes {i}"
        for i in range(10)
    ]
    _episode(bank, "ep_2026-11-06_001", chatty_turns)
    for idx in range(2, 5):
        _episode(bank, f"ep_2026-11-0{5 + idx}_001", [f"user: bought pottery clay at shop {idx}"])
    _reindex(bank)
    hits = conversation_search.search(bank, "pottery kiln glaze", limit=6)
    ep_ids = [h.id for h in hits]
    assert len(hits) == 6
    # Top half keeps pure RRF precision on the highest-scoring chatty episode
    assert ep_ids[:3] == ["ep_2026-11-06_001"] * 3
    # Tail surfaces the other matching episodes instead of turns 4-6 of the same chatty session
    assert set(ep_ids[3:]) == {"ep_2026-11-07_001", "ep_2026-11-08_001", "ep_2026-11-09_001"}


def test_the_tail_looks_only_so_far_down_for_another_conversation(bank, monkeypatch):
    """With no reach, the tail is plain fused order: the chatty conversation keeps every place."""
    chatty = [f"user: pottery kiln glaze batch number {i} details" if i % 2 == 0
              else f"assistant: pottery kiln glaze temperature notes {i}" for i in range(10)]
    _episode(bank, "ep_2026-11-06_001", chatty)
    for idx in range(2, 5):
        _episode(bank, f"ep_2026-11-0{5 + idx}_001", [f"user: bought pottery clay at shop {idx}"])
    _reindex(bank)
    monkeypatch.setattr(conversation_search, "TAIL_REACH", 0)
    assert [h.id for h in conversation_search.search(bank, "pottery kiln glaze", limit=6)] == ["ep_2026-11-06_001"] * 6
