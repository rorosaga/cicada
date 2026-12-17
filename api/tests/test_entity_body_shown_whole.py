"""Speed 2026-10-29: ``entity_body._shown_whole`` finds whole-token anchors with ``str.find`` instead of one regex scan
of the whole growing text per anchor. It must answer exactly as the regex did, on every input."""
from __future__ import annotations

import random
import re

import pytest

from api.services import entity_body


def _regex(anchor: str, folded: str) -> bool:
    return re.search(r"(?<![\w.,:/-])" + re.escape(anchor) + r"(?![\w]|[.,:/-]\w)", folded) is not None


@pytest.mark.parametrize(("anchor", "folded"), [
    ("40", "it took 400 days"), ("40", "it took 40 days"), ("5", "since 2025"), ("5", "since 2025, 5 times"),
    ("2025", "on 2025-10-03"), ("2025", "on 2025."), ("2025", "on 2025.5"), ("v1", "v1.2"), ("v1", "v1."),
    ("alpha", "_alpha"), ("alpha", "alpha_"), ("alpha", "x.alpha"), ("alpha", "x/alpha"), ("alpha", "x alpha"),
    ("[[alpha project]]", "see [[alpha project]] here"), ("example.com", "at www.example.com"),
    ("café", "un café, deux"), ("é", "ée é"), ("1", ""), ("", "abc"), ("", ""), ("a", "a"),
])
def test_known_cases_match_the_regex(anchor, folded):
    assert entity_body._shown_whole(anchor, folded) == _regex(anchor, folded)


def test_random_text_matches_the_regex():
    rng = random.Random(29)
    alphabet = "ab1 2._,:/-éß_[]x"
    for _ in range(20000):
        folded = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24)))
        anchor = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 3)))
        assert entity_body._shown_whole(anchor, folded) == _regex(anchor, folded), (anchor, folded)


# ---- the index over the text already shown (lookup_speed, 2026-12-11) ------------------------------------------------

def _folded_one_by_one(lines, shown):
    """``collapse_repeats`` as it was: every anchor looked for in the whole growing text."""
    from api.services import text_fold

    seen_terms = set(text_fold.subject_terms(shown))
    seen_anchors = entity_body._anchors(shown) | {text_fold.fold(w) for w in re.findall(r"\d[\d.,:/-]*", shown)}
    seen, kept, folded = text_fold.fold(shown), [], 0
    for line in lines:
        if not line.lstrip().startswith(("- ", "* ")):
            kept.append(line)
            continue
        terms, anchors = text_fold.subject_terms(line), entity_body._anchors(line)
        new = any(a not in seen_anchors and not entity_body._shown_whole(a, seen) for a in anchors)
        share = (len(terms & seen_terms) / len(terms)) if terms else 1.0
        if not new and share >= entity_body.REPEAT_SHARE:
            folded += 1
            continue
        kept.append(line)
        seen_terms |= terms
        seen_anchors |= anchors
        seen += " " + text_fold.fold(line)
    return kept, folded


_PIECES = ["a", "b1", "40", "400", "4.0", "5", "2025", "x-y", "[[Al", "Al]]", "[[Al - b]]", "[[Al b]]", "Al", "Öl",
           "http://e.co/a?b=1", "http://e.co/a", "e.co", "-" * 40, "--", "-", "...", ",", ":", "/", "'s", "_", "’", "[[",
           "]]", "É", "ª", "Paid", "12:30", "12:30:15", "1,2", "٣", "日本", "#1", "- b]]", "- "]


def test_repeats_are_folded_exactly_as_the_search_of_the_whole_text_folded_them():
    rng, some = random.Random(1211), 0

    def line():
        text = "".join(rng.choice(_PIECES) + rng.choice(["", " ", " ", ",", ".", " - "]) for _ in range(rng.randint(1, 7)))
        return rng.choice(["- ", "- ", "* ", "  - ", ""]) + text

    for _ in range(6000):
        shown = "\n".join(line() for _ in range(rng.randint(0, 4)))
        lines = [line() for _ in range(rng.randint(1, 14))]
        want = _folded_one_by_one(lines, shown)
        assert entity_body.collapse_repeats(lines, shown) == want, (shown, lines)
        some += want[1] > 0
    assert some > 1000


def test_four_times_the_facts_is_about_four_times_the_searching(monkeypatch):
    """Counted in characters searched, not seconds: the old way searched sixteen times as many."""
    real, searched = entity_body._shown_whole, []
    monkeypatch.setattr(entity_body, "_shown_whole", lambda a, text: searched.append(len(text)) or real(a, text))

    def cost(n):
        searched.clear()
        facts = [f"- [[Page {i:05d}]] moved step {i} on 2026-{1 + i % 12:02d}-{1 + i % 28:02d}, see https://example.com/{i}?q={i}"
                 for i in range(n)]
        kept, _ = entity_body.collapse_repeats(facts, "A page.")
        assert len(kept) == n
        return sum(searched)

    small, large = cost(500), cost(2000)
    assert large <= 6 * max(small, 500 * 100), (small, large)
