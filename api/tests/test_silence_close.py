"""Ruling 105, amended 2026-12-21 (owner): a conflict, a "same as?" and a page edit nobody answered in 30 days settle by
silence, undoably, after a held first run. Synthetic banks, invented names, no network."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from api import main  # noqa: F401 - its models are built before the clock is pinned
from api.services import (alias_collisions, bank_index, claim_reconciler, clarification_manager, inbox_tend, markdown_parser,
                          silence_close, web_settle, who_typed, wrong_aliases)
from api.services.claims import UNSURE_NOTE, Claim, Evidence, is_current, parse_claims, unsure_note, write_claims
from api.tests import test_inbox_tend as ti
from api.tests.test_inbox_tend import memory  # noqa: F401 - the shared fixture

pytestmark = pytest.mark.usefixtures("pinned_clock")

TODAY = date.fromisoformat(ti.TODAY)


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


OLD = ago(40)
EP_A, EP_B = f"ep_{ago(50)}_001", f"ep_{ago(45)}_001"


def _path(memory, item_id="inbox-001"):
    return memory / "inbox" / f"{item_id}.md"


def _decide(memory, item_id="inbox-001"):
    path = _path(memory, item_id)
    return silence_close.Pass(memory, today=ti.TODAY).decide(path, markdown_parser.parse(path).frontmatter)


def _open(memory) -> set[str]:
    return {p.stem for p in (memory / "inbox").glob("inbox-*.md")}


def _claims(memory, eid="alpha-project") -> dict[str, Claim]:
    return {str(c.object): c for c in parse_claims((memory / "entities" / f"{eid}.md").read_text(encoding="utf-8"))}


def _say(memory, episode: str, text: str, **fm) -> None:
    ti._episode(memory, episode, text, **fm)


def _conflict(memory, *, a_by="user", b_by="user", a_ep=EP_A, b_ep=EP_B, created=OLD, item="inbox-001", a_fm=None, both=False, **fm) -> None:
    """Alpha Project launches in "Spring" (said first, on the page) or "Autumn" (said later; only offered
    unless ``both``)."""
    who = {"user": "user: ", "assistant": "assistant: "}
    if a_ep == b_ep:
        _say(memory, a_ep, f"{who[a_by]}Alpha Project launches in Spring.\n\n{who[b_by]}Alpha Project launches in Autumn.")
    else:
        _say(memory, a_ep, f"{who[a_by]}Alpha Project launches in Spring.")
        _say(memory, b_ep, f"{who[b_by]}Alpha Project launches in Autumn.")
    day_a, day_b = a_ep[3:13], b_ep[3:13]
    spring = Claim(id="clm_a", text="Alpha Project launches in Spring", subject="alpha-project", predicate="launches",
                   object="Spring", object_kind="literal", valid_from=day_a, recorded_at=day_a, confidence=0.7,
                   source_trust="user_stated" if a_by == "user" else "agent_extracted",
                   evidence=[Evidence(episode=a_ep, start=len(who[a_by]), end=len(who[a_by]) + 31, kind=a_by)], source_episodes=[a_ep], **(a_fm or {}))
    autumn = Claim(id="clm_b", text="Alpha Project launches in Autumn", subject="alpha-project", predicate="launches",
                   object="Autumn", object_kind="literal", valid_from=day_b, recorded_at=day_b, source_episodes=[b_ep])
    ti._entity(memory, "alpha-project", type="project", status="active", name="Alpha Project",
               body=write_claims("## Summary\nA project.\n", [spring, *([autumn] if both else [])]))
    ti._item(memory, item, kind="conflict", required_input="choice", entity_id="alpha-project", entity_name="Alpha Project",
             predicate="launches", question="When does Alpha Project launch?", created_date=created, source_episode=b_ep,
             options=[{"key": "a", "label": "Spring", "claim_id": "clm_a", "observed_at": day_a, "source_episode": a_ep},
                      {"key": "b", "label": "Autumn", "claim_id": "clm_b", "observed_at": day_b, "source_episode": b_ep},
                      {"key": "both", "label": "Both"}], **fm)
    ti._commit(memory)


def _same(memory, item="inbox-001", *, created=OLD, **fm) -> None:
    ti._entity(memory, "bob-example", type="person", name="Bob Example", status="active")
    ti._entity(memory, "robert-example", type="person", name="Robert Example", status="active")
    ti._item(memory, item, kind="merge_suggestion", required_input="merge", entity_id="bob-example", entity_name="Bob Example",
             merge_target_hint="robert-example", title="Is Bob Example the same as Robert Example?", created_date=created, **fm)
    ti._commit(memory)


def _edit(memory, item="inbox-001", *, created=OLD) -> None:
    ti._entity(memory, "beta-tool", type="tool", name="Beta Tool", status="active", aliases=["Gamma Tool"])
    rel = wrong_aliases.propose(memory, "beta-tool", "Gamma Tool", "the two are different things.", day=created)
    assert rel == f"inbox/{item}.md"
    ti._commit(memory)


def _pass(memory, **kw):
    report = inbox_tend.Report()
    ti.run(inbox_tend.policy_pass(memory, ti._Settings(memory), report, **{"judge": False, **kw}))
    return report


# --------------------------------------------------------------------------- (a) a conflict keeps the newest, unsure


def test_a_conflict_keeps_the_value_said_last_marked_unsure_and_undo_holds(memory):
    _conflict(memory)
    page = memory / "entities" / "alpha-project.md"
    before = markdown_parser.parse(page).frontmatter
    d, _ = _decide(memory)
    assert (d.rule, d.request, d.unsure) == (silence_close.NEWEST, {"action": "resolve", "option_key": "b"}, True)
    assert ti._settle(memory, d)
    got = _claims(memory)
    assert is_current(got["Autumn"]) and got["Autumn"].unsure
    assert not is_current(got["Spring"]) and got["Spring"].unsure is None, "the other value is history, never dropped"
    assert got["Autumn"].confidence < 0.9 and not got["Autumn"].picked, "kept, not confirmed"
    assert "confirmed" not in page.read_text(encoding="utf-8").lower()
    assert markdown_parser.parse(page).frontmatter["last_referenced"] == before["last_referenced"], "silence is no mention"
    row = next(r for r in web_settle.list_settled(memory) if r["id"] == "inbox-001")
    assert row["group"] == "sleep" and row["answer"] == "Autumn" and "30 days" in row["reason"]
    inbox_tend.undo(memory, "inbox-001")
    assert is_current(_claims(memory)["Spring"]) and "Autumn" not in _claims(memory)
    assert _decide(memory) == (None, "undone")
    silence_close.switch(memory, True)
    _pass(memory)
    assert "inbox-001" in _open(memory), "the next night leaves it with the person"


def _fade(memory, eid="alpha-project", **change) -> None:
    """What a night's fading writes: every open fact and the page a little weaker, charged through tomorrow."""
    path = memory / "entities" / f"{eid}.md"
    page = markdown_parser.parse(path)
    claims = parse_claims(page.body)
    for c in claims:
        if is_current(c):
            c.confidence, c.decayed_through = round(c.confidence * 0.9, 4), ago(-1)
            for key, value in change.items():
                setattr(c, key, value)
    fm = dict(page.frontmatter)
    fm.update(confidence=0.31, version=int(fm.get("version") or 1) + 1)
    markdown_parser.write(path, fm, write_claims(page.body, claims))
    ti._commit(memory)
    bank_index.invalidate(memory)


def test_a_value_kept_only_as_history_does_not_borrow_the_winners_words(memory):
    _conflict(memory, a_ep=EP_B, b_ep=EP_A)   # "Spring", on the page, was said last; "Autumn" is only in the question
    d, _ = _decide(memory)
    assert d.request["option_key"] == "a" and ti._settle(memory, d)
    got = _claims(memory)
    assert is_current(got["Spring"]) and not is_current(got["Autumn"])
    assert got["Autumn"].evidence == [], "the settle's words are where Spring was said"


@pytest.mark.parametrize("both", [False, True])
def test_undo_holds_after_a_night_of_fading_and_keeps_the_fading(memory, both):
    _conflict(memory, both=both)
    before = _claims(memory)
    assert ti._settle(memory, _decide(memory)[0])
    _fade(memory)
    _fade(memory)
    faded = _claims(memory)["Autumn"]
    inbox_tend.undo(memory, "inbox-001")
    got = _claims(memory)
    assert set(got) == set(before) and all(is_current(c) and c.unsure is None for c in got.values())
    assert got["Spring"] == before["Spring"], "what the settle closed was not fading: back as it was"
    if both:
        assert (got["Autumn"].confidence, got["Autumn"].decayed_through) == (faded.confidence, faded.decayed_through)
    fm = markdown_parser.parse(memory / "entities" / "alpha-project.md").frontmatter
    assert fm["confidence"] == 0.31, "the page's own fading stays"


def test_undo_still_refuses_when_more_than_fading_changed_the_fact(memory):
    _conflict(memory)
    assert ti._settle(memory, _decide(memory)[0])
    _fade(memory, text="Alpha Project launches in late Autumn")
    page = (memory / "entities" / "alpha-project.md").read_bytes()
    with pytest.raises(inbox_tend.NotUndoable):
        inbox_tend.undo(memory, "inbox-001")
    assert (memory / "entities" / "alpha-project.md").read_bytes() == page


def test_a_side_nobody_can_be_heard_saying_leaves_the_question_open(memory):
    _conflict(memory, b_by="assistant")
    path = _path(memory)
    fm = dict(markdown_parser.parse(path).frontmatter)
    fm["options"] = [{**o, "label": "launch done", "claim_id": "clm_gone"} if o.get("key") == "a" else o
                     for o in fm["options"]]   # a label of the model's own; the page holds no fact for it
    markdown_parser.write(path, fm, "Context.")
    assert _decide(memory) == (None, "unknown_speaker")


@pytest.mark.parametrize("a_by, b_by, kept, unsure", [
    ("assistant", "user", "b", False),
    ("assistant", "assistant", "b", True),
    ("user", "user", "b", True),
])
def test_the_persons_own_words_beat_silence(memory, a_by, b_by, kept, unsure):
    _conflict(memory, a_by=a_by, b_by=b_by)
    d, _ = _decide(memory)
    assert (d.request["option_key"], d.unsure) == (kept, unsure)
    assert ti._settle(memory, d)
    winner = _claims(memory)["Autumn"]
    assert is_current(winner) and bool(winner.unsure) is unsure
    assert [ev.kind for ev in winner.evidence if ev.is_span()] == [b_by], "whose words it rests on"


def test_their_older_word_beside_someone_elses_newer_one_is_theirs_to_decide(memory):
    _conflict(memory, a_by="user", b_by="assistant")
    assert _decide(memory) == (None, "persons_words")


def test_whose_words_a_side_is_is_judged_now_not_read_off_the_claim(memory):
    _conflict(memory, a_by="user", b_by="assistant")
    _say(memory, EP_A, "user: Alpha Project launches in Spring.", **{who_typed.KEY: who_typed.rows([0])})
    d, _ = _decide(memory)
    assert (d.request["option_key"], d.unsure) == ("b", True), "another agent typed it: the kind stored on the claim is old"


@pytest.mark.parametrize("value, said, kind", [
    ("6", "[Image #6] When I refresh the website the video is slow", None),
    ("58", "please merge #58 and the launch count", None),
    ("off", "your last turn broke off. The launch count is fine", None),
    ("6", "the launch count is 6 now", "user"),
    ("Autumn", "let us say Autumn", "user"),
    ("six at most", "keep it to six at most", "user"),
])
def test_a_bare_value_counts_only_where_the_sentence_is_about_the_question(memory, value, said, kind):
    _say(memory, EP_A, f"user: {said}.")
    hits = silence_close._hits(memory, EP_A, value, silence_close._topic({"predicate": "value-of-launch-count"}))
    assert [h[2] for h in hits] == ([kind] if kind else [])


def test_a_value_the_person_picked_is_never_closed_by_silence(memory):
    _conflict(memory, a_fm={"picked": ago(48)})
    assert _decide(memory) == (None, "picked")


def test_values_of_one_day_go_by_where_they_were_said_or_stay_open(memory):
    _conflict(memory, b_ep=EP_A)
    assert _decide(memory)[0].request["option_key"] == "b", "one conversation: the one said later in it"
    _say(memory, EP_A, "user: Alpha Project launches in Spring, and its sequel in Autumn.")
    assert _decide(memory) == (None, "no_newest"), "one message holding both is no change of mind"
    _conflict(memory, b_ep=f"ep_{ago(50)}_002")
    assert _decide(memory) == (None, "no_newest"), "two conversations of a day with no times: nothing says which"
    for ep, hour in ((EP_A, "15"), (f"ep_{ago(50)}_002", "11")):
        value = "Spring" if ep == EP_A else "Autumn"
        _say(memory, ep, f"user: Alpha Project launches in {value}.",
             turns=[{"offset": 0, "ts": f"{ago(50)}T{hour}:00:00+00:00"}])
    assert _decide(memory)[0].request["option_key"] == "a", "with times: the one said later that day"


def test_a_question_about_one_fact_or_with_labels_only_is_left(memory):
    _conflict(memory, asks="still")
    assert _decide(memory) == (None, "needs_person")
    _conflict(memory)
    fm = markdown_parser.parse(_path(memory)).frontmatter
    ti._item(memory, "inbox-001", **{**fm, "options": [{"key": "a", "label": "Spring"}, {"key": "b", "label": "Autumn"}]})
    assert _decide(memory) == (None, "labels_only")


# --------------------------------------------------------------------------- the mark, afterwards


def _unsure(memory) -> Claim:
    _conflict(memory)
    assert ti._settle(memory, _decide(memory)[0])
    return _claims(memory)["Autumn"]


@pytest.mark.parametrize("kind, day, kept", [("user", 0, False), ("assistant", 0, True), ("user", 60, True)])
def test_only_the_person_saying_it_again_since_clears_the_mark(memory, kind, day, kept):
    claim = _unsure(memory)
    said = (date.fromisoformat(claim.unsure) - timedelta(days=day)).isoformat()
    again = Claim(id="clm_c", text=claim.text, subject=claim.subject, predicate=claim.predicate, object=claim.object,
                  valid_from=said, recorded_at=said, source_trust="user_stated" if kind == "user" else "agent_extracted",
                  evidence=[Evidence(episode=f"ep_{said}_009", start=0, end=9, kind=kind)], source_episodes=[f"ep_{said}_009"])
    claim_reconciler._reinforce(claim, again, memory)
    assert bool(claim.unsure) is kept


def test_the_mark_survives_the_file_and_goes_with_a_close(memory):
    claim = _unsure(memory)
    assert Claim.from_dict(claim.to_dict()).unsure == claim.unsure
    assert "unsure" not in Claim(id="c", text="t", subject="s", predicate="p", object="o").to_dict()
    claim.valid_to = ti.TODAY
    assert claim.unsure is None and unsure_note(claim) == ""


def test_every_door_an_agent_reads_says_unsure(memory):
    from api.services import ask_service, hook_recall, mcp_tools, page_citations, search_index, transclusion_resolver

    claim = _unsure(memory)
    path = memory / "entities" / "alpha-project.md"
    ctx = mcp_tools.ToolContext(memory_path=lambda: memory, session_id="s", harness="claude-code")
    assert UNSURE_NOTE in str(mcp_tools.recall_detail(ctx, "alpha-project"))
    assert UNSURE_NOTE in str(mcp_tools.get_perspective(ctx, "alpha-project"))
    assert UNSURE_NOTE in mcp_tools._render_entity_summary(memory / "entities", {"entity_id": "alpha-project"})
    assert UNSURE_NOTE in ask_service._claim_context(claim, [claim])["validity"]
    payload = search_index.claim_payload(claim)
    assert UNSURE_NOTE in hook_recall._said(claim.text, payload)
    assert transclusion_resolver.claim_to_model(claim, turns=None).unsure == claim.unsure
    fm = markdown_parser.parse(path)
    rows, _n, _ev = page_citations._belief_rows(parse_claims(fm.body), page_citations._Sources(memory))
    assert [r["unsure"] for r in rows if r["claimId"] == claim.id] == [True]


# --------------------------------------------------------------------------- (b) "same as?" keeps them apart


def test_same_as_keeps_the_pages_apart_and_is_not_asked_again_until_said_again(memory):
    _same(memory)
    pages = {p.name: p.read_bytes() for p in (memory / "entities").glob("*.md")}
    d, _ = _decide(memory)
    assert (d.rule, d.request) == (silence_close.APART, None)
    assert ti._settle(memory, d)
    assert {p.name: p.read_bytes() for p in (memory / "entities").glob("*.md")} == pages, "nothing joined, nothing written"
    held = silence_close.asked_and_quiet
    assert held(memory, "robert-example", "bob-example") and held(memory, "bob-example", "robert-example", EP_A)
    closed = str(markdown_parser.parse(memory / "inbox" / "settled" / "inbox-001.md").frontmatter["settled"]["at"])[:10]
    assert not held(memory, "bob-example", "robert-example", f"ep_{closed}_001"), "a new conversation asks it anew"
    inbox_tend.undo(memory, "inbox-001")
    assert not held(memory, "bob-example", "robert-example") and _decide(memory) == (None, "undone")


def test_the_writers_of_same_as_ask_the_gate(memory):
    _same(memory)
    assert ti._settle(memory, _decide(memory)[0])
    bank_index.invalidate(memory)
    pair = alias_collisions.Pair("bob-example", "robert-example")
    assert alias_collisions.ask_sync(memory, pair, ti.TODAY) is None
    from api.services import role_people, same_name_tend

    assert same_name_tend.ask_pair(memory, "bob-example", "robert-example", today=TODAY) is None
    assert role_people.ask_same(memory, "bob-example", "robert-example", "Context.") is None
    made = clarification_manager.ClarificationManager(memory).create(
        entity_name="Bob Example", source_episode=EP_A, uncertainty_type="Possible duplicate of Robert Example",
        suggested_classification="person", suggested_confidence=0.6, source_context="Bob Example")
    assert not made and _open(memory) == set()


# --------------------------------------------------------------------------- (c) a page edit is dropped


def test_a_page_edit_is_dropped_and_not_suggested_again(memory):
    _edit(memory)
    page = memory / "entities" / "beta-tool.md"
    before = page.read_bytes()
    d, _ = _decide(memory)
    assert (d.rule, d.request) == (silence_close.DROPPED, None)
    assert ti._settle(memory, d)
    assert page.read_bytes() == before, "not remembered as the person's own no"
    assert wrong_aliases.propose(memory, "beta-tool", "Gamma Tool", "the two are different things.") is None
    assert any(r["id"] == "inbox-001" for r in web_settle.list_settled(memory))
    inbox_tend.undo(memory, "inbox-001")
    assert _open(memory) == {"inbox-001"}


def test_a_page_edit_that_quotes_the_person_waits_for_them(memory):
    _edit(memory)
    fm = markdown_parser.parse(_path(memory)).frontmatter
    said = {"episode": EP_A, "start": 0, "end": 9, "hash": "x"}
    ti._item(memory, "inbox-001", **{**fm, "evidence": [{**said, "kind": "assistant"}]})
    assert _decide(memory)[0].rule == silence_close.DROPPED
    ti._item(memory, "inbox-001", **{**fm, "evidence": [{**said, "kind": "user"}]})
    assert _decide(memory) == (None, "persons_words")


def test_a_value_typed_without_the_space_before_its_unit_is_still_the_persons(memory):
    _say(memory, EP_A, "user: the shelf is 25.8mm tall.\n\nassistant: The shelf is 25.8 mm tall.")
    assert [h[2] for h in silence_close._hits(memory, EP_A, "25.8 mm", set())] == ["user", "assistant"]


@pytest.mark.parametrize("kind", ["sensitive", "chat_follow", "decision"])
def test_the_kinds_only_the_person_answers_never_settle(memory, kind):
    ti._entity(memory, "beta-tool", type="tool")
    ti._item(memory, "inbox-001", kind=kind, entity_id="beta-tool", entity_name="Beta Tool", created_date=ago(400))
    assert _decide(memory)[0] is None


# --------------------------------------------------------------------------- the clock


def test_thirty_days_count_from_when_it_could_be_answered(memory):
    _same(memory, created=ago(29))
    assert _decide(memory) == (None, "waiting")
    _same(memory, created=ago(30))
    assert _decide(memory)[0] is not None
    _same(memory, created=ago(90), remind_after=ago(10))
    assert _decide(memory) == (None, "waiting"), "a day it was put off does not count"
    _same(memory, created=ago(90), remind_after=(TODAY + timedelta(days=3)).isoformat())
    assert _decide(memory) == (None, "deferred")
    _conflict(memory, b_ep=f"ep_{ago(5)}_001", created=ago(90))
    assert _decide(memory) == (None, "waiting"), "a value added five days ago is five days old to the person"


def test_days_a_question_was_hidden_do_not_count(memory, monkeypatch):
    _edit(memory)
    silence_close.switch(memory, True)
    monkeypatch.setattr(silence_close, "is_hidden", lambda *a, **k: True)
    assert _decide(memory) == (None, "hidden")
    _pass(memory)   # the night saw it hidden
    monkeypatch.setattr(silence_close, "is_hidden", lambda *a, **k: False)
    assert _decide(memory) == (None, "waiting")
    later = (TODAY + timedelta(days=30)).isoformat()
    path = _path(memory)
    assert silence_close.Pass(memory, today=later).decide(path, markdown_parser.parse(path).frontmatter)[0] is not None


def test_a_question_an_unread_conversation_names_waits_for_sleep_to_read_it(memory):
    _conflict(memory)
    _say(memory, f"ep_{ago(1)}_001", "user: Alpha Project moved again.", processed=False)
    bank_index.invalidate(memory)
    assert _decide(memory) == (None, "unread")
    _say(memory, f"ep_{ago(1)}_001", "user: Go on.\n\nassistant: Alpha Project moved again.", processed=False)
    bank_index.invalidate(memory)
    assert _decide(memory)[0] is not None, "only the person's own words can hold their answer"


def test_what_the_person_pasted_is_not_their_word(memory):
    _conflict(memory, b_by="assistant")
    text = 'user: look\n<pasted_content id="1a">\nAlpha Project launches in Spring.\n</pasted_content id="1a">\nthanks'
    _say(memory, EP_A, text)
    path = memory / "entities" / "alpha-project.md"
    parsed = markdown_parser.parse(path)
    claim = parse_claims(parsed.body)[0]
    claim.source_trust, at = "agent_extracted", text.index("Alpha")
    claim.evidence = [Evidence(episode=EP_A, start=at, end=at + 31, kind="user")]
    markdown_parser.write(path, parsed.frontmatter, write_claims(parsed.body, [claim]))
    d, _ = _decide(memory)
    assert (d.request["option_key"], d.unsure) == ("b", True)


# --------------------------------------------------------------------------- the first run is held


def test_the_first_run_waits_for_a_go_where_old_questions_were_already_open(memory):
    _same(memory)
    assert silence_close.status(memory) == {"state": "held", "waiting": {"merge_suggestion": 1}, "left": {}}
    report = _pass(memory)
    assert report.settled == 0 and _open(memory) == {"inbox-001"}, "an update settles nothing by itself"
    silence_close.switch(memory, True)
    assert _open(memory) == {"inbox-001"}, "the go settles nothing either: the next Sleep does"
    assert _pass(memory).settled == 1 and _open(memory) == set()
    silence_close.switch(memory, False)
    assert silence_close.state(memory) == "off"


def test_a_go_with_a_list_settles_those_questions_as_they_were_read_and_no_other(memory):
    for n in (1, 2, 3):
        _same(memory, item=f"inbox-00{n}")
    marks = silence_close.status(memory, marks=True)["marks"]
    assert set(marks) == {"inbox-001", "inbox-002", "inbox-003"}
    silence_close.switch(memory, True, {k: marks[k] for k in ("inbox-001", "inbox-002")})
    path = _path(memory, "inbox-002")   # changed after it was read
    markdown_parser.write(path, {**markdown_parser.parse(path).frontmatter, "priority": 0.9}, "Something new was said.")
    ti._commit(memory)
    bank_index.invalidate(memory)
    seen = silence_close.status(memory)
    assert (seen["waiting"], seen["left"]) == ({"merge_suggestion": 1}, {"not_listed": 2})
    assert _pass(memory).settled == 1 and _open(memory) == {"inbox-002", "inbox-003"}
    assert _pass(memory).settled == 0, "the list holds on the nights after too"
    silence_close.switch(memory, True)
    assert _pass(memory).settled == 2 and _open(memory) == set(), "a go without a list is for every question"


def test_a_list_that_cannot_be_read_allows_nothing(memory):
    _same(memory)
    silence_close._save(memory, {"on": True, "only": "inbox-001"})
    assert _pass(memory).settled == 0 and _open(memory) == {"inbox-001"}


def test_a_memory_with_nothing_old_starts_by_itself_and_stays_started(memory):
    _same(memory, created=ago(3))
    _pass(memory)
    path = _path(memory)
    markdown_parser.write(path, {**markdown_parser.parse(path).frontmatter, "created_date": ago(31)}, "Context.")
    ti._commit(memory)
    bank_index.invalidate(memory)
    assert silence_close.state(memory) == "on"
    assert _pass(memory).settled == 1


def test_silence_is_last_a_question_the_judge_has_not_read_waits(memory):
    _conflict(memory, b_ep=EP_A, both=True)   # both on the page, one day: the judge's to read
    silence_close.switch(memory, True)

    def judge(*_a, **_k):
        raise RuntimeError("no answer")

    _pass(memory, judge=True, llm_fn=judge)
    assert "inbox-001" in _open(memory)
    _pass(memory)
    assert "inbox-001" not in _open(memory), "with no judge to wait for, silence settles it"


def test_the_switch_over_http(memory, monkeypatch):
    from fastapi.testclient import TestClient

    from api.config import get_settings
    from api.services import auth

    _same(memory)
    monkeypatch.setitem(main.app.dependency_overrides, get_settings, lambda: ti._Settings(memory))
    client = TestClient(main.app, headers={"Authorization": f"Bearer {auth.get_token()}"})
    assert client.get("/inbox/silence").json()["state"] == "held"
    assert client.post("/inbox/silence", params={"on": True}).json() == {
        "state": "on", "waiting": {"merge_suggestion": 1}, "left": {}}
    marks = client.get("/inbox/silence", params={"marks": True}).json()["marks"]
    assert set(marks) == {"inbox-001"}
    assert client.post("/inbox/silence", params={"on": True}, json={"only": {}}).json()["left"] == {"not_listed": 1}
    assert client.post("/inbox/silence", params={"on": True}, json={"only": marks}).json()["left"] == {}
    assert _open(memory) == {"inbox-001"}
