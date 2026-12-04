"""Every node the graph shows opens a page (owner 2026-12-04: hub nodes said "Couldn't read this page.").

The app opens a page node with `GET /entities/{id}` and draws a hub node's page from the hub's own `member of` links in
the graph it already holds. So the invariant, measured over the whole `/graph` body: every non-hub node answers 200 on
its page route, and every hub node has at least one `member of` link to a node that does. A hub whose members are all
gone is no node. The topic tier folds one topic's spellings into one hub and makes none for a tag that repeats a type
hub or says where a page came from.

Synthetic bank only: placeholder names (`alpha-tool`, `beta-concept`), no real values.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.config import Settings
from api.services import bank_index, graph_builder, hub_builder, markdown_parser

# (id, type, tags): enough pages per tag to pass `hub_tag_min_members` (5).
PAGES = (
    [(f"alpha-tool-{i}", "tool", ["agent", "Python", "tool", "bookmark"]) for i in range(4)]
    + [(f"beta-concept-{i}", "concept", ["agents", "python"]) for i in range(4)]
    + [(f"gamma-person-{i}", "person", ["contact", "robotics"]) for i in range(6)]
    + [("delta-project", "project", ["agent", "agents", "open-source"])]
    + [(f"eps-media-{i}", "media", ["open-source", "ai"]) for i in range(6)]
)


def _bank(root: Path) -> Path:
    (root / "entities").mkdir(parents=True)
    for eid, kind, tags in PAGES:
        fm = {"id": eid, "name": eid.replace("-", " ").title(), "type": kind, "status": "active", "confidence": 0.8,
              "tags": tags}
        markdown_parser.write(root / "entities" / f"{eid}.md", fm, "## Summary\nA synthetic page.\n")
    return root


def _settings() -> Settings:
    return Settings(_env_file=None)


def _hub(root: Path, stem: str) -> dict:
    return markdown_parser.parse(root / "hubs" / f"{stem}.md").frontmatter


@pytest.fixture
def client(tmp_path, monkeypatch):
    root = _bank(tmp_path / "memory")
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    config.get_settings.cache_clear()
    graph_builder._CACHE.update({"key": None, "value": None})
    graph_builder._CACHE_ALL.update({"key": None, "value": None})
    bank_index.invalidate()
    try:
        with TestClient(main.app) as c:
            yield c, root
    finally:
        config.get_settings.cache_clear()


def _graph(c) -> dict:
    r = c.get("/graph")
    assert r.status_code == 200, r.text
    return r.json()


def _assert_every_node_opens(c, graph: dict) -> None:
    ids = {n["id"] for n in graph["nodes"]}
    members: dict[str, set[str]] = {}
    for link in graph["links"]:
        if link.get("label") == "member of":
            members.setdefault(link["source"], set()).add(link["target"])
    hubs = [n for n in graph["nodes"] if n.get("isHub")]
    assert hubs, "the bank makes hubs: a test with none proves nothing"
    for node in graph["nodes"]:
        if node.get("isHub"):
            shown = members.get(node["id"], set()) & ids
            assert shown, f"{node['id']} would open an empty page"
            assert node["memberCount"] >= len(shown)
            continue
        r = c.get(f"/entities/{node['id']}")
        assert r.status_code == 200, f"{node['id']} has no readable page ({r.status_code})"


def test_every_graph_node_opens_a_page(client):
    c, root = client
    hub_builder.regenerate_hubs_and_index(root, _settings())
    _assert_every_node_opens(c, _graph(c))


def test_a_hub_whose_members_are_all_gone_is_no_node(client):
    c, root = client
    hub_builder.regenerate_hubs_and_index(root, _settings())
    # A hub file left behind from before its pages went (Sleep removes it at its next run; the graph never shows it).
    markdown_parser.write(root / "hubs" / "topic-gone.md",
                          {"type": "hub", "hub_kind": "tag", "name": "Gone", "member_count": 2,
                           "members": [{"id": "no-such-page", "name": "No Such Page"}]}, "## Gone\n")
    graph = _graph(c)
    assert "hub:topic-gone" not in {n["id"] for n in graph["nodes"]}
    _assert_every_node_opens(c, graph)


def test_one_topic_is_one_hub_and_no_hub_repeats_a_type_or_a_provenance(tmp_path):
    root = _bank(tmp_path / "memory")
    hub_builder.regenerate_hubs_and_index(root, _settings())
    stems = {p.stem for p in (root / "hubs").glob("*.md")}
    # `agent` + `agents` is one hub, its members each counted once (delta-project carries both tags).
    assert "topic-agent" in stems and "topic-agents" not in stems
    agent = _hub(root, "topic-agent")
    ids = [m["id"] for m in agent["members"]]
    assert len(ids) == len(set(ids)) == 9
    # `Python` and `python` are one hub, named as its pages spell it most.
    assert "topic-python" in stems
    assert _hub(root, "topic-python")["name"] == "Python"
    # A tag that repeats a type hub (tool, contact) or says how a page arrived (bookmark) makes none.
    assert not stems & {"topic-tool", "topic-contact", "topic-bookmark"}
    # `robotics` has no singular among the tags, so it is never cut to a word nobody wrote.
    assert "topic-robotics" in stems
    # Names read as words: short ones in capitals, hyphens as spaces.
    assert _hub(root, "topic-ai")["name"] == "AI"
    assert _hub(root, "topic-open-source")["name"] == "Open source"


def test_the_next_run_removes_the_hubs_the_fold_retires(tmp_path):
    root = _bank(tmp_path / "memory")
    (root / "hubs").mkdir()
    for stem in ("topic-agents", "topic-tool", "topic-bookmark"):
        markdown_parser.write(root / "hubs" / f"{stem}.md", {"type": "hub", "hub_kind": "tag", "name": stem,
                                                             "members": []}, "")
    hub_builder.regenerate_hubs_and_index(root, _settings())
    stems = {p.stem for p in (root / "hubs").glob("*.md")}
    assert not stems & {"topic-agents", "topic-tool", "topic-bookmark"}


@pytest.mark.parametrize("key,expected", [("companies", ("company", "compani", "companie")),
                                          ("agents", ("agent",)), ("class", ()), ("as", ())])
def test_plural_folds(key, expected):
    assert hub_builder._plural_folds(key) == expected
