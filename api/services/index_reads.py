"""What each page and conversation puts in the vector indexes, built once per version of it (speed win 1, 2026-12-22).

Sleep syncs three vector tables after every batch. Each sync used to read, parse, cut and hash every page twice and every
conversation once to find the handful that changed: on a made-up memory of the owner's size (14,850 pages, 16,300
conversations) about two thirds of the index step.

So a digest of the rows a document gives is kept here under its **signature**: every input of those rows that can move.
A document whose signature still holds, and whose rows in the table still digest the same, is not read again. The table
is compared in full every time, so a row another writer changed, dropped or left behind is found as it always was; only
the reading of unchanged files is saved.

A signature is more than the file's own stamp:

- a page: its stamp, both ledgers' (``claims_ledger``, ``facts_ledger``), its held decay state (``decay_held``), the text
  mode, and for a saved thing why it was saved, which lives in other files (:func:`reason_signature`);
- a page's claims: the same stamps, and the day (whether a claim is current depends on it);
- a conversation: its stamp and the layout it is cut with.

An input missing from that list would leave an old row in the table. :func:`audit` is the check: at the end of every run,
whichever way it ended (``sleep_cycle.run``), each document answered from here since the last audit is built afresh, a
difference is counted and the table repaired. The count must be 0. Process-local and disposable (the derived-index rail):
a process that dies loses it, and the next one builds every document again.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import os
import threading
from pathlib import Path
from typing import Callable, Iterable, Iterator

#: (bank, kind) -> {document: ((its stamps, what else its rows rest on), digest of its rows)}.
_KEPT: dict[tuple[str, str], dict[str, tuple]] = {}
#: (bank, kind) -> the documents answered from ``_KEPT`` since the last audit.
_SERVED: dict[tuple[str, str], set[str]] = {}
_BANKS_MAX = 3
_LOCK = threading.Lock()
#: Documents built (not answered from what was kept) since the process started: for tests and the timing note.
builds = 0


class Audit:
    """One end-of-run pass: how many documents it built again and how many gave other rows than were kept."""

    def __init__(self) -> None:
        self.checked = 0
        self.differences = 0


_AUDIT: contextvars.ContextVar[Audit | None] = contextvars.ContextVar("index_reads_audit", default=None)


@contextlib.contextmanager
def audit() -> Iterator[Audit]:
    """Within the block, a document answered from memory since the last audit is built afresh and compared."""
    found = Audit()
    token = _AUDIT.set(found)
    try:
        yield found
    finally:
        _AUDIT.reset(token)


def owed(memory_path: Path) -> bool:
    """Was any document of this bank answered from memory since the last audit?"""
    with _LOCK:
        return any(names for (bank, _kind), names in _SERVED.items() if bank == str(memory_path))


def clear() -> None:
    with _LOCK:
        _KEPT.clear()
        _SERVED.clear()


def digest(rows: Iterable[tuple[str, str, str]]) -> bytes:
    """The identity of a document's ``(key, text hash, metadata JSON)`` rows, whatever order they come in."""
    h = hashlib.blake2b(digest_size=16)
    for row in sorted(rows):
        for part in row:
            data = part.encode("utf-8", "surrogatepass")
            h.update(b"%d:" % len(data))
            h.update(data)
    return h.digest()


#: How a row's key names its document (``vector_index``: ``<page>``, ``<page>:<claim>``, ``<conversation>#<passage>``).
_DOC_OF: dict[str, Callable[[str], str]] = {
    "entities": lambda key: key,
    "claims": lambda key: key.split(":", 1)[0],
    "episodes": lambda key: key.rsplit("#", 1)[0],
}


def by_document(kind: str, table: dict[str, tuple[int, str, str]]) -> dict[str, list[tuple[str, str, str]]]:
    """The table's rows grouped by document: ``{document: [(key, hash, metadata JSON)]}``."""
    doc_of = _DOC_OF[kind]
    out: dict[str, list[tuple[str, str, str]]] = {}
    for key, (_rowid, hash_, metadata) in table.items():
        out.setdefault(doc_of(key), []).append((key, hash_, metadata))
    return out


def rows(memory_path: Path, kind: str, documents: dict[str, tuple], build: Callable[[str], tuple[list, tuple | None]],
         table: dict[str, tuple[int, str, str]] | None,
         rests_on: Callable[[tuple], tuple | None] | None = None) -> list[tuple[str, str | None, str, str]]:
    """Every document's rows, ``(key, text, metadata JSON, text hash)``, in the order of ``documents``.

    ``documents``: ``{document: its stamps}``, taken before any is read, so a change during a read shows at the next
    sync. ``build(document)`` reads it: its rows, and what they rest on beyond the stamps (``None`` for nothing);
    ``rests_on(that)`` says what it would be now. ``table``: the rows stored now, ``None`` for a table that has to be
    built whole. A document answered from memory gives the table's own rows with ``text`` ``None``: they are stored
    already."""
    global builds
    slot = (str(memory_path), kind)
    check = _AUDIT.get()
    with _LOCK:
        kept = dict(_KEPT.get(slot) or {})
        served = set(_SERVED.get(slot) or ())
    stored = by_document(kind, table) if table is not None else {}
    out: list[tuple[str, str | None, str, str]] = []
    now: dict[str, tuple] = {}
    for doc, stamps in documents.items():
        had = kept.get(doc)
        same = had is not None and had[0][0] == stamps and (
            had[0][1] is None or (rests_on is not None and rests_on(had[0][1]) == had[0][1]))
        if same and table is not None and not (check is not None and doc in served):
            mine = stored.get(doc) or []
            if digest(mine) == had[1]:
                out.extend((key, None, metadata, hash_) for key, hash_, metadata in mine)
                now[doc] = had
                if check is None:   # the audit's own answers are for documents built since the last one: nothing owed
                    served.add(doc)
                continue
        made, further = build(doc)
        builds += 1
        out.extend(made)
        found = digest((key, hash_, metadata) for key, _text, metadata, hash_ in made)
        if check is not None and doc in served:
            check.checked += 1
            check.differences += int(same and found != had[1])
        served.discard(doc)
        now[doc] = ((stamps, further), found)
    with _LOCK:
        for bank in list(dict.fromkeys(b for b, _k in _KEPT if b != slot[0]))[:-(_BANKS_MAX - 1)]:
            for other in [k for k in _KEPT if k[0] == bank]:
                _KEPT.pop(other, None)
                _SERVED.pop(other, None)
        _KEPT[slot] = now
        _SERVED[slot] = served & now.keys()
    return out


def page_stamps(entities_dir: Path) -> dict[str, tuple]:
    """``{page file name: (its stamp, its claims ledger's, its facts ledger's)}``, one listing of the folder, by name."""
    from api.services import bank_index, private_store

    claims_suffix, facts_suffix = bank_index.LEDGER_SUFFIXES
    listed = private_store.listing(entities_dir, (".md", claims_suffix, facts_suffix))
    return {name: (listed[name], listed.get(name[:-3] + claims_suffix), listed.get(name[:-3] + facts_suffix))
            for name in sorted(n for n in listed if n.endswith(".md"))}


class Reasons:
    """Why each saved thing was saved, as an input of its page's row (``saved_join.page_reason``), over one sync."""

    def __init__(self, memory_path: Path) -> None:
        from api.services import private_store, save_folders

        self.memory_path = Path(memory_path)
        folder = private_store.folder(self.memory_path)
        self.episodes = private_store.listing(folder, (".md",)) if folder.exists() else {}
        try:
            st = os.stat(self.memory_path / save_folders.STORE)
            self.folders: tuple | None = (st.st_mtime_ns, st.st_size)
        except OSError:
            self.folders = None

    def signature(self, frontmatter: dict | None, reason: str) -> tuple | None:
        """What the ``reason`` of a page with this frontmatter rests on; ``None`` for a page that takes none. A save the
        person answered about, or whose link they wrote elsewhere, reads further files (a project's name, the quoted
        conversation), so its reason is asked again at every sync; any other rests on its own conversations and the
        folders' reasons alone."""
        from api.services import bank_index, saved_join, saved_why

        if not isinstance(frontmatter, dict) or frontmatter.get("type") != "media":
            return None
        episodes = tuple(str(e or "") for e in frontmatter.get("source_episodes") or [])
        further = False
        for ep in episodes:
            f = bank_index.file(self.memory_path, "episodes", f"{ep}.md") if ep.startswith("ep_") else None
            fm = f.frontmatter if f is not None and isinstance(f.frontmatter, dict) else {}
            further = further or bool(saved_why.records_of(fm)) or bool(fm.get(saved_join.SAID_KEY))
        if further:
            return ("asked", episodes, reason)
        return ("held", episodes, self._stamps(episodes))

    def _stamps(self, episodes: tuple) -> tuple:
        return (self.folders, *(self.episodes.get(f"{ep.strip()}.md") for ep in episodes))

    def now(self, kept: tuple) -> tuple:
        """The signature ``kept`` would have now."""
        from api.services import saved_join

        how, episodes, _was = kept
        if how == "held":
            return (how, episodes, self._stamps(episodes))
        return (how, episodes, saved_join.page_reason(self.memory_path, {"type": "media", "source_episodes": list(episodes)}))
