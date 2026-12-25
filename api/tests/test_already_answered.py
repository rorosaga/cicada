"""Cicada never asks what its record already holds (G274, 2026-12-10).

The person was asked the name of somebody whose named page already said who they were, was asked "who or what is X?" about a
page that said it, and was asked again about two pages they had already said were one. Synthetic banks only (Ines Varga the owner, Marisol Quinn); real git, no engine, no network."""
from __future__ import annotations

import asyncio

import pytest

from api.models.schemas import InboxResolveRequest
from api.services import (entity_merge, entity_resolver, inbox_service, inbox_tend, markdown_parser, merge_rejections, page_join,
                          role_people)
from api.services.claims import Claim, Evidence, parse_claims, write_claims
from api.services.clarification_manager import ClarificationManager
from api.tests.test_answered_questions import _commit, _fm, _git, _open, _page, _Settings, memory  # noqa: F401

OWNER = "ines-varga"
EP = "ep_2026-10-08_001"
SEEN = "ep_2026-09-01_001"
SAID = "Marisol Quinn is my girlfriend"


def _claim(memory, page, predicate, *, subject="marisol-quinn", obj=OWNER, kind="user", said=SAID, **over):
    """A claim on ``page`` whose evidence is ``said``, a turn of ``kind``."""
    ep = memory / "episodes" / f"{EP}.md"
    if not ep.is_file() or said != SAID:
        markdown_parser.write(ep, {"id": EP, "timestamp": "2026-10-08T10:00:00Z"}, f"user: {said}.\n")
    path = memory / "entities" / f"{page}.md"
    parsed = markdown_parser.parse(path)
    claim = Claim(id=f"clm_{predicate}_{subject}", text=SAID, subject=subject, predicate=predicate, object=obj,
                  valid_from="2026-10-08", source_episodes=[EP],
                  evidence=[Evidence(episode=EP, start=6, end=6 + len(said), kind=kind)], **over)
    markdown_parser.write(path, dict(parsed.frontmatter), write_claims(parsed.body, [claim]))


def _placeholder(memory, eid="partner", name="Partner", roles=("partner",)):
    _page(memory, eid, name, unnamed=True, owner_roles=list(roles),
          source_episodes=["ep_2026-10-01_001", "ep_2026-10-02_001"])


def _item(memory, n, **fm):
    path = memory / "inbox" / f"inbox-{n:03d}.md"
    markdown_parser.write(path, {"kind": "clarification", "status": "pending", "priority": 0.5,
                                 "created_date": "2026-10-28", **fm}, "synthetic")
    return path


def _name_question(memory, eid="partner", role="partner"):
    return _item(memory, 1, asks="name", entity_id=eid, entity_name=eid.title(), owner_role=role)


def _who_question(memory, eid="marisol-quinn", name="Marisol Quinn"):
    return _item(memory, 2, entity_id=eid, entity_name=name, uncertainty_type="identity", why_asked="two pages rest on it")


def _settle(memory, path):
    decision, why = inbox_tend.policy(memory, path, _fm(path))
    assert decision is not None, why
    assert asyncio.run(inbox_tend.apply(memory, _Settings(memory), decision))
    return decision


# ---------- "What's the name of your partner?"


@pytest.mark.parametrize("predicate", ["girlfriend-of", "partner-of"])
def test_a_relation_one_named_person_holds_in_the_persons_words_answers_the_name(memory, predicate):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", predicate)
    _placeholder(memory)
    q = _name_question(memory)
    _commit(memory)
    d = _settle(memory, q)
    assert (d.rule, d.request) == ("already_named", {"action": "answer", "answer": "Marisol Quinn"})
    assert _open(memory) == [] and not (memory / "entities" / "partner.md").exists()
    page = markdown_parser.parse(memory / "entities" / "marisol-quinn.md")
    assert page.frontmatter["owner_roles"] == ["partner"]
    assert "Named in the inbox" not in page.body                       # Sleep's act is never written as the person's
    assert "Cicada-Author: user" not in _git(memory, "log", "-1", "--format=%B")
    assert merge_rejections.same_rows(memory) == []
    inbox_tend.undo_committed(memory, "inbox-001")
    assert (memory / "entities" / "partner.md").is_file() and _open(memory) == ["inbox-001"]


def test_an_agents_sentence_a_closed_claim_or_two_holders_answer_nothing(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _placeholder(memory)
    q = _name_question(memory)
    for over in ({"kind": "assistant"}, {"valid_to": "2026-10-20"}):
        _claim(memory, "marisol-quinn", "girlfriend-of", **over)
        _commit(memory)
        assert role_people.already_named(memory, "partner", "partner") is None, over
    _claim(memory, "marisol-quinn", "girlfriend-of")
    _commit(memory)
    assert role_people.already_named(memory, "partner", "partner") == "marisol-quinn"
    _page(memory, "rosa-lind", "Rosa Lind")
    _claim(memory, "rosa-lind", "partner-of", subject="rosa-lind")
    _commit(memory)
    assert inbox_tend.policy(memory, q, _fm(q))[0] is None


def test_a_relation_said_before_its_holder_came_up_stays_a_question(memory):  # noqa: F811
    """"My partner" of years ago may be somebody else, in the inbox and in Stage 2 alike."""
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", "girlfriend-of")
    _page(memory, "partner", "Partner", unnamed=True, owner_roles=["partner"],
          source_episodes=["ep_2022-04-09_002", "ep_2026-10-02_001"])
    q = _name_question(memory)
    _commit(memory)
    assert inbox_tend.policy(memory, q, _fm(q))[0] is None
    (memory / "entities" / "partner.md").unlink()
    pages = [{"id": p.stem, "frontmatter": (m := markdown_parser.parse(p)).frontmatter, "body": m.body}
             for p in sorted((memory / "entities").glob("*.md"))]
    batch = [{"episode_id": "ep_2022-04-09_002", "relationships": [], "entities": [{"name": "my girlfriend", "type": "person"}]}]
    role_people.canonicalize(batch, pages, {"name": "Ines Varga", "owner": True})
    assert batch[0]["entities"][0]["name"] == "Girlfriend"


def test_a_plural_relation_is_never_joined_by_a_claim(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", "sister-of")
    _placeholder(memory, "sister", "Sister", ("sister",))
    q = _name_question(memory, "sister", "sister")
    _commit(memory)
    assert inbox_tend.policy(memory, q, _fm(q))[0] is None


def test_a_name_question_whose_page_was_folded_into_a_named_one_is_closed(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _placeholder(memory, "sister", "Sister", ("sister",))
    q = _name_question(memory, "sister", "sister")
    _commit(memory)
    page_join.merge(memory, "sister", "marisol-quinn")
    _commit(memory, "x") if _git(memory, "status", "--porcelain") else None
    if q.exists():
        d = _settle(memory, q)
        assert (d.rule, d.request) == ("already_named", None)
    assert _open(memory) == []


def test_a_nickname_marked_unnamed_is_not_a_named_holder(memory):  # noqa: F811
    _page(memory, "quinny-(unnamed)", "Quinny (unnamed)")
    _claim(memory, "quinny-(unnamed)", "girlfriend-of", subject="quinny-(unnamed)")
    _placeholder(memory)
    _commit(memory)
    assert role_people.already_named(memory, "partner", "partner") is None
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", "girlfriend-of")
    _commit(memory)
    assert role_people.already_named(memory, "partner", "partner") == "marisol-quinn"


def test_folding_the_placeholder_answers_the_same_as_question_about_it_too(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _placeholder(memory)
    _claim(memory, "marisol-quinn", "girlfriend-of")
    pair = _item(memory, 4, kind="merge_suggestion", entity_id="marisol-quinn", entity_name="Marisol Quinn",
                 merge_target_hint="partner")
    _commit(memory)
    assert role_people.ensure_question(memory, "partner") is not None
    _commit(memory, "asked")
    [name_question] = [p for p in (memory / "inbox").glob("inbox-*.md") if _fm(p).get("asks") == "name"]
    _settle(memory, name_question)
    if pair.exists():
        assert _settle(memory, pair).rule == "already_one_page"
    assert _open(memory) == []


def test_stage_2_sends_the_relation_to_the_person_who_holds_it_in_any_of_its_words(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", "partner-of")
    _commit(memory)
    pages = [{"id": p.stem, "frontmatter": (m := markdown_parser.parse(p)).frontmatter, "body": m.body}
             for p in sorted((memory / "entities").glob("*.md"))]
    batch = [{"episode_id": EP, "relationships": [], "entities": [{"name": "my girlfriend", "type": "person"}]}]
    role_people.canonicalize(batch, pages, {"name": "Ines Varga", "owner": True}, memory)
    assert batch[0]["entities"][0]["name"] == "Marisol Quinn"


# ---------- a claim alone puts nobody on somebody's page (2026-12-25)


def _add_claim(memory, page, subject, predicate, obj, **over):
    path = memory / "entities" / f"{page}.md"
    parsed = markdown_parser.parse(path)
    more = Claim(id=f"clm_{predicate}", text="x", subject=subject, predicate=predicate, object=obj, valid_from="2026-10-09", **over)
    markdown_parser.write(path, dict(parsed.frontmatter), write_claims(parsed.body, [*parse_claims(parsed.body), more]))


def _mother(memory, said):
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", "mother-of", said=said)
    _placeholder(memory, "mother", "Mother", ("mother",))
    q = _name_question(memory, "mother", "mother")
    _commit(memory)
    return q


@pytest.mark.parametrize("said", ["Mom asked if you'd call", "Marisol says mom is coming on Thursday",
                                  "I told my mom Marisol is here", "Marisol called"])
def test_a_wrong_claim_on_words_that_do_not_say_it_leaves_the_question_open(memory, said):  # noqa: F811
    """A sister filed as the mother, on the person's own turn: two people stay two pages, in the inbox, in Stage 2 and in the repair."""
    q = _mother(memory, said)
    assert inbox_tend.policy(memory, q, _fm(q))[0] is None
    assert role_people.survey(memory).merges == []
    pages = [{"id": p.stem, "frontmatter": (m := markdown_parser.parse(p)).frontmatter, "body": m.body}
             for p in sorted((memory / "entities").glob("*.md")) if p.stem != "mother"]
    batch = [{"episode_id": EP, "relationships": [], "entities": [{"name": "my mom", "type": "person"}]}]
    role_people.canonicalize(batch, pages, {"name": "Ines Varga", "owner": True}, memory)
    assert batch[0]["entities"][0]["name"] != "Marisol Quinn"


@pytest.mark.parametrize("subject,predicate,obj,settles", [
    ("marisol-quinn", "sister-of", OWNER, False), (OWNER, "sibling-of", "marisol-quinn", False),
    ("marisol-quinn", "partner-of", OWNER, False), (OWNER, "mother-of", "marisol-quinn", False),
    (OWNER, "child-of", "marisol-quinn", True), ("marisol-quinn", "friend-of", OWNER, True)])
def test_someone_who_is_already_another_relative_is_not_the_answer(memory, subject, predicate, obj, settles):  # noqa: F811
    q = _mother(memory, "Marisol is my mom")
    _add_claim(memory, "marisol-quinn", subject, predicate, obj)
    _commit(memory)
    assert (inbox_tend.policy(memory, q, _fm(q))[0] is not None) is settles


def test_a_first_name_two_people_share_names_neither(memory):  # noqa: F811
    q = _mother(memory, "Marisol is my mom")
    assert inbox_tend.policy(memory, q, _fm(q))[0] is not None
    _page(memory, "marisol-lind", "Marisol Lind")
    _commit(memory)
    assert inbox_tend.policy(memory, q, _fm(q))[0] is None


@pytest.mark.parametrize("cls,quote", [
    ("partner", "had dinner with my girlfriend Marisol and her dad"), ("partner", "my girlfriend (Marisol)"),
    ("partner", "my girlfriend’s name is Marisol"), ("partner", "mi novia se llama Marisol"), ("partner", "Marisol es mi novia"),
    ("partner", "is Marisol the same as Girlfriend? yes, she is my gf."), ("mother", "mi mamá Marisol"),
    ("mother", "**Marisol Quinn** is my mum")])
def test_words_that_call_them_that(cls, quote):
    assert role_people.calls_them(quote, ["marisol quinn", "marisol"], cls)


@pytest.mark.parametrize("cls,quote", [
    ("mother", "my mom, Marisol and I"), ("mother", "Marisol is my mom's friend"), ("mother", "my mom called Marisol"),
    ("mother", "Marisol is my mother-in-law"), ("mother", "Marisol is not my mom"), ("mother", "Marisol met Rosa. She is my mom"),
    ("mother", "Marisol came with my sister, she is my mom"), ("partner", "Marisol is my partner on the thesis"),
    ("partner", "my ex-girlfriend Marisol"), ("partner", "my girlfriend's sister Marisol"),
    ("partner", "my girlfriend Marisol Reyes"), ("partner", "Marisol es mi pareja de baile")])
def test_words_that_only_hold_both(cls, quote):
    assert not role_people.calls_them(quote, ["marisol quinn", "marisol"], cls)


# ---------- "Who or what is Marisol Quinn?"


def test_who_is_x_is_closed_and_not_asked_when_the_persons_words_say_it(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", "sister-of")
    q = _who_question(memory)
    _commit(memory)
    d = _settle(memory, q)
    assert (d.rule, d.request) == ("already_known", None) and _open(memory) == []
    made = ClarificationManager(memory).create(entity_name="Marisol Quinn", source_episode=EP, uncertainty_type="identity",
                                               suggested_classification="person", suggested_confidence=0.5, source_context="x")
    assert made is None and _open(memory) == []


def test_who_is_x_stays_for_a_vague_tie_an_agents_word_or_a_name_two_people_share(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    q = _who_question(memory)
    for predicate, kind in (("associated-with", "user"), ("sister-of", "assistant")):
        _claim(memory, "marisol-quinn", predicate, kind=kind)
        _commit(memory)
        assert inbox_tend.known_already(memory, _fm(q)) is None, predicate
    _claim(memory, "marisol-quinn", "sister-of")
    _page(memory, "marisol-quinn-2", "Marisol Quinn")
    _commit(memory)
    assert inbox_tend.known_already(memory, _fm(q)) is None


def test_who_is_x_stays_when_the_page_holds_a_relative_and_a_colleague(memory):  # noqa: F811
    """Two people under one nickname, folded into one page: its claims name a relation each, and neither answers."""
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _claim(memory, "marisol-quinn", "sister-of")
    q = _who_question(memory)
    _commit(memory)
    assert inbox_tend.known_already(memory, _fm(q)) == "marisol-quinn"
    path = memory / "entities" / "ines-varga.md"
    parsed = markdown_parser.parse(path)
    friend = Claim(id="clm_f", text="x", subject=OWNER, predicate="is-teammate-and-colleague-of", object="marisol-quinn",
                   valid_from="2026-10-09")
    markdown_parser.write(path, dict(parsed.frontmatter), write_claims(parsed.body, [friend]))
    _commit(memory)
    assert inbox_tend.known_already(memory, _fm(q)) is None


# ---------- "yes, they are the same" is kept as "no" is


def _merged(memory):
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _page(memory, "mari-q", "Mari Q", aliases=["she", "the neighbour"])
    _commit(memory)
    return page_join.merge(memory, "mari-q", "marisol-quinn")


def test_the_persons_merge_is_kept_and_its_undo_takes_it_back(memory):  # noqa: F811
    done = _merged(memory)
    assert merge_rejections.said_same(memory, "Mari Q") == "marisol-quinn"
    assert merge_rejections.same_rows(memory) == [("mari-q", "marisol-quinn")]   # never a word that once stood for it
    assert _git(memory, "status", "--porcelain") == ""                 # committed with the merge
    page_join.undo(memory, done["commit"])
    assert merge_rejections.said_same(memory, "Mari Q") is None
    assert (memory / "entities" / "mari-q.md").is_file()


def test_sleeps_own_join_and_a_relations_title_are_not_the_persons_word(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _page(memory, "mari-q", "Mari Q")
    _placeholder(memory)
    _commit(memory)
    page_join.merge(memory, "mari-q", "marisol-quinn", author="cicada", by_sleep=True)
    page_join.merge(memory, "partner", "marisol-quinn")
    assert merge_rejections.same_rows(memory) == []


def test_a_later_no_takes_back_the_yes(memory):  # noqa: F811
    _merged(memory)
    merge_rejections.add_rejected(memory, "mari-q", "marisol-quinn")
    assert merge_rejections.said_same(memory, "Mari Q") is None


def test_a_merged_name_never_makes_a_page_or_a_question_again(memory):  # noqa: F811
    """The page's prose note is gone (Sleep rewrote the page), and the extractor gives the thing another type."""
    _page(memory, "quinn-labs", "Quinn Labs", type_="company")
    _page(memory, "ql", "QL", type_="concept")
    _commit(memory)
    page_join.merge(memory, "ql", "quinn-labs")
    path = memory / "entities" / "quinn-labs.md"
    fm = {**markdown_parser.parse(path).frontmatter, "aliases": []}
    markdown_parser.write(path, fm, "## Summary\nA new article.\n")
    page = {"id": "quinn-labs", "frontmatter": fm, "body": ""}
    by_id = {"quinn-labs": page}
    match = entity_resolver._answered_match({"name": "QL", "type": "tool"}, {}, memory, by_id)
    assert match["candidate"]["id"] == "quinn-labs"
    assert entity_resolver._answered_match({"name": "QL", "type": "person"}, {}, memory, by_id) is None
    made = ClarificationManager(memory).create(entity_name="QL", source_episode=EP,
                                               uncertainty_type="Possible duplicate of Quinn Labs",
                                               suggested_classification="concept", suggested_confidence=0.5, source_context="x")
    assert made is None and _open(memory) == []


def test_the_inbox_yes_is_kept_in_the_answers_own_commit(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _item(memory, 3, entity_id="mari-q", entity_name="Mari Q", merge_target_hint="marisol-quinn", kind="merge_suggestion",
          uncertainty_type="Possible duplicate of Marisol Quinn")
    _commit(memory)
    asyncio.run(inbox_service.resolve("inbox-003", InboxResolveRequest(action="merge", merge_target="marisol-quinn"),
                                      _Settings(memory)))
    assert merge_rejections.said_same(memory, "Mari Q") == "marisol-quinn"
    assert _git(memory, "status", "--porcelain") == ""


def test_a_relation_travels_with_the_page_it_is_folded_into(memory):  # noqa: F811
    _page(memory, "marisol-quinn", "Marisol Quinn", source_episodes=[SEEN])
    _placeholder(memory)
    _commit(memory)
    entity_merge.merge_entities(memory, loser_id="partner", winner_id="marisol-quinn")
    assert markdown_parser.parse(memory / "entities" / "marisol-quinn.md").frontmatter["owner_roles"] == ["partner"]
