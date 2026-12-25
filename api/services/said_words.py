"""Does a line repeat a conversation? Asked before anything goes to somebody else (G279, `for_someone`).

A line repeats one when a conversation has, in the same order:

* **six words in a row** of it (:data:`RUN`), wherever they stand in the line; or
* **a whole sentence** of it, however short, so a fact that is the person's own sentence word for word counts; or
* **what it puts in quotation marks**.

Words are compared as words: capitals, accents, punctuation, bold, links and line breaks make no difference, and a date or
a time is one word. Where a script puts no space between words each character is one, so there a shorter run is enough.
Everything in the conversation's file is read, its title too, whoever said it. On the made-up memories the consolidation
tests fill, about one line in ten repeats that much.

**Which conversations** is the caller's to say, line by line (`for_someone`): six ordinary words found somewhere in
thousands of conversations are no quote. One pass answers for every line. No model, nothing is written, and what is found
is a yes, never the words or where they were."""
from __future__ import annotations

import html
import re
import unicodedata

RUN = 6
_LINK = re.compile(r"!?\[([^\[\]]{0,2000})\]\([^()\s]{0,2000}(?:\s+\"[^\"]*\")?\)")
_WIKILINK = re.compile(r"\[\[(?:[^\[\]|]{0,500}\|)?([^\[\]|]{0,500})\]\]")
_INSIDE_A_WORD = re.compile(r"(?<=\w)['\u2019\u02bc](?=\w)")
#: Scripts written with no space between words.
_UNSPACED = re.compile("([\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff"
                       "\U00020000-\U0003ffff])")
_WORD = re.compile(r"\d+(?:[.,:/-]\d+)*|[^\W_]+")
_SENTENCE = re.compile(r"(?<=[.!?;\u3002\uff01\uff1f])[\"'\u201d\u2019)\]*_]*\s+|(?<=[\u3002\uff01\uff1f])|\n+")
_QUOTED = re.compile("\"([^\"]+)\"|\u201c([^\u201d]+)\u201d|\u201e([^\u201c\u201d]+)[\u201c\u201d]|\u00ab([^\u00bb]+)\u00bb"
                     "|\u300c([^\u300d]+)\u300d|\u2018((?:[^\u2019]|\u2019(?=\\w))+)\u2019|(?<!\\w)'((?:[^']|'(?=\\w))+)'(?!\\w)")


def words(text: str) -> list[str]:
    """``text`` as the words it is compared by."""
    if "[" in text:
        text = _WIKILINK.sub(r"\1", _LINK.sub(r"\1", text))
    if "&" in text:
        text = html.unescape(text)
    if not text.isascii():
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if unicodedata.category(c) not in ("Mn", "Cf"))
        text = _UNSPACED.sub(r" \1 ", text)
    return _WORD.findall(_INSIDE_A_WORD.sub("", text).casefold())


def _runs(found: list[str], n: int):
    return zip(*(found[i:] for i in range(n)))


def _asked(text: str) -> set[tuple[str, ...]]:
    """What must stand in no conversation for ``text`` to go."""
    out = set(_runs(words(text), RUN))
    parts = [*_SENTENCE.split(text), *(next(filter(None, m.groups())) for m in _QUOTED.finditer(text))]
    # A longer one is found by its first six.
    out.update(tuple(short) for p in parts if 2 <= len(short := words(p)) < RUN)
    return out


class Repeats:
    """Which of these texts repeat a conversation. ``lines`` are asked by all three rules; ``names`` (a page's name) only by
    the first, because a name is a few words that every conversation about it says."""

    def __init__(self, lines, names=()):
        self._lines = {text: _asked(text) for text in lines}
        self._names = {text: set(_runs(words(text), RUN)) for text in names}
        self._runs: dict[int, set[tuple[str, ...]]] = {}
        for asked in (*self._lines.values(), *self._names.values()):
            for run in asked:
                self._runs.setdefault(len(run), set()).add(run)
        self._said: dict[tuple[str, ...], set[str]] = {}      # what was found, and in which conversations

    def read(self, eid: str, conversation: str) -> None:
        found = words(conversation) if self._runs else []
        for n, runs in self._runs.items():
            for run in runs.intersection(_runs(found, n)):
                self._said.setdefault(run, set()).add(eid)

    def line(self, text: str, among: set[str] | None = None) -> bool:
        """``among``: the conversations it is compared with; None is every one that was read."""
        return self._any(self._lines[text], among)

    def name(self, text: str, among: set[str] | None = None) -> bool:
        return self._any(self._names[text], among)

    def _any(self, asked: set[tuple[str, ...]], among: set[str] | None) -> bool:
        return any(run in self._said and (among is None or not among.isdisjoint(self._said[run])) for run in asked)
