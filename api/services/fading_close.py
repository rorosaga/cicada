"""Ruling 105 (owner, 2026-12-07): what happens to a fading check, and to a "what is X?" whose name went quiet.

The settle rules themselves live in :mod:`inbox_tend` (``fading_closed``, ``fading_archived``, ``name_quiet``), engine-free
and undoable like every Sleep settle. This module holds what both ends share: the numbers, and the gate that keeps a
closed fading check from being raised again the next night while its page has not faded further
(:func:`held`, read by both of ``inbox_generator``'s decay writers).

- (1) A fading check about a person, project, skill, place (any type but the four below) that nobody answers closes
  itself after :data:`QUIET_DAYS`; the page stays as it is. It is asked again only when the page fades a further
  :data:`FADES_FURTHER` below where it stood when the check closed, or fades again after a later mention.
- (2) A fading check about a concept, tool, company or media page (:data:`ARCHIVE_TYPES`) is never asked: Sleep archives
  the page itself, undoably, and a later mention brings the page back (``conflict_resolver``'s recovery).
- (3) A "what is X?" about a name with no page, not said in any conversation for :data:`QUIET_DAYS`, is dropped (the
  person's own dismiss: nothing is written, the name stays in the conversations and the pending store, where recall
  finds it); Stage 2 raises it again when a conversation names it.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from api.services import markdown_parser

#: Days a fading check waits for the person before it closes (1), and days a name must go unsaid before its
#: "what is X?" is dropped (3).
QUIET_DAYS = 30
#: How much further a page must fade below where it stood when its check closed before it is asked again (1).
FADES_FURTHER = 0.1
#: The page types whose fading is never asked (2): Sleep archives them itself.
ARCHIVE_TYPES = frozenset({"concept", "tool", "company", "media"})
#: The settle rules (``inbox_tend.RULES``).
CLOSED = "fading_closed"
ARCHIVED = "fading_archived"
NAME_QUIET = "name_quiet"


def days_since(day: str | None, today: date | None = None) -> int | None:
    """Whole days from an ISO day (or timestamp) to today; ``None`` when it is not a day."""
    try:
        then = date.fromisoformat(str(day or "").strip()[:10])
    except ValueError:
        return None
    return ((today or date.today()) - then).days


def _closed(settled_dir: Path, wanted: set[str]) -> dict[str, tuple[float, str]]:
    """``{entity_id: (lowest confidence a closed check stood at, the day of that close)}`` for the wanted pages, from
    the settled records rule (1) left (``inbox/settled/``). One read of each record; most are skipped on their text."""
    out: dict[str, tuple[float, str]] = {}
    if not settled_dir.is_dir():
        return out
    for path in settled_dir.glob("inbox-*.md"):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if CLOSED not in text or "decay" not in text:
            continue
        try:
            fm = markdown_parser.parse(path).frontmatter
        except Exception:  # noqa: BLE001 — an unreadable record holds nothing back
            continue
        settled = fm.get("settled") if isinstance(fm.get("settled"), dict) else {}
        entity = str(fm.get("entity_id") or "")
        if str(fm.get("kind") or "") != "decay" or settled.get("rule") != CLOSED or entity not in wanted:
            continue
        try:
            conf = float(fm.get("priority"))
        except (TypeError, ValueError):
            continue
        day = str(settled.get("at") or "")[:10]
        prev = out.get(entity)
        if prev is None or conf < prev[0]:
            out[entity] = (conf, day)
    return out


def held(memory_path: Path, nudges: list[dict]) -> set[str]:
    """The pages whose ``decay_nudge`` raises no question this night: their check closed unanswered (1), no
    conversation has named them since, and none of this night's nudges takes them :data:`FADES_FURTHER` below where
    they stood then. An undone close is no longer a settled record, so it holds nothing."""
    lowest: dict[str, float] = {}
    for n in nudges:
        if n.get("action") != "decay_nudge":
            continue
        entity = str(n.get("id") or "")
        try:
            conf = float(n.get("new_confidence", 0) or 0)
        except (TypeError, ValueError):
            conf = 0.0
        if entity and (entity not in lowest or conf < lowest[entity]):
            lowest[entity] = conf
    if not lowest:
        return set()
    memory_path = Path(memory_path)
    closed = _closed(memory_path / "inbox" / "settled", set(lowest))
    out: set[str] = set()
    for entity, (conf, day) in closed.items():
        page = memory_path / "entities" / f"{entity}.md"
        try:
            said = str(markdown_parser.parse(page).frontmatter.get("last_referenced") or "")[:10] if page.exists() else ""
        except Exception:  # noqa: BLE001
            said = ""
        if said and day and said > day:
            continue   # mentioned since the close: a new fade, asked like any page
        if lowest[entity] > conf - FADES_FURTHER:
            out.add(entity)
    return out
