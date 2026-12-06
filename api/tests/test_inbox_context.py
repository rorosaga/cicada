"""G115 Phase 1 / G97 — the cause behind an inbox item, resolved at read.

The link is already on disk (a clarification's `source_episode`, a claim's
`source_episodes`, a page's `source_episodes`) and was thrown away at the API
boundary. `inbox_context` resolves it in three tiers, engine-free, and
`GET /inbox` serves it under an ETag that now moves with entities and episodes.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

import _bench
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, inbox_context, inbox_service, markdown_parser, predicates
from api.tests._own_parses import own_parses

EPISODE_BODY = (
    "user: I have been sketching alpha-project all week, mostly the parser.\n"
    "assistant: Noted. Alpha Project is the parser rewrite, right?\n"
    "user: Yes. Bob Example reviewed the design yesterday and liked it.\n"
)


def _episode(memory: Path, ep_id: str, body: str = EPISODE_BODY, **fm) -> Path:
    (memory / "episodes").mkdir(parents=True, exist_ok=True)
    path = memory / "episodes" / f"{ep_id}.md"
    markdown_parser.write(
        path,
        {"id": ep_id, "timestamp": "2026-08-20T10:00:00+00:00", "title": "Parser planning",
         "session_id": "ses_2026-08-20_abcdef12", "harness": "claude-code", "origin": "claude-code",
         "processed": True, **fm},
        body,
    )
    return path


def _entity(memory: Path, entity_id: str, name: str, *, episodes: list[str], body: str = "", etype="project") -> Path:
    (memory / "entities").mkdir(parents=True, exist_ok=True)
    path = memory / "entities" / f"{entity_id}.md"
    markdown_parser.write(
        path,
        {"name": name, "type": etype, "status": "active", "confidence": 0.6,
         "created": "2026-08-01", "last_referenced": "2026-08-20", "source_episodes": episodes,
         "tags": [], "related": [], "version": 1},
        body or f"# {name}\n",
    )
    return path


CLAIMS = """# Bob Example

```claims
- id: clm_2026-06-01_a1
  subject: bob-example
  predicate: works-at
  object: alpha-corp
  observer: agent
  source_trust: agent_extracted
  confidence: 0.6
  valid_from: '2026-06-01'
  recorded_at: '2026-06-01'
  source_episodes: [ep_2026-06-01_001]
- id: clm_2026-08-20_b2
  subject: bob-example
  predicate: works-at
  object: beta-corp
  observer: agent
  source_trust: agent_extracted
  confidence: 0.6
  valid_from: '2026-08-20'
  recorded_at: '2026-08-20'
  source_episodes: [ep_2026-08-20_001]
```
"""


def _item(memory: Path, item_id: str, fm: dict, body: str = "ctx") -> Path:
    (memory / "inbox").mkdir(parents=True, exist_ok=True)
    path = memory / "inbox" / f"{item_id}.md"
    markdown_parser.write(path, {"status": "pending", "required_input": "choice", "created_date": "2026-08-21", **fm}, body)
    return path


@pytest.fixture
def memory(tmp_path: Path) -> Path:
    bank_index.invalidate()
    m = tmp_path / "memory"
    m.mkdir()
    return m


# ---------- excerpt mechanics (pure) ----------


def test_locate_mention_prefers_name_then_id_then_token():
    text = "user: talked about alpha-project and Bob Example today"
    assert inbox_context.locate_mention(text, "Alpha Project", "alpha-project") == (19, 32)
    assert inbox_context.locate_mention(text, "Bob Example", "bob-example") == (37, 48)
    assert inbox_context.locate_mention(text, "Zeta Thing", "zeta-thing") is None
    # a 4+ char token of the name still finds it ("Example")
    assert inbox_context.locate_mention(text, "Example Person", "example-person") == (41, 48)


def test_excerpt_window_cuts_on_word_boundaries_and_recomputes_offsets():
    text = ("w " * 200) + "the alpha-project parser" + (" w" * 200)
    span = inbox_context.locate_mention(text, "Alpha Project", "alpha-project")
    ex = inbox_context.excerpt_around(text, span, radius=20)
    assert ex.excerpt.startswith("w ") and not ex.excerpt.startswith(" ")
    assert len(ex.excerpt) <= 20 * 2 + len("alpha-project") + 4
    s, e = ex.mention_offsets[0]
    assert ex.excerpt[s:e] == "alpha-project"
    assert text[ex.start:ex.end] == ex.excerpt


def test_excerpt_without_a_mention_is_the_head_and_has_no_offsets():
    text = "a b c " * 300
    ex = inbox_context.excerpt_around(text, None, radius=240)
    assert ex.mention_offsets == [] and 0 < len(ex.excerpt) <= 480
    # start/end stay in step with the trimming — they are what a viewer hands
    # to GET /episodes/{id}/span, so they must slice back to the same string.
    assert text[ex.start:ex.end] == ex.excerpt


# ---------- three tiers ----------


def test_tier_item_uses_the_items_own_source_episode(memory):
    _episode(memory, "ep_2026-08-20_001")
    _entity(memory, "alpha-project", "Alpha Project", episodes=[])
    _item(memory, "inbox-001", {"kind": "clarification", "entity_id": "alpha-project",
                                 "entity_name": "Alpha Project", "title": "Who is Alpha Project?",
                                 "source_episode": "ep_2026-08-20_001", "uncertainty_type": "unclear"})
    [item] = inbox_service.load_inbox(memory)
    assert item.cause.tier == "item" and item.cause.episode_id == "ep_2026-08-20_001"
    assert item.cause.conversation_title == "Parser planning"
    assert item.cause.conversation_id == "ses_2026-08-20_abcdef12" and item.cause.harness == "claude-code"
    s, e = item.cause.mention_offsets[0]
    # R1 orders the candidates display-name first, so the highlighted span is
    # the prose spelling on line 2 ("Alpha Project"), not the slug on line 1.
    assert item.cause.excerpt[s:e] == "Alpha Project"
    assert item.cause.span_kind == "derived"
    assert item.entity_type == "project" and item.source_episode == "ep_2026-08-20_001"


def test_tier_claim_picks_the_freshest_option_claims_episode(memory):
    _episode(memory, "ep_2026-06-01_001", body="user: Bob Example joined alpha-corp.\n")
    _episode(memory, "ep_2026-08-20_001", body="user: Bob Example moved to beta-corp last week.\n")
    _entity(memory, "bob-example", "Bob Example", episodes=["ep_2026-06-01_001"], body=CLAIMS, etype="person")
    _item(memory, "inbox-002", {"kind": "conflict", "entity_id": "bob-example", "entity_name": "Bob Example",
                                 "title": "Where does Bob Example work now?", "predicate": "works-at",
                                 "question": "Where does Bob Example work now?", "claim_id": "clm_2026-08-20_b2",
                                 "options": [
                                     {"key": "a", "label": "alpha-corp", "claim_id": "clm_2026-06-01_a1",
                                      "observed_at": "2026-06-01", "last_referenced": "2026-06-01"},
                                     {"key": "b", "label": "beta-corp", "claim_id": "clm_2026-08-20_b2",
                                      "observed_at": "2026-08-20", "last_referenced": "2026-08-20"}]})
    [item] = inbox_service.load_inbox(memory)
    assert item.cause.tier == "claim" and item.cause.episode_id == "ep_2026-08-20_001"
    assert "beta-corp" in item.cause.excerpt
    assert item.claim_id == "clm_2026-08-20_b2"
    assert item.extractor_confidence == pytest.approx(0.6)


def test_tier_entity_falls_back_to_the_pages_last_source_episode(memory):
    _episode(memory, "ep_2026-08-19_001", body="user: nothing here\n")
    _episode(memory, "ep_2026-08-20_001")
    _entity(memory, "alpha-project", "Alpha Project", episodes=["ep_2026-08-19_001", "ep_2026-08-20_001"])
    _item(memory, "inbox-003", {"kind": "decay", "entity_id": "alpha-project", "entity_name": "Alpha Project",
                                 "title": "No recent mentions of Alpha Project"})
    [item] = inbox_service.load_inbox(memory)
    assert item.cause.tier == "entity" and item.cause.episode_id == "ep_2026-08-20_001"


def test_no_source_recorded_is_served_not_hidden(memory):
    _entity(memory, "alpha-project", "Alpha Project", episodes=["ep_2099-01-01_001"])  # missing on disk
    _item(memory, "inbox-004", {"kind": "decay", "entity_id": "alpha-project", "entity_name": "Alpha Project",
                                 "title": "No recent mentions of Alpha Project"})
    [item] = inbox_service.load_inbox(memory)
    assert item.cause.tier == "none" and item.cause.excerpt == inbox_context.NO_SOURCE
    assert item.cause.episode_id is None


def test_a_g118_span_on_the_chosen_claim_is_the_mention(memory):
    ep = _episode(memory, "ep_2026-08-20_001", body="user: Bob Example moved to beta-corp last week.\n")
    text = markdown_parser.parse(ep).body
    from api.services import evidence
    start = text.index("moved to beta-corp"); end = start + len("moved to beta-corp")
    body = CLAIMS.replace(
        "  source_episodes: [ep_2026-08-20_001]\n",
        "  source_episodes: [ep_2026-08-20_001]\n"
        f"  evidence:\n  - episode: ep_2026-08-20_001\n    start: {start}\n    end: {end}\n    kind: user\n    hash: {evidence.body_hash(text)}\n",
    )
    _entity(memory, "bob-example", "Bob Example", episodes=[], body=body, etype="person")
    _item(memory, "inbox-005", {"kind": "conflict", "entity_id": "bob-example", "entity_name": "Bob Example",
                                 "title": "q", "predicate": "works-at", "question": "q?", "claim_id": "clm_2026-08-20_b2",
                                 "options": [{"key": "b", "label": "beta-corp", "claim_id": "clm_2026-08-20_b2"}]})
    [item] = inbox_service.load_inbox(memory)
    s, e = item.cause.mention_offsets[0]
    assert item.cause.excerpt[s:e] == "moved to beta-corp" and item.cause.span_kind == "asserted"


def test_item_from_file_without_context_keeps_the_legacy_shape(memory):
    path = _item(memory, "inbox-006", {"kind": "decay", "entity_id": "x", "entity_name": "X", "title": "t"})
    item = inbox_service._item_from_file(path)
    assert item.cause is None and item.entity_type is None


# ---------- G98 cardinality ----------


def test_cardinality_unions_the_runtime_map_and_the_seed_with_multi_winning(tmp_path):
    assert predicates.cardinality(tmp_path, "uses") == "multi"          # seed, no runtime map
    assert predicates.cardinality(tmp_path, "takes-place-in") == "single"
    assert predicates.cardinality(tmp_path, "part-of") == "multi"           # 2026-11-06: a part may be in several wholes
    assert predicates.cardinality(tmp_path, "works-at") == "multi"          # 2026-10-14
    assert predicates.cardinality(tmp_path, "description") == "unknown"
    assert predicates.cardinality(None, "uses") == "multi"
    # A bank map adds predicates the seed never had.
    (tmp_path / "_predicates.yaml").write_text(
        "single_valued: [uses, employer]\nmulti_valued: [description]\n"
    )
    assert predicates.cardinality(tmp_path, "employer") == "single"      # runtime-only single
    assert predicates.cardinality(tmp_path, "description") == "multi"    # runtime-only multi
    # R4: a stale bank map (seeded before commit e9a7c6b moved `uses` to
    # multi_valued, and never refreshed because `install_predicate_map` leaves a
    # populated map alone) must NOT resurrect the false single-valued reading —
    # this is the live-bank case the G98 evidence came from.
    assert predicates.cardinality(tmp_path, "uses") == "multi"


def test_multi_valued_conflict_is_informational_at_read(memory):
    _entity(memory, "alpha-project", "Alpha Project", episodes=[])
    _item(memory, "inbox-007", {"kind": "conflict", "entity_id": "alpha-project", "entity_name": "Alpha Project",
                                 "title": "q", "predicate": "uses", "question": "What does Alpha Project use now?",
                                 "options": [{"key": "a", "label": "fastapi"}, {"key": "b", "label": "sqlite"}]})
    [item] = inbox_service.load_inbox(memory)
    assert item.informational is True


# ---------- budget ----------


def test_fifty_items_resolve_under_budget_and_parse_each_file_once(memory, monkeypatch):
    for i in range(60):
        _episode(memory, f"ep_2026-07-{(i % 28) + 1:02d}_{i:03d}", body=f"user: about alpha-project-{i % 50} today\n")
    for i in range(50):
        _entity(memory, f"alpha-project-{i}", f"Alpha Project {i}", episodes=[f"ep_2026-07-{(i % 28) + 1:02d}_{i:03d}"])
        _item(memory, f"inbox-{i + 1:03d}", {"kind": "decay", "entity_id": f"alpha-project-{i}",
                                                "entity_name": f"Alpha Project {i}", "title": "t"})
    bank_index.invalidate()
    parsed = own_parses(memory, monkeypatch)
    t0, c0 = time.perf_counter(), time.process_time()
    items = inbox_service.load_inbox(memory)
    cold, cold_cpu = time.perf_counter() - t0, time.process_time() - c0
    assert len(items) == 50 and all(i.cause.tier == "entity" for i in items)
    # 60 episodes + 50 pages + 50 inbox items: the items' own headers go through `bank_index` too (speed 2026-10-29),
    # so a later load re-parses only an item that moved.
    assert len(parsed) <= 160, "each episode/entity/item frontmatter parsed at most once"
    mid = len(parsed)
    t0, c0 = time.perf_counter(), time.process_time()
    inbox_service.load_inbox(memory)
    warm, warm_cpu = time.perf_counter() - t0, time.process_time() - c0
    assert len(parsed) == mid, "a second load re-parses no frontmatter"
    # The parse counts above are the real guard (they are deterministic); these
    # two are loose smoke bounds against an accidental O(items x files) walk.
    # Do NOT tighten them to the ~100 ms G97 measured on the live bank — a
    # wall-clock assertion at that margin is a flaky test, not a budget.
    # In CPU time, the wall clock under 4× (`_bench`): a busy Mac is not an O(items x files) walk.
    _bench.within(warm_cpu, warm, 1.0, "warm load")
    _bench.within(cold_cpu, cold, 5.0, "cold load")


# ---------- ETag: the server half ----------


@pytest.fixture
def client(memory, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_HOME", str(memory.parent / "home"))
    config.get_settings.cache_clear()
    bank_index.invalidate()
    with TestClient(main.app) as c:
        yield c
    config.get_settings.cache_clear()


def test_inbox_etag_moves_when_an_episode_or_entity_changes(client, memory):
    ep = _episode(memory, "ep_2026-08-20_001")
    _entity(memory, "alpha-project", "Alpha Project", episodes=["ep_2026-08-20_001"])
    _item(memory, "inbox-001", {"kind": "decay", "entity_id": "alpha-project", "entity_name": "Alpha Project", "title": "t"})
    r1 = client.get("/inbox"); etag = r1.headers["etag"]
    assert client.get("/inbox", headers={"If-None-Match": etag}).status_code == 304
    time.sleep(0.02)
    markdown_parser.write(ep, markdown_parser.parse(ep).frontmatter, EPISODE_BODY + "user: one more line\n")
    r2 = client.get("/inbox", headers={"If-None-Match": etag})
    assert r2.status_code == 200 and r2.headers["etag"] != etag
    assert r2.json()[0]["cause"]["excerpt"]


# ---------- a conversation reads as one, a note as whole sentences (owner 2026-11-24) ----------


def test_a_chat_cause_carries_its_turns_and_a_merge_marks_both_names(memory):
    body = (
        "user: Then do you think Samuel Example could join the lab trip?\n"
        "assistant: I am not sure. Is Sam Example the same person as Samuel Example?\n"
        "user: No idea, ask me later.\n"
    )
    _episode(memory, "ep_2026-08-20_002", body, correspondent={"name": "Agent Example"})
    _entity(memory, "samuel-example", "Samuel Example", episodes=[], etype="person")
    _entity(memory, "sam-example", "Sam Example", episodes=[], etype="person")
    _item(memory, "inbox-002", {"kind": "merge_suggestion", "entity_id": "sam-example", "entity_name": "Sam Example",
                                 "merge_target_hint": "samuel-example", "title": "Same person?",
                                 "source_episode": "ep_2026-08-20_002", "suggested_classification": "person"})
    [item] = inbox_service.load_inbox(memory)
    cause = item.cause
    assert [t.role for t in cause.turns] == ["user", "assistant", "user"]
    assert cause.correspondent == "Agent Example"
    marked = [cause.excerpt[a:b] for a, b in cause.mention_offsets]
    assert marked[0] == "Sam Example" and marked.count("Samuel Example") == 2
    assert cause.focus == [body.index("Sam Example"), body.index("Sam Example") + len("Sam Example")]
    assert cause.start is None and not cause.cut_before and not cause.cut_after
    mid = cause.turns[1]
    assert cause.excerpt[mid.content_start:mid.end].startswith("I am not sure.")


def test_a_note_cause_is_whole_sentences_and_a_cut_is_said(memory):
    filler = "The weekly notes cover plans for the quarter and the budget. " * 12
    note = filler + "Alpha Project moved to the second milestone. Bob Example approved it." + filler
    _episode(memory, "ep_2026-08-20_003", note, harness=None, origin="notes")
    _entity(memory, "alpha-project", "Alpha Project", episodes=[])
    _item(memory, "inbox-003", {"kind": "clarification", "entity_id": "alpha-project",
                                 "entity_name": "Alpha Project", "title": "Who is Alpha Project?",
                                 "source_episode": "ep_2026-08-20_003", "uncertainty_type": "unclear"})
    [item] = inbox_service.load_inbox(memory)
    cause = item.cause
    assert cause.turns == [] and cause.cut_before and cause.cut_after
    assert cause.excerpt.startswith("The weekly notes") and cause.excerpt.endswith(".")
    s, e = cause.mention_offsets[0]
    assert cause.excerpt[s:e] == "Alpha Project"
    assert note[cause.start:cause.start + len(cause.excerpt)] == cause.excerpt
    assert cause.focus == [s + cause.start, e + cause.start]


# ---------- the card says what the Reader says for the same turn (relay, meeting; owner 2026-11-24) ----------


def _merge_item(memory: Path, ep: str, name: str = "Sam Example"):
    _entity(memory, "samuel-example", "Samuel Example", episodes=[], etype="person")
    _entity(memory, "sam-example", name, episodes=[], etype="person")
    _item(memory, "inbox-009", {"kind": "merge_suggestion", "entity_id": "sam-example", "entity_name": name,
                                 "merge_target_hint": "samuel-example", "title": "Same person?",
                                 "source_episode": ep, "suggested_classification": "person"})
    [item] = inbox_service.load_inbox(memory)
    return item


def test_a_relayed_conversations_cause_carries_its_relay_as_the_reader_does(memory):
    from api.services import provenance

    body = ("user: Is Sam Example the same person as Samuel Example?\n"
            "assistant: I cannot tell from here.\n"
            "user: Then ask me later.\n")
    fm = {"harness": "chatgpt", "origin": "chatgpt", "evidence_kind": "assistant", "relay": {"app": "chatgpt"}}
    _episode(memory, "ep_2026-08-20_009", body, **fm)
    cause = _merge_item(memory, "ep_2026-08-20_009").cause
    assert cause.turns and cause.relay is not None
    assert cause.relay.app == "chatgpt" and cause.relay.label == "ChatGPT"
    # The Reader's own record for the same episode says the same.
    reader = provenance._relay(markdown_parser.parse(memory / "episodes" / "ep_2026-08-20_009.md").frontmatter)
    assert (cause.relay.app, cause.relay.label) == (reader.app, reader.label)
    # An export upgraded it: the words are the person's own and the Reader no longer calls it a relay.
    _episode(memory, "ep_2026-08-20_009", body, **{**fm, "relay": {"app": "chatgpt", "upgraded_at": "2026-08-21"}})
    bank_index.invalidate()
    assert inbox_service.load_inbox(memory)[0].cause.relay is None


def test_a_meetings_cause_carries_its_facts_and_never_draws_the_summary_as_a_bubble(memory):
    body = ("assistant: Summary (written by Hex)\n- Sam Example joined late.\n"
            "speaker:ana-example: Is Sam Example the same person as Samuel Example?\n"
            "user: I think so.\n"
            "speaker:ana-example: Then let us write it down.\n")
    meeting = {"recorder": "hex", "app": "zoom", "speakers": ["Ana Example"], "attendees": ["Ana Example", "Bo Example"]}
    _episode(memory, "ep_2026-08-20_010", body, folder_kind="meetings", meeting=meeting, harness=None, origin="hex")
    cause = _merge_item(memory, "ep_2026-08-20_010").cause
    # The mention is in the recorder's summary first: no bubble window, a plain quote instead.
    assert cause.turns == [] and "Sam Example" in cause.excerpt
    body2 = body.replace("- Sam Example joined late.", "- It was a short call.")
    _episode(memory, "ep_2026-08-20_010", body2, folder_kind="meetings", meeting=meeting, harness=None, origin="hex")
    bank_index.invalidate()
    cause = inbox_service.load_inbox(memory)[0].cause
    assert cause.meeting is not None and cause.meeting.summary_turn == 1 and cause.meeting.app == "zoom"
    assert cause.meeting.summary_turn not in [t.index for t in cause.turns], "the summary is the header card, never a neighbour"
    assert [t.speaker for t in cause.turns if t.role == "speaker"] == ["Ana Example", "Ana Example"]


def test_a_chat_that_cannot_be_windowed_falls_back_to_the_quote_and_the_question_stays(memory, monkeypatch):
    _episode(memory, "ep_2026-08-20_011", EPISODE_BODY.replace("Bob Example", "Sam Example"))

    def boom(*a, **k):
        raise ValueError("an odd episode")

    monkeypatch.setattr(inbox_context.evidence_window, "chat", boom)
    cause = _merge_item(memory, "ep_2026-08-20_011").cause
    assert cause.turns == [] and "Sam Example" in cause.excerpt and cause.start is not None


def test_a_held_secret_is_never_in_the_quote_the_fallback_serves_either(memory, monkeypatch):
    body = "Sam Example wrote down the vault phrase hunter2 last week. We spoke about Sam Example after lunch."
    _episode(memory, "ep_2026-08-20_012", body, harness=None, origin="notes")
    secret = body.index("hunter2")
    from api.services import source_spans

    monkeypatch.setattr(source_spans, "held_ranges", lambda *a, **k: ((secret, secret + 7),))
    cause = _merge_item(memory, "ep_2026-08-20_012").cause
    assert "hunter2" not in cause.excerpt
