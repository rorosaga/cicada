"""The person's own run that moves the older facts of their very long pages beside them, and the one that undoes it
(G290; ``facts_ledger``). A memory's first move is never an update's side effect: ordinary writes there move
nothing until this has run once (``facts_ledger.held``).

Every page is read back before it counts: the same facts in the same order with the same sources, the same prose,
claims and frontmatter. One that does not read back is put back as it was (``failed_check``). One `cicada` commit."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from loguru import logger

from api.services import (
    claims, claims_ledger, facts_ledger, git_service, hub_pages, markdown_parser, page_ledgers, page_lock,
    write_admission,
)

TRIGGER, UNDO_TRIGGER = "maintenance/older-facts", "maintenance/older-facts-undo"
SleepRunning = hub_pages.SleepRunning


@dataclass
class Survey:
    """Counts only: never a name, a path or a word of the memory."""

    pages: int = 0
    unreadable: int = 0
    facts_before: int = 0
    facts_after: int = 0
    facts_moved: int = 0
    pages_to_write: int = 0
    not_one_list: int = 0
    most_facts_before: int = 0
    most_facts_after: int = 0
    largest_page_bytes_before: int = 0
    largest_page_bytes_after: int = 0
    ledger_bytes_after: int = 0
    dirty: int = 0
    failed_check: int = 0
    written: int = 0
    resumed: int = 0
    committed: bool = False
    _todo: list = field(default_factory=list, repr=False)
    _facts: dict = field(default_factory=dict, repr=False)
    _bytes: dict = field(default_factory=dict, repr=False)
    _whole: dict = field(default_factory=dict, repr=False)

    def counts(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if not k.startswith("_")}

    def _after(self) -> None:
        self.most_facts_after = max(self._facts.values(), default=0)
        self.largest_page_bytes_after = max(self._bytes.values(), default=0)


def picture(frontmatter: dict, body: str) -> tuple:
    """Everything a page says, for "the same page as before": its facts in order, the rest of its prose, its claims, its
    source rows and its other frontmatter."""
    prose = claims.strip_claims_block(body or "")
    start, end, entries = facts_ledger._list(prose)  # noqa: SLF001
    facts = [e.text.rstrip() for e in entries if isinstance(e, facts_ledger.Fact)]
    others = [e for e in entries if not isinstance(e, facts_ledger.Fact)]
    around = " ".join((prose[:max(start, 0)] + prose[max(end, 0):]).split())
    fm = {k: v for k, v in frontmatter.items()
          if k not in (facts_ledger.STAMP, claims_ledger.STAMP, "section_provenance")}
    stands_on = hub_pages._fingerprint(body or "")  # noqa: SLF001
    return facts, others, around, stands_on, facts_ledger.rows_of(frontmatter), fm


def _survey(memory_path: Path, *, undo: bool) -> Survey:
    result = Survey()
    for path in sorted((memory_path / "entities").glob("*.md")):
        result.pages += 1
        try:
            text = path.read_text(encoding="utf-8")
            beside = len(facts_ledger.read_facts(path))
        except (OSError, UnicodeDecodeError):
            result.unreadable += 1
            continue
        on_page = facts_ledger.count(text) if "\n## Key Facts" in text else 0
        size = path.stat().st_size
        result._facts[path.stem], result._bytes[path.stem] = on_page, size
        if beside and facts_ledger.STAMP in markdown_parser.header(path)[0]:
            whole = facts_ledger.count(facts_ledger.merged(text, facts_ledger.read_facts(path)))
        else:
            whole = on_page
        result._whole[path.stem] = whole
        result.facts_before += whole
        result.facts_after += whole
        result.most_facts_before = max(result.most_facts_before, on_page)
        result.largest_page_bytes_before = max(result.largest_page_bytes_before, size)
        if undo:
            if beside:
                result._todo.append((path, text))
        elif on_page > facts_ledger.FACTS_MAX:
            if facts_ledger._readable(claims.strip_claims_block(text)):  # noqa: SLF001
                result._todo.append((path, text))
            else:
                result.not_one_list += 1
    result.pages_to_write = len(result._todo)
    result._after()
    return result


def survey(memory_path, *, undo: bool = False) -> Survey:
    """What a run would do. Writes nothing."""
    result = _survey(Path(memory_path), undo=undo)
    for path, _text in result._todo:
        parsed = markdown_parser.parse(path)
        with facts_ledger.go(not undo):
            _fm, body, data = facts_ledger.split(path, parsed.frontmatter, parsed.body)
        before, after = result._facts[path.stem], facts_ledger.count(body)
        result.facts_moved += abs(before - after)
        result.ledger_bytes_after += len(data or b"")
        result._facts[path.stem] = after
        # The page's own text less the facts that leave it; the source rows that leave with them make it smaller still.
        result._bytes[path.stem] -= len(parsed.body.encode("utf-8")) - len(body.encode("utf-8"))
    result._after()
    return result


def _at_head(memory_path: Path, page_id: str) -> tuple | None:
    """:func:`picture` of a page and its ledgers as committed."""
    texts = [hub_pages._head_bytes(memory_path, rel) for rel in page_ledgers.files(page_id)]  # noqa: SLF001
    page, older_claims, older_facts = (t.decode("utf-8") if t is not None else None for t in texts)
    split = markdown_parser.split_frontmatter(page) if page else None
    if split is None:
        return None
    fm = markdown_parser.load_yaml(split[0]) or {}
    markdown_parser._normalize_dates(fm)  # noqa: SLF001
    body = split[1].strip()
    if older_claims:
        body = claims_ledger.merged(body, facts_ledger.lines_of(older_claims)).strip()
    return picture(fm, facts_ledger.at_revision(fm, body, older_facts))


def _ours(memory_path: Path, page_id: str) -> bool:
    """A page dirty in git that says exactly what its committed version says: a run that stopped before its commit."""
    try:
        parsed = markdown_parser.parse(memory_path / "entities" / f"{page_id}.md")
        return _at_head(memory_path, page_id) == picture(parsed.frontmatter, parsed.body)
    except Exception:  # noqa: BLE001 - what cannot be compared is somebody else's change
        return False


def run(memory_path, *, sleep_running: Callable[[], bool], undo: bool = False) -> Survey:
    """Move the older facts of every page past the limit beside it (``undo``: put every one back), read each page back,
    and commit. Raises :class:`SleepRunning` before writing anything while Sleep runs or holds the pages. A page dirty in
    git is left alone, unless all it differs by is a run that stopped before its commit: that is committed now."""
    memory_path = Path(memory_path)
    git = (memory_path / ".git").exists()
    rels: list[str] = []
    with write_admission.admitted(memory_path, refuse=lambda: SleepRunning("Sleep is holding this memory's pages")):
        if sleep_running():
            raise SleepRunning("a Sleep run is in progress; run this after it ends")
        with page_lock.page_lock(memory_path):
            result = _survey(memory_path, undo=undo)
            dirty = git_service.dirty_paths_sync(memory_path, "entities") if git else frozenset()
            changed = {(page_ledgers.page_of(rel) or rel).rsplit("/", 1)[-1][:-3] for rel in dirty}
            stopped = {rel.rsplit("/", 1)[-1][:-len(facts_ledger.SUFFIX)] for rel in dirty
                       if rel.endswith(facts_ledger.SUFFIX)}
            ours = {p for p in changed if (p in stopped or any(path.stem == p for path, _ in result._todo))
                    and _ours(memory_path, p)}
            for path, text in result._todo:
                if path.stem in changed - ours or path.read_text(encoding="utf-8") != text:
                    result.dirty += 1
                    continue
                files = [path, *page_ledgers.paths(path)]
                held = {f: f.read_bytes() if f.exists() else None for f in files}
                try:
                    with facts_ledger.go(not undo):
                        parsed = markdown_parser.parse(path)
                        before = picture(parsed.frontmatter, parsed.body)
                        markdown_parser.write(path, parsed.frontmatter, parsed.body)
                    back = markdown_parser.parse(path)
                    same = picture(back.frontmatter, back.body) == before
                    after = facts_ledger.count(path.read_text(encoding="utf-8"))
                except Exception as exc:  # noqa: BLE001 - one page never stops the others; it goes back as it was
                    logger.warning(f"older facts: a page was put back ({type(exc).__name__})")
                    same, after = False, 0
                if not same:
                    _put_back(held)
                    result.failed_check += 1
                    continue
                result.facts_moved += abs(result._facts[path.stem] - after)
                result.facts_after += facts_ledger.count(back.body) - result._whole[path.stem]
                result._facts[path.stem], result._bytes[path.stem] = after, path.stat().st_size
                rels.append(f"entities/{path.name}")
            result.written = len(rels)
            resumed = [f"entities/{p}.md" for p in sorted(ours) if f"entities/{p}.md" not in rels]
            result.resumed = len(resumed)
            result.ledger_bytes_after = sum(p.stat().st_size for p in (memory_path / "entities").glob(
                "*" + facts_ledger.SUFFIX))
            result._after()
            rels = sorted({*rels, *resumed})
            if rels and git:
                trigger = UNDO_TRIGGER if undo else TRIGGER
                subject = (f"Older facts put back on {len(rels)} page(s)" if undo
                           else f"Older facts moved beside {len(rels)} page(s)")
                git_service.commit_paths_sync(memory_path, git_service.build_commit_message(
                    subject, [f"{rel}: updated (trigger: {trigger})" for rel in rels], authors=["cicada"]), rels)
                result.committed = True
    return result


def _put_back(held: dict[Path, bytes | None]) -> None:
    for path, data in held.items():
        if data is None:
            path.unlink(missing_ok=True)
        elif not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
