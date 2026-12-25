"""An export is a copy to keep: today's files, and what is likely a password, a card or an ID masked in them.

Without its history, an export holds the files as they are now and no earlier version of any: not a password taken out
with Remove, not a conversation deleted in the last 30 days. What :mod:`sensitive_text` finds in the files is masked as an
engine reads it, ``[held back: <kind>]``, whatever the person answered about it: *Keep it* keeps it in the memory, not in
a file that leaves it. **The memory itself is only read.** With its history an export is the whole folder, byte for byte,
because a mask on today's files would hide nothing that the history beside them shows.

**By what a file is, by the rules Remove follows.** The structured removers of `sensitive_purge` do the work, so a masked
page still parses. A value that is confident, distinctive and rare in this memory goes from every file; any other (a word,
an unsure hit, a token half the memory uses) only from its own conversation, and from what cites that conversation on a
line that speaks of a secret. A page's own words are read by themselves too, as `sensitive_hold` reads a prompt.

**A hash of a conversation is a way to check a guess**: with every other word in the file, a short password is found by
trying. So the hashes of a masked conversation go wherever they are kept, and a quote's place in it reads as changed.

**Closed.** A value still standing after the structured pass (a file that does not parse, a field that is a key) is taken
out as plain text, and a file that cannot be checked at all stops the export. Nothing here stores, logs or returns a value:
the person is told how many of each kind. No model."""
from __future__ import annotations

import hashlib
import json
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from loguru import logger

from api.services import evidence, markdown_parser, private_store, sensitive_flags, sensitive_purge, sensitive_text
from api.services.sensitive_text import HELD_MARK, Hit

FAILED = "This memory couldn't be checked for passwords, so nothing was exported."
#: Where a mark's brackets could break the file or its name.
PLAIN_MARK = "held-back"
#: A locked note's words from before it was locked (`notes_sync`), by suffix alone: they wait for the person's decision
#: here and go nowhere.
LOCKED_SUFFIX = ".locked"
#: Rebuilt on first use, in a form no mask reaches: a database, the old vector index.
_REBUILT = re.compile(r"\.(db|sqlite3?)(-\w+)?$")
_REBUILT_DIRS = frozenset({"leann"})
_HASH_FIELD = re.compile(r"""((?:\b|_)(?:hash|sha)["']?\s*:\s*["']?)([0-9a-f]{12,64})\b""")
_CODE = re.compile(r"(?<![0-9a-f])[0-9a-f]{12,64}(?![0-9a-f])")
#: A conversation's id as a whole: ``_001`` is no mention of ``_0011``.
_TOKEN = re.compile(r"[\w-]+")


class CopyError(Exception):
    """Why there is no file, in words for the person."""


def left_out(rel: str) -> bool:
    """A file a copy without history never carries, beside the ones no export does (`bank_registry.write_zip`)."""
    parts = rel.split("/")
    return ".git" in parts or parts[0] in _REBUILT_DIRS or rel.endswith(LOCKED_SUFFIX) or bool(_REBUILT.search(parts[-1]))


def _episode_id(rel: str) -> str | None:
    folder, _, name = rel.partition("/")
    return name[:-3] if folder == "episodes" and name.endswith(".md") and "/" not in name else None


_WORD = re.compile(r"[A-Za-z0-9]+")
_ESCAPE = re.compile(r"\\[nrtbf\"/\\]")


_STARTS = re.compile(r"(?<!\w)(?=([A-Za-z0-9](?:[ -]?[A-Za-z0-9]){3}))")


class _Index:
    """Which of these values a text may hold, without asking it about each one. A value stands in a text only when a plain
    word of it (one with a digit, the rarer kind) is a word of that text. A long number may have its groups apart, so it is
    known by how it starts; an accent may be written as an escape, so those few are asked for by a piece. A yes is checked
    by the caller; a no is final."""

    def __init__(self, values):
        self.words: dict[str, list[str]] = {}
        self.starts: dict[str, list[str]] = {}
        self.pieces: list[tuple[str, str]] = []
        for value in values:
            compact = re.sub(r"[ -]", "", value)
            word = max(_WORD.findall(value), key=lambda w: (any(c.isdigit() for c in w), len(w)), default="")
            if not value.isascii() or not word:
                self.pieces.append((word, value))
            elif len(compact) >= 12 and compact.isalnum() and sum(c.isdigit() for c in compact) * 2 >= len(compact):
                self.starts.setdefault(compact[:4], []).append(value)
            else:
                self.words.setdefault(word, []).append(value)

    def of(self, text: str) -> list[str]:
        out = [value for piece, value in self.pieces if piece in text]
        read = [text, _ESCAPE.sub(" ", text)] if "\\" in text else [text]
        for known, find in ((self.words, _WORD), (self.starts, _STARTS)):
            if known:
                seen = {w for t in read for w in find.findall(t)}
                if find is _STARTS:
                    seen = {re.sub(r"[ -]", "", w) for w in seen}
                for key in known.keys() & seen:
                    out.extend(known[key])
        return out


def _spelled(value: str) -> re.Pattern[str]:
    """The value as text, however JSON or YAML writes it and wherever a long one was folded."""
    forms = {value, json.dumps(value)[1:-1], yaml.dump(value, default_style='"', width=10 ** 6).strip()[1:-1]}
    core = "|".join(r"\s+".join(re.escape(p) for p in f.split()) for f in sorted(forms, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{core})(?!\w)")


@dataclass
class _Value:
    mark: str
    spelled: re.Pattern[str]


@dataclass
class Copy:
    """What is masked in one memory's copy, and the counts that are said. The values live in this object alone."""
    everywhere: dict[str, _Value] = field(default_factory=dict)
    #: conversation id -> what goes only from it and from what cites it.
    nearby: dict[str, dict[str, str]] = field(default_factory=dict)
    #: A hash of a masked conversation -> what stands in its place.
    hashes: dict[str, str] = field(default_factory=dict)
    masked_ids: set[str] = field(default_factory=set)
    index: _Index = field(default_factory=lambda: _Index(()))
    masked: dict[str, int] = field(default_factory=dict)
    pages: int = 0
    conversations: int = 0
    locked_notes: int = 0

    def name(self, rel: str) -> str:
        """A file named after a value."""
        for value in self.index.of(rel):
            if sensitive_text.holds(rel, value):
                rel = self.everywhere[value].spelled.sub(PLAIN_MARK, rel)
        return rel

    def data(self, rel: str, raw: bytes) -> bytes:
        """What the copy holds for the file ``rel``, whose bytes are ``raw``. The same bytes when nothing goes."""
        if b"\0" in raw:
            return raw                                   # a picture, a sound: not text
        text = raw.decode("utf-8", errors="surrogateescape")
        try:
            new = self._text(rel, text)
        except Exception as exc:  # noqa: BLE001 - never a file nobody could check
            logger.warning(f"An export could not check a file: {type(exc).__name__}")
            raise CopyError(FAILED) from None
        return raw if new == text else new.encode("utf-8", errors="surrogateescape")

    def _text(self, rel: str, text: str) -> str:
        here = {value: self.everywhere[value] for value in self.index.of(text)}
        marks = {value: v.mark for value, v in here.items()}
        eid = _episode_id(rel)
        if eid is not None:
            new = _conversation(text, marks, _hits(rel, text))
        else:
            new = self._other(rel, text, marks)
        for value, v in here.items():                    # a key, or a file that does not parse
            if sensitive_text.holds(new, value) or v.spelled.search(new):
                new = v.spelled.sub(PLAIN_MARK, new)
                if sensitive_text.holds(new, value):     # a long number with its groups apart
                    new = sensitive_text.take_out(new, {value: PLAIN_MARK}, speaks=True)[0]
        return self._without_hashes(new)

    def _other(self, rel: str, text: str, marks: dict[str, str]) -> str:
        path = Path(rel)
        parses = rel.endswith((".md", ".jsonl", ".yaml", ".yml", ".json"))
        rounds = [(marks, ())] if marks else []
        rounds += [(self.nearby[where], (where,)) for where in sorted(self.nearby.keys() & {rel, *_TOKEN.findall(text)})]
        for wanted, tied in rounds:
            try:
                text = (sensitive_purge.cleaned(path, text, wanted, tied) if parses
                        else sensitive_text.take_out(text, wanted)[0])
            except Exception as exc:  # noqa: BLE001 - it does not parse: as plain text
                logger.debug(f"An export read a file as plain text: {type(exc).__name__}")
                text = sensitive_text.take_out(text, wanted)[0]
        own = [h for h in sensitive_text.find(text, harness=True) if h.sure]    # a common value, still where it was said
        return sensitive_text.replace_hits(text, own, PLAIN_MARK) if own else text

    def _without_hashes(self, text: str) -> str:
        if not self.hashes:
            return text
        if self.hashes.keys() & set(_CODE.findall(text)):
            text = _CODE.sub(lambda m: self.hashes.get(m.group(0), m.group(0)), text)
        if not self._cites(text):
            return text
        # A quote keeps the hash of the conversation as it was when it was quoted, which may be no hash known here.
        lines = text.split("\n")
        prose = "\n".join(line for line in lines if not line.startswith("{"))
        named = self._cites(prose)
        return "\n".join(_HASH_FIELD.sub(_stale, line) if (self._cites(line) if line.startswith("{") else named) else line
                         for line in lines)

    def _cites(self, text: str) -> bool:
        return not self.masked_ids.isdisjoint(_TOKEN.findall(text))


def _stale(m: re.Match) -> str:
    return m.group(1) + "x" * len(m.group(2))


def _split(text: str) -> tuple[dict | None, str, str]:
    """``(frontmatter, its text, body)``; no frontmatter is None and the whole text is the body."""
    m = markdown_parser._FENCED.match(text)               # noqa: SLF001 - as `sensitive_purge` reads a page
    if m is None:
        return None, "", text
    try:
        fm = markdown_parser.load_yaml(m.group(1) or "")
    except Exception:  # noqa: BLE001
        fm = None
    return (fm, text[:m.start(2)], m.group(2)) if isinstance(fm, dict) else (None, "", text)


def _conversation(text: str, marks: dict[str, str], hits: list[Hit]) -> str:
    fm, head, body = _split(text)
    found = [*hits, *(h for value, mark in marks.items() for h in sensitive_text.occurrences(body, value, _kind(mark)))]
    if not found and not marks and not sensitive_text.find(head):     # a title may say what the body doesn't
        return text
    new_fm, new_body = sensitive_flags.masked_copy(fm or {}, body, found, marks)
    if fm is None:
        return new_body
    if new_fm == fm and new_body == body:
        return text
    dumped = yaml.dump(new_fm, default_flow_style=False, sort_keys=False).strip()
    if new_body != body:
        dumped = _HASH_FIELD.sub(_stale, dumped)
    return f"---\n{dumped}\n---\n{new_body}"


def _kind(mark: str) -> str:
    return next((k for k in sensitive_text.KINDS if HELD_MARK.format(kind=k) == mark), sensitive_text.PASSWORD)


# ---- what is found --------------------------------------------------------------------------------------------------

_lock = threading.Lock()
#: file -> (a digest of its text, where its hits are), so the export need not read again what the sheet just counted. In
#: memory, one memory at a time, offsets and kinds only.
_found: dict[str, tuple[bytes, tuple[Hit, ...]]] = {}


def _hits(rel: str, text: str) -> list[Hit]:
    """What stands in one file: a conversation's body by its own record, anything else as a prompt is read."""
    digest = hashlib.sha256(text.encode("utf-8", errors="surrogateescape")).digest()
    with _lock:
        known = _found.get(rel)
    if known is not None and known[0] == digest:
        return list(known[1])
    if _episode_id(rel) is not None:
        fm, _head, body = _split(text)
        hits = sensitive_flags.hits_of(fm or {}, body)
    else:
        hits = [h for h in sensitive_text.find(text, harness=True) if h.sure]
    with _lock:
        _found[rel] = (digest, tuple(hits))
    return hits


def _read(path: Path) -> str | None:
    try:
        raw = private_store.read_bytes(path)
    except FileNotFoundError:                            # a page being written had a temporary file beside it
        return None
    return None if b"\0" in raw else raw.decode("utf-8", errors="surrogateescape")


def plan(files: list[tuple[str, Path]]) -> Copy:
    """Every file of one memory (its name inside it, and where it is), looked through once. :class:`CopyError` when one
    cannot be."""
    try:
        return _plan(files)
    except OSError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"An export could not be checked: {type(exc).__name__}")
        raise CopyError(FAILED) from None


def _plan(files: list[tuple[str, Path]]) -> Copy:
    out = Copy()
    with _lock:
        for gone in set(_found) - {rel for rel, _p in files}:
            del _found[gone]
    sure: dict[str, str] = {}
    unsure: dict[str, str] = {}
    said_in: dict[str, set[str]] = {}
    for rel, path in files:
        eid = _episode_id(rel)
        out.pages += rel.startswith("entities/") and rel.endswith(".md")
        out.conversations += eid is not None
        out.locked_notes += rel.endswith(LOCKED_SUFFIX)
        if left_out(rel):
            continue
        text = _read(path)
        hits = _hits(rel, text) if text else []
        body = (_split(text)[2] if eid is not None else text) if hits else ""
        for h in hits:
            value = body[h.start:h.end]
            (sure if h.sure else unsure).setdefault(value, h.kind)
            said_in.setdefault(value, set()).add(eid or rel)
    kinds = {**unsure, **sure}
    out.masked = dict(Counter(kind for _key, kind in {(_same(v, k), k) for v, k in kinds.items()}))
    candidates = [v for v in sure if sensitive_text.distinctive(v)]
    holding = _holding(files, candidates)
    free = {v for v in candidates if holding[v][0] <= sensitive_text.RARE_CONVERSATIONS + 1
            and holding[v][1] <= sensitive_flags._RARE_FILES}      # noqa: SLF001
    for value, kind in kinds.items():
        mark = HELD_MARK.format(kind=kind)
        if value in free:
            out.everywhere[value] = _Value(mark, _spelled(value))
        else:
            for where in said_in[value]:
                out.nearby.setdefault(where, {})[sensitive_text.Guarded(value)] = mark
    out.index = _Index(out.everywhere)
    _forget_hashes(out, files)
    return out


def _same(value: str, kind: str) -> str:
    """One card written two ways is one card."""
    return re.sub(r"[ -]", "", value) if kind in (sensitive_text.CARD, sensitive_text.BANK, sensitive_text.ID) else value


def _holding(files: list[tuple[str, Path]], candidates: list[str]) -> dict[str, list[int]]:
    """How many conversations and how many other files hold each value."""
    held = {v: [0, 0] for v in candidates}
    index = _Index(candidates)
    for rel, path in files if candidates else ():
        if left_out(rel) or not (text := _read(path)):
            continue
        for value in index.of(text):
            if sensitive_text.holds(text, value):
                held[value][_episode_id(rel) is None] += 1
    return held


def _forget_hashes(out: Copy, files: list[tuple[str, Path]]) -> None:
    """The hashes on record of every conversation something is masked in: they would let a guess be checked."""
    masked = []
    for rel, path in files:
        eid = _episode_id(rel)
        if eid is None or not (text := _read(path)):
            continue
        here = {v: out.everywhere[v].mark for v in out.index.of(text)}
        hits = _hits(rel, text)
        if not hits and not here:
            continue
        head, body = _split(text)[1:]
        new = _split(_conversation(text, here, hits))[2]
        if new == body:
            continue
        masked.append(eid)
        for known in {evidence.body_hash(body), *(m.group(2) for m in _HASH_FIELD.finditer(head))}:
            out.hashes[known] = "x" * len(known)
    out.masked_ids = set(masked)
