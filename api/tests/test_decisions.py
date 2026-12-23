"""Open decisions (owner 2026-12-01, `decisions`): an agent asks, the person answers anywhere, nothing lasts for life."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, decisions, inbox_service, markdown_parser, mcp_tools

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
ASKER = {"author": "claude-code", "session_id": "ses-asker", "harness": "claude-code"}


@pytest.fixture
def bank(tmp_path):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "inbox"):
        (memory / sub).mkdir(parents=True)
    bank_index.invalidate()
    return memory


def _ask(bank, question="Which mail may Cicada read?", **kw):
    kw.setdefault("options", ["Sent and replied", "All mail"])
    kw.setdefault("recommend", "1")
    kw.setdefault("asked_by", ASKER)
    rel, created = decisions.ask(bank, question=question, now=kw.pop("now", NOW), **kw)
    return rel.rsplit("/", 1)[-1].removesuffix(".md"), created


def test_an_ask_is_one_inbox_question_with_its_options_recommendation_and_end(bank):
    item, created = _ask(bank, why="Least reach first.")
    assert created
    fm = markdown_parser.parse(bank / "inbox" / f"{item}.md").frontmatter
    assert fm["kind"] == "decision" and fm["recommended_key"] == "a"
    assert [o["label"] for o in fm["options"]] == ["Sent and replied", "All mail"]
    assert decisions.parse_time(fm["expires_at"]) == NOW + timedelta(hours=decisions.DEFAULT_HOURS)
    assert fm["asked_by"]["session_id"] == "ses-asker"


def test_the_same_question_from_the_same_conversation_is_not_asked_twice(bank):
    first, _ = _ask(bank)
    again, created = _ask(bank, question="which mail may cicada read")
    assert again == first and not created
    other, created = _ask(bank, asked_by={**ASKER, "session_id": "ses-other"})
    assert created and other != first


@pytest.mark.parametrize("kw, words", [
    ({"question": "Why?"}, "question"),
    ({"options": ["Only one"], "recommend": None}, "two options"),
    ({"recommend": "Something else"}, "recommend"),
])
def test_a_bad_ask_says_why(bank, kw, words):
    with pytest.raises(decisions.DecisionError, match=words):
        _ask(bank, **kw)


def test_an_expiry_is_capped_and_an_expired_decision_closes(bank):
    item, _ = _ask(bank, expires_in_hours=10_000)
    fm = markdown_parser.parse(bank / "inbox" / f"{item}.md").frontmatter
    assert decisions.parse_time(fm["expires_at"]) == NOW + timedelta(hours=decisions.MAX_HOURS)
    short, _ = _ask(bank, question="Ship the notch today?", expires_in_hours=2)
    later = NOW + timedelta(hours=3)
    assert [r["id"] for r in decisions.open_decisions(bank, later)] == [item]
    assert decisions.tend(bank, later) == {"expired": 1}
    assert not (bank / "inbox" / f"{short}.md").exists()
    rec = markdown_parser.parse(decisions.decided_dir(bank) / f"{short}.md").frontmatter
    assert rec["outcome"] == "expired"


def test_only_the_asking_conversation_closes_it(bank):
    item, _ = _ask(bank)
    with pytest.raises(decisions.DecisionError, match="another conversation"):
        decisions.close(bank, item, "went_ahead", session_id="ses-other")
    decisions.close(bank, item, "went_ahead", session_id="ses-asker", now=NOW)
    mine = decisions.for_asker(bank, session_id="ses-asker", now=NOW)
    assert [(r["id"], r["state"]) for r in mine] == [(item, "went_ahead")]


def test_numbers_are_never_reused_after_a_close(bank):
    item, _ = _ask(bank)
    decisions.close(bank, item, "withdrawn", session_id="ses-asker")
    assert inbox_service.next_inbox_num(bank / "inbox") == int(item.split("-")[1]) + 1


@pytest.fixture
def client(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_a_decision_sits_above_every_other_question(client, bank):
    markdown_parser.write_new(bank / "inbox" / "inbox-001.md",
                              {"kind": "clarification", "status": "pending", "title": "Who is Zed?",
                               "entity_id": "zed", "entity_name": "Zed", "created_date": "2026-12-01"}, "Who?\n")
    item, _ = _ask(bank, now=datetime.now(timezone.utc))
    served = client.get("/inbox").json()
    assert served[0]["id"] == item and served[0]["kind"] == "decision"
    assert served[0]["decision"]["state"] == "open"
    assert [o["recommended"] for o in served[0]["options"]] == [True, False]


def test_the_person_answers_in_the_app_and_it_becomes_memory(client, bank):
    item, _ = _ask(bank, now=datetime.now(timezone.utc))
    out = client.post(f"/inbox/{item}/resolve", json={"action": "resolve", "optionKey": "a",
                                                       "answer": "only what I sent"})
    assert out.status_code == 200, out.text
    rec = markdown_parser.parse(decisions.decided_dir(bank) / f"{item}.md").frontmatter
    assert rec["outcome"] == "answered" and rec["answer"]["via"] == "app"
    ep = markdown_parser.parse(bank / "episodes" / f"{rec['answer_episode']}.md")
    assert ep.frontmatter["evidence_kind"] == "user" and ep.frontmatter["processed"] is False
    assert "user: Sent and replied. only what I sent" in ep.body
    listed = client.get("/decisions").json()
    assert listed["open"] == [] and listed["closed"][0]["answer"]["label"] == "Sent and replied"


def test_an_agent_relays_the_answer_as_its_own_account(client, bank):
    item, _ = _ask(bank, now=datetime.now(timezone.utc))
    out = client.post(f"/inbox/{item}/resolve", json={"action": "resolve", "answer": "neither, wait a week",
                                                       "via": "agent", "relayedBy": "chatgpt",
                                                       "quote": "neither, wait a week"})
    assert out.status_code == 200, out.text
    rec = markdown_parser.parse(decisions.decided_dir(bank) / f"{item}.md").frontmatter
    assert rec["answer"]["via"] == "chatgpt" and rec["answer"]["words"] == "neither, wait a week"
    ep = markdown_parser.parse(bank / "episodes" / f"{rec['answer_episode']}.md")
    assert ep.frontmatter["evidence_kind"] == "assistant" and ep.frontmatter["relayed_by"] == "chatgpt"


def test_the_rest_door_asks_and_closes_by_ref(client, bank):
    made = client.post("/decisions", json={"question": "Expose Cicada on 443?", "options": ["Funnel", "No"],
                                           "recommend": "Funnel", "asker": "continuity", "ref": "coord:continuity:1"})
    assert made.status_code == 201, made.text
    item = made.json()["id"]
    assert client.get("/decisions").json()["open"][0]["askedBy"]["title"] == "continuity"
    assert client.post(f"/decisions/{item}/close", json={"outcome": "went_ahead", "ref": "nope"}).status_code == 422
    assert client.post(f"/decisions/{item}/close", json={"outcome": "went_ahead",
                                                         "ref": "coord:continuity:1"}).status_code == 200
    assert client.get("/decisions").json()["closed"][0]["state"] == "went_ahead"


def _ctx(bank, session="ses-asker"):
    return mcp_tools.ToolContext(memory_path=lambda: bank, session_id=session, harness="claude-code")


def test_the_mcp_tool_asks_lists_and_closes(bank, monkeypatch):
    monkeypatch.setattr(mcp_tools.ToolContext, "sleep_running", lambda self: False)
    ctx = _ctx(bank)
    said = str(mcp_tools.ask_decision(ctx, "Merge the notch PR now?", ["Yes", "Wait"], "Yes", "CI is green."))
    assert said.startswith("Asked: `inbox-")
    item = said.split("`")[1]
    other = _ctx(bank, "ses-other")
    listing = str(mcp_tools.check_nudges(other, None, mode="decisions"))
    assert "Merge the notch PR now?" in listing and "(recommended)" in listing
    assert item not in str(mcp_tools.check_nudges(other, None, mode="list")).split("decisions\")")[-1]
    refused = str(mcp_tools.ask_decision(other, close=item, outcome="went_ahead"))
    assert "another conversation" in refused
    assert "Closed" in str(mcp_tools.ask_decision(ctx, close=item, outcome="went_ahead"))
    assert "you went ahead" in str(mcp_tools.check_nudges(ctx, None, mode="decisions"))


def test_every_step_commits_its_own_files_in_a_git_bank(client, bank):
    import subprocess

    def git(*args):
        return subprocess.run(["git", "-C", str(bank), *args], capture_output=True, text=True, check=True).stdout

    git("init", "-q")
    git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "start")
    item = client.post("/decisions", json={"question": "Expose Cicada on 443?", "options": ["Funnel", "No"],
                                           "ref": "r1"}).json()["id"]
    assert git("status", "--porcelain") == ""
    assert client.post(f"/inbox/{item}/resolve", json={"action": "resolve", "optionKey": "b"}).status_code == 200
    assert git("status", "--porcelain") == ""
    log = git("log", "--format=%s%n%b")
    assert "Inbox resolution (decision)" in log and "Cicada-Author: user" in log and "Decision asked" in log
    late = client.post("/decisions", json={"question": "Ship today?", "expiresInHours": 1, "ref": "r2"}).json()["id"]
    assert decisions.tend(bank, datetime.now(timezone.utc) + timedelta(hours=2)) == {"expired": 1}
    assert git("status", "--porcelain") == "" and not (bank / "inbox" / f"{late}.md").exists()


def test_a_recommendation_with_no_list_is_the_one_option(bank):
    item, _ = _ask(bank, options=[], recommend="Tailscale Funnel on 443")
    fm = markdown_parser.parse(bank / "inbox" / f"{item}.md").frontmatter
    assert fm["options"] == [{"key": "a", "label": "Tailscale Funnel on 443"}] and fm["recommended_key"] == "a"


def test_the_now_line_says_decisions_wait_and_never_how_many():
    from api.services import handshake

    state = {"generated_at": "2026-12-01T10:00:00+00:00", "decisions_open": 2}
    local = handshake._now_block(state, "default")
    assert "- Decisions agents left for the person wait in the app (`cicada_check_nudges(mode=\"decisions\")`). " \
           "Never bring one up unless they ask or are talking about it." in local
    remote = handshake._now_block(state, "default", remote=True, decisions_tool=False)
    assert "- Decisions agents left for the person wait in the app. Never" in remote
    assert "cicada_check_nudges" not in remote
    for text in (local, remote):     # ruling 112: no door asks an agent to raise one whatever the topic
        assert "raise" not in text and "soonest" not in text
    # Ruling 120: a total is never in the note, neither the decisions' nor the questions'.
    assert local == handshake._now_block({**state, "decisions_open": 41, "inbox": {"pending": 455}}, "default")
    assert "decision" not in handshake._now_block({**state, "decisions_open": 0}, "default").lower()


def test_ask_mode_leads_with_a_decision_only_on_its_own_topic(bank, monkeypatch):
    """Ruling 112 (owner 2026-12-11): a chat about something else never ends in an agent's upkeep question; a chat about
    the decision's subject still hears it, from any agent."""
    monkeypatch.setattr(mcp_tools.ToolContext, "sleep_running", lambda self: False)
    asker = _ctx(bank)
    item = str(mcp_tools.ask_decision(asker, "Merge the notch PR now?", ["Yes", "Wait"], "Yes")).split("`")[1]
    other = _ctx(bank, "ses-other")
    off = str(mcp_tools.check_nudges(other, "my lease ends in March and I feel lost", mode="ask"))
    assert item not in off and off.startswith("No open question")
    said = str(mcp_tools.check_nudges(other, "should we merge the notch PR today", mode="ask"))
    assert said.startswith("A decision about this waits on the person") and f"`{item}`" in said
    assert "Yes (option_key=a), recommended" in said and "Ask nothing" in said    # no question of Sleep's on it
    assert str(mcp_tools.resolve_inbox(other, item, None, None, False, None, skip=True)).startswith("Skipped")
    assert item not in str(mcp_tools.check_nudges(other, "should we merge the notch PR today", mode="ask"))
    refusal = mcp_tools.check_nudges(other, "", mode="ask")
    assert item not in str(refusal)
    assert f"`{item}`" in str(mcp_tools.check_nudges(_ctx(bank, "ses-asks"), None, mode="decisions"))   # when they ask


TOPIC = "merging the notch PR"


def test_a_decision_is_on_topic_by_meaning_or_by_its_own_words():
    from api.services import inbox_ask_gate, question_meaning

    q = "Sleep reads about 100 saved posts a night. Keep Cicada at that pace?"
    on = inbox_ask_gate.decision_relevant
    assert on(q, "how fast does Sleep get through my saved posts?")
    assert not on(q, "Use Cicada to read what you know about my lease")      # naming the memory is no topic
    assert not on(q, "") and not on("", "anything at all")
    # A long message about something else holds two of its words by chance (2026-12-11); a long one about it holds more.
    long = ("My lease ends in spring and the landlord answered today. I saved the contract, then walked home at night, "
            "cooked dinner, called my sister about her wedding, packed a suitcase, fixed the bike, watered the plants, "
            "paid the electricity bill and read two chapters of a novel before bed. ")
    q2 = "Sleep reads saved posts each night. Slow the pace, pause videos, or raise the budget?"
    assert not on(q2, long)
    assert on(q2, "Is Sleep going too fast through my saved posts and videos at night? I would rather keep the budget.")
    # The search model's answer wins over the words, both ways.
    assert not on(q, "how fast does Sleep get through my saved posts?", margin=question_meaning.MARGIN - 0.01)
    assert on(q, "that backlog of things I kept", margin=question_meaning.MARGIN)


def test_recall_leads_with_a_decision_once_per_conversation(bank, monkeypatch):
    """Ruling 86 (g): an app with no hook learns what waits on the person from recall, once per conversation, and only
    from a recall about it (ruling 112)."""
    monkeypatch.setattr(mcp_tools.ToolContext, "sleep_running", lambda self: False)
    mcp_tools._RECALL_DECISIONS.clear()
    item = str(mcp_tools.ask_decision(_ctx(bank), "Merge the notch PR now?", ["Yes", "Wait"], "Yes")).split("`")[1]
    other = _ctx(bank, "ses-other")
    assert mcp_tools._recall_decision_lead(other, bank, "the lease renewal") is None
    lead = mcp_tools._recall_decision_lead(other, bank, TOPIC)
    assert lead and f"`{item}`" in lead and "Yes (option_key=a), recommended" in lead
    assert mcp_tools._recall_decision_lead(other, bank, TOPIC) is None           # shown once to this conversation
    assert mcp_tools._recall_decision_lead(_ctx(bank, "ses-third"), bank, TOPIC) is not None
