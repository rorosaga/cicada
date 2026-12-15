"""Conversation-level provenance aggregation (G48) — "which conversation
produced this memory".

An ``origin_stats.py`` clone, one axis over: where that module groups episodes
by *capture origin* (mcp / telegram / claude-export), this one groups them by
*conversation* — the ``session_id`` an MCP client stamped at capture, or G20's
``source_id`` for an imported chat thread. Entities are credited transitively
through ``source_episodes``, exactly as in ``origin_stats.aggregate_origins``,
PLUS (PR #20 review fix) any entity whose in-page ``claims`` block carries a
claim stamped with a matching ``session_id`` — the durable trail a direct
``cicada_write_claim`` against an EXISTING entity leaves when it has no
source episode to record in frontmatter.

PRIVACY: transcripts are NEVER read. The only filesystem contact with
``~/.claude`` in this entire feature is the ``os.path.isfile`` inside
:func:`default_transcript_exists`. No transcript content, and no transcript
path, is returned, logged, or written to a bank.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from api.services import private_store
from api.services import bank_index, source_overview, text_fold
from api.services.claims import parse_claims
from api.services import sensitive_titles

# A Claude Code session id is a canonical UUID (`--session-id` requires one).
# Anything else — notably a minted `ses_YYYY-MM-DD_xxxxxxxx` id — can never
# reach a filesystem probe or a resume launch.
SESSION_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)

# Cap on the entity ids carried by ONE conversation row. Mirrors
# ``git_service.MAX_COMMIT_ENTITIES``: the app renders a tappable chip per id,
# so an uncapped list is both a fat payload and a big layout pass. The honest
# count rides alongside as ``entity_count``, so the app says "+N more".
MAX_CONVERSATION_ENTITIES = 12


def is_uuid(value: str) -> bool:
    return bool(SESSION_UUID_RE.match((value or "").strip()))


def project_slug(project_dir: str) -> str:
    """Claude Code's transcript directory name for a project.

    Every non-alphanumeric character of the ABSOLUTE path becomes ``-``
    (verified for ``/``, ``_`` and ``.``).
    """
    return re.sub(r"[^A-Za-z0-9]", "-", project_dir or "")


def transcripts_root() -> Path:
    return Path.home() / ".claude" / "projects"


def codex_sessions_root() -> Path:
    return Path.home() / ".codex" / "sessions"


#: G253: how long one listing of Codex's session file NAMES answers "is this session still there" (a list of 200 rows
#: asks 200 times; Codex keeps one file per session under dated folders, so a name is found by listing, not by path).
CODEX_IDS_TTL_S = 30.0
_CODEX_IDS: tuple[float, str, frozenset[str]] = (0.0, "", frozenset())
_CODEX_ID_RE = re.compile(r"-([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\.jsonl$")


def codex_session_ids(root: Path | None = None) -> frozenset[str]:
    """The session ids Codex still holds a rollout file for (`rollout-<time>-<uuid>.jsonl`), by NAME only: the
    folders are listed, no file is opened or statted beyond the listing. Cached :data:`CODEX_IDS_TTL_S`."""
    import time

    global _CODEX_IDS
    base = root if root is not None else codex_sessions_root()
    now = time.monotonic()
    at, key, ids = _CODEX_IDS
    if key == str(base) and now - at < CODEX_IDS_TTL_S:
        return ids
    found: set[str] = set()
    try:
        for dirpath, _dirs, files in os.walk(base):
            for name in files:
                if name.startswith("rollout-") and (m := _CODEX_ID_RE.search(name)):
                    found.add(m.group(1).lower())
    except OSError:
        pass
    _CODEX_IDS = (now, str(base), frozenset(found))
    return _CODEX_IDS[2]


def default_transcript_exists(
    project_dir: str | None, session_id: str, *, root: Path | None = None
) -> bool:
    """True when a resumable transcript file exists for this session: Claude Code's (by project folder and id) or,
    G253, Codex's (by id among its session files' names).

    ``os.path.isfile`` (and, for Codex, a listing of names) ONLY — never opened, never parsed. Top-level only: a
    ``<uuid>/subagents/`` directory is a subagent's transcript store, not a
    session, and ``isfile`` rejects a directory for free.
    """
    if not is_uuid(session_id):
        return False
    if project_dir:
        base = root if root is not None else transcripts_root()
        if os.path.isfile(base / project_slug(project_dir) / f"{session_id}.jsonl"):
            return True
    return root is None and session_id.strip().lower() in codex_session_ids()


def _group(memory_path: Path) -> dict[str, dict]:
    """conversation id -> raw group state (INCLUDING project_dir).

    Built once per state of the episodes and entities folders (``bank_index.derived_over``): the join parses every
    page's claims, ~1.4 s on a 9,000-page bank, and ``/conversations/recent`` paid it on every request that was not a
    304 (2026-11-09). Callers read the groups and never change them."""
    if not private_store.exists(private_store.folder(memory_path)):
        return {}

    def build(episode_files, entity_files):
        # Speed 2026-12-04: the pages' half of the join is kept over `entities/` alone, so a captured turn (which
        # moves only `episodes/`) no longer re-parses every page's claims: 1.3 of 1.7 s of each `_state.md` rebuild on
        # an 8,800-file bank, once per turn while a conversation runs. Read here, after this build's own listing, so
        # it is never older than the generations the groups are kept under.
        links = bank_index.derived(memory_path, "entities", "conversation_links", _entity_links)
        return _build_groups(episode_files, entity_files, links=links)

    return bank_index.derived_over(memory_path, ("episodes", "entities"), "conversation_groups", build)


def _entity_links(entity_files) -> list[tuple[str, tuple, frozenset[str]]]:
    """Each page's ``(id, source_episodes, every session its claims were written in)``: what ties a page to a
    conversation, read once per state of ``entities/``."""
    out = []
    for f in entity_files:
        fm = f.frontmatter
        sessions = frozenset(sid for claim in parse_claims(f.body()) for sid in claim.all_session_ids())
        out.append((str(fm.get("id") or f.stem), tuple(fm.get("source_episodes", []) or []), sessions))
    return out


def _build_groups(episode_files, entity_files, *, links=None) -> dict[str, dict]:
    groups: dict[str, dict] = {}
    episode_conversation: dict[str, str] = {}

    for f in episode_files:
        fm = f.frontmatter
        session_id = str(fm.get("session_id") or "").strip()
        source_id = str(fm.get("source_id") or "").strip()
        conversation_id = session_id or source_id
        if not conversation_id:
            # Pre-G48 MCP episodes and every non-conversation capture
            # (bookmarks, RSS, media) simply don't appear. No backfill.
            continue

        episode_id = str(fm.get("id") or f.stem)
        episode_conversation[episode_id] = conversation_id

        group = groups.setdefault(
            conversation_id,
            {"conversation_id": conversation_id,
             "kind": "mcp" if session_id else "import",
             "entity_ids": set(),
             "episodes": []},
        )
        group["episodes"].append((str(fm.get("timestamp") or ""), episode_id, fm))

    for entity_id, source_episodes, claim_sessions in (links if links is not None else _entity_links(entity_files)):
        entity_conversations: set[str] = set()
        for ep_id in source_episodes:
            conversation_id = episode_conversation.get(ep_id)
            if conversation_id:
                entity_conversations.add(conversation_id)
        # PR #20 review fix: a direct `cicada_write_claim` against an
        # EXISTING entity never touches this entity's frontmatter
        # `source_episodes` (only page CREATION does), so an episode-less
        # write would otherwise never connect this conversation to the
        # entity it changed. The claim itself carries the writing session
        # (Claim.session_id, stamped by agentic_write.write_claim) — credit
        # it here, but only to a conversation that already has an episode
        # group (never manufacture a phantom conversation row from a claim
        # alone).
        # PR #20 round-2 review fix: a claim reinforced by a LATER
        # conversation restating the same fact carries every writing
        # session in `session_ids` (claim_reconciler._reinforce), not
        # just the first writer's scalar `session_id` — credit all of
        # them, via Claim.all_session_ids()'s back-compat merge.
        for sid in claim_sessions:
            if sid in groups:
                entity_conversations.add(sid)
        for conversation_id in entity_conversations:
            groups[conversation_id]["entity_ids"].add(entity_id)

    for group in groups.values():
        # Sort by (timestamp, episode id) so an episode without a timestamp
        # still lands deterministically instead of by filesystem order.
        group["episodes"].sort(key=lambda e: (e[0], e[1]))
        first_ts, _first_id, first_fm = group["episodes"][0]
        last_ts, _last_id, last_fm = group["episodes"][-1]

        group["title"] = sensitive_titles.title_shown(str(first_fm.get("title") or ""), first_fm) or "Untitled"
        group["first_seen"] = first_ts
        group["last_seen"] = last_ts
        group["episode_count"] = len(group["episodes"])
        group["origin"] = str(last_fm.get("origin") or "").strip()
        group["harness"] = next(
            (str(fm.get("harness") or "").strip()
             for _ts, _id, fm in group["episodes"] if str(fm.get("harness") or "").strip()),
            "",
        )
        group["source_keys"] = {source_overview.row_key(fm) for _ts, _id, fm in group["episodes"]}
        group["project_dir"] = next(
            (str(fm.get("project_dir") or "").strip()
             for _ts, _id, fm in group["episodes"] if str(fm.get("project_dir") or "").strip()),
            None,
        )
        del group["episodes"]

    return groups


def project_conversation(group: dict, *, transcript_exists) -> dict:
    """One group -> the public row. ``project_dir`` is deliberately dropped.

    Shared by ``aggregate_conversations`` (the list) and
    ``GET /conversations/{id}`` (the by-id lookup), so both serialise a
    conversation exactly the same way.
    """
    entity_ids = sorted(group["entity_ids"])
    return {
        "conversation_id": group["conversation_id"],
        "kind": group["kind"],
        "harness": group["harness"],
        "origin": group["origin"],
        "title": group["title"],
        "first_seen": group["first_seen"],
        "last_seen": group["last_seen"],
        "episode_count": group["episode_count"],
        "entity_ids": entity_ids[:MAX_CONVERSATION_ENTITIES],
        "entity_count": len(entity_ids),
        # RESERVED, always None in this slice. Nothing that writes memory
        # records a model against a conversation id: the only producer of a
        # ``session_id`` telemetry ref (MCP ``agentic_write``) has no model to
        # record, so any ledger join here would be a guaranteed-empty scan of
        # the whole ledger on every request. The field stays on the wire so the
        # app keeps decoding unchanged once engine calls carry session refs
        # (G49).
        "model": None,
        # Computed per request, NEVER cached or persisted: transcripts get
        # retention-cleaned behind our back.
        "resumable": bool(
            transcript_exists(group.get("project_dir"), group["conversation_id"])
        ),
    }


def aggregate_conversations(
    memory_path: Path,
    *,
    limit: int = 20,
    transcript_exists=default_transcript_exists,
    harness: str | None = None,
    origin: str | None = None,
    q: str | None = None,
) -> list[dict]:
    """Recent conversations, newest write first.

    Returns snake_case dicts matching ``schemas.ConversationSummary``'s field
    names (``CamelModel`` has ``populate_by_name=True``, so
    ``ConversationSummary(**row)`` just works). ``project_dir`` is NOT included
    — only the resume endpoint ever sees it.

    ``harness`` / ``origin`` (G124 R5) filter BEFORE the cap: the Sources
    page's per-harness list must never lose an older conversation to a page
    limit. ``harness`` names the overview's row (`source_overview.source_key`,
    the one partition), so a card's number and the list under it agree:
    ``"unknown"`` is an agent session that named no app, never every record
    with an empty harness field — a chat over Messages has its own row
    (ROR-109) — and a host's sessions list under the host (G228).

    ``q`` (G136, design §3.7/§3.9 item 4) is a title filter applied BEFORE
    the cap for the same reason: the Harness-conversations field filters the
    ≤ 200 rows it holds locally, and "beyond the cap" must mean the whole
    bank, not the next page. Every word of ``q`` must be a folded substring
    of the title (``text_fold.contains_all`` — case- and accent-blind, the
    app's QuickMatch normalisation). It runs on the raw groups, before
    ``project_conversation``, so a filtered-out row never costs its
    ``transcript_exists`` probe.
    """
    groups = _group(Path(memory_path))
    if q is not None and q.strip():
        groups = {
            cid: g for cid, g in groups.items() if text_fold.contains_all(g["title"], q)
        }
    if harness is not None:
        wanted = "harness:" + (harness or source_overview.UNKNOWN)
        groups = {cid: g for cid, g in groups.items() if wanted in g["source_keys"]}
    rows = [
        project_conversation(g, transcript_exists=transcript_exists)
        for g in groups.values()
    ]
    if origin is not None:
        rows = [r for r in rows if r["origin"] == origin]
    rows.sort(key=lambda r: (r["last_seen"], r["conversation_id"]), reverse=True)
    return rows[: max(1, int(limit or 20))]


def find_conversation(memory_path: Path, conversation_id: str) -> dict | None:
    """One conversation's raw group, INCLUDING ``project_dir``. ``None`` if unknown."""
    group = _group(Path(memory_path)).get((conversation_id or "").strip())
    if group is None:
        return None
    return dict(group)
