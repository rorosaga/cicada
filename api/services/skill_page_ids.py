"""Which page in the bank is an installed skill's (owner 2026-12-14: "skills in the cluster page like any other type
of entity"). One place answers it, so the page writer (``skill_pages``) and the Skills read (``skill_inventory``, which
tells the app which page to open) never disagree.

A skill's page id is its hyphenated name. When a page with that id already stands and is not the skill's own (a project,
a person, a page the person edited), the skill's page is ``<id>-skill`` instead, so a skill named like a project still
has a page and the project is never touched. Read-only: this module writes nothing.
"""
from __future__ import annotations

from pathlib import Path

from api.services import entity_body, markdown_parser
from api.services.id_utils import sanitize_id
from api.services.skill_tag import is_agent_skill

#: The page types an agent-made page may be retyped from (Stage 1 files a tool the person talks about as one of these).
ADOPTABLE_TYPES = frozenset({"tool", "concept", "skill"})


def adoptable(fm: dict, body: str) -> bool:
    """A page Stage 1 made that no person has touched and that has no picture or owner: safe to retype as the skill's."""
    from api.services import conflict_resolver

    if str(fm.get("type") or "") not in ADOPTABLE_TYPES or fm.get("picture") or fm.get("owner"):
        return False
    try:
        sections = entity_body.parse_sections(body)
    except Exception:  # noqa: BLE001
        return False
    return not conflict_resolver._is_human_edited(fm, sections)


def page_name(name: str, entry: dict | None = None) -> str:
    """The name the page carries: a role skill's catalog page name, else the folder's own name."""
    if entry and entry.get("roles"):
        return str(entry.get("pageName") or entry.get("invoke") or name)
    return name


def _stands_in_the_way(memory_path: Path, entity_id: str) -> bool:
    path = Path(memory_path) / "entities" / f"{entity_id}.md"
    if not path.is_file():
        return False
    try:
        parsed = markdown_parser.parse(path)
    except Exception:  # noqa: BLE001
        return True
    fm = parsed.frontmatter or {}
    return not (is_agent_skill(fm) or adoptable(fm, parsed.body))


def page_id_for(memory_path: Path | None, name: str) -> str:
    """The id of the page for the skill named ``name`` in this bank."""
    base = sanitize_id(name)
    if memory_path is not None and _stands_in_the_way(memory_path, base):
        return f"{base}-skill"
    return base
