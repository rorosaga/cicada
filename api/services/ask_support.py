"""The words that support an answer (owner 2026-12-21, ruling 116, G136): which stored span a cited page may quote.

A citation's ``evidence`` is the claim nearest the QUESTION, chosen before the answer exists. Quoted under the answer it
could be any line of the page ("when is it due?", answered 2 January, over "assembled by 9 November"). This picks after the
answer is written, from what the model was shown of the page, and keeps a span only when both hold:

1. the claim or line it backs is **stated in one sentence of the answer**, and
2. the span's **own visible words** share that fact, so the reader sees the support without opening it.

A conversation the answer used with no page between (:func:`in_conversation`) is judged by its own sentences.

No model, no fuzziness and no score on the wire: words, numbers and days, folded and stemmed (``text_fold``,
``ask_sources.named_days``). It prefers silence: a paraphrase or another language finds nothing and the page shows its days.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from api.services import ask_sources, evidence, source_spans, text_fold
from api.services.claims import Evidence

#: At most this many spans a page (one is shown; the others stand in when it cannot be).
MAX_SUPPORT = 3
#: What a row shows of a span (three lines): support further in would not be seen.
VISIBLE_CHARS = 240
#: Spans read per page, so a hub page never reads the bank.
_MAX_SPANS = 12

_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_NUMBER = re.compile(r"(?<![\w-])\d+(?:[.,]\d+)*(?![\w-])")
_DATE_WORDS = frozenset(text_fold.stem(w) for w in (*ask_sources._MONTHS, *ask_sources._ES_MONTHS, "setiembre"))


#: "yesterday" in an old quote is not the day before today: only days a text writes out are compared.
_RELATIVE = re.compile(r"\b(?:yesterday|ago|ayer|anteayer|hace)\b", re.IGNORECASE)


@dataclass(frozen=True)
class _Facts:
    """The specific things a text says: its subject words, its numbers, its days."""

    words: frozenset[str] = frozenset()
    numbers: frozenset[str] = frozenset()
    days: tuple[str, ...] = ()

    @classmethod
    def of(cls, text: str, leave_out: set[str]) -> "_Facts":
        days = tuple(ask_sources.named_days(_RELATIVE.sub(" ", text or "")))
        return cls(frozenset(text_fold.subject_terms(text) - leave_out - (_DATE_WORDS if days else set())),
                   frozenset() if days else frozenset(n for n in _NUMBER.findall(text or "") if len(n) > 1), days)

    def __len__(self) -> int:
        return len(self.words) + len(self.numbers) + len(self.days)

    def common(self, other: "_Facts") -> "_Facts":
        return _Facts(self.words & other.words, self.numbers & other.numbers,
                      tuple(d for d in self.days if any(_same_day(d, o) for o in other.days)))

    def plus(self, other: "_Facts") -> "_Facts":
        return _Facts(self.words | other.words, self.numbers | other.numbers, self.days + other.days)

    def less(self, other: "_Facts") -> "_Facts":
        return _Facts(self.words - other.words, self.numbers - other.numbers,
                      tuple(d for d in self.days if not any(_same_day(d, o) for o in other.days)))


def _same_day(a: str, b: str) -> bool:
    if a.startswith("-") or b.startswith("-"):   # no year said: the month and the day decide
        return a[-6:] == b[-6:]
    return a == b


def _sentences(answer: str) -> list[str]:
    return [s for s in (part.strip() for part in _SENTENCE.split(answer or "")) if s]


def _names(ent: dict) -> set[str]:
    out: set[str] = set()
    for name in (ent.get("entity_name"), str(ent.get("entity_id") or "").replace("-", " "), *(ent.get("aliases") or [])):
        out |= text_fold.subject_terms(str(name or ""))
    return out


def _shown(ent: dict) -> list[tuple[str, str, list]]:
    """``(what it says, its value, its evidence)`` for each claim and line of the page the model was shown."""
    claims = [(c.text, str(c.object or ""), c.evidence) for c in ent.get("shown_claims") or []]
    return claims + [(text, "", spans) for text, spans in ent.get("shown_lines") or []]


def _stated(statement: _Facts, value: _Facts, sentence: _Facts, named: bool) -> _Facts | None:
    """What the sentence states of ``statement``, or None when it does not state it: at least two things and half of
    it; or one alone when that is a day or its whole value, and the sentence is about the page."""
    common = statement.common(sentence)
    if len(common) >= 2 and len(common) * 2 >= len(statement):
        return common
    whole_value = len(value) > 0 and len(value.common(sentence)) == len(value)
    return common if len(common) >= 1 and named and (common.days or whole_value) else None


def supporting(memory_path: Path, ent: dict, answer: str, question: str = "", *, only_page: bool = False) -> list[dict]:
    """The spans of ``ent`` whose words support ``answer``, best first, as stored; ``[]`` when none does.
    ``only_page``: the answer rests on this page alone, so "It is due on 2 January" is about it without naming it; so is
    one to a question that names the page."""
    names = _names(ent)
    only_page = only_page or bool(names & text_fold.subject_terms(question))
    sentences = [(_Facts.of(s, names), only_page or bool(names & text_fold.subject_terms(s))) for s in _sentences(answer)]
    ranked = []
    for text, value, spans in _shown(ent):
        if not any(ev.is_span() for ev in spans or []):
            continue
        statement, whole = _Facts.of(f"{text} {value}", names), _Facts.of(value, names)
        for sentence, named in sentences:
            common = _stated(statement, whole, sentence, named)
            if common is not None:
                ranked.append((common, spans))
    ranked.sort(key=lambda r: -len(r[0]))   # stable: the order the model was shown decides a tie

    found: dict[tuple, tuple[int, dict]] = {}
    sources: dict[str, source_spans.Source | None] = {}
    for common, ev in [(common, ev) for common, spans in ranked for ev in spans if ev.is_span()][:_MAX_SPANS]:
        if ev.episode not in sources:
            sources[ev.episode] = source_spans.Source.open(memory_path, ev.episode)
        # Its words must carry the stated fact itself, not merely sit near it.
        carried = len(common.common(_Facts.of(_words(sources[ev.episode], ev)[:VISIBLE_CHARS], names)))
        key = (ev.episode, ev.start, ev.end)
        if carried > found.get(key, (0, {}))[0]:
            found[key] = (carried, ev.to_dict())
    return [span for _, span in sorted(found.values(), key=lambda f: -f[0])[:MAX_SUPPORT]]


def in_conversation(memory_path: Path, episode: str, answer: str, question: str, seen: str) -> list[dict]:
    """The sentences of a conversation the answer used that support it, best first. No claim points into it, so the
    sentence itself is judged: the model was shown it (``seen``, the prompt or what the tools returned), it shares at
    least two things with the question and one sentence of the answer, and one of them is what the answer adds to the
    question (or the day the answer gives is the day this was said)."""
    source = source_spans.Source.open(memory_path, episode)
    if source is None or source.removed:
        return []
    asked = _Facts.of(question, set())
    answers: list[_Facts] = []
    lead = _Facts()
    for sentence in _sentences(answer):   # "Hana Example. She sent it on Sunday.": a short lead belongs to what follows
        said = _Facts.of(sentence, set())
        answers.append(said.plus(lead))
        lead = said if len(said) < 3 else _Facts()
    said_on = _Facts(days=(ask_sources.said_day(memory_path, episode) or "",))
    text = evidence.mask_labels(evidence.mask_gaps(source.text, source.gaps))
    shown = " ".join(seen.split())
    found: list[tuple[int, bool, int, int]] = []
    for turn in evidence.turns(text, override=source.override, gaps=source.gaps):
        if turn.role == evidence.GAP_KIND:
            continue
        for start, end in _pieces(text, turn.content_start, turn.end):
            words = " ".join(text[start:end].split())
            if not _was_shown(words, shown) or source_spans.overlaps_held(start, end, source.held):
                continue
            facts = _Facts.of(words[:VISIBLE_CHARS], set())
            best = 0
            for sentence in answers:
                both = facts.common(sentence.plus(asked))
                adds = facts.common(sentence).less(asked)
                if len(both) < 2 or len(both) * 3 < len(facts) and len(both) < 4:
                    continue
                if len(adds) or said_on.common(sentence).days:
                    best = max(best, len(both) + 2 * len(adds) + 2 * len(adds.days))
            if best:
                found.append((best, turn.role != "user", start, end))
    found.sort(key=lambda f: (-f[0], *f[1:]))   # a tie goes to the person's own words, then the first said
    digest = evidence.body_hash(source.text)
    return [Evidence(episode=episode, start=start, end=end, hash=digest,
                     kind=evidence.kind_for(episode, source.text, start, source.override, source.gaps)).to_dict()
            for _, _, start, end in found[:MAX_SUPPORT]]


def _pieces(text: str, start: int, end: int):
    """``(start, end)`` of each sentence or line in ``text[start:end]``, without the space around it."""
    at = start
    for stop in [m.span() for m in _SENTENCE.finditer(text, start, end)] + [(end, end)]:
        a, b = at, stop[0]
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if b > a:
            yield a, b
        at = stop[1]


def _was_shown(words: str, shown: str) -> bool:
    """Were these words in front of the model? Whole, or by either end when a long line was clipped."""
    return words in shown or (len(words) > 60 and (words[:50] in shown or words[-50:] in shown))


def _words(source: "source_spans.Source | None", ev) -> str:
    """The span's words as they stand now; "" when they are gone, moved or held back."""
    if source is None or source.removed or ev.end > len(source.text):
        return ""
    status = evidence.span_status(source.text, end=ev.end, hash=ev.hash, appendable=source.is_episode)
    if status == evidence.SPAN_STALE or source_spans.overlaps_held(ev.start, ev.end, source.held):
        return ""
    return source.text[ev.start:ev.end]
