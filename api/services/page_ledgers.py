"""The files beside an entity page that are part of it: its claims ledger (``claims_ledger``) and its facts ledger
(``facts_ledger``). A page and its ledgers are one unit: committed, restored, renamed, deleted and watched together, since a
page write moves lines between them. One list, so a caller that handles a page's files never names a suffix itself."""
from __future__ import annotations

from pathlib import Path

from api.services import claims_ledger, facts_ledger

SUFFIXES: tuple[str, ...] = (claims_ledger.SUFFIX, facts_ledger.SUFFIX)


def rels(rel: str) -> list[str]:
    """The ledgers of a memory-relative ``entities/<id>.md``, there or not; ``[]`` for any other path."""
    rel = str(rel)
    if rel.startswith("entities/") and rel.endswith(".md") and rel.count("/") == 1:
        return [rel[:-3] + suffix for suffix in SUFFIXES]
    return []


def files(page_id: str) -> list[str]:
    """Every file of one page, memory-relative: the page first."""
    rel = f"entities/{page_id}.md"
    return [rel, *rels(rel)]


def page_of(rel: str) -> str | None:
    """``entities/<id>.md`` for one of its ledgers, else ``None``."""
    rel = str(rel)
    if rel.startswith("entities/") and rel.count("/") == 1:
        for suffix in SUFFIXES:
            if rel.endswith(suffix):
                return rel[:-len(suffix)] + ".md"
    return None


def paths(page) -> list[Path]:
    page = Path(page)
    return [page.with_name(page.stem + suffix) for suffix in SUFFIXES]


def is_ledger(name: str) -> bool:
    return str(name).endswith(SUFFIXES)


def with_ledgers(memory_path, rels_, *, existing_only: bool = False) -> list[str]:
    """``rels_`` with each page's ledgers after it: always when they exist on disk; otherwise only when ``existing_only`` is
    false (a commit records a removal, a footprint an absence)."""
    out: list[str] = []
    for rel in rels_:
        out.append(rel)
        out += [r for r in rels(rel) if not existing_only or (Path(memory_path) / r).exists()]
    return list(dict.fromkeys(out))


def remove(page) -> list[str]:
    """Delete a page's ledgers, after what they held went elsewhere (a merged-away page): the removed ones, memory-relative.
    Inside a Sleep settle each removal is reported (`settle_guard`): a settle that fails puts them back with the page."""
    import os

    from api.services import settle_guard

    gone = []
    for ledger in paths(page):
        settle_guard.writing(ledger)
        try:
            os.unlink(ledger)
        except FileNotFoundError:
            continue
        settle_guard.wrote(ledger, None)
        gone.append(f"entities/{ledger.name}")
    return gone


#: Ledgers a page write in this process took away because the page holds all they held again (`markdown_parser.write`): the
#: page is still there, so its next commit asks git about the ledger (`git_service._with_ledgers`).
_EMPTIED: set[str] = set()


def emptied(ledger, *, now: bool = False) -> bool:
    key = str(ledger)
    if now:
        _EMPTIED.add(key)
    return key in _EMPTIED
