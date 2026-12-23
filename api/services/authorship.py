"""Whose words an episode holds, read from its own record — the ONE value every evidence reader passes as ``override``.

Two answers existed before this module, and every reader read only the first:

* **Declared** (R-F2 / R-LS7): an episode's ``evidence_kind`` — ``user`` (a watched folder's own files, a reminder, a
  Notion page of the person's) or ``assistant`` (someone else's words: a shared list, a relayed app's turn, an agent's
  memory note, a day of traces). It wins.
* **A saved item** (2026-10-29, :data:`evidence.SAVE_KIND`): a bookmark, a saved link, a saved-list post, a feed item,
  a watched day, a tab group, a calendar entry. Its body is the page's own words — the title, the site, the
  description Cicada fetched — with the person's own reason or note in its own section (``evidence.PERSON_SECTIONS``).
  A save carries no turn marker, so before this R4's default read the WHOLE save as the person's writing: a fetched
  description of four paragraphs was four "exchanges in the person's own words" (promotion), and a span in it was
  labelled ``user`` (``evidence.speaker_kind``) — which ruling 42, the Contacts-card rule and ``web_context``'s
  protection all read as the person's. Derived on read, never stored, so no existing episode is rewritten and every
  reader agrees from its next read.

* **An agent's saved note** (ruling 50, owner 2026-10-29, :data:`evidence.AGENT_KIND`): an episode an agent wrote
  through a tool door — ``cicada_save_episode`` over stdio (``source: mcp``), the remote connector (``mcp-remote``),
  or the command line from an agent's shell (``cli`` with the harness or session it ran in). It has no turn marker,
  so before this R4's default read it as the person's own writing: it counted toward promotion, its spans were
  ``user`` evidence, and agent notes minted event pages. Its words are the agent's now — every span the markers would
  give the person is ``assistant`` and Stage 1 gives a claim resting on it the agent as observer
  (``entity_extractor.assistant_observer``). The person's own ``cicada save`` in their own terminal (no harness, no
  session) stays theirs. Derived on read like a saved item, so the existing notes read right on the next run.

What makes an episode a saved item is the episode's own record, never what a line says: the saving door's
``media_entity_id`` or ``url``, or a saving door's ``origin``/``source`` (:func:`saved_origin`, the list
``inbox_tend`` already used to keep a saved page's title from counting as the person's words).

* **Turns another agent typed** (2026-12-21, :class:`evidence.AgentTurns`): in a captured session, the ``user:`` lines
  the episode's record says an agent wrote (`who_typed`): ``assistant``, while the person's own turns stay theirs.
"""
from __future__ import annotations

import functools

from api.services import who_typed
from api.services.evidence import AGENT_KIND, SAVE_KIND, AgentTurns

#: Where something saved comes from (a bookmark, a saved post, a feed, a watch or web history, a read page): its text
#: is the page's, not the person's — a name in its title, link or byline is never "their own words".
SAVED_ORIGINS = frozenset({"bookmark", "saved-link", "media", "rss", "pdf", "ingest", "watch-history",
                           "watch-history-month", "video-watch", "page-read", "profile-read", "web-check",
                           "source-check", "web-history", "safari-tab", "chrome-tab-group", "tab-group",
                           # G39/G233: a book's record in Apple Books or a Goodreads shelf — the book's words and the
                           # library's fields; the person's notes and review sit under ``## User note``.
                           "apple-books", "goodreads",
                           # 2026-12-01: a picture the person saved from their phone (``saved_images``): the reason is
                           # theirs, the text in the picture is the picture's.
                           "saved-image"})
SAVED_SUFFIXES = ("-bookmark", "-bookmarks", "-saved", "-history", "-likes", "-playlist", "-tab", "-tabs")


@functools.cache
def _saving_doors() -> frozenset[str]:
    from api.services import source_overview   # the catalog is fixed at import; read once

    return SAVED_ORIGINS | {o for spec in source_overview.CATALOG if spec.kind in ("browser", "social", "feed")
                            for o in spec.origins}


def saved_origin(tag) -> bool:
    """Whether an episode's ``origin`` or ``source`` is a saving door (a bookmark, a saved post, a feed, a history):
    what came through it is the saved page's text, not something the person said."""
    t = str(tag or "").strip().lower()
    if not t:
        return False
    return t in _saving_doors() or t.endswith(SAVED_SUFFIXES)


def is_saved(fm: dict | None) -> bool:
    """A saved item, by its own record: the saving door's page link (``media_entity_id``, ``url``) or a saving door's
    ``origin``/``source``."""
    if not isinstance(fm, dict):
        return False
    if fm.get("media_entity_id") or fm.get("url"):
        return True
    return any(saved_origin(fm.get(k)) for k in ("origin", "source"))


#: The ``source`` of a note an agent saved through a tool door (``mcp_tools.save_episode``): stdio, remote, the CLI.
AGENT_SAVE_SOURCES = frozenset({"mcp", "mcp-remote", "cli"})


def agent_saved(fm: dict | None) -> bool:
    """An agent's saved note, by its own record (ruling 50): a tool door's ``source``; for the command line, only when
    the record names the harness or session whose shell ran it — the person's own terminal names neither."""
    if not isinstance(fm, dict):
        return False
    source = str(fm.get("source") or "").strip().lower()
    if source not in AGENT_SAVE_SOURCES:
        return False
    if source != "cli":
        return True
    harness = str(fm.get("harness") or "").strip().lower()
    return bool(str(fm.get("session_id") or "").strip() or (harness and harness != "unknown"))


def of(fm: dict | None) -> str | None:
    """The ``override`` for an episode: its declared ``evidence_kind``, else :data:`evidence.AGENT_KIND` for an agent's
    saved note, else :data:`evidence.SAVE_KIND` for a saved item, else :class:`evidence.AgentTurns` for a captured
    session another agent typed into (`who_typed`), else ``None`` (the turn markers decide, R4)."""
    if not isinstance(fm, dict):
        return None
    declared = str(fm.get("evidence_kind") or "").strip()
    if declared:
        return declared
    if agent_saved(fm):
        return AGENT_KIND
    if is_saved(fm):
        return SAVE_KIND
    return AgentTurns.of(who_typed.stored(fm))


#: The key Sleep's episode dict carries :func:`of` under (``sleep_cycle``), read from the whole frontmatter.
KEY = "words_of"


def of_episode(episode: dict | None) -> str | None:
    """:func:`of` for an episode dict (Sleep's, an ``inbox_tend`` conversation): the value Sleep read from the whole
    frontmatter when it carries one, else what the dict itself holds."""
    if isinstance(episode, dict) and KEY in episode:
        return episode[KEY]
    return of(episode)
