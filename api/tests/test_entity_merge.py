from pathlib import Path
import pytest
import yaml
from api.services import claims
from api.services.entity_merge import merge_entities


def _write(ents: Path, eid: str, fm: dict, body: str):
    (ents / f"{eid}.md").write_text("---\n" + yaml.safe_dump(fm, sort_keys=False) + "---\n\n" + body)


def test_merge_unions_sources_and_repoints_edges(tmp_path):
    ents = tmp_path / "entities"; ents.mkdir()
    _write(ents, "user", {"name": "user", "type": "person", "status": "active",
                          "confidence": 0.8, "source_episodes": ["ep_1"], "related": ["mongodb"]},
           "## Summary\nThe user.\n\n## Key Facts\n- likes concise summaries\n")
    _write(ents, "rorosaga", {"name": "rorosaga", "type": "person", "status": "active",
                             "confidence": 0.7, "source_episodes": ["ep_2"], "related": ["barcelona"]},
           "## Summary\nGitHub handle.\n\n## Key Facts\n- based in Barcelona\n")
    (tmp_path / "graph_edges.yaml").write_text(yaml.safe_dump(
        {"edges": [{"source": "rorosaga", "target": "mongodb", "label": "works-at"}]}))

    out = merge_entities(tmp_path, loser_id="rorosaga", winner_id="user")

    assert not (ents / "rorosaga.md").exists()          # loser deleted
    win = (ents / "user.md").read_text()
    assert "ep_1" in win and "ep_2" in win               # source_episodes unioned
    assert "based in Barcelona" in win                    # loser Key Facts merged in
    assert "The user." in win                             # winner Summary survives
    assert "likes concise summaries" in win               # winner Key Fact survives
    edges = yaml.safe_load((tmp_path / "graph_edges.yaml").read_text())["edges"]
    assert edges[0]["source"] == "user"                   # edge repointed
    assert out["repointed_edges"] == 1


def test_self_merge_raises(tmp_path):
    ents = tmp_path / "entities"; ents.mkdir()
    _write(ents, "user", {"name": "user", "type": "person", "status": "active",
                          "confidence": 0.8, "source_episodes": ["ep_1"]},
           "## Summary\nThe user.\n")

    with pytest.raises(ValueError):
        merge_entities(tmp_path, loser_id="user", winner_id="user")

    assert (ents / "user.md").exists()


def test_noncanonical_section_collision_keeps_both(tmp_path):
    ents = tmp_path / "entities"; ents.mkdir()
    _write(ents, "user", {"name": "user", "type": "person", "status": "active",
                          "confidence": 0.8, "source_episodes": ["ep_1"]},
           "## Summary\nThe user.\n\n## My Notes\nWinner note content.\n")
    _write(ents, "rorosaga", {"name": "rorosaga", "type": "person", "status": "active",
                             "confidence": 0.7, "source_episodes": ["ep_2"]},
           "## Summary\nGitHub handle.\n\n## My Notes\nLoser note content.\n")

    merge_entities(tmp_path, loser_id="rorosaga", winner_id="user")

    win = (ents / "user.md").read_text()
    assert "Winner note content." in win
    assert "Loser note content." in win


def test_merge_preserves_winner_claims_block(tmp_path):
    ents = tmp_path / "entities"; ents.mkdir()
    winner_body = claims.write_claims(
        "## Summary\nThe user.\n\n## Key Facts\n- likes concise summaries\n",
        [claims.Claim(id="clm_w1", text="a winner claim")],
    )
    _write(ents, "user", {"name": "user", "type": "person", "status": "active",
                          "confidence": 0.8, "source_episodes": ["ep_1"]},
           winner_body)
    _write(ents, "rorosaga", {"name": "rorosaga", "type": "person", "status": "active",
                             "confidence": 0.7, "source_episodes": ["ep_2"]},
           "## Summary\nGitHub handle.\n\n## Key Facts\n- based in Barcelona\n")

    merge_entities(tmp_path, loser_id="rorosaga", winner_id="user")

    win = (ents / "user.md").read_text()
    result_claims = claims.parse_claims(win)
    assert result_claims, "winner's claims block must survive the merge"
    assert any(c.id == "clm_w1" for c in result_claims)
    assert "based in Barcelona" in win


def test_merge_repoints_related_and_wikilinks_on_third_entity(tmp_path):
    ents = tmp_path / "entities"; ents.mkdir()
    _write(ents, "user", {"name": "user", "type": "person", "status": "active",
                          "confidence": 0.8, "source_episodes": ["ep_1"]},
           "## Summary\nThe user.\n")
    _write(ents, "rorosaga", {"name": "rorosaga", "type": "person", "status": "active",
                             "confidence": 0.7, "source_episodes": ["ep_2"]},
           "## Summary\nGitHub handle.\n")
    _write(ents, "mongodb", {"name": "mongodb", "type": "tool", "status": "active",
                             "confidence": 0.6, "source_episodes": ["ep_3"],
                             "related": ["rorosaga"]},
           "## Summary\nWorks with [[rorosaga]] on the project.\n")

    out = merge_entities(tmp_path, loser_id="rorosaga", winner_id="user")

    third = (ents / "mongodb.md").read_text()
    third_fm = yaml.safe_load(third.split("---")[1])
    assert "rorosaga" not in third_fm.get("related", [])
    assert "user" in third_fm.get("related", [])
    assert "[[rorosaga]]" not in third
    assert "[[user]]" in third
    assert out["repointed_refs"] >= 1


def test_merge_carries_a_loser_links_section(tmp_path):
    """A page folded in with a Links section used to raise AttributeError (a bullet line is not a dict)."""
    ents = tmp_path / "entities"; ents.mkdir()
    _write(ents, "alpha", {"name": "Alpha", "type": "company", "status": "active", "confidence": 0.7,
                           "source_episodes": ["ep_1"]},
           "## Summary\nAlpha.\n\n## Links\n- [Site](https://alpha.example) — home\n")
    _write(ents, "beta", {"name": "Beta", "type": "company", "status": "active", "confidence": 0.7,
                          "source_episodes": ["ep_2"]},
           "## Summary\nBeta.\n\n## Links\n- [Repo](https://git.example/beta) — code\n- [Site](https://alpha.example)\n")

    merge_entities(tmp_path, loser_id="beta", winner_id="alpha")

    win = (ents / "alpha.md").read_text()
    assert "[Repo](https://git.example/beta) — code" in win
    assert win.count("https://alpha.example") == 1        # deduped by URL


@pytest.mark.parametrize("cached", [False, True])
def test_the_reference_pretest_never_skips_a_page_that_names_the_loser(tmp_path, cached):
    """G132: `repoint_references` reads a page only when its folded text holds the loser's id or name; every way a
    page can name it (another case, a long name YAML wraps, a wikilink with a label, a claim's subject) still moves,
    with and without the bring-in's scan cache, and a page changed between two joins is read again."""
    from api.services import entity_merge

    long_name = "The Very Long Name Of A Research Group That Keeps Going Well Past Eighty Characters Wide"
    ents = tmp_path / "entities"; ents.mkdir()
    _write(ents, "winner", {"name": "Winner", "type": "org"}, "## Summary\nW.\n")
    _write(ents, "long-group", {"name": long_name, "type": "org"}, "## Summary\nL.\n")
    _write(ents, "old-group", {"name": "Old Group", "type": "org"}, "## Summary\nO.\n")
    _write(ents, "by-case", {"name": "By case", "type": "org", "related": ["OLD GROUP"]}, "## Summary\nx\n")
    _write(ents, "by-long", {"name": "By long", "type": "org", "related": [long_name]}, "## Summary\nx\n")
    _write(ents, "by-link", {"name": "By link", "type": "org"}, "## Summary\nSee [[old group|them]].\n")
    claim = claims.Claim(id="clm_2026-01-01_001", text="Old Group plans", subject="old-group", predicate="plans",
                         object="ship", object_kind="literal", source_episodes=["ep_1"])
    _write(ents, "by-claim", {"name": "By claim", "type": "org"}, claims.write_claims("## Summary\nx\n", [claim]))
    _write(ents, "unrelated", {"name": "Unrelated", "type": "org"}, "## Summary\nNothing here.\n")
    assert yaml.safe_dump({"related": [long_name]}).count("\n") > 2       # YAML really wraps it

    def run():
        merge_entities(tmp_path, loser_id="old-group", winner_id="winner")
        merge_entities(tmp_path, loser_id="long-group", winner_id="winner")

    if cached:
        with entity_merge.reference_scan_cache():
            run()
    else:
        run()
    assert "OLD GROUP" not in (ents / "by-case.md").read_text()
    assert long_name not in " ".join((ents / "by-long.md").read_text().split())
    assert "[[Winner|them]]" in (ents / "by-link.md").read_text()
    assert '"subject": "winner"' in (ents / "by-claim.md").read_text()
