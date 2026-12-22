"""Which pages a new name is worth asking the judge about, when all they share with it is a word (G209, 2026-12-22).

Stage 2 puts a name to the judge beside every page of its kind that shares a word with it, and most of those answers are
"different": on a memory where one project's name is in seventy page names, each new name with that word meets all seventy.
:func:`worth_asking` leaves out the pages whose only tie is such a word. It asks no model, joins nothing and remembers
nothing: what it leaves out today is weighed afresh the next time the name comes up.

It only ever takes pages away, and puts what is left closest name first. It never touches:

* a page a lead points at (an alias, a close spelling, a name said beside it): those are not word matches, and
  `entity_resolver._existing_llm_candidates` never hands them here;
* anything for a **person**: a common first name is exactly where a person's page would be missed, and people were 1 in 60 of
  the calls;
* a page whose **whole name** is inside the new one ("Harbor" for "Harbor release"): the thing itself, and the page a
  part, a stage or a version of it belongs to.

Behind ``Settings.sleep_fewer_name_questions``, off until a benchmark shows no loss.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable

#: A word in the names of more pages of one kind than this says what they are about, not which one is meant.
COMMON_WORD_PAGES = 12
#: Names this alike (``fuzz.ratio``) are weighed whatever word they share.
ALIKE = 65
#: The most pages a name is weighed against on a shared word: two calls of the judge.
MOST_PAGES = 12


class SharedWords:
    """The words of the bank's page names, read once per Stage 2 run: which pages hold each word, and how many of a kind."""

    def __init__(self, pages: Iterable[dict], name_of: Callable[[dict], str], kinds_of: Callable[[dict], Iterable[str]],
                 words_of: Callable[[str], frozenset[str]]):
        self._pages = list(pages)
        self._holders: dict[str, list[int]] = {}
        self._held: Counter[tuple[str, str]] = Counter()
        for place, page in enumerate(self._pages):
            kinds = tuple(kinds_of(page))
            for word in words_of(name_of(page)):
                self._holders.setdefault(word, []).append(place)
                self._held.update((kind, word) for kind in kinds)

    def sharing(self, words: Iterable[str]) -> list[dict]:
        """The pages with one of ``words`` in their name, in the bank's own order."""
        return [self._pages[n] for n in sorted({n for word in words for n in self._holders.get(word, ())})]

    def held_by(self, kind: str, word: str) -> int:
        return max(1, self._held[(kind, word)])


def worth_asking(kind: str, words: frozenset[str], sharing: list[tuple[dict, frozenset[str], float]],
                 shared: SharedWords) -> list[dict]:
    """The candidates of ``sharing`` to put to the judge, the closest names first. Each comes with the words of its page's
    name and how alike the two names are; ``words`` are the new name's.

    The order matters: the judge answers a few pages a call and the first "same" is taken. In the bank's order, which is the
    alphabet's, "Acme pump follow-up" was asked about before "Pump", and a mention of the Acme pump landed on the follow-up."""
    if kind == "person":
        return [candidate for candidate, _, _ in sharing]
    ranked: list[tuple[tuple[bool, float, float], int]] = []
    for place, (_, theirs, alike) in enumerate(sharing):
        both = words & theirs
        whole = theirs <= words
        if not whole and alike < ALIKE and len(both) == 1 and shared.held_by(kind, next(iter(both))) > COMMON_WORD_PAGES:
            continue
        ranked.append(((whole, sum(1 / shared.held_by(kind, word) for word in both), alike), place))
    ranked.sort(key=lambda item: item[0], reverse=True)   # a tie keeps the bank's order
    return [sharing[place][0] for _, place in ranked[:MOST_PAGES]]
