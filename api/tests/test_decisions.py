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


def test_the_now_line_counts_open_decisions_on_every_door():
    from api.services import handshake

    state = {"generated_at": "2026-12-01T10:00:00+00:00", "decisions_open": 2}
    local = handshake._now_block(state, "default")
    assert "2 decisions from agents wait on the person (`cicada_check_nudges(mode=\"decisions\")`): raise" in local
    remote = handshake._now_block(state, "default", remote=True, decisions_tool=False)
    assert "2 decisions from agents wait on the person: raise" in remote and "cicada_check_nudges" not in remote
    assert "decision" not in handshake._now_block({**state, "decisions_open": 0}, "default")


def test_ask_mode_leads_with_a_decision_whatever_the_topic(bank, monkeypatch):
    """Owner 2026-12-01, "agent lead first": any agent raises it, then the questions about the topic."""
    monkeypatch.setattr(mcp_tools.ToolContext, "sleep_running", lambda self: False)
    asker = _ctx(bank)
    item = str(mcp_tools.ask_decision(asker, "Merge the notch PR now?", ["Yes", "Wait"], "Yes")).split("`")[1]
    other = _ctx(bank, "ses-other")
    said = str(mcp_tools.check_nudges(other, "the weather in alpha-town", mode="ask"))
    assert said.startswith("A decision waits on the person") and f"`{item}`" in said and "Yes (option_key=a), recommended" in said
    assert "ask nothing" in said    # no question about the weather itself
    assert str(mcp_tools.resolve_inbox(other, item, None, None, False, None, skip=True)).startswith("Skipped")
    assert "A decision waits" not in str(mcp_tools.check_nudges(other, "the weather", mode="ask"))
    refusal = mcp_tools.check_nudges(other, "", mode="ask")
    assert "A decision waits" not in str(refusal)


def test_recall_leads_with_a_decision_once_per_conversation(bank, monkeypatch):
    """Ruling 86 (g): an app with no hook learns what waits on the person from recall, once per conversation."""
    monkeypatch.setattr(mcp_tools.ToolContext, "sleep_running", lambda self: False)
    mcp_tools._RECALL_DECISIONS.clear()
    item = str(mcp_tools.ask_decision(_ctx(bank), "Merge the notch PR now?", ["Yes", "Wait"], "Yes")).split("`")[1]
    other = _ctx(bank, "ses-other")
    lead = mcp_tools._recall_decision_lead(other, bank)
    assert lead and f"`{item}`" in lead and "Yes (option_key=a), recommended" in lead
    assert mcp_tools._recall_decision_lead(other, bank) is None                 # shown once to this conversation
    assert mcp_tools._recall_decision_lead(_ctx(bank, "ses-third"), bank) is not None
