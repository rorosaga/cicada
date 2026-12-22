"""The lines of a synced record that are Cicada's, not the source's (G104, 2026-12-22).

Every synced source is stored as a record: a title, ``**Field:**`` lines, ``## Section`` headings, then the text. When
Cicada changes that wrapper, the next sync rewrites the record and it is read as a revision. Notes lost their
``**Modified:**`` line that way, and Sleep withdrew what it had learned from three untouched notes as "edited and no longer
says it". So a wrapper line that went because of Cicada is no removed text (`episode_revision`):

* one Cicada stopped writing: :data:`RETIRED`. ``test_record_wrapper.py`` pins what each writer writes, so dropping a line
  fails there until it is listed here;
* one that moved, or whose value now stands under a new label in place of its own. Both labels are compared, so an event
  moved an hour later, whose old end is its new start, is still the source's edit.

A field that is gone, or changed, for any other reason is the source's own change (a due date cleared, an event moved)."""
from __future__ import annotations

import re

#: ``source`` -> the openings of wrapper lines Cicada once wrote for it and no longer does.
RETIRED: dict[str, tuple[str, ...]] = {
    "apple-notes": ("**Modified:**",),
}
_FIELD = re.compile(r"^\*\*([^*\n]{1,60}):\*\*[ \t]*(.*)$")


def _words(text: str) -> str:
    return " ".join(text.split())


def header_end(text: str) -> int:
    """Where the record's header ends: its title, blank lines and ``**Field:**`` lines, from the top."""
    pos = 0
    for line in text.splitlines(keepends=True):
        bare = line.strip()
        if bare and not bare.startswith("# ") and not _FIELD.match(bare):
            break
        pos += len(line)
    return pos


def _fields(text: str) -> set[tuple[str, str]]:
    found = (_FIELD.match(line.strip()) for line in text[:header_end(text)].splitlines())
    return {(m[1], v) for m in found if m and (v := _words(m[2]))}


class Lost:
    """Which lines missing from ``body`` went because of Cicada, for one record of ``source``."""

    def __init__(self, source: str | None, prior: str, body: str):
        self.source = source
        self._retired = RETIRED.get(str(source or ""), ())
        self._prior, self._body = prior, body
        self._end = header_end(prior)
        self._fields: tuple[set, set] | None = None

    def ours(self, at: int, line: str) -> bool:
        """``line`` (at offset ``at`` of the version read before) is gone, and not by the source's hand."""
        bare = line.strip()
        if self._retired and bare.startswith(self._retired) and (at < self._end or bare.startswith("## ")):
            return True
        if at >= self._end or (m := _FIELD.match(bare)) is None or not (value := _words(m[2])):
            return False
        if self._fields is None:
            self._fields = _fields(self._prior), _fields(self._body)
        was, now = self._fields
        if (m[1], value) in now:
            return True
        old = {label for label, _v in was}
        return m[1] not in {label for label, _v in now} and any(v == value and label not in old for label, v in now)
