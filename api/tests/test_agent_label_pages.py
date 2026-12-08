# api/tests/test_agent_label_pages.py
"""G264: an agent's own label (a session's name, a worker's window, a team role) is never a page.

Synthetic fixtures only: placeholder labels (``alpha_worker``, ``beta-task``), projects (``alpha-project``) and people
(``bob-example``). No real transcript or bank is read.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from api.services import agent_labels, entity_extractor
from api.services import transcript_capture as tc
from api.services import transcript_extract as tx

SID = "11111111-2222-4333-8444-555555555555"


def _line(typ: str, content, **extra) -> str:
    obj = {"type": typ, "uuid": f"u-{len(json.dumps(content))}", "parentUuid": None,
           "timestamp": "2026-09-03T10:00:00.000Z", "sessionId": SID, "cwd": "/home/example/alpha-project",
           "message": {"role": typ, "content": content}}
    obj.update(extra)
    return json.dumps(obj)


def _title(name: str) -> str:
    return json.dumps({"type": "custom-title", "customTitle": name, "sessionId": SID})


# --- capture: the session's own name ------------------------------------------------------------------------------


def test_capture_keeps_the_name_a_session_was_given_and_the_last_rename_wins():
    lines = [_title("first_name"), _line("user", "hello"), _line("assistant", [{"type": "text", "text": "hi"}]),
             _title("alpha_worker")]
    conv = tx.extract_claude_code(lines)
    assert conv.session_name == "alpha_worker"
    assert len(conv.turns) == 2, "a title record is never a turn"
    meta = tc.capture_meta(conv, "user: hello\n\nassistant: hi")
    assert meta["session_name"] == "alpha_worker"
    assert "session_name" in tc.META_KEYS, "a later capture updates it with the other metadata"


def test_a_session_with_no_name_records_none():
    conv = tx.extract_claude_code([_line("user", "hello")])
    assert conv.session_name is None
    assert "session_name" not in tc.capture_meta(conv, "user: hello")


# --- what counts as a label ---------------------------------------------------------------------------------------


def test_labels_come_from_an_agent_tools_syntax():
    text = "\n".join([
        "You are worker alpha_worker of the example team. Read your brief at ~/team/briefs/alpha_worker-0215.md.",
        "rex window new beta-task -s example-ops -c /tmp/wt --json -- claude --model opus -n beta-task 'go'",
        "team-tell example orchestrator gamma_fix \"DONE\"",
        "Started worker `delta_pages`; its handoff is in handoff-delta_pages.md.",
        "tmux new-window -t ops -n epsilon_run",
        "You are zeta_lists. In herdr workspace w4: tab `eta-graph` (the graph).",
    ])
    got = agent_labels.of_text(text)
    assert {"alpha worker", "beta task", "gamma fix", "delta pages", "epsilon run", "orchestrator", "zeta lists",
            "eta graph"} <= got


def test_ordinary_words_are_no_label():
    text = ("I talked to bob-example about alpha-project. The worker union met on Tuesday. Run claude to check it.\n"
            "Ask claude, then `sort -n results.csv | head -n 20`. You are right. You are well-known, so open a tab.")
    assert agent_labels.of_text(text) == set()


def test_only_an_agent_session_has_labels():
    text = "rex window new alpha_worker -- claude -n alpha_worker"
    chat = {"origin": "chatgpt", "content": text}
    session = {"harness": "claude-code", "content": text}
    assert agent_labels.labels_for(chat, text) == frozenset()
    assert "alpha worker" in agent_labels.labels_for(session, text)


def test_the_owner_and_the_banks_live_pages_are_never_labels(tmp_path):
    (tmp_path / "episodes").mkdir()
    (tmp_path / "entities").mkdir()
    (tmp_path / "entities" / "alpha-project.md").write_text("---\nname: alpha-project\ntype: project\nstatus: active\n"
                                                             "---\n\nA project.\n")
    (tmp_path / "entities" / "unity.md").write_text("---\nname: Unity\ntype: tool\nstatus: active\n"
                                                     "aliases:\n- gamma_worker\n---\n\nAn engine.\n")
    (tmp_path / "entities" / "delta_task.md").write_text("---\nname: delta_task\ntype: person\nstatus: archived\n"
                                                          "---\n\nA label's page, archived.\n")
    (tmp_path / "episodes" / "ep_2026-12-01_001.md").write_text(
        "---\nid: ep_2026-12-01_001\nharness: claude-code\nsession_name: beta-task\n---\n\nuser: hi\n")
    text = ("rex window new alpha-project -- claude -n alpha-project\nrex window new bob_example\n"
            "rex window new unity\nrex window new gamma_worker\nrex window new delta_task")
    episode = {"harness": "claude-code"}
    got = agent_labels.labels_for(episode, text, memory_path=tmp_path, owner="Bob Example")
    assert "alpha project" not in got, "a worker named after the person's project never takes the project away"
    assert "bob example" not in got
    assert "beta task" in got, "another captured session's own name is a label in every agent session"
    assert "unity" not in got, "a worker named after a live page never takes the page away"
    assert {"gamma worker", "delta task"} <= got, "a stray alias or an archived label page shields nothing"


# --- the scrub ---------------------------------------------------------------------------------------------------


def test_scrub_drops_a_label_page_its_variants_its_aliases_and_what_is_said_about_it():
    labels = frozenset({"alpha worker", "beta task"})
    entities = [
        {"name": "alpha_worker", "type": "person"},
        {"name": "Beta-Task worker", "type": "tool"},
        {"name": "alpha-project", "type": "project", "aliases": ["alpha", "alpha_worker"]},
    ]
    rels = [{"source": "alpha_worker", "target": "alpha-project", "type": "works_on"},
            {"source": "bob-example", "target": "alpha-project", "type": "works_on"}]
    values = [{"entity": "beta-task", "attribute": "status", "value": "done"}]
    dropped = agent_labels.scrub(entities, rels, values, labels)
    assert [e["name"] for e in entities] == ["alpha-project"]
    assert entities[0]["aliases"] == ["alpha"]
    assert rels == [{"source": "bob-example", "target": "alpha-project", "type": "works_on"}]
    assert values == []
    assert dropped == 5


def test_stage_one_never_makes_a_page_from_an_agents_label(monkeypatch):
    content = ("user: You are worker alpha_worker of the example team. Read your brief at briefs/alpha_worker-0215.md\n\n"
               "assistant: I will fix the alpha-project importer and tell bob-example.")
    found = [{"name": "alpha_worker", "type": "person"}, {"name": "alpha-project", "type": "project"},
             {"name": "bob-example", "type": "person"}]

    async def fake(ep_id, chunk, ci, total, settings, **kw):
        return {"entities": [dict(e) for e in found], "relationships": []}

    monkeypatch.setattr(entity_extractor, "_extract_chunk", fake)
    settings = SimpleNamespace(memory_path=None, litellm_model="m")
    session = {"id": "ep_a", "content": content, "timestamp": "2026-12-02T10:00:00+00:00", "origin": "claude-code",
               "harness": "claude-code", "capture_kind": "transcript"}
    out = asyncio.run(entity_extractor.extract([session], settings))
    assert sorted(e["name"] for e in out[0]["entities"]) == ["alpha-project", "bob-example"]

    # The same words in a chat with a person: not an agent's session, nothing is taken out.
    chat = {"id": "ep_b", "content": content, "timestamp": "2026-12-02T10:00:00+00:00", "origin": "chatgpt"}
    out = asyncio.run(entity_extractor.extract([chat], settings))
    assert "alpha_worker" in [e["name"] for e in out[0]["entities"]]


def test_a_worker_named_in_its_orchestrators_session_is_a_label_in_the_same_sleep(monkeypatch):
    orchestrator = {"id": "ep_o", "content": "user: start the team\n\nassistant: rex window new gamma_fix -- claude",
                    "timestamp": "2026-12-02T10:00:00+00:00", "origin": "claude-code", "harness": "claude-code"}
    other = {"id": "ep_p", "content": "user: what did gamma_fix finish?\n\nassistant: it merged the fix.",
             "timestamp": "2026-12-02T11:00:00+00:00", "origin": "claude-code", "harness": "claude-code"}

    async def fake(ep_id, chunk, ci, total, settings, **kw):
        return {"entities": [{"name": "gamma_fix", "type": "tool"}], "relationships": []}

    monkeypatch.setattr(entity_extractor, "_extract_chunk", fake)
    out = asyncio.run(entity_extractor.extract([orchestrator, other], SimpleNamespace(memory_path=None,
                                                                                      litellm_model="m")))
    assert all(o["entities"] == [] for o in out)


# --- the one-time sweep of a bank's label pages (through the backend) --------------------------------------------


def _page(root, pid: str, typ: str, sources: list[str], status: str = "active") -> None:
    srcs = "".join(f"\n- {s}" for s in sources)
    (root / "entities" / f"{pid}.md").write_text(f"---\nname: {pid}\ntype: {typ}\nstatus: {status}\n"
                                                 f"source_episodes:{srcs}\n---\n\nA page.\n")


def _sweep_bank(root):
    (root / "episodes").mkdir(parents=True)
    (root / "entities").mkdir()
    (root / "episodes" / "ep_2026-12-02_001.md").write_text(
        "---\nid: ep_2026-12-02_001\nharness: claude-code\n---\n\n"
        "user: You are worker alpha_worker of the team. rex window new beta_task -- claude\n")
    (root / "episodes" / "ep_2026-12-02_002.md").write_text(
        "---\nid: ep_2026-12-02_002\norigin: chatgpt\n---\n\nuser: my beta task list is long\n")
    _page(root, "alpha_worker", "person", ["ep_2026-12-02_001"])
    _page(root, "beta_task", "concept", ["ep_2026-12-02_001", "ep_2026-12-02_002"])
    _page(root, "alpha_worker_old", "tool", ["ep_2026-12-02_001"], status="archived")
    _page(root, "bob-example", "person", ["ep_2026-12-02_002"])
    return root


def test_the_plan_finds_label_pages_and_keeps_one_the_persons_own_conversation_names(tmp_path):
    from api.services import agent_label_sweep

    rows, _n = agent_label_sweep.plan(_sweep_bank(tmp_path))
    got = {r["id"]: r for r in rows}
    assert set(got) == {"alpha_worker", "beta_task"}
    assert got["alpha_worker"]["keep"] is False and got["alpha_worker"]["agent_sources"] == 1
    assert got["beta_task"]["keep"] is True and got["beta_task"]["person_says_it"] == 1


def test_the_backend_archives_the_plan_in_one_cicada_commit_and_refuses_a_moved_plan(tmp_path, monkeypatch):
    import subprocess

    from fastapi.testclient import TestClient

    from api import config, main
    from api.services import agent_label_sweep, markdown_parser

    memory = _sweep_bank(tmp_path / "bank")
    git = lambda *a: subprocess.run(["git", "-C", str(memory), *a], check=True, capture_output=True, text=True).stdout
    git("init", "-q")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "seed")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    client = TestClient(main.app)
    rows, _n = agent_label_sweep.plan(memory)

    assert client.post("/agent-label-pages/archive", json={"plan": "0000000000"}).status_code == 409
    answer = client.post("/agent-label-pages/archive", json={"plan": agent_label_sweep.stamp(rows)})
    assert answer.status_code == 200 and answer.json() == {"archived": 1, "kept": 1}
    fm = markdown_parser.parse(memory / "entities" / "alpha_worker.md").frontmatter
    assert fm["status"] == "archived" and fm["retired_by"] == "agent-label"
    assert git("log", "-1", "--name-only", "--format=").split() == ["entities/alpha_worker.md"]
    assert "Cicada-Author: cicada" in git("log", "-1", "--format=%B")
    assert git("status", "--porcelain") == ""
