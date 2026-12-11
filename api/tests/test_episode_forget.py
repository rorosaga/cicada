"""Ruling 98 (owner 2026-12-04, amends 97): Delete, and forget what only this conversation taught. Invented values only."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from api.services import bank_index, episode_delete, episode_forget, markdown_parser, revision_cascade

GONE = "ep_2026-11-02_001"
OTHER = "ep_2026-11-03_001"


def _git(bank: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=bank, check=True,
                          capture_output=True, text=True).stdout


def _claim(cid: str, subject: str, predicate: str, obj: str, episodes: list[str], **extra) -> str:
    entry = {"id": cid, "text": f"{subject} {predicate} {obj}", "subject": subject, "predicate": predicate,
             "object": obj, "object_kind": "node", "observer": "agent", "context": "general", "epistemic": "explicit",
             "source_trust": "agent_extracted", "confidence": 0.5, "valid_from": "2026-11-02", "valid_to": None,
             "superseded_by": None, "supersedes": None, "recorded_at": "2026-11-04", "source_episodes": episodes,
             "evidence": [{"episode": e, "hash": "aaaaaaaaaaaa", "start": -1, "end": -1, "kind": "reasoning"}
                          for e in episodes], **extra}
    return json.dumps(entry)


def _page(bank: Path, pid: str, fm: dict, body: str, claims: list[str]) -> None:
    fence = "\n".join(claims) or "[]"
    text = f"{body.strip()}\n\n```claims\n{fence}\n```"
    markdown_parser.write(bank / "entities" / f"{pid}.md", fm, text)


@pytest.fixture
def bank(tmp_path, monkeypatch) -> Path:
    b = tmp_path / "bank"
    for d in ("episodes", "entities", "inbox", "hubs"):
        (b / d).mkdir(parents=True)
    _git(b, "init", "-q")
    for eid, words in ((GONE, "user: the zorblex kettle leaked"), (OTHER, "user: the garden beds by the path")):
        markdown_parser.write(b / "episodes" / f"{eid}.md",
                              {"id": eid, "timestamp": f"{eid[3:13]}T09:00:00Z", "source": "claude-export",
                               "processed": True, "processed_by": "sleep", "title": words[6:]}, words)
    # The owner's page: it cites both conversations; one History line and one claim come only from the forgotten one.
    _page(b, "owner-a", {"name": "Owner A", "type": "person", "owner": True, "status": "active",
                         "source_episodes": [GONE, OTHER], "related": ["zorblex", "garden-beds"]},
          "## Summary\nOwner A plans gardens.\n\n## History\n"
          "- 2026-11-02: Found the Zorblex kettle leaking and asked how to report it.\n"
          "- 2026-11-03: Planned the garden beds.\n"
          "- 2026-11-05: Mentioned a kettle again.\n",
          [_claim("clm_a1", "owner-a", "found-leak-in", "zorblex", [GONE]),
           _claim("clm_a2", "owner-a", "may-report-to", "agency-x", [GONE]),
           _claim("clm_a3", "owner-a", "plans", "garden-beds", [OTHER]),
           _claim("clm_a4", "owner-a", "likes", "tea", [GONE, OTHER])])
    # A page made from the forgotten conversation alone.
    _page(b, "zorblex", {"name": "Zorblex", "type": "company", "status": "active", "source_episodes": [GONE],
                         "aliases": ["Zorblex kettles"], "related": ["Owner A"]},
          "## Summary\nZorblex makes kettles.\n\n## Key Facts\n- Zorblex makes kettles.\n",
          [_claim("clm_z1", "zorblex", "owned-by", "parent-co", [GONE])])
    # A page both conversations taught: it stays, losing only this conversation.
    _page(b, "garden-beds", {"name": "Garden Beds", "type": "concept", "status": "active",
                             "source_episodes": [GONE, OTHER]},
          "## Summary\nRaised beds.\n", [_claim("clm_g1", "garden-beds", "near", "path", [OTHER])])
    (b / "graph_edges.yaml").write_text(
        "edges:\n- source: owner-a\n  target: zorblex\n  label: mentions\n"
        "- source: owner-a\n  target: agency-x\n  label: may-report-to\n"
        "- source: owner-a\n  target: garden-beds\n  label: plans\n  claim_id: clm_a3\n"
        "- source: zorblex\n  target: parent-co\n  label: owned-by\n  claim_id: clm_z1\n")
    (b / "hubs" / "companies.md").write_text(
        "---\ntype: hub\nmembers:\n- id: zorblex\n  name: Zorblex\n- id: acme\n  name: Acme\n---\n\n# Companies\n\n"
        "- [[Zorblex]] (company, 0.5): Zorblex makes kettles.\n- [[Acme]] (company, 0.6): Acme makes anvils.\n")
    (b / "pending_entities.jsonl").write_text(
        json.dumps({"name": "Parent Co", "type": "company", "source_episode": GONE}) + "\n"
        + json.dumps({"name": "Path", "type": "place", "source_episode": GONE,
                      "heard_in": [{"episode": OTHER}]}) + "\n"
        + json.dumps({"name": "Tea", "type": "concept", "source_episode": OTHER}) + "\n")
    markdown_parser.write(b / "inbox" / "inbox-001.md", {"kind": "clarification", "entity_id": "zorblex"}, "Which Zorblex?")
    markdown_parser.write(b / "inbox" / "inbox-002.md", {"kind": "clarification", "entity_id": "garden-beds"}, "Which beds?")
    _git(b, "add", "-A")
    _git(b, "commit", "-qm", "start")
    bank_index.invalidate()
    # No other conversation waits to be read, and no person or agent wrote a page (git answers for the fixture).
    monkeypatch.setattr(revision_cascade, "naming_conversations", lambda *a, **k: [])
    yield b
    bank_index.invalidate()


def test_the_plan_removes_only_the_page_this_conversation_alone_taught(bank):
    plan = episode_forget.plan(bank, [GONE])
    assert set(plan.pages) == {"zorblex"}
    assert plan.kept == {"owner-a": "owner", "garden-beds": "other_conversation"}
    assert set(plan.claims) == {"clm_a1", "clm_a2", "clm_z1"}
    assert plan.days == ("2026-11-02",)


def test_the_dry_run_counts_and_writes_nothing(bank):
    plan = episode_forget.plan(bank, [GONE])
    before = _git(bank, "status", "--porcelain")
    out = episode_forget.summary(bank, plan)
    assert out["pages_removed"] == 1 and out["claims_removed"] >= 2 and out["edges_removed"] == 3
    assert out["questions_removed"] == 1 and out["hub_entries_removed"] == 2
    assert _git(bank, "status", "--porcelain") == before


def test_forget_removes_what_only_it_taught_and_keeps_what_others_support(bank):
    plan = episode_forget.plan(bank, [GONE])
    episode_delete.delete(bank, [GONE])
    out = episode_forget.apply(bank, plan)
    assert out["committed"] and out["pages_removed"] == 1
    assert not (bank / "entities" / "zorblex.md").exists()
    owner = (bank / "entities" / "owner-a.md").read_text()
    assert "Zorblex" not in owner and "zorblex" not in owner and "agency-x" not in owner
    assert "2026-11-03: Planned the garden beds." in owner
    assert "2026-11-05: Mentioned a kettle again." in owner          # another day's line stays
    fm = markdown_parser.parse(bank / "entities" / "owner-a.md").frontmatter
    assert fm["source_episodes"] == [OTHER] and fm["related"] == ["garden-beds"]
    from api.services.claims import parse_claims

    claims = {c.id: c for c in parse_claims(markdown_parser.parse(bank / "entities" / "owner-a.md").body)}
    assert set(claims) == {"clm_a3", "clm_a4"}
    assert claims["clm_a4"].source_episodes == [OTHER] and [e.episode for e in claims["clm_a4"].evidence] == [OTHER]
    garden = markdown_parser.parse(bank / "entities" / "garden-beds.md").frontmatter
    assert garden["source_episodes"] == [OTHER]
    edges = (bank / "graph_edges.yaml").read_text()
    assert "zorblex" not in edges and "agency-x" not in edges and "clm_a3" in edges
    hub = (bank / "hubs" / "companies.md").read_text()
    assert "Zorblex" not in hub and "zorblex" not in hub and "Acme" in hub
    pending = [json.loads(line) for line in (bank / "pending_entities.jsonl").read_text().splitlines()]
    assert [p["name"] for p in pending] == ["Path", "Tea"] and pending[0]["source_episode"] == OTHER
    assert not (bank / "inbox" / "inbox-001.md").exists() and (bank / "inbox" / "inbox-002.md").exists()
    assert _git(bank, "status", "--porcelain").strip() == ""
    assert "Zorblex" in _git(bank, "show", "HEAD~1:entities/zorblex.md")   # git keeps the older version
    import subprocess as sp

    grep = sp.run(["grep", "-ril", "--exclude-dir=.git", "zorblex", str(bank)], capture_output=True, text=True)
    assert grep.stdout.strip() == ""


def test_a_file_the_plan_does_not_touch_comes_back_byte_for_byte(bank):
    plan = episode_forget.plan(bank, [GONE])
    text = "---\nname: Elsewhere\n---\n\n## Summary\nNothing to do with it.\n"
    assert episode_forget.transform("entities/elsewhere.md", text, plan) == (text, {})
    edges = (bank / "graph_edges.yaml").read_text()
    new, n = episode_forget.edges_text(edges, plan)
    assert n == 3 and "- source: owner-a\n  target: garden-beds\n  label: plans\n  claim_id: clm_a3\n" in new


def test_a_page_another_page_still_names_is_kept(bank):
    path = bank / "entities" / "garden-beds.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body.replace("Raised beds.", "Raised beds, like Zorblex."))
    bank_index.invalidate()
    plan = episode_forget.plan(bank, [GONE])
    assert plan.pages == {} and plan.kept["zorblex"] == "named_elsewhere"


def test_the_plan_round_trips_for_recently_deleted(bank):
    plan = episode_forget.plan(bank, [GONE])
    again = episode_forget.Plan.from_dict(json.loads(json.dumps(plan.to_dict())))
    assert again.pages == plan.pages and again.claims == plan.claims and again.triples == plan.triples


@pytest.fixture
def client(bank, monkeypatch):
    from fastapi.testclient import TestClient

    from api import config, main

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_the_sleep_route_previews_then_forgets(bank, client):
    preview = client.get(f"/sleep/episodes/{GONE}/forget")
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["pages_removed"] == 1 and "owner" in body["kept_because"]
    assert (bank / "entities" / "zorblex.md").exists()            # a dry run writes nothing
    got = client.delete(f"/sleep/episodes/{GONE}", params={"forget": "true"})
    assert got.status_code == 200, got.text
    assert got.json()["deleted"] == 1 and got.json()["forgotten"]["pages_removed"] == 1
    assert not (bank / "entities" / "zorblex.md").exists()
