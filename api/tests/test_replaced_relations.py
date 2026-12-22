"""A relationship the person said took another's place closes the one it replaced (G289): the logic, no model.

Synthetic names only. The judge is a fake: it answers the list prompt with line numbers and the check with yes or no."""
from __future__ import annotations

import re

import pytest

from api.services import claim_pipeline, claims as C, entity_extractor, markdown_parser, replaced_relations as rr
from api.tests.test_new_user_endings import _bank, _settings

PAGE = "alpha-project"
OLD_DAY, NEW_DAY = "2026-09-24", "2026-11-08"


def _claim(cid, predicate, obj, *, subject=PAGE, day=OLD_DAY, said="user", kind="node", note="", **kw):
    c = C.Claim(id=cid, text=f"{subject} {predicate} {obj}", subject=subject, predicate=predicate, object=obj,
                object_kind=kind, valid_from=day, source_episodes=[f"ep_{day}_001"],
                evidence=[C.Evidence(episode=f"ep_{day}_001", start=0, end=5, hash="h", kind=said)] if said else [],
                **{"source_trust": "agent_extracted", "origin": "chatgpt", **kw})
    c.replaces = note
    return c


def _new(**kw):
    return _claim("new", "keeps-data-in", "sqlite", day=NEW_DAY, **{"note": "where the data is kept", **kw})


def _ids(new, *pool, kinds=None):
    return [c.id for c in rr.candidates(new, pool, kinds)]


# ---- what Stage 1 may say ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("raw, note", [("Postgres", "Postgres"), ("  where it  is kept ", "where it is kept"), (True, "not said"),
                                       (None, ""), (False, ""), ("null", ""), ("", ""), (["x"], ""), ("n/a", "")])
def test_the_note_is_a_short_text_or_nothing(raw, note):
    assert rr.note_of({"replaces": raw}) == note


def test_a_relationship_and_a_value_carry_the_note_and_an_ending_never_does():
    out = entity_extractor.entities_to_claims([{"episode_id": f"ep_{NEW_DAY}_001", "relationships": [
        {"source": "alpha", "target": "sqlite", "label": "keeps data in", "replaces": "Postgres"},
        {"source": "alpha", "target": "vercel", "label": "dropped", "replaces": "Vercel"},
        {"source": "alpha", "target": "sentry", "label": "uses"},
        {"source": "alpha", "target": "bun", "label": "runs on"},                        # two chunks of one conversation:
        {"source": "alpha", "target": "bun", "label": "runs on", "replaces": "Node"}],   # the second one read the change
        "values": [{"entity": "alpha", "attribute": "hosting", "value": "Fly", "replaces": "Vercel"}]}], None)
    assert [rr.replaces(c) for c in out] == ["Postgres", "", "", "Node", "Vercel"]
    assert all("replaces" not in c.to_dict() for c in out)      # read by one step, never stored


# ---- which lines are asked about ---------------------------------------------------------------------------------

def test_a_line_that_shares_one_end_is_a_candidate_on_its_own_page_or_another():
    lead = _claim("new", "leads-design-of", PAGE, subject="tomas", day=NEW_DAY, note="who leads the design")
    before = _claim("old", "leads-design-of", PAGE, subject="ines")
    other = _claim("other", "uses", "figma", subject="gamma")
    assert _ids(lead, before, other) == ["old"]
    assert _ids(_new(), _claim("a", "stores-data-in", "postgres"), other) == ["a"]
    assert _ids(_new(), _claim("v", "value-of-data-store", "Postgres", kind="literal")) == ["v"]


@pytest.mark.parametrize("why, old", [
    ("closed", _claim("x", "uses", "postgres", valid_to="2026-10-01")),
    ("said later", _claim("x", "uses", "postgres", day="2026-12-01")),
    ("the same conversation", _claim("x", "uses", "postgres", day=NEW_DAY)),
    ("the same two things", _claim("x", "uses", "sqlite")),
    ("the person's own claim", _claim("x", "uses", "postgres", source_trust="user_stated", origin="manual_edit")),
    ("picked by the person", _claim("x", "uses", "postgres", picked=OLD_DAY)),
    ("true for life", _claim("x", "born-in", "lisbon", decay_class="evergreen")),
    ("another observer's", _claim("x", "uses", "postgres", observer="external:bob-example")),
    ("another context's", _claim("x", "uses", "postgres", context="family")),
])
def test_what_is_never_asked_about(why, old):
    assert _ids(_new(), old) == [], why


def test_an_assistants_words_never_end_what_the_person_said():
    said, inferred = _claim("said", "uses", "postgres"), _claim("inferred", "uses", "mysql", said="assistant")
    assert _ids(_new(said="assistant"), said, inferred) == ["inferred"]
    assert set(_ids(_new(), said, inferred)) == {"said", "inferred"}


def test_a_page_of_many_lines_shows_the_likeliest_first_and_never_more_than_the_bound():
    many = [_claim(f"m{i}", "mentions", f"thing-{i}") for i in range(200)]
    named, worded, kin = (_claim("named", "stores-in", "postgres"), _claim("worded", "keeps-data-in", "mysql"),
                          _claim("kin", "runs", "redis"))
    got = _ids(_new(note="Postgres"), *many, kin, worded, named, kinds={"sqlite": "tool", "redis": "tool"})
    assert got[:3] == ["named", "worded", "kin"] and len(got) == rr.MAX_LINES


# ---- the answers ---------------------------------------------------------------------------------------------------

class _Judge:
    """Names the lines whose text holds one of ``pick``; says yes to a check whose EARLIER holds one of ``yes``;
    calls a sentence alone still true when it holds one of ``stands``."""

    def __init__(self, pick=(), yes=(), stands=()):
        self.pick, self.yes, self.stands, self.asked, self.checked, self.last = pick, yes, stands, [], [], []

    def __call__(self, prompt):
        if "EARLIER LINES" in prompt:
            self.asked.append(prompt)
            rows = re.findall(r"^(\d+)\. (.*)$", prompt, re.M)
            return {"replaced": [int(n) for n, text in rows if any(p in text for p in self.pick)]}
        if "THE SENTENCE:" in prompt:
            self.last.append(prompt)
            return {"today": "true" if any(s in prompt.split("LATER, ")[0] for s in self.stands) else "false", "same_kind": True}
        self.checked.append(prompt)
        return {"no_longer_so": any(y in prompt.split("LATER:")[0] for y in self.yes)}


@pytest.fixture
def words(monkeypatch):
    monkeypatch.setattr(rr._Words, "of", lambda self, claim: f"words of {claim.id}")


def test_every_answer_yes_closes_and_one_no_keeps(words):
    pool = {PAGE: [_claim("a", "stores-data-in", "postgres"), _claim("b", "uses", "redis"), _claim("c", "uses", "sentry")]}
    judge = _Judge(pick=("postgres", "redis"), yes=("postgres",))
    assert rr.plan([_new()], pool, judge) == {"new": {"a"}}
    assert len(judge.asked) == 1 and len(judge.checked) == 2 and len(judge.last) == 1 and "words of new" in judge.checked[0]


def test_a_wider_fact_stays_when_only_a_detail_inside_it_changed(words):
    """A promotion does not end working there, however sure the check was (the everyday Sleep of 2026-12-22)."""
    pool = {PAGE: [_claim("a", "works-at", "postgres"), _claim("b", "stores-in", "mysql")]}
    judge = _Judge(pick=("postgres", "mysql"), yes=("postgres", "mysql"), stands=("postgres",))
    assert rr.plan([_new()], pool, judge) == {"new": {"b"}} and len(judge.last) == 2


@pytest.mark.parametrize("last", [{}, None, {"today": "unclear"}, {"today": "true", "same_kind": True}, {"today": None},
                                  {"today": "false"}, {"today": "false", "same_kind": False}])
def test_only_a_plain_false_closes(words, last):
    judge = _Judge(pick=("postgres",), yes=("postgres",))
    ask = lambda p: last if "THE SENTENCE:" in p else judge(p)  # noqa: E731
    assert rr.plan([_new()], {PAGE: [_claim("a", "uses", "postgres")]}, ask) == {}


def test_no_word_of_change_no_words_no_older_line_or_no_judge_costs_no_call(words, monkeypatch):
    pool, judge = {PAGE: [_claim("a", "uses", "postgres")]}, _Judge(pick=("postgres",), yes=("postgres",))
    assert rr.plan([_new(note="")], pool, judge) == {} and rr.plan([_new()], {}, judge) == {}
    assert rr.plan([_new()], pool, None) == {}
    monkeypatch.setattr(rr._Words, "of", lambda self, claim: "")
    assert rr.plan([_new()], pool, judge) == {} and not judge.asked


@pytest.mark.parametrize("reply", [{}, None, {"replaced": "1"}, {"replaced": [0, 9, "x", None]}])
def test_an_unusable_reply_or_a_failed_call_keeps_every_line(words, reply):
    pool = {PAGE: [_claim("a", "uses", "postgres")]}
    assert rr.plan([_new()], pool, lambda _p: reply) == {}

    def down(_prompt):
        raise RuntimeError("engine")
    assert rr.plan([_new()], pool, down) == {}


def test_the_calls_are_bounded(words):
    news = [_claim(f"n{i}", "uses", f"tool-{i}", day=NEW_DAY, note="x") for i in range(rr.MAX_ASKS + 9)]
    judge = _Judge(pick=("postgres",))
    rr.plan(news, {PAGE: [_claim("a", "uses", "postgres")]}, judge)
    assert len(judge.asked) == rr.MAX_ASKS and len(judge.checked) <= rr.MAX_CHECKS


# ---- through the pipeline, the record and its Undo -------------------------------------------------------------------

def _read(memory, day, rows, said, speaker="user", turn="{}"):
    """One conversation on disk and what Stage 1 made of it, each relationship resting on the whole line."""
    ep = f"ep_{day}_001"
    from api.services import evidence

    markdown_parser.write(memory / "episodes" / f"{ep}.md", {"id": ep, "timestamp": f"{day}T10:00:00+00:00", "source": "chatgpt"},
                          f"{speaker}: {turn.format(said)}\n")
    text = evidence.source_text(memory, ep)
    start = text.index(said)
    span = {"episode": ep, "start": start, "end": start + len(said), "hash": evidence.body_hash(text), "kind": speaker}
    return [{"episode_id": ep, "origin": "chatgpt", "entities": [], "relationships": [
        {"source": PAGE, "label": label, "target": target, "source_episode": ep, "source_episode_timestamp": f"{day}T10:00:00",
         "evidence": [span], **({"replaces": note} if note else {})} for label, target, note in rows]}]


def _nights(tmp_path, note="where the data is kept", speaker="user", pick=("Postgres",), yes=("Postgres",), turn="{}"):
    memory = _bank(tmp_path)
    (memory / "episodes").mkdir(exist_ok=True)
    first = _read(memory, OLD_DAY, [("stores its data in", "Postgres", ""), ("uses", "Redis", "")], "It stores its data in Postgres.")
    claim_pipeline.run_claim_pipeline(first, [], memory, _settings(memory), now_date=OLD_DAY)
    judge = _Judge(pick, yes)
    second = _read(memory, NEW_DAY, [("keeps its data in", "SQLite", note)], "It keeps its data in SQLite now.", speaker, turn)
    out = claim_pipeline.run_claim_pipeline(second, [], memory, _settings(memory), now_date=NEW_DAY, value_judge=judge)
    page = {c.object: c for c in C.parse_claims(markdown_parser.parse(memory / "entities" / f"{PAGE}.md").body)}
    return memory, page, out, judge


def test_a_change_said_closes_the_old_line_keeps_the_rest_and_deletes_nothing(tmp_path):
    memory, page, out, _judge = _nights(tmp_path)
    assert page["postgres"].valid_to == NEW_DAY and page["postgres"].superseded_by == page["sqlite"].id
    assert page["sqlite"].valid_to is None and page["redis"].valid_to is None
    assert [a["action"] for a in out["audit"] if a["action"].startswith("replaced")] == ["replaced"]
    from api.services import web_settle

    (row,) = web_settle.list_settled(memory)
    assert row["id"] == "chg-001" and row["group"] == "sleep" and row["quote"] == "It keeps its data in SQLite now."


@pytest.mark.parametrize("kw", [{"note": ""}, {"speaker": "assistant"}, {"pick": ()}, {"yes": ()},
                                {"turn": "Look at this:\n<pasted_content>\n{}\n</pasted_content>"}])
def test_only_mentioned_said_by_the_assistant_pasted_or_refused_once_both_stay(tmp_path, kw):
    memory, page, _out, _judge = _nights(tmp_path, **kw)
    assert page["postgres"].valid_to is None and page["sqlite"].valid_to is None
    assert not list((memory / "inbox").rglob("chg-*.md"))


def test_the_undo_reopens_it_and_sleep_never_closes_it_again(tmp_path):
    memory, _page, _out, _judge = _nights(tmp_path)
    paths, lines, rec = rr.undo(memory, "chg-001")
    page = {c.object: c for c in C.parse_claims(markdown_parser.parse(memory / "entities" / f"{PAGE}.md").body)}
    assert page["postgres"].valid_to is None and page["postgres"].superseded_by is None and page["sqlite"].supersedes is None
    assert rec["rule"] == rr.RULE and len(lines) == 2 and not (memory / paths[-1]).exists()
    with pytest.raises(rr.NotUndoable):
        rr.undo(memory, "chg-001")
    judge = _Judge(("Postgres",), ("Postgres",))
    again = _read(memory, "2026-11-20", [("moved its data to", "DuckDB", "Postgres")], "Its data is in DuckDB now.")
    claim_pipeline.run_claim_pipeline(again, [], memory, _settings(memory), now_date="2026-11-20", value_judge=judge)
    page = {c.object: c for c in C.parse_claims(markdown_parser.parse(memory / "entities" / f"{PAGE}.md").body)}
    assert page["postgres"].valid_to is None


def test_a_fact_waiting_under_a_name_with_no_page_closes_where_it_waits_and_its_undo_reopens_it(tmp_path):
    from api.services import pending_store
    from api.services.pending_store import PendingEntity

    memory = _bank(tmp_path)
    (memory / "episodes").mkdir(exist_ok=True)

    def night(day, who, said, note="", judge=None):
        read = _read(memory, day, [], said)
        rel = _read(memory, day, [("x", "y", note)], said)[0]["relationships"][0]
        read[0]["relationships"] = [{**rel, "source": who, "label": "leads the design of", "target": PAGE}]
        pending_store.upsert(memory, PendingEntity(who, "person", "", f"ep_{day}_001", 0.6, [], []))
        claim_pipeline.run_claim_pipeline(read, [], memory, _settings(memory), now_date=day, value_judge=judge)

    def held():
        return {c.subject: c for c in rr.held_claims(memory)}

    night(OLD_DAY, "Ines Calder", "Ines Calder leads the design.")
    assert held()["ines-calder"].valid_to is None
    night(NEW_DAY, "Tomas Rell", "Tomas Rell leads the design since this week.", "who leads the design", _Judge(("Ines",), ("Ines",)))
    assert held()["ines-calder"].valid_to == NEW_DAY and held()["tomas-rell"].valid_to is None

    # The day she gets a page, it reaches it as history.
    (memory / "entities" / "ines-calder.md").write_text("---\nname: Ines Calder\ntype: person\n---\n\nInes Calder.\n")
    import shutil

    other = tmp_path / "copy"
    shutil.copytree(memory, other)
    claim_pipeline.run_claim_pipeline([], [], other, _settings(other), now_date="2026-11-20", name_to_id={"Ines Calder": "ines-calder"})
    (c,) = C.parse_claims(markdown_parser.parse(other / "entities" / "ines-calder.md").body)
    assert c.valid_to == NEW_DAY and c.superseded_by == held()["tomas-rell"].id

    for bank in (memory, other):        # undone where it waits, and undone on the page it went to
        paths, _lines, _rec = rr.undo(bank, "chg-001")
        assert paths[0] == (pending_store.PENDING_STORE_FILE if bank is memory else "entities/ines-calder.md")
    assert held()["ines-calder"].valid_to is None and held()["ines-calder"].picked


def test_an_undo_is_refused_when_the_fact_changed_since(tmp_path):
    memory, _page, _out, _judge = _nights(tmp_path)
    path = memory / "entities" / f"{PAGE}.md"
    parsed = markdown_parser.parse(path)
    claims = C.parse_claims(parsed.body)
    next(c for c in claims if c.object == "postgres").valid_to = "2026-11-01"
    markdown_parser.write(path, parsed.frontmatter, C.write_claims(parsed.body, claims))
    with pytest.raises(rr.NotUndoable, match="changed since"):
        rr.undo(memory, "chg-001")


def test_the_route_undoes_it_as_the_persons_commit_and_a_failed_commit_changes_nothing(tmp_path, monkeypatch):
    import asyncio
    import subprocess

    from fastapi import HTTPException

    from api.routers import inbox as router
    from api.services import web_settle

    memory, _page, _out, _judge = _nights(tmp_path)

    def git(*args):
        return subprocess.run(["git", "-C", str(memory), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              capture_output=True, text=True, check=True).stdout

    git("init", "-q"), git("config", "user.name", "t"), git("config", "user.email", "t@example.com")
    git("add", "-A"), git("commit", "-qm", "night")

    def undo():
        return asyncio.run(router.undo_settled("chg-001", settings=_settings(memory)))

    with monkeypatch.context() as m:
        def boom(*_a, **_k):
            raise RuntimeError("index locked")
        m.setattr(web_settle, "commit_sync", boom)
        with pytest.raises(RuntimeError):
            undo()
    assert git("status", "--porcelain") == ""
    assert undo() == {"status": "reopened", "id": "chg-001"}
    assert "Change undone" in git("log", "--format=%s") and "Cicada-Author: user" in git("log", "--format=%B")
    assert "chg-001" not in git("ls-files")
    with pytest.raises(HTTPException) as gone:
        undo()
    assert gone.value.status_code == 404
