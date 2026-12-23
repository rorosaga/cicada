"""What Sleep's tail reads of each page, read once per version of the page (speed 2026-12-06).

Stages 5.5 (wikilink ``mentions`` edges), 5.6 (hubs and ``_index.md``) and 5.7 (claim edges) are bank-wide by design:
each output is a function of every page. Each used to parse every page again, in every batch: on the owner's memory
(10,700 pages) about 40 s of a one-conversation batch, a sixth of every batch of a 122-batch night. The per-batch page
cache (`markdown_parser.page_cache`) is dropped at each batch's end and on every admitted writer's release, so it rarely
served them.

So each page's part of those outputs is kept here, keyed on the page's own ``(mtime_ns, size)`` and, for a page whose
claims overflow into a ledger, the ledger's: the links its prose draws, its one-line summary, and the fields of its
claims that 5.7 reads. Its frontmatter comes from :mod:`bank_index`, which keeps it the same way. A batch then reads
only the pages that changed since the last one; the stages still combine every page, so their output is the one a
full read gives (proved on a copy of the owner's bank, byte for byte: ``docs/architecture/capture-and-sleep.md``).
Whether a claim is current is asked again on every read (it depends on the day), as ``graph_builder`` does.

A plain cycle reads every page afresh (:func:`full_read`, ``sleep_cycle._run_batch``). A drain does it once, at its end
and on every way out (:func:`audit`, ``sleep_cycle._audit_edges_safely``, since 2026-12-22; its first batch before): each
page answered from here is read again, and one that says something else (its content changed without its stamp moving)
is counted, dropped, and the edges and hubs written again. Kept across a restart in ``header_snapshot`` under a mark of the code that computes it. Process-local and
disposable (the derived-index rail): losing it costs one full read.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import sys
import threading
from pathlib import Path
from typing import Iterator, NamedTuple

from api.services import bank_index, markdown_parser, page_ledgers


class PageTail(NamedTuple):
    """One page version's part of the tail. Builtins and dates only (``header_snapshot`` keeps it)."""
    #: The display names of its ``[[wikilinks]]``, in order (``wikilink_resolver.extract_wikilinks``).
    links: tuple
    #: ``hub_builder._one_line_summary`` of its body.
    summary: str
    #: One per claim of its fence and ledger, in order: ``graph_builder.edge_fields`` (``None`` when the claims could
    #: not be read; 5.7 then fails as a parse error would have made it).
    facts: tuple | None


#: abspath -> (page mtime_ns, page size, ledger stamp | None, PageTail). Bounded: a bank switch or a mass rewrite simply
#: refills it.
_READS: dict[str, tuple[int, int, tuple | None, PageTail]] = {}
_READS_MAX = 65536
#: The pages answered from ``_READS`` since the last :func:`audit`.
_SERVED: set[str] = set()
_LOCK = threading.Lock()
#: Set by :func:`full_read`: what the block has read afresh (page paths, and ``("bank", path)`` for a bank whose headers
#: it re-read). A page is read afresh once a block, then served like any other read (the three stages share it).
_FULL: contextvars.ContextVar[set | None] = contextvars.ContextVar("tail_reads_full", default=None)
#: Pages read (not served from what was kept) since the process started: for tests and the timing note.
reads = 0


@contextlib.contextmanager
def full_read() -> Iterator[None]:
    """Within the block, every page is read afresh, once: the tail's full rebuild. The headers too (``bank_index``)."""
    token = _FULL.set(set())
    try:
        yield
    finally:
        _FULL.reset(token)


def pages(memory_path: Path) -> Iterator[tuple[str, dict, PageTail]]:
    """``(id, frontmatter, PageTail)`` for every page of ``memory_path/entities`` a parse can read, in file-name order
    — the pages ``markdown_parser.parse`` would have returned, each read only if it changed. The frontmatter is
    ``bank_index``'s own: never mutate it."""
    memory_path = Path(memory_path)
    _keep_once()
    fresh = _FULL.get()
    if fresh is not None and ("bank", str(memory_path)) not in fresh:
        fresh.add(("bank", str(memory_path)))
        bank_index.invalidate(memory_path)
    for entry in bank_index.files(memory_path, "entities"):
        got = _read(entry)
        if got is not None:
            yield entry.stem, got[0], got[1]


def _ledger_stamp(path: str, frontmatter: dict) -> tuple | None:
    if not (isinstance(frontmatter, dict)
            and (markdown_parser._LEDGER_STAMP in frontmatter or markdown_parser._FACTS_STAMP in frontmatter)):
        return None
    from api.services import page_ledgers

    out: list = []
    for ledger in page_ledgers.paths(path):
        try:
            st = os.stat(ledger)
        except OSError:
            out.append("absent")
        else:
            out += (st.st_ino, st.st_mtime_ns, st.st_size)
    return tuple(out)


def _read(entry) -> tuple[dict, PageTail] | None:
    global reads
    path = str(entry.path)
    fm = entry.frontmatter
    ledger = _ledger_stamp(path, fm)
    fresh = _FULL.get()
    if fresh is None or path in fresh:
        with _LOCK:
            hit = _READS.get(path)
        if hit is not None and hit[0] == entry.mtime_ns and hit[1] == entry.size and hit[2] == ledger:
            if fresh is None:
                with _LOCK:
                    _SERVED.add(path)
            return fm, hit[3]
    try:
        content = entry.path.read_text(encoding="utf-8")
        st = os.stat(entry.path)
    except OSError:
        return None
    if (st.st_mtime_ns, st.st_size) == (entry.mtime_ns, entry.size):
        try:
            body = markdown_parser.body_of(entry.path, content, fm)
        except Exception:  # noqa: BLE001 - a page a parse could not read is skipped, as before
            return None
        keep = True
    else:   # moved since it was listed: read whole, as a parse would, and keep nothing
        try:
            parsed = markdown_parser.parse(entry.path)
        except Exception:  # noqa: BLE001
            return None
        fm, body, keep = parsed.frontmatter or {}, parsed.body, False
    tail = _tail_of(body)
    reads += 1
    if fresh is not None:
        fresh.add(path)
    if keep and _ledger_stamp(path, fm) == ledger:
        with _LOCK:
            if len(_READS) >= _READS_MAX:
                _READS.clear()
            _READS[path] = (entry.mtime_ns, entry.size, ledger, tail)
            _SERVED.discard(path)
    return fm, tail


def _tail_of(body: str) -> PageTail:
    from api.services.claims import parse_claims
    from api.services.graph_builder import edge_fields
    from api.services.hub_builder import _one_line_summary
    from api.services.wikilink_resolver import extract_wikilinks

    try:
        facts = tuple(edge_fields(c) for c in parse_claims(body))
    except Exception:  # noqa: BLE001 - 5.7 fails on this page as its parse did
        facts = None
    return PageTail(tuple(extract_wikilinks(body)), _one_line_summary(body), facts)


def owed(memory_path: Path) -> bool:
    """Was any page of this bank answered from what is kept since the last :func:`audit`?"""
    from api.services import claim_reads

    prefix = os.path.join(str(memory_path), "entities") + os.sep
    with _LOCK:
        served = set(_SERVED)
    cache = markdown_parser.open_page_cache()
    # A run that ends before its tail may have been answered by its page cache alone.
    pages = set(cache.served) if cache is not None and cache.run_long else set()
    return any(p.startswith(prefix) for p in served | claim_reads.served() | pages)


def audit(memory_path: Path) -> tuple[int, int]:
    """Read again every page answered from what is kept since the last audit: ``(pages read, pages that say something
    else than what was kept)``. One read a page checks every store a run answers from: this one, the headers
    (``bank_index``), the claims (`claim_reads`) and the run's parsed pages (`markdown_parser.page_cache`, when one is
    open). A page that differs is forgotten by each, so the next reader has it as it is. A page whose stamp moved since
    is no difference: the next reader reads it anyway."""
    from api.services import claim_reads

    memory_path = Path(memory_path)
    prefix = os.path.join(str(memory_path), "entities") + os.sep
    cache = markdown_parser.open_page_cache()
    with _LOCK:
        served = {p for p in _SERVED if p.startswith(prefix)}
    claims_served, pages_served = claim_reads.served(), set(cache.served) if cache is not None else set()
    checked, stale = 0, []
    for entry in bank_index.files(memory_path, "entities"):
        path = str(entry.path)
        if path not in served and path not in claims_served and path not in pages_served:
            continue
        with _LOCK:
            hit = _READS.get(path) if path in served else None
        if hit is not None and ((hit[0], hit[1]) != (entry.mtime_ns, entry.size)
                                or hit[2] != _ledger_stamp(path, entry.frontmatter)):
            hit = None
        checked += 1
        try:
            parsed = markdown_parser.parse_afresh(entry.path)
            same = _same_header(entry.frontmatter, parsed.frontmatter) and (hit is None or _tail_of(parsed.body) == hit[3])
            if path in claims_served:
                same = not claim_reads.differs(path, parsed) and same
            if path in pages_served:
                same = not cache.differs(path, parsed) and same
        except Exception:  # noqa: BLE001 - no longer readable: not what was kept
            same = False
        if not same:
            st = _stamp_of(entry.path)
            if st == (entry.mtime_ns, entry.size):   # rewritten while it was read: the next reader sees that itself
                stale.append(path)
    with _LOCK:
        for path in stale:
            _READS.pop(path, None)
        _SERVED.difference_update(served)
    if stale:
        bank_index.forget(memory_path, [f"entities/{os.path.basename(p)}" for p in stale])
    return checked, len(stale)


def _same_header(kept: dict, whole: dict) -> bool:
    """Is ``kept`` (``bank_index``'s, which leaves out two long blocks) the header of a page read whole? A whole read
    also marks which ledger it folded in (``claims_ledger``'s ``read``): the parse's own mark, not the file's."""
    def of(fm: dict) -> dict:
        out = {k: v for k, v in dict.items(fm) if k not in ("turns", markdown_parser.PROVENANCE)}
        if isinstance(out.get("claims_ledger"), dict):
            out["claims_ledger"] = {k: v for k, v in out["claims_ledger"].items() if k != "read"}
        return out
    return of(kept) == of(whole)


def _stamp_of(path: Path) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def clear() -> None:
    with _LOCK:
        _READS.clear()
        _SERVED.clear()


def _reads_of(bank: str) -> dict:
    """For ``header_snapshot``: this bank's reads at the version each page still has."""
    prefix = os.path.join(bank, "entities") + os.sep
    listed = bank_index.listing(Path(bank), "entities")
    with _LOCK:
        return {k: (m, n, led, tuple(t)) for k, (m, n, led, t) in _READS.items()
                if k.startswith(prefix) and tuple(listed.get(os.path.basename(k)) or ()) == (m, n)}


def _seed_reads(bank: str, data: dict) -> None:
    """Back after a restart. Safe as it stands: :func:`_read` uses an entry only at its file's stamps."""
    prefix = os.path.join(bank, "entities") + os.sep
    with _LOCK:
        for key, row in data.items():
            if not (isinstance(key, str) and key.startswith(prefix) and isinstance(row, tuple) and len(row) == 4):
                continue
            mtime_ns, size, ledger, tail = row
            if isinstance(tail, tuple) and len(tail) == 3:
                _READS.setdefault(key, (mtime_ns, size, ledger, PageTail(*tail)))


_KEPT = False


def _keep_once() -> None:
    """Registered on first use, not at import: the modules its mark names import this one."""
    global _KEPT
    if not _KEPT:
        _KEPT = True
        _keep_across_restarts()


def _keep_across_restarts() -> None:
    from api.services import claims, claims_ledger, facts_ledger, graph_builder, header_snapshot, hub_builder, wikilink_resolver

    header_snapshot.keep("tail_reads.pages", _reads_of, _seed_reads,
                         header_snapshot.code_mark(sys.modules[__name__], claims, claims_ledger, facts_ledger, graph_builder,
                                                   hub_builder, wikilink_resolver, markdown_parser))
