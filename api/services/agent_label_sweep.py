"""G264's one-time sweep: the pages Sleep made from an agent's own label, planned and archived.

Before G264, Stage 1 could read a session's name, a team worker's window name or a team role as an entity, and some
reached pages (a few typed ``person``). :func:`plan` finds them with no model: a live page whose name or alias is a
label an agent session gives itself (``agent_labels.own_labels``), never a project or an organisation, never the owner.
A page any of the person's own conversations (a chat, a meeting) names is kept: the person talks about the thing.

:func:`archive_planned` archives the rest the way ``list_pages.retire_source`` retires a source's pages
(``status: archived``, ``retired_by: agent-label``) in one Cicada commit. It runs in the backend
(``POST /agent-label-pages/archive``), inside the route's admitted transaction, so the commit goes through the
bank's one git writer; ``scripts/agent_label_pages.py`` prints the plan and calls the route. Undo: revert the commit;
a later mention in the person's own conversation brings a page back as ever.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from api.services import private_store
from api.services import agent_labels, markdown_parser

RETIRED_BY = "agent-label"
KEPT_TYPES = {"project", "organization"}


class PlanMoved(ValueError):
    """The bank's label pages are no longer what the dry run listed."""


def _front(path: Path) -> tuple[dict, str]:
    parsed = markdown_parser.parse(path)
    return parsed.frontmatter or {}, parsed.body or ""


def _owner(memory: Path) -> str | None:
    try:
        from api.services import owner_identity
        return owner_identity.owner_name(memory, None)
    except Exception:
        return None


def _live(fm: dict) -> bool:
    return str(fm.get("status") or "active").strip().lower() not in ("archived", "dropped")


def plan(memory: Path | str, keep: list[str] | tuple[str, ...] = ()) -> tuple[list[dict], int]:
    """Every live page named for a label, with counts of what its sources are (never a title); and how many labels the
    bank's agent sessions give. A row's ``keep`` is true when a person's conversation cites it or ``keep`` names it."""
    memory = Path(memory)
    labels: set[str] = set()
    agent_eps: set[str] = set()
    for path in private_store.paths(private_store.folder(memory), "ep_*.md"):
        fm, body = _front(path)
        if agent_labels.is_agent_session(fm):
            agent_eps.add(path.stem)
            labels |= agent_labels.own_labels(fm, body)
    labels.discard(agent_labels.norm(_owner(memory) or ""))
    labels.discard("")

    def says(ep: str, names: list) -> bool:
        path = private_store.path(memory, ep)
        if not private_store.exists(path):
            return False
        text = agent_labels.norm(_front(path)[1])
        return any(isinstance(n, str) and n and agent_labels.norm(n) in text for n in names)

    rows = []
    for path in sorted((memory / "entities").glob("*.md")):
        fm, _body = _front(path)
        if not _live(fm) or str(fm.get("type") or "") in KEPT_TYPES:
            continue
        names = [fm.get("name"), fm.get("title"), *(fm.get("aliases") or [])]
        if not any(isinstance(n, str) and n and (agent_labels.norm(n) in labels or agent_labels._bare(n) in labels)
                   for n in names):
            continue
        sources = [str(s) for s in fm.get("source_episodes") or []]
        outside = [s for s in sources if s not in agent_eps]
        rows.append({"id": path.stem, "type": fm.get("type"), "status": str(fm.get("status") or "active").lower(),
                     "sources": len(sources), "agent_sources": len(sources) - len(outside),
                     "person_sources": len(outside), "person_says_it": sum(1 for s in outside if says(s, names)),
                     "keep": bool(outside) or path.stem in keep})
    return rows, len(labels)


def stamp(rows: list[dict]) -> str:
    """The plan's fingerprint: the ids it would archive."""
    return hashlib.sha256(",".join(r["id"] for r in rows if not r["keep"]).encode()).hexdigest()[:10]


def archive_planned(memory: Path | str, plan_stamp: str, keep: list[str] | tuple[str, ...] = ()) -> dict:
    """Archive what :func:`plan` lists now, only if it is what the dry run stamped (:class:`PlanMoved` otherwise).
    The caller holds the bank's admission (the route's ``run_admitted``); the commit is Cicada's, alone.
    ``{"archived", "kept"}`` — counts, never a title."""
    from api.services import bank_index, git_service, page_lock

    memory = Path(memory)
    rows, _n = plan(memory, keep)
    if stamp(rows) != plan_stamp:
        raise PlanMoved("The label pages changed since the dry run. Run it again.")
    written: list[str] = []
    with page_lock.page_lock(memory):
        for row in rows:
            if row["keep"]:
                continue
            path = memory / "entities" / f"{row['id']}.md"
            parsed = markdown_parser.parse(path)
            fm = parsed.frontmatter
            if not _live(fm):
                continue
            fm["status"] = "archived"
            fm["retired_by"] = RETIRED_BY
            markdown_parser.write(path, fm, parsed.body)
            written.append(f"entities/{row['id']}.md")
        if written:
            message = git_service.build_commit_message(
                f"Pages made from an agent's own label {datetime.now(timezone.utc).date().isoformat()} (G264)",
                [f"{p}: archived (source: n/a, trigger: agent-label)" for p in written],
                authors=[git_service.CICADA_AUTHOR])
            git_service.commit_paths_sync(memory, message, written)
    bank_index.invalidate(memory)
    return {"archived": len(written), "kept": sum(1 for r in rows if r["keep"])}
