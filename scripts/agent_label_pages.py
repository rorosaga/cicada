"""Pages Sleep made from an agent's own label, listed and archived (G264). A dry run unless ``--apply``.

Before G264, Stage 1 could read a session's name, a team worker's window name or a team role as an entity, and some
reached pages (a few typed ``person``). This finds them on a bank with no model: a live page whose name or alias is a
label an agent session gives itself (`agent_labels.of_text`, a captured ``session_name``), never a project or an
organisation, never the owner. Per page it prints the id, type, status and how many of its source conversations are
agent sessions, and whether any conversation of the person's own (a chat, a meeting) names it: such a page is KEPT
(the person talks about the thing) and so is any page ``--keep`` names. Titles are never printed.

``--apply`` archives the rest the way ``list_pages.retire_source`` does: ``status: archived`` and ``retired_by:
agent-label`` on each page, one commit by Cicada under the bank's admission and page locks (refused while Sleep holds
the pages). Undo: revert that commit; a later mention in the person's own conversation brings a page back as ever.

  api/.venv/bin/python scripts/agent_label_pages.py --memory /path/to/bank            # dry run
  api/.venv/bin/python scripts/agent_label_pages.py --memory /path/to/bank --apply --plan <stamp> [--keep id ...]
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.services import agent_labels, markdown_parser  # noqa: E402

RETIRED_BY = "agent-label"
KEPT_TYPES = {"project", "organization"}


def _front(path: Path) -> tuple[dict, str]:
    parsed = markdown_parser.parse(path)
    return parsed.frontmatter or {}, parsed.body or ""


def _owner(memory: Path) -> str | None:
    try:
        from api.services import owner_identity
        return owner_identity.owner_name(memory, None)
    except Exception:
        return None


def scan(memory: Path) -> tuple[list[dict], int]:
    """Every live page named for a label, with what its sources say; and how many labels the bank's sessions give."""
    labels: set[str] = set()
    agent_eps: set[str] = set()
    for path in sorted((memory / "episodes").glob("ep_*.md")):
        fm, body = _front(path)
        if agent_labels.is_agent_session(fm):
            agent_eps.add(path.stem)
            labels |= agent_labels.own_labels(fm, body)

    def says(ep: str, names: list) -> bool:
        path = memory / "episodes" / f"{ep}.md"
        if not path.exists():
            return False
        text = agent_labels.norm(_front(path)[1])
        return any(isinstance(n, str) and n and agent_labels.norm(n) in text for n in names)
    owner = agent_labels.norm(_owner(memory) or "")
    labels.discard(owner)
    labels.discard("")
    rows = []
    for path in sorted((memory / "entities").glob("*.md")):
        fm, _body = _front(path)
        status = str(fm.get("status") or "active").lower()
        if status in ("archived", "dropped") or str(fm.get("type") or "") in KEPT_TYPES:
            continue
        names = [fm.get("name"), fm.get("title"), *(fm.get("aliases") or [])]
        if not any(isinstance(n, str) and n and (agent_labels.norm(n) in labels or agent_labels._bare(n) in labels)
                   for n in names):
            continue
        sources = [str(s) for s in fm.get("source_episodes") or []]
        outside = [s for s in sources if s not in agent_eps]
        spoken = [s for s in outside if says(s, names)]
        rows.append({"id": path.stem, "type": fm.get("type"), "status": status, "sources": len(sources),
                     "agent_sources": len(sources) - len(outside), "person_sources": len(outside),
                     "person_says_it": len(spoken), "keep": bool(outside)})
    return rows, len(labels)


def stamp(rows: list[dict]) -> str:
    return hashlib.sha256(",".join(r["id"] for r in rows if not r["keep"]).encode()).hexdigest()[:10]


def apply(memory: Path, ids: list[str]) -> int:
    from api.services import bank_index, git_service, page_lock, write_admission

    rows = []
    with write_admission.admitted(memory), page_lock.page_lock(memory):
        for pid in ids:
            path = memory / "entities" / f"{pid}.md"
            if not path.exists():
                continue
            parsed = markdown_parser.parse(path)
            fm = parsed.frontmatter
            if str(fm.get("status") or "active").lower() in ("archived", "dropped"):
                continue
            fm["status"] = "archived"
            fm["retired_by"] = RETIRED_BY
            markdown_parser.write(path, fm, parsed.body)
            rows.append(f"entities/{pid}.md")
        if rows:
            message = git_service.build_commit_message(
                f"Pages made from an agent's own label {datetime.now(timezone.utc).date().isoformat()} (G264)",
                [f"{p}: archived (source: n/a, trigger: agent-label)" for p in rows],
                authors=[git_service.CICADA_AUTHOR])
            git_service.commit_paths_sync(memory, message, rows)
        bank_index.invalidate(memory)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--memory", type=Path, required=True, help="the bank folder")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--plan", help="the stamp the dry run printed, for --apply")
    parser.add_argument("--keep", nargs="*", default=[], help="page ids to keep although they match")
    args = parser.parse_args()
    rows, n_labels = scan(args.memory)
    for r in rows:
        if r["id"] in args.keep:
            r["keep"] = True
    print(f"labels the bank's agent sessions give: {n_labels}")
    print("id | type | status | sources | agent sessions | person's conversations | person's names it | verdict")
    for r in rows:
        verdict = "KEEP" if r["keep"] else "archive"
        print(f"{r['id']} | {r['type']} | {r['status']} | {r['sources']} | {r['agent_sources']} | "
              f"{r['person_sources']} | {r['person_says_it']} | {verdict}")
    to_archive = [r["id"] for r in rows if not r["keep"]]
    plan = stamp(rows)
    print(f"matched {len(rows)}, archive {len(to_archive)}, keep {len(rows) - len(to_archive)}; plan {plan}")
    if not args.apply:
        print("dry run: nothing written.")
        return 0
    if args.plan != plan:
        print("--apply needs --plan with the stamp of this very list: run the dry run again")
        return 2
    print(f"archived {apply(args.memory, to_archive)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
