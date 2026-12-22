"""A fact stored as a bare triple is shown in words, with the pages' names (orchestrator, 2026-12-22)."""
import pytest

from api.services import page_relevance, predicates
from api.services.claims import Claim

NAMES = {"dana-example": "Dana Example", "globex-example": "Globex Example"}


@pytest.mark.parametrize("text, predicate, shown", [
    ("dana-example works-at Globex Example", "works-at", "Dana Example works at Globex Example"),
    ("dana-example works-at globex-example", "works-at", "Dana Example works at Globex Example"),
    ("Dana Example works-at Globex Example", "works-at", "Dana Example works at Globex Example"),
    ("dana-example uses Tern", "uses", "Dana Example uses Tern"),
    ("dana-example keeps-bees-in a shed", "keeps-bees-in", "Dana Example keeps bees in a shed"),
    # A written sentence stays word for word, even one that names a slug later on.
    ("Dana Example works at Globex Example since May", "works-at", "Dana Example works at Globex Example since May"),
    ("They said dana-example works-at Globex Example", "works-at", "They said dana-example works-at Globex Example"),
    ("dana-examples works-at Globex Example", "works-at", "dana-examples works-at Globex Example"),
    ("", "works-at", ""),
])
def test_a_bare_triple_is_said_in_words(text, predicate, shown):
    assert predicates.in_words(text, subject="dana-example", predicate=predicate, name="Dana Example",
                               names=NAMES) == shown


def _claim(**kw) -> Claim:
    return Claim(**{"id": "clm_1", "text": "dana-example works-at Globex Example", "subject": "dana-example",
                    "predicate": "works-at", "object": "globex-example", "object_kind": "node", **kw})


def test_the_persons_own_words_are_never_reworded():
    assert page_relevance.said(_claim(), NAMES) == "Dana Example works at Globex Example"
    assert page_relevance.said(_claim(origin="companion_app"), NAMES) == "dana-example works-at Globex Example"


def test_a_page_with_no_name_keeps_its_id():
    assert page_relevance.said(_claim(), {}) == "dana-example works at Globex Example"


def test_why_it_matters_and_the_article_say_a_fact_the_same_way():
    """The card drops the line when the article below says the same fact, so both must word it alike."""
    assert page_relevance._text(_claim(), NAMES) == page_relevance.said(_claim(), NAMES)
