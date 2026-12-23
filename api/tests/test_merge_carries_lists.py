"""A page merge loses no list from the page it absorbs (G61 S3-a's rule for ``sources``, now every list).

``repos:`` was the one found: the losing page's repositories went with it. Synthetic pages only."""
from __future__ import annotations

from api.services import (
    decay_policy,
    decision_why,
    entity_merge,
    fact_sources,
    github_repos,
    markdown_parser,
    page_edits,
    project_ownership,
    role_people,
)


def _pages(tmp_path, loser: dict, winner: dict) -> dict:
    """Merge ``loser-example`` into ``winner-example`` and return the surviving page's frontmatter."""
    ents = tmp_path / "entities"
    ents.mkdir(parents=True)
    for eid, extra in (("loser-example", loser), ("winner-example", winner)):
        markdown_parser.write(ents / f"{eid}.md", {"name": eid, "type": "project", "confidence": 0.5, **extra}, "Prose.")
    entity_merge.merge_entities(tmp_path, "loser-example", "winner-example")
    return markdown_parser.parse(ents / "winner-example.md").frontmatter


def _lists(side: str) -> dict:
    """One row on every list a page may carry, plus one no code knows yet."""
    return {
        "source_episodes": [f"ep_{side}"],
        "tags": [f"tag-{side}"],
        "related": [f"page-{side}"],
        "aliases": [f"Example {side} name"],
        fact_sources.REMOVED_KEY: [{"ref": f"https://example.test/gone-{side}"}],
        "sources": [{"ref": f"https://example.test/{side}"}],
        page_edits.CORRECTIONS: [{"old": f"old words {side}", "new": "new words"}],
        page_edits.ALIASES_REMOVED: [{"alias": f"Wrong {side}"}],
        project_ownership.ADDED_KEY: [f"ep_added_{side}"],
        project_ownership.REMOVED_KEY: [f"ep_removed_{side}"],
        project_ownership.PAGES_ADDED_KEY: [f"added-{side}"],
        project_ownership.PAGES_REMOVED_KEY: [f"removed-{side}"],
        project_ownership.PROVIDER_KEY: [{"provider": "claude", "id": f"p-{side}"}],
        github_repos.REPOS_KEY: [{"url": f"https://github.com/example-org/{side}"}],
        github_repos.REPOS_REMOVED_KEY: [f"https://github.com/example-org/unlinked-{side}"],
        decay_policy.KEPT_ON_KEY: ["2026-01-01" if side == "loser" else "2026-02-02"],
        decision_why.PAGE_KEY: [{"at": "2026-01-01" if side == "loser" else "2026-02-02", "why": side}],
        "repos": [{"path": f"/tmp/example/{side}", "remote": "example"}],
        "paths": [{"path": f"/tmp/example/folder-{side}"}],
        "collections": [f"List {side}"],
        "checks": [{"ref": f"https://example.test/check-{side}", "at": "2026-01-01"}],
        "a_list_added_later": [f"row-{side}"],
    }


def _holds(value, wanted) -> bool:
    text = repr(value)
    return all(repr(part) in text for part in (wanted.values() if isinstance(wanted, dict) else [wanted])
               if isinstance(part, str))


def test_every_list_on_the_absorbed_page_is_on_the_surviving_one(tmp_path):
    loser, winner = _lists("loser"), _lists("winner")
    merged = _pages(tmp_path, loser, winner)
    for key in loser:
        for side in (winner, loser):
            assert _holds(merged.get(key), side[key][0]), f"{key}: {side[key][0]} is not on the merged page: {merged.get(key)}"


def test_a_list_only_the_absorbed_page_has_travels_whole(tmp_path):
    loser = _lists("loser")
    merged = _pages(tmp_path, loser, {})
    for key in loser:
        assert _holds(merged.get(key), loser[key][0]), f"{key}: {merged.get(key)}"


def test_the_same_repository_on_both_pages_is_one_row_and_the_surviving_page_wins(tmp_path):
    merged = _pages(tmp_path,
                    {"repos": [{"path": "/tmp/example/a", "remote": "old"}, {"path": "/tmp/example/a", "device": "other"}]},
                    {"repos": [{"path": "/tmp/example/a", "remote": "kept"}]})
    assert merged["repos"] == [{"path": "/tmp/example/a", "remote": "kept"}, {"path": "/tmp/example/a", "device": "other"}]


def test_roles_still_travel_only_on_the_persons_own_join(tmp_path):
    ents = tmp_path / "entities"
    ents.mkdir()
    markdown_parser.write(ents / "a.md", {"name": "a", "type": "person", role_people.ROLES_KEY: ["partner"]}, "Prose.")
    markdown_parser.write(ents / "b.md", {"name": "b", "type": "person"}, "Prose.")
    entity_merge.merge_entities(tmp_path, "a", "b", by_sleep=True)
    assert role_people.ROLES_KEY not in markdown_parser.parse(ents / "b.md").frontmatter
