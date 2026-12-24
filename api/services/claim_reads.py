"""Each page's claims, parsed once per version of the page (speed 2026-12-07).

Stage 5.56 reconciles a batch's claims against every page's ``claims`` fence (``claim_pipeline``), and used to parse
every page again for it in every batch: on the owner's memory (10,700 pages, 27k claims) about 20 s of each batch of a
night (live log, 6 Dec), the per-batch page cache (`markdown_parser.page_cache`) being cold by then. Most of those pages
had not changed since the batch before.

So each page's parsed claims are kept here, keyed on the page's own ``(st_ino, st_mtime_ns, st_size)`` and, for a page
whose claims overflow into a ledger, the ledger's (absent counts as a stamp) — the discipline of
`markdown_parser.load_yaml_file` and `tail_reads`. A batch parses only the pages that changed since the last one; every
page is still offered to the reconciler, so its output is the one a full read gives. Every caller gets its own copy (a
pickle round trip): Stage 3 edits the claims it is handed in place (decay, supersede), and never edits what the next
caller reads.

A plain cycle parses every page afresh (:func:`full_read`, ``sleep_cycle._run_batch``); a drain checks every page once, at
its end, with the tail's (:func:`differs`, `tail_reads.audit`): a page whose content changed without its stamp moving (an
in-place rewrite of the same size within one clock tick, never a write through ``markdown_parser``, which replaces the
file) is found the same night. Process-local and disposable (the derived-index rail): losing
it costs one full read.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import pickle
import threading
from pathlib import Path
from typing import Iterator

from api.services import markdown_parser

#: abspath -> (page stamp, ledger stamp | None, pickled ``list[Claim]``). Bounded: a bank switch or a mass rewrite
#: simply refills it.
_READS: dict[str, tuple[tuple, tuple | None, bytes]] = {}
_READS_MAX = 65536
#: The pages answered from ``_READS`` since the last `tail_reads.audit`.
_SERVED: set[str] = set()
_LOCK = threading.Lock()
#: Set by :func:`full_read`: the pages the block has read afresh. A page is read afresh once a block, then served like
#: any other read.
_FULL: contextvars.ContextVar[set | None] = contextvars.ContextVar("claim_reads_full", default=None)
#: Pages parsed (not served from what was kept) since the process started: for tests and the timing note.
reads = 0


@contextlib.contextmanager
def full_read() -> Iterator[None]:
    """Within the block, every page is parsed afresh, once."""
    token = _FULL.set(set())
    try:
        yield
    finally:
        _FULL.reset(token)


def _stamp(path: str) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _ledger_path(path: str) -> str:
    from api.services import claims_ledger

    return os.fspath(claims_ledger.path_for(Path(path)))


def _ledger_now(path: str) -> tuple:
    """The page's ledger stamp; ``("absent",)`` when there is none."""
    return _stamp(_ledger_path(path)) or ("absent",)


def page_claims(filepath: Path | str):
    """``parse_claims(markdown_parser.parse(filepath).body)`` (the ledger folded in), as the caller's own list; ``None``
    where that parse raises, or the page is gone."""
    return _page_claims(filepath)[0]


def _page_claims(filepath: Path | str) -> tuple[list | None, bytes | None]:
    """The page's claims as the caller's own list, and the pickle they were copied from (``None`` when there is none:
    see :func:`unchanged`)."""
    from api.services.claims import parse_claims

    global reads
    path = os.path.abspath(os.fspath(filepath))
    stamp = _stamp(path)
    if stamp is None:
        return None, None
    fresh = _FULL.get()
    if fresh is None or path in fresh:
        with _LOCK:
            hit = _READS.get(path)
        if hit is not None and hit[0] == stamp and (hit[1] is None or hit[1] == _ledger_now(path)):
            if fresh is None:
                with _LOCK:
                    _SERVED.add(path)
            return pickle.loads(hit[2]), hit[2]
    ledger_before = _ledger_now(path)   # taken BEFORE the read: a later change re-parses
    try:
        parsed = markdown_parser.parse(Path(path))
    except Exception:  # noqa: BLE001 - a page a parse cannot read is skipped, as it always was
        return None, None
    claims = parse_claims(parsed.body)
    reads += 1
    if fresh is not None:
        fresh.add(path)
    has_ledger = isinstance(parsed.frontmatter, dict) and markdown_parser._LEDGER_STAMP in parsed.frontmatter
    ledger = ledger_before if has_ledger else None
    try:
        data = pickle.dumps(claims, protocol=pickle.HIGHEST_PROTOCOL)
    except (pickle.PicklingError, TypeError, AttributeError):
        return claims, None
    if _stamp(path) == stamp and (ledger is None or _ledger_now(path) == ledger):
        with _LOCK:
            if len(_READS) >= _READS_MAX:
                _READS.clear()
            _READS[path] = (stamp, ledger, data)
    return pickle.loads(data), data   # the kept bytes stay the read's own, never the caller's


def bank_claims(memory_path: Path, *, versions: dict | None = None) -> dict:
    """``{page stem: [Claim]}`` for every ``entities/*.md`` a parse can read, in file-name order: what
    ``claim_pipeline._load_existing_claims_by_subject`` always returned, each page parsed only if it changed.
    ``versions``, when given, gets each page's version as read, for :func:`unchanged`."""
    entities_dir = Path(memory_path) / "entities"
    by_subject: dict = {}
    if not entities_dir.exists():
        return by_subject
    for filepath in sorted(entities_dir.glob("*.md")):
        claims, data = _page_claims(filepath)
        if claims is not None:
            by_subject[filepath.stem] = claims
            if versions is not None:
                versions[filepath.stem] = data
    return by_subject


def unchanged(claims: list, version: bytes | None) -> bool:
    """True when ``claims`` are still exactly the version :func:`bank_claims` handed out: they pickle to the same bytes,
    so every field of every claim is as read (the same bytes load to the same state). Bytes that differ say nothing (a
    transient mark, a field set to the value it had): the caller then compares the claims as it always did. One C-level
    dump a page, against a ``to_dict`` per claim: what lets a batch skip the pages Stage 3 did not touch."""
    if version is None:
        return False
    try:
        return pickle.dumps(claims, protocol=pickle.HIGHEST_PROTOCOL) == version
    except (pickle.PicklingError, TypeError, AttributeError):
        return False


def version_of(claims: list) -> bytes | None:
    """``claims`` as a version (:func:`unchanged`, :func:`as_read`); ``None`` when they do not pickle."""
    try:
        return pickle.dumps(claims, protocol=pickle.HIGHEST_PROTOCOL)
    except (pickle.PicklingError, TypeError, AttributeError):
        return None


def as_read(version: bytes | None) -> list | None:
    """The claims of a version as read, as ``Claim.to_dict`` rows; ``None`` without one."""
    if version is None:
        return None
    return [c.to_dict() for c in pickle.loads(version)]


def served() -> set[str]:
    with _LOCK:
        return set(_SERVED)


def differs(path: str, parsed) -> bool:
    """Do the claims kept for the page at ``path`` differ from those of ``parsed``, read just now? Ones that do are
    forgotten. Claims kept under another stamp are never served, so they are no difference."""
    from api.services.claims import parse_claims

    with _LOCK:
        _SERVED.discard(path)
        hit = _READS.get(path)
    if hit is None or hit[0] != _stamp(path) or (hit[1] is not None and hit[1] != _ledger_now(path)):
        return False
    if [c.to_dict() for c in pickle.loads(hit[2])] == [c.to_dict() for c in parse_claims(parsed.body)]:
        return False
    with _LOCK:
        _READS.pop(path, None)
    return True


def clear() -> None:
    with _LOCK:
        _READS.clear()
        _SERVED.clear()
