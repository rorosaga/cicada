"""G149 — the recall hook's engine: which pages a prompt NAMES (R-H2), what a
note says about them (R-H5), the session window (R-H7) and the on-device-only
re-rank (R-H4). Synthetic bank only (alpha-project, bob-example, example.com);
no real bank, no ~/.cicada, no model, no network."""
from __future__ import annotations

import time

import numpy as np
import pytest

from api.services import (
    bank_index, hook_recall, markdown_parser, mcp_tools, providers, recall_text, search_index,
)


def _claim(cid: str, text: str, *, subject: str, since: str | None = None, until: str | None = None) -> str:
    row = f"- id: {cid}\n  text: \"{text}\"\n  subject: {subject}\n  predicate: note\n  object: x\n"
    if since:
        row += f"  valid_from: '{since}'\n"
    if until:
        row += f"  valid_to: '{until}'\n"
    return row


def _page(memory, eid, name, etype, *, aliases=(), summary="", claims=(), status="active", confidence=0.7,
          extra_body=""):
    body = (f"## Summary\n{summary}\n\n" if summary else "") + extra_body
    if claims:
        body += "```claims\n" + "".join(claims) + "```\n"
    markdown_parser.write(memory / "entities" / f"{eid}.md",
                          {"name": name, "type": etype, "status": status, "confidence": confidence,
                           "aliases": list(aliases), "tags": []}, body)


def _index(memory):
    bank_index.invalidate()
    search_index.reset()
    search_index.rebuild(memory)


@pytest.fixture(autouse=True)
def _clean():
    hook_recall.reset()
    yield
    hook_recall.reset()
    search_index.reset()
    bank_index.invalidate()


@pytest.fixture
def bank(tmp_path):
    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (memory / sub).mkdir(parents=True)
    _page(memory, "alpha-project", "Alpha Project", "project", aliases=["Alpha"], confidence=0.9,
          summary="Rebuilding the onboarding flow for the beta.",
          claims=[_claim("c1", "The beta ships on October 1.", subject="alpha-project", since="2026-09-01"),
                  _claim("c2", "Bob Example reviews the designs.", subject="alpha-project", since="2026-08-20"),
                  _claim("c3", "The beta ships in September.", subject="alpha-project", since="2026-07-01",
                         until="2026-09-01"),
                  _claim("c4", "The team uses a shared board.", subject="alpha-project", since="2026-06-01")])
    _page(memory, "bob-example", "Bob Example", "person", aliases=["Bob"], summary="Designer on the alpha project.",
          claims=[_claim("c5", "Works at Example Corp.", subject="bob-example", since="2026-05-01")])
    _page(memory, "example-corp", "Example Corp", "company", summary="A design studio.")
    _page(memory, "memory-concept", "Memory", "concept", summary="How recall works.")
    _page(memory, "temporal-decay", "Temporal Decay", "concept", summary="Silence is a signal.")
    _page(memory, "python-tool", "Python", "tool", summary="Prefers uv over pip.")
    _page(memory, "zurich", "Zürich", "location", summary="Where the studio is.")
    _page(memory, "old-project", "Old Project", "project", status="archived", summary="Wound down.")
    _page(memory, "pat-owner", "Pat Owner", "person", aliases=["Pat"], summary="The person this memory is for.")
    _page(memory, "gamma-thing", "Gamma Thing", "concept")                      # nothing to say
    _page(memory, "cicada-api", "Cicada Api", "directory", summary="A checkout.")
    _page(memory, "delta-zero", "Delta Zero", "concept", summary="Mentions alpha in its body only.")
    markdown_parser.write(memory / "_state.md", {"type": "state", "owner_id": "pat-owner"}, "")
    markdown_parser.write(memory / "inbox" / "inbox-001.md",
                          {"kind": "conflict", "status": "pending", "entity_id": "alpha-project",
                           "entity_name": "Alpha Project", "question": "Is the beta still on October 1?",
                           "priority": 0.5}, "ctx")
    markdown_parser.write(memory / "inbox" / "inbox-002.md",
                          {"kind": "conflict", "status": "pending", "entity_id": "bob-example",
                           "entity_name": "Bob Example", "question": "Which studio?",
                           "remind_after": "2099-01-01"}, "ctx")
    markdown_parser.write(memory / "inbox" / "inbox-003.md",
                          {"kind": "normalization", "status": "pending", "entity_id": "alpha-project",
                           "entity_name": "Alpha Project", "question": "Fold a predicate?"}, "ctx")
    _index(memory)
    return memory


# R-H2's table: the floor, decided on these and recorded as the ruling.
CASES = [
    ("How is the Alpha Project going?", ["alpha-project"]),
    ("can you ask bob about the designs", ["bob-example"]),
    ("Draft an email to Bob Example and cc the alpha team", ["bob-example", "alpha-project"]),
    ("What did we decide about temporal decay?", ["temporal-decay"]),
    ("Is Example Corp still a client?", ["example-corp"]),
    ("write a python script to rename files", ["python-tool"]),
    ("ALPHA PROJECT status?", ["alpha-project"]),
    ("book a desk at the zurich office", ["zurich"]),
    ("fix the failing test in the parser", []),
    ("there's a memory leak in the app", []),            # a one-word concept name is never a mention
    ("let's decay the learning rate", []),               # half of a two-word name is not the name
    ("the example in the docs is wrong", []),            # "example" alone names neither Example page
    ("what happened to the old project", []),            # archived
    ("Pat, remember to push", []),                       # the owner is the primer's, not a note's
    ("open cicada api in the editor", []),               # a directory never
    ("tell me about gamma thing", []),                   # a page with nothing to say
    ("thanks!", []),
    ("ok", []),
]


@pytest.mark.parametrize("prompt,expected", CASES, ids=[c[0][:32] for c in CASES])
def test_the_floor_injects_only_what_the_message_names(bank, prompt, expected):
    result = hook_recall.prompt_context(bank, prompt)
    assert list(result.injected) == expected, result.reason
    assert (result.text is None) == (not expected)


def test_a_prompt_the_harness_wrote_gets_no_note(bank):
    """Claude Code runs the prompt hook when a background task reports back; the report's words are not a message."""
    report = ("[SYSTEM NOTIFICATION - NOT USER INPUT]\nThis is an automated background-task event.\n\n"
              "<task-notification>\n<task-id>a1</task-id>\n<result>The alpha project status is green.</result>\n"
              "</task-notification>")
    for prompt in (report, report.split("\n\n", 1)[1], '<task-notification kind="x">alpha project</task-notification>'):
        result = hook_recall.prompt_context(bank, prompt)
        assert result.text is None and not result.injected and result.reason == "not_typed"
    assert not hook_recall.typed(report) and "not_typed" in hook_recall.REASONS
    # Typed words that only mention the tag far into a paste are still a message.
    typed = "alpha project status? " + "x" * hook_recall.NOT_TYPED_HEAD_CHARS + " <task-notification>"
    assert hook_recall.typed(typed) and list(hook_recall.prompt_context(bank, typed).injected) == ["alpha-project"]


def test_a_miss_says_why_in_an_enum(bank):
    assert hook_recall.prompt_context(bank, "ok").reason == "no_terms"
    assert hook_recall.prompt_context(bank, "fix the failing test").reason == "no_match"
    assert hook_recall.prompt_context(bank, "alpha project?").reason == "injected"
    assert set(hook_recall.REASONS) >= {"injected", "primer", "no_terms", "no_match", "recently_shown",
                                        "index_not_ready", "no_bank", "timeout", "error"}


def test_the_note_says_what_the_page_holds_and_nothing_stale(bank):
    result = hook_recall.prompt_context(bank, "How is the Alpha Project going?")
    text = result.text
    assert text.startswith(recall_text.RECALL_HEADER) and text.endswith(recall_text.RECALL_FOOTER)
    assert "- Alpha Project (project, `alpha-project`): Rebuilding the onboarding flow for the beta." in text
    assert "  · The beta ships on October 1. (since 2026-09-01)" in text
    assert "  · Bob Example reviews the designs. (since 2026-08-20)" in text
    assert "September" not in text, "a closed claim is history, not recall"
    assert "shared board" not in text, "at most two current claims, newest first"
    assert "inbox-" not in text and result.inbox_id is None, (
        "naming the page is not enough: the message is not about the beta date (owner, 2026-10-14)")
    assert result.tokens <= hook_recall.MAX_TOKENS


def test_an_open_question_rides_the_note_only_when_the_message_is_about_it(bank):
    """The ask gate (owner, 2026-10-14): the question comes up when the message is about its own subject — here
    the beta's date — and as a statement the agent can act on naturally, never a banner to append."""
    result = hook_recall.prompt_context(bank, "Is the Alpha Project beta still shipping in October?")
    text = result.text
    assert "`inbox-001`" in text and "Is the beta still on October 1?" in text
    assert "inbox-003" not in text, "normalization items are app-only (check_nudges' filter)"
    assert "not asked" in text and "cicada_resolve_inbox(id, option_key or answer, quote)" in text
    assert 'cicada_check_nudges(mode="list", entity_ids=["alpha-project"])' in text
    assert result.inbox_id == "inbox-001" and result.tokens <= hook_recall.MAX_TOKENS


def test_the_next_note_carries_the_question_as_a_person_would_ask_it(bank):
    """Ruling 86 (b): the first note carries the plain line and builds the card off the request path; once it is
    built, the note hands the question as a person would ask it, when it came up, and how to record the answer."""
    from api.services import nudge_card

    prompt = "Is the Alpha Project beta still shipping in October?"
    first = hook_recall.prompt_context(bank, prompt)
    assert first.inbox_id == "inbox-001"
    nudge_card._WORKER.submit(lambda: None).result(timeout=30)        # the one worker has finished the card
    card = nudge_card.cached_note(bank, "inbox-001")
    assert card is not None and "Ask it like:" in card
    again = hook_recall.prompt_context(bank, prompt)
    assert "Ask it like:" in again.text and "`inbox-001`" in again.text and "don't ask" in again.text
    assert again.tokens <= hook_recall.MAX_TOKENS



def test_near_the_deadline_the_note_goes_out_without_its_question(bank):
    """The question's pointer is looked for only with :data:`hook_recall.QUESTION_RESERVE_S` left: by meaning it scores
    every inbox item, and the pages' note is what the budget is for."""
    prompt = "Is the Alpha Project beta still shipping in October?"
    late = hook_recall.prompt_context(bank, prompt, deadline=hook_recall.QUESTION_RESERVE_S - 0.01, clock=lambda: 0.0)
    assert "alpha-project" in late.injected and late.inbox_id is None and "inbox-001" not in late.text
    on_time = hook_recall.prompt_context(bank, prompt, deadline=10.0, clock=lambda: 0.0)
    assert on_time.inbox_id == "inbox-001"


def test_the_unread_leg_gives_up_at_its_time(monkeypatch, tmp_path):
    """Past ``until`` the leg answers nothing at once, before a word query or a parse: a long message asked one query
    per word and a parse per conversation, ~330 ms on the owner-sized bank."""
    from api.services import ask_sources, search_index

    asked: list = []
    monkeypatch.setattr(search_index, "ensure_fresh", lambda *a, **k: asked.append("fresh") or "ready")
    assert ask_sources.rare_word_turns(tmp_path, "alpha beta gamma delta", 3, until=1.0, clock=lambda: 5.0) == []
    assert asked == []

def test_a_deferred_question_is_never_pointed_at(bank):
    result = hook_recall.prompt_context(bank, "can you ask bob about it")
    assert result.injected == ("bob-example",) and "inbox-002" not in result.text and result.inbox_id is None


def test_the_body_never_names_a_page(bank):
    with search_index.Reader(bank) as reader:
        docs = reader.docs([d for d, _ in reader.name_candidates(["alpha"], 40)])
    assert "delta-zero" not in {d.ref for d in docs.values()}, "R-H3: title and aliases only"


def test_the_note_reads_its_rows_in_one_step_and_in_the_same_order(bank):
    """2026-12-22: each row stepped to gives the interpreter up, so beside one busy thread the name lookup took ~1 s."""
    import json

    class Counting:
        def __init__(self, conn):
            self.conn, self.rows, self.sql = conn, 0, []

        def execute(self, sql, params=()):
            self.sql.append((sql, params))
            got = self.conn.execute(sql, params).fetchall()
            self.rows += len(got)

            class Cursor(list):
                fetchone = lambda s: s[0] if s else None  # noqa: E731
                fetchall = lambda s: list(s)  # noqa: E731
            return Cursor(got)

        def close(self):
            self.conn.close()

    with search_index.Reader(bank) as reader:
        reader.conn = counting = Counting(reader.conn)
        found = reader.name_candidates(["alpha", "bob", "example", "python", "corp"], 40)
        assert len(found) >= 4 and counting.rows == 1
        docs = reader.docs([d for d, _ in found])
        assert set(docs) == {d for d, _ in found} and counting.rows == 2
        assert docs[found[0][0]].meta["name"] and docs[found[0][0]].stamp is not None
        inbox = reader.inbox_docs()
        assert counting.rows == 3
        one_by_one = [(int(i), k, r, json.loads(m)) for i, k, r, m in counting.conn.execute(
            "SELECT id, kind, ref, meta FROM docs WHERE kind = 'inbox' ORDER BY id")]
        assert [(d.id, d.kind, d.ref, d.meta) for d in inbox] == one_by_one
    assert [s for _d, s in found] == sorted(s for _d, s in found), "best first, as SQLite ranked them"


ENGLISH = [
    "Fix the failing test in the parser", "Summarize this error log for me", "Write a function that parses dates",
    "What does this stack trace mean", "Rename the variables to be clearer", "Make the button bigger on mobile",
    "Explain how async iterators work", "Why is the build slow today", "Draft a polite reply to this email",
    "Convert this list into a table", "Add type hints to this module", "Review the diff before I merge",
]


def named_prompts(memory, n=60, *, total=2000):
    """``(page id, a prompt naming it)`` over the synthetic bank ``test_search_latency.write_bank`` builds."""
    out = []
    for i in range(0, total, total // n):
        if i % 5 == 4:          # media pages are not in the entity table
            continue
        page = markdown_parser.parse(memory / "entities" / f"e-{i}.md")
        out.append((f"e-{i}", f"Where does {page.frontmatter['name']} stand after last week?"))
    return out


def test_a_named_page_is_injected_every_note_fits_and_english_injects_nothing(tmp_path):
    """The behaviour `test_hook_recall_latency.py` times at 2,000 pages, on 300 from the same generator (#353 note:
    a `bench` file is never the default run, so what it asserts beside a clock must also be asserted here)."""
    import random

    from test_search_latency import write_bank

    memory = tmp_path / "memory"
    write_bank(memory, random.Random(7), entities=300, episodes=0)
    _index(memory)
    for page_id, prompt in named_prompts(memory, 30, total=300):
        result = hook_recall.prompt_context(memory, prompt)
        assert page_id in result.injected, prompt
        assert result.tokens <= hook_recall.MAX_TOKENS
    for prompt in ENGLISH:
        assert hook_recall.prompt_context(memory, prompt).injected == (), prompt


def test_the_note_never_exceeds_its_budget(tmp_path):
    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (memory / sub).mkdir(parents=True)
    long = "word " * 400
    for n in range(3):
        _page(memory, f"huge-{n}", f"Huge {n} " + "x" * 190, "project", aliases=[f"Hugealias{n}"], summary=long,
              claims=[_claim(f"h{n}{k}", long[:390], subject=f"huge-{n}", since=f"2026-09-0{k + 1}")
                      for k in range(3)])
    _index(memory)
    result = hook_recall.prompt_context(memory, "hugealias0 hugealias1 hugealias2")
    assert result.text and result.tokens <= hook_recall.MAX_TOKENS
    assert result.injected and result.injected[0] in {"huge-0", "huge-1", "huge-2"}
    for page_id in result.injected:
        assert f"`{page_id}`" in result.text, "the ledger and the window record only what was shown"


def test_recently_shown_pages_step_aside_for_two_firings(bank):
    session = "s-1"

    def fire(prompt):
        result = hook_recall.prompt_context(bank, prompt, recent=hook_recall.RECENT.recent(session))
        hook_recall.RECENT.remember(session, result.injected)
        return result

    assert fire("Alpha Project?").injected == ("alpha-project",)                    # t1
    assert fire("and the alpha project budget?").reason == "recently_shown"          # t2: t1 is in the window
    assert fire("alpha project again").reason == "recently_shown", "t3: the window [t1, t2] still holds t1"
    assert fire("alpha project, once more").injected == ("alpha-project",), "t4: the window is [t2, t3]"
    assert fire("fix the failing test").reason == "no_match"                        # a miss ages the window too
    hook_recall.RECENT.reset(session)
    assert fire("alpha project").injected == ("alpha-project",), "SessionStart resets the window"


def test_the_window_is_bounded():
    window = hook_recall.RecentPages(turns=2, sessions=3)
    for n in range(5):
        window.remember(f"s{n}", ["alpha-project"])
    assert window.recent("s0") == frozenset() and window.recent("s4") == {"alpha-project"}


def test_a_long_prompt_reads_its_head_and_its_tail(bank):
    pasted = "lorem ipsum dolor " * 1500
    assert hook_recall.prompt_context(bank, pasted + " so how is the alpha project?").injected == ("alpha-project",)
    middle = "lorem " * 1200 + "alpha project " + "ipsum " * 3000
    assert hook_recall.prompt_context(bank, middle).injected == ()
    window = hook_recall.prompt_window("a" * 20_000)
    assert len(window) == hook_recall.HEAD_CHARS + 1 + hook_recall.TAIL_CHARS


def test_no_usable_index_injects_nothing(bank, monkeypatch):
    monkeypatch.setattr(search_index, "ensure_fresh", lambda *a, **k: "building")
    assert hook_recall.prompt_context(bank, "alpha project").reason == "index_not_ready"


def test_the_session_primer_fits_both_harness_caps(bank):
    for harness in ("claude-code", "codex"):
        result = hook_recall.session_primer(bank, harness)
        assert result.reason == "primer" and result.injected == ()
        assert result.text.startswith(recall_text.PRIMER_HEADER)
        assert ("# Cicada: personal memory for this person" in result.text) == (harness == "codex")
        assert len(result.text) <= 9_500, "Claude Code caps a hook string at 10,000 chars; Codex at 2,500 tokens"
    assert recall_text.is_injection(hook_recall.session_primer(bank, "codex").text)


def test_nudge_visible_is_check_nudges_filter():
    today = "2026-09-24"
    base = {"kind": "conflict", "entity_id": "alpha-project"}
    assert mcp_tools.nudge_visible(base, wanted={"alpha-project"}, today=today)
    assert not mcp_tools.nudge_visible({**base, "kind": "normalization"}, wanted=set(), today=today)
    assert not mcp_tools.nudge_visible(base, wanted={"bob-example"}, today=today)
    assert not mcp_tools.nudge_visible({**base, "remind_after": "2099-01-01"}, wanted=set(), today=today)
    assert not mcp_tools.nudge_visible(base, wanted=set(), today=today, skipped={"inbox-9"}, stem="inbox-9")
    assert mcp_tools.nudge_visible(base, wanted=set(), today=today), "no ids = no entity filter (check_nudges)"


# --- R-H4: the stored vectors re-order named pages, only on-device and already loaded ---

MODEL = "test/on-device-model"


def _one_hot(texts, *, is_query=False):
    rows = np.zeros((len(texts), 8), dtype=np.float32)
    for i, text in enumerate(texts):
        rows[i, 0] = 0.01
        for k in range(1, 6):
            if f"k{k}" in text.lower().split():
                rows[i, k] = 1.0
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


@pytest.fixture
def five(tmp_path, monkeypatch):
    from api.services import page_use
    from api.services.vector_index import SqliteVecIndexer

    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (memory / sub).mkdir(parents=True)
    words = ["One", "Two", "Three", "Four", "Five"]
    for n, word in enumerate(words, 1):
        # Named "Item …" so "alpha" is each page's alias, not a word several page names share (a common noun, 2026-10-27).
        _page(memory, f"alpha-{word.lower()}", f"Item {word}", "project", aliases=["Alpha"],
              summary=f"Marker k{n} lives here.")
    # The word order: what has come up lately, the one first, never its confidence.
    monkeypatch.setattr(page_use, "lately_cached",
                        lambda _m: {f"alpha-{word.lower()}": 1.0 - n / 10 for n, word in enumerate(words, 1)})
    _page(memory, "zeta-page", "Zeta Page", "project", summary="Marker k5 k5 k5.")   # the vectors' favourite
    _index(memory)
    SqliteVecIndexer(memory, embed_fn=_one_hot, model_name=MODEL).index_entities()
    return memory


def test_the_vectors_reorder_pages_the_message_named_when_the_model_is_warm(five, monkeypatch):
    calls = []

    def embed(texts, *, is_query=False):
        calls.append(is_query)
        return _one_hot(texts, is_query=is_query)

    monkeypatch.setitem(providers._EMBED_CACHE, MODEL, (embed, MODEL))
    result = hook_recall.prompt_context(five, "what about alpha k5", deadline=10**9, clock=lambda: 0.0)
    assert result.injected[0] == "alpha-five" and len(result.injected) == 3
    assert "zeta-page" not in result.injected, "R-H4: the vectors never add a page the message did not name"
    assert calls == [True]


def test_a_cold_or_hosted_model_is_never_loaded_or_called(five, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the hook must never build or call an embedder here")

    monkeypatch.setattr(providers, "cached_embed_fn_for_model", boom)
    monkeypatch.setattr(providers, "resolve_embed_fn_for_model", boom)
    lexical = ("alpha-one", "alpha-two", "alpha-three")
    assert hook_recall.prompt_context(five, "alpha k5", deadline=10**9, clock=lambda: 0.0).injected == lexical
    hook_recall.reset()
    monkeypatch.setattr(hook_recall, "_recorded_model", lambda _m: "text-embedding-3-small")
    monkeypatch.setitem(providers._EMBED_CACHE, "text-embedding-3-small", (boom, "text-embedding-3-small"))
    assert hook_recall.prompt_context(five, "alpha k5", deadline=10**9, clock=lambda: 0.0).injected == lexical
    assert providers.warm_local_embed_fn("openrouter/google/gemini-embedding") is None
    assert providers.warm_local_embed_fn(None) is None and providers.warm_local_embed_fn("unknown") is None


def test_no_time_left_means_no_rerank(five, monkeypatch):
    monkeypatch.setitem(providers._EMBED_CACHE, MODEL, (_one_hot, MODEL))
    result = hook_recall.prompt_context(five, "alpha k5", deadline=0.1, clock=lambda: 0.0)
    assert result.injected == ("alpha-one", "alpha-two", "alpha-three")


def _crowded(tmp_path, n, etype="concept", status="active"):
    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (memory / sub).mkdir(parents=True)
    for i in range(n):
        _page(memory, f"word{i:02d}", f"Word{i:02d}", etype, status=status, summary="A one-word page.")
    _page(memory, "bob-example", "Bob Example", "person", aliases=["Bobby"], summary="Designer on the alpha project.")
    _index(memory)
    return memory, " ".join(f"word{i:02d}" for i in range(n))


def test_one_word_pages_never_crowd_out_the_page_the_message_names(tmp_path):
    """Final review: 45 one-word concepts matched the prompt and won on bm25,
    so the 40-row cut dropped the person the message also named."""
    memory, words = _crowded(tmp_path, 45)
    result = hook_recall.prompt_context(memory, f"Ask Bobby about {words}")
    assert result.reason == "injected" and result.injected == ("bob-example",)


def test_pages_that_can_never_be_named_are_cut_before_the_limit(tmp_path):
    memory, words = _crowded(tmp_path, 45, etype="project", status="archived")
    with search_index.Reader(memory) as reader:
        rows = reader.name_candidates(["bobby", *words.split()], 5, statuses=hook_recall.LIVE_STATUSES,
                                      skip_types=hook_recall.SKIP_TYPES)
        refs = {d.ref for d in reader.docs([d for d, _ in rows]).values()}
    assert refs == {"bob-example"}, "archived pages filtered in SQL, before the LIMIT"
    assert hook_recall.prompt_context(memory, f"Ask Bobby about {words}").injected == ("bob-example",)


def test_a_question_rides_a_sessions_notes_once_and_three_at_most():
    """Ruling 86 (f): never nag. A question carried by a note stays out of that session's notes for a while, and a
    session gets at most three."""
    asked = hook_recall.AskedQuestions()
    assert asked.state("s1", now=0.0) == (frozenset(), True)
    asked.remember("s1", "inbox-001", now=0.0)
    assert asked.state("s1", now=10.0) == (frozenset({"inbox-001"}), True)
    assert asked.state("s2", now=10.0) == (frozenset(), True)                     # another session is not this one
    asked.remember("s1", "inbox-002", now=20.0)
    asked.remember("s1", "inbox-003", now=30.0)
    assert asked.state("s1", now=40.0)[1] is False                                 # its share is used
    assert asked.state("s1", now=hook_recall.ASKED_TTL_S + 40.0) == (frozenset(), True)
    asked.remember(None, "inbox-009")
    assert asked.state(None) == (frozenset(), True)


def test_a_named_page_is_parsed_once_until_it_changes(bank, monkeypatch):
    """The pages a message names come back message after message; a big page's parse took ~140 ms of the note."""
    from api.services import markdown_parser

    parses: list = []
    real = markdown_parser.parse
    monkeypatch.setattr(markdown_parser, "parse", lambda p, *a, **k: parses.append(p) or real(p, *a, **k))
    first = hook_recall._live_claim_rows(bank, "alpha-project")
    assert hook_recall._live_claim_rows(bank, "alpha-project") == first and len(parses) == 1
    page = bank / "entities" / "alpha-project.md"
    page.write_text(page.read_text() + "\n")
    hook_recall._live_claim_rows(bank, "alpha-project")
    assert len(parses) == 2, "a changed page is read again"


def test_an_unread_conversation_is_parsed_once_until_it_changes(tmp_path, monkeypatch):
    """A transcript's frontmatter is most of a parse (2-20 ms, up to 12 per message); one waiting for Sleep rarely
    changes, so the long-lived recall process parses it once."""
    from api.services import ask_sources, evidence

    (tmp_path / "episodes").mkdir()
    ep = tmp_path / "episodes" / "ep_2026-12-01_001.md"
    ep.write_text("---\nid: ep_2026-12-01_001\n---\nuser: the gamma launch slipped a week\n\nassistant: noted\n")
    reads: list = []
    real = evidence.source_document
    monkeypatch.setattr(evidence, "source_document", lambda *a, **k: reads.append(a) or real(*a, **k))
    first = ask_sources._unread_doc(tmp_path, "ep_2026-12-01_001")
    assert first is not None and [first[1][t.content_start:t.end] for t in first[2]] == ["the gamma launch slipped a week"]
    assert ask_sources._unread_doc(tmp_path, "ep_2026-12-01_001") is first and len(reads) == 1
    ep.write_text(ep.read_text() + "\nuser: and the delta one too\n")
    assert len(ask_sources._unread_doc(tmp_path, "ep_2026-12-01_001")[2]) == 2 and len(reads) == 2


def test_the_note_aims_before_the_route_stops_waiting(monkeypatch, tmp_path):
    """A note done at 301 ms is a timeout: its deadline is the route's wait less the hand-back from its thread."""
    import asyncio

    from api.routers import capture

    seen: dict = {}

    def respond(root, **kw):
        seen["left"] = kw["deadline"] - time.monotonic()
        return hook_recall.Injection.none("no_match"), None

    monkeypatch.setattr(hook_recall, "respond", respond)
    req = capture.HookContextRequest(event="user_prompt_submit", harness="claude-code", session_id="s1", prompt="hi")
    asyncio.run(capture.hook_context_answer(req, tmp_path))
    # The upper bound carries a float epsilon: on Windows time.monotonic() ticks every ~15 ms, so no time may have
    # passed between the deadline and this read, and the sum's rounding then lands a few 1e-13 s above the aim.
    # A real regression (aiming at the whole budget, no hand-back) is 15 ms over, far past 1 ms.
    assert hook_recall.PROMPT_BUDGET_S - hook_recall.HANDOFF_S - 0.05 < seen["left"] <= (
        hook_recall.PROMPT_BUDGET_S - hook_recall.HANDOFF_S + 0.001)
