"""Two names that may be one person or one thing (G209, 2026-12-22, `two_names`).

A scripted judge and screen on a scratch bank with real git. Every name is invented; no engine, no network."""
from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import date
from pathlib import Path

import pytest

from api.services import (bank_index, inbox_ask_gate, inbox_tend, inbox_wording, join_undo, markdown_parser, merge_rejections,
                          predicates, same_name_doubts, search_index, two_names)
from api.services.claims import Claim, write_claims

TODAY = date(2026, 11, 20)
A_LINE = "Memo restored the green tram at the Vallejo depot"
B_LINE = "Guillermo Ibarra restored the green tram at the Vallejo depot"


def run(coro):
    return asyncio.run(coro)


def _git(memory: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(memory), *args], check=True, capture_output=True, text=True).stdout


def _commit(memory: Path, msg: str = "seed") -> None:
    _git(memory, "add", "-A")
    _git(memory, "commit", "-qm", msg)
    bank_index.invalidate(memory)


class _Settings:
    def __init__(self, memory_path: Path):
        self.memory_path = memory_path
        self.inbox_defer_days = 30
        self.litellm_model = "test-model"
        self.llm_mode = "byok"
        self.two_names = True


@pytest.fixture
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    m = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (m / sub).mkdir(parents=True)
    predicates.install_predicate_map(m)
    _git(m, "init", "-q")
    _git(m, "config", "user.email", "t@example.com")
    _git(m, "config", "user.name", "t")
    markdown_parser.write(m / "entities" / "ines-varga.md", {"name": "Ines Varga", "type": "person", "owner": True}, "")
    _commit(m)
    return m


_N = iter(range(1, 10_000))


def say(memory: Path, name: str, line: str, *, kind: str = "person", said: str | None = None, **fm) -> str:
    """A conversation in which the person says ``line``, and the page ``name`` it is a claim of (made, or added to)."""
    from api.services.claims import parse_claims
    from api.services.id_utils import sanitize_id

    n, eid = next(_N), sanitize_id(name)
    ep = f"ep_2026-11-{1 + n % 18:02d}_{n:03d}"
    markdown_parser.write(memory / "episodes" / f"{ep}.md",
                          {"id": ep, "timestamp": f"{ep[3:13]}T09:00:00+00:00", "processed": True, "title": "chat",
                           "source": "claude-code"}, f"user: {said or line}.\nassistant: Noted.\n")
    path = memory / "entities" / f"{eid}.md"
    if path.exists():
        page = markdown_parser.parse(path)
        meta, claims = dict(page.frontmatter), parse_claims(page.body)
        meta["source_episodes"] = [*meta["source_episodes"], ep]
    else:
        meta, claims = {"name": name, "type": kind, "status": "active", "confidence": 0.8, "created": ep[3:13],
                        "last_referenced": ep[3:13], "source_episodes": [ep], "related": [], "version": 1}, []
    meta.update(fm)
    claims.append(Claim(id=f"clm_{ep[3:13]}_{n:08x}", text=line, subject=eid, predicate="did", object=line,
                        object_kind="literal", source_episodes=[ep]))
    markdown_parser.write(path, meta, write_claims(f"## Summary\n{name}.\n", claims))
    _commit(memory, f"night {n}")
    return eid


def script(*answers):
    queue, calls = list(answers), []

    async def ask(system, prompt):
        calls.append(prompt)
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    ask.calls = calls
    return ask


def screen_all():
    """A screen that says yes to every pair it is shown: the bar must hold without it."""
    calls = []

    async def ask(system, prompt):
        calls.append(prompt)
        pairs, n = [], 0
        for line in prompt.splitlines():
            if line.startswith("N") and line.split(".")[0][1:].isdigit():
                n = int(line.split(".")[0][1:])
            elif line.startswith("   ") and line[4:5] == ".":
                pairs.append({"n": n, "other": line[3]})
        return {"pairs": pairs}

    ask.calls = calls
    return ask


def fact(here=A_LINE, there=B_LINE, how="nickname", **more) -> dict:
    return {"verdict": "one", "leaning": "one", "how": how, "said": None, "here": here, "there": there,
            "known_a": "who restored a tram", "known_b": "who restored a tram", "reason": "r", **more}


def said(words: str, verdict: str = "one", **more) -> dict:
    return {"verdict": verdict, "how": "other", "said": words, "reason": "r", **more}


WAIT = {"verdict": "cannot_tell", "leaning": "none", "known_a": "who sold you a kayak",
        "known_b": "the notary who prepared your deed", "reason": "r"}


def tend(memory, judge, screen=None, **kw):
    search_index.ensure_fresh(memory, wait=True, max_age_s=0)
    return run(two_names.tend(memory, _Settings(memory), judge, screen or screen_all(), today=TODAY, **kw))


def pages(memory) -> set[str]:
    return {p.stem for p in (memory / "entities").glob("*.md")} - {"ines-varga"}


def opened(memory) -> list[dict]:
    return [markdown_parser.parse(p).frontmatter for p in sorted((memory / "inbox").glob("inbox-*.md"))]


def memo(memory) -> None:
    say(memory, "Memo", A_LINE)
    say(memory, "Guillermo Ibarra", B_LINE)


# --------------------------------------------------------------------------- names, read by code


@pytest.mark.parametrize("a,b,person,how", [
    ("Guillermo Ibarra", "Memo", True, "nickname"), ("Jonas Thorsen", "JT", True, "initials"),
    ("Nordic Tide Institute", "NTI", False, "initials"), ("Алексей Громов", "Aleksei Gromov", True, "alphabet"),
    ("Σοφία Παππά", "Sofia Pappa", True, "alphabet"),
    ("Maja Lind", "Mia Lind", True, ""), ("Orchard", "Huerto", False, ""), ("Kelvo", "Kelvo Notes", False, ""),
    ("Memo", "Guillermo", False, ""), ("PR #1140", "PR #1144", False, ""), ("Mango", "Mongo", False, "spelling"),
    ("Kit", "Kid", False, ""), ("La Casa del Viento", "Casa del Viento", False, "spelling")])
def test_the_forms_of_a_name_code_can_see(a, b, person, how):
    assert two_names.form(a, b, person=person) == how == two_names.form(b, a, person=person)


@pytest.mark.parametrize("handle", ["0xZorb", "777abc", "1999pip1999"])
def test_a_handle_with_digits_is_nobodys_nickname(handle):
    """A digit read as another alphabet, which could be any name (the dry run of 2026-12-22): 36 of 89 doubts were these."""
    assert [two_names.form(handle, n, person=True) for n in ("Greta Falk", "Mona Lind", "Bruno")] == ["", "", ""]
    assert two_names.form(handle, handle.lower(), person=True) == "spelling"


def test_a_word_in_letters_the_code_cannot_read_is_nobodys_nickname():
    assert two_names.form("美琳", "Bruno", person=True) == ""


@pytest.mark.parametrize("full", ["Jonas A. Thorsen", "Ines's brother", "N.O.V.A.", "J F Thorsen"])
def test_a_lone_letter_in_a_name_fits_nobody(full):
    """A middle initial fitted every name that starts with it, so nobody was ever `alone` (the dry run of 2026-12-22)."""
    assert [two_names.form(n, full, person=True) for n in ("Adrian", "Sam", "Nadia", "Oskar", "Frida")] == [""] * 5


def test_a_title_is_no_first_name():
    assert two_names.form("ProfessorPlum", "Professor Oskar Lind", person=True) == ""
    assert two_names.form("Oskar", "Professor Oskar", person=True) == "nickname"


def test_an_alias_of_one_word_decides_nothing():
    assert two_names.forms(["Alex Finn"], ["Alex Florensa", "Alex"], person=True) == ""
    assert two_names.forms(["Monte Carlo method", "MC"], ["Megatron Cantina", "MC"], person=False) == ""
    assert two_names.forms(["Memo"], ["Tranviario", "Guillermo Ibarra"], person=True) == "nickname"


def test_no_model_is_asked_about_the_relatives_two_names_already_say_are_two(memory):
    cases = json.loads((Path(__file__).parents[2] / "benchmarks/consolidation/two_people_cases.json").read_text())["two"]
    for n, case in enumerate(cases):
        a, b = (two_names.Thing(f"{i}-{n}", name, [name], "person", True, []) for i, name in enumerate(case["names"]))
        assert two_names.may_be_one(memory, a, b), case


def test_it_is_off_until_it_is_turned_on(memory):
    from api.config import Settings

    assert Settings(_env_file=None).two_names is False
    memo(memory)
    off = _Settings(memory)
    off.two_names = False
    judge = script(fact())
    report = run(two_names.run_tail(memory, off, user_triggered=True, judge=judge, screen=screen_all(), today=TODAY))
    assert report.joined == 0 and judge.calls == [] and not two_names._state_file(memory).exists()


# --------------------------------------------------------------------------- one


def test_a_nickname_and_one_specific_fact_join_as_one_undoable_settle(memory):
    memo(memory)
    judge = script(fact())
    report = tend(memory, judge)
    assert report.joined == 1 and len(judge.calls) == 2 and "sceptical" in judge.calls[1]
    assert pages(memory) == {"guillermo-ibarra"}                          # the fuller name stays
    page = markdown_parser.parse(memory / "entities" / "guillermo-ibarra.md")
    assert "Memo" in page.frontmatter["aliases"] and A_LINE in page.body
    assert opened(memory) == [] and same_name_doubts.names(memory) == {}
    assert _git(memory, "status", "--porcelain").strip() == ""


def test_undoing_the_join_keeps_them_apart_for_good(memory):
    memo(memory)
    tend(memory, script(fact()))
    item = next((memory / "inbox" / "settled").glob("inbox-*.md")).stem
    inbox_tend.undo(memory, item)
    bank_index.invalidate(memory)
    assert pages(memory) == {"memo", "guillermo-ibarra"}
    say(memory, "Memo", "Memo restored the green tram again")
    judge = script(fact())
    assert tend(memory, judge).joined == 0 and judge.calls == []


def test_the_persons_own_words_join_two_names_that_share_nothing(memory):
    say(memory, "Orchard", "Orchard counts the harvest crates", kind="project")
    words = "Orchard goes out under the name Huerto, it is the same app"
    say(memory, "Huerto", words, kind="project")
    assert tend(memory, script(said(words))).joined == 1
    assert len(pages(memory)) == 1


# --------------------------------------------------------------------------- never a wrong one


def test_a_shared_fact_alone_never_joins(memory):
    """A couple shares the house: both reads say one, and the names are not forms of one name."""
    say(memory, "Rasmus", "Rasmus bought the lighthouse at Brennvik")
    say(memory, "Tilda", "Tilda bought the lighthouse at Brennvik")
    judge = script(fact("Rasmus bought the lighthouse at Brennvik", "Tilda bought the lighthouse at Brennvik"))
    report = tend(memory, judge)
    assert report.joined == 0 and judge.calls == []         # nothing said names both, so nothing could ever show them one
    say(memory, "Tilda", "Tilda and Rasmus painted it blue")
    assert tend(memory, judge).joined == 0 and judge.calls
    assert pages(memory) == {"rasmus", "tilda"}


def test_a_nickname_that_fits_somebody_else_too_never_joins_on_a_fact(memory):
    memo(memory)
    say(memory, "Guillermo Prado", "Guillermo Prado teaches cello in Merida")
    assert tend(memory, script(fact())).joined == 0
    assert {"memo", "guillermo-ibarra"} <= pages(memory)


def _hear(memory: Path, words: str) -> None:
    """A meeting in which somebody else says ``words``."""
    n = next(_N)
    ep = f"ep_2026-11-{1 + n % 18:02d}_{n:03d}"
    markdown_parser.write(memory / "episodes" / f"{ep}.md", {"id": ep, "timestamp": f"{ep[3:13]}T09:00:00+00:00", "processed": True,
                                                              "title": "meeting", "source": "meeting"}, f"speaker:Mina Okoye: {words}\n")
    for page in pages(memory):
        path = memory / "entities" / f"{page}.md"
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, {**parsed.frontmatter, "source_episodes": [*parsed.frontmatter["source_episodes"], ep]}, parsed.body)
    _commit(memory)


@pytest.mark.parametrize("words,joins", [("Memo is Guillermo Ibarra", True), ("Is Memo Guillermo Ibarra?", False),
                                         ("I think Memo is Guillermo Ibarra", False), ("Memo is not Guillermo Ibarra", False)])
def test_a_named_speaker_counts_only_as_a_plain_statement(memory, words, joins):
    memo(memory)
    _hear(memory, words)
    assert tend(memory, script(said(words))).joined == int(joins)


def test_somebody_elses_words_never_join_names_that_do_not_fit(memory):
    """Wrong, or a joke: both reads believe it, and the pair still stays two."""
    say(memory, "Rasmus", "Rasmus keeps bees")
    say(memory, "Tilda", "Tilda sells kayaks")
    _hear(memory, "Rasmus is Tilda")
    judge = script(said("Rasmus is Tilda"))
    assert tend(memory, judge).joined == 0 and judge.calls


def test_two_names_one_turn_holds_never_join_on_a_fact(memory):
    """Ruling 74 (b): named together, only words that present them as one join them."""
    memo(memory)
    say(memory, "Memo", "Memo and Guillermo Ibarra came to supper")
    assert tend(memory, script(fact())).joined == 0


def test_a_common_fact_or_one_nobody_said_is_no_evidence(memory):
    memo(memory)
    invented = tend(memory, script(fact(here="Memo and Guillermo are the same man")))
    assert invented.joined == 0 and invented.read == 1


def test_a_common_word_is_no_fact(memory):
    for i in range(8):
        say(memory, f"Person Number{i}x", f"Person Number{i}x goes to the Brennvik gym", kind="person")
    say(memory, "Memo", "Memo goes to the Brennvik gym")
    say(memory, "Guillermo Ibarra", "Guillermo Ibarra goes to the Brennvik gym")
    a, b = "Memo goes to the Brennvik gym", "Guillermo Ibarra goes to the Brennvik gym"
    assert tend(memory, script(fact(a, b))).joined == 0


def test_the_sceptical_read_has_to_agree(memory):
    memo(memory)
    assert tend(memory, script(fact(), WAIT)).joined == 0
    assert set(same_name_doubts.names(memory)) == {("guillermo-ibarra", "memo")}


@pytest.mark.parametrize("a,b,kind", [("Kelvo", "Kelvo Notes", "project"), ("Maja Lind", "Tilda Lind", "person")])
def test_a_product_and_two_full_names_never_reach_a_model(memory, a, b, kind):
    say(memory, a, f"{a} opened the Brennvik ferry stall", kind=kind)
    say(memory, b, f"{b} opened the Brennvik ferry stall", kind=kind)
    judge = script(fact())
    assert tend(memory, judge).read == 0 and judge.calls == []


@pytest.mark.parametrize("how", ["nickname", "spelling", "translation"])
def test_two_sisters_with_near_names_and_one_fact_never_join_whatever_the_reads_say(memory, how):
    a, b = "Maja Lind opened the Brennvik ferry stall", "Mia Lind opened the Brennvik ferry stall"
    say(memory, "Maja Lind", a)
    say(memory, "Mia Lind", b)
    assert tend(memory, script(fact(a, b, how=how))).joined == 0


def test_a_things_translated_name_joins_on_a_specific_fact_and_an_unnamed_relation_does_not(memory):
    a, b = "La Casa del Viento sleeps nine above Cadaques", "The House of the Wind sleeps nine above Cadaques"
    say(memory, "La Casa del Viento", a, kind="location")
    say(memory, "The House of the Wind", b, kind="location")
    assert tend(memory, script(fact(a, b, how="other"))).joined == 0
    say(memory, "La Casa del Viento", "La Casa del Viento has a terrace", kind="location")
    assert tend(memory, script(fact(b, a, how="translation"))).joined == 1     # the one more was said of is B now


def test_a_person_is_never_a_thing(memory):
    say(memory, "Memo", A_LINE)
    say(memory, "Tranvia", "Tranvia is the green tram at the Vallejo depot", kind="project")
    judge = script(fact())
    assert tend(memory, judge).read == 0 and judge.calls == []


# --------------------------------------------------------------------------- the doubt


def test_an_unclear_pair_is_held_on_record_and_nobody_else_proposes_it(memory):
    memo(memory)
    tend(memory, script(WAIT))
    assert ("guillermo-ibarra", "memo") in merge_rejections.kept_apart(memory)
    assert not merge_rejections.is_rejected(memory, "memo", "guillermo-ibarra")      # a doubt, not a "two"
    assert _git(memory, "status", "--porcelain").strip() == ""


def test_a_doubt_is_read_again_only_when_something_new_is_said(memory):
    memo(memory)
    tend(memory, script(WAIT))
    say(memory, "Tilda Moe", "Tilda Moe keeps bees")
    judge = script(fact())
    assert tend(memory, judge).read == 0 and judge.calls == []
    words = "Memo is what everybody calls Guillermo Ibarra"
    say(memory, "Memo", words)
    assert tend(memory, script(said(words))).joined == 1


def test_later_words_that_name_two_settle_it_the_other_way_undoably(memory):
    memo(memory)
    tend(memory, script(WAIT))
    words = "Memo met Guillermo Ibarra for the first time today"
    say(memory, "Memo", words)
    report = tend(memory, script(said(words, "two")))
    assert (report.apart, report.joined) == (1, 0)
    assert merge_rejections.is_rejected(memory, "memo", "guillermo-ibarra") and opened(memory) == []
    item = next((memory / "inbox" / "settled").glob("inbox-*.md")).stem
    inbox_tend.undo(memory, item)
    assert not merge_rejections.is_rejected(memory, "memo", "guillermo-ibarra")


def test_two_needs_words_that_name_both(memory):
    memo(memory)
    report = tend(memory, script({"verdict": "two", "said": None, "reason": "r"}))
    assert report.apart == 0 and report.asked == 0
    assert same_name_doubts.names(memory)[("guillermo-ibarra", "memo")]["leans"] == "two"


def test_a_merge_carries_the_doubt_to_the_page_that_stays(memory):
    same_name_doubts.add_names(memory, [("memo", "guillermo-ibarra"), ("tilda", "tilda-moe")], today="2026-11-20")
    same_name_doubts.fold(memory, "memo", "memo-ibarra")
    assert set(same_name_doubts.names(memory)) == {("guillermo-ibarra", "memo-ibarra"), ("tilda", "tilda-moe")}


# --------------------------------------------------------------------------- the question


def test_a_doubt_becomes_one_question_with_what_was_said_of_each(memory):
    memo(memory)
    assert tend(memory, script(WAIT)).asked == 1
    fm = opened(memory)[0]
    assert fm["title"] == ("Is Memo, who sold you a kayak, the same person as Guillermo Ibarra, the notary who prepared "
                           "your deed?")
    assert inbox_wording.spoken(fm, TODAY.isoformat()).question == fm["title"]
    say(memory, "Memo", "Memo likes figs")
    assert tend(memory, script(WAIT)).asked == 0                      # once


def test_a_reminder_that_does_not_read_as_one_is_left_out():
    assert two_names._clause("who sold you a kayak") and two_names._clause("the notary who prepared your deed")
    assert not two_names._clause("said bought new gloves") and not two_names._clause("who " + "x" * 80)


def test_a_bare_question_already_open_is_said_with_what_was_said_of_each(memory):
    memo(memory)
    markdown_parser.write(memory / "inbox" / "inbox-007.md", {
        "kind": "merge_suggestion", "required_input": "merge", "status": "pending", "priority": 0.4, "entity_id": "guillermo-ibarra",
        "entity_name": "Guillermo Ibarra", "title": "Is Guillermo Ibarra the same as Memo?", "created_date": "2026-11-18",
        "merge_target_hint": "memo", "detected": "person_duplicate"}, "Asked.")
    _commit(memory)
    tend(memory, script(WAIT))
    fm, = opened(memory)
    assert "who sold you a kayak" in fm["title"] and _git(memory, "status", "--porcelain").strip() == ""
    say(memory, "Memo", "Memo is what everybody calls Guillermo Ibarra")
    assert tend(memory, script(said("Memo is what everybody calls Guillermo Ibarra"))).joined == 1
    assert opened(memory) == [] and pages(memory) == {"guillermo-ibarra"}


def test_a_pair_only_the_small_model_thought_of_leaves_no_trace(memory):
    """Two people named in one sentence: read once, held nowhere, asked never, no record that they are two."""
    say(memory, "Rasmus", "Rasmus and Tilda came to supper")
    say(memory, "Tilda", "Tilda keeps bees")
    judge = script(said("Rasmus and Tilda came to supper", "two"))
    assert tend(memory, judge).apart == 0 and judge.calls
    again = script(WAIT)
    assert tend(memory, again).read == 0 and again.calls == []
    assert same_name_doubts.names(memory) == {} and opened(memory) == [] and merge_rejections.load_rejected(memory) == set()


def test_the_question_comes_up_when_either_name_does(memory):
    memo(memory)
    tend(memory, script(WAIT))
    fm = opened(memory)[0]
    for words, comes in (("lunch with Memo", True), ("I wrote to Guillermo Ibarra", True), ("the tram is late", False)):
        assert inbox_ask_gate.relevant(inbox_ask_gate.with_page_names(memory, fm), words)[0] is comes


def test_no_more_than_a_few_questions_a_run(memory):
    for i, (short, full) in enumerate([("Memo", "Guillermo Ibarra"), ("Kiko", "Francisco Duarte"), ("Bob", "Robert Falk"),
                                       ("Peggy", "Margaret Orne"), ("Sasha", "Alexander Brandt")]):
        say(memory, short, f"{short} mends clocks{i}")
        say(memory, full, f"{full} mends clocks{i}")
    report = tend(memory, script(WAIT))
    assert report.asked == two_names.MAX_QUESTIONS and report.held == 5


# --------------------------------------------------------------------------- what a run looks at


def test_a_bank_that_was_there_before_is_not_swept(memory, monkeypatch):
    memo(memory)
    head = _git(memory, "rev-parse", "HEAD").strip()
    two_names._save_state(memory, {"mark": head})
    screen = screen_all()
    assert tend(memory, script(fact()), screen).looked == 0 and screen.calls == []
    say(memory, "Tilda Moe", "Tilda Moe keeps bees")
    assert tend(memory, script(fact()), screen).looked == 1


def test_initials_of_a_thing_go_through_the_screen_and_a_nickname_does_not(memory):
    async def nobody(system, prompt):
        return {"pairs": []}

    say(memory, "Nordic Tide Institute", "Nordic Tide Institute funds the buoy at Brennvik", kind="company")
    say(memory, "NTI", "NTI funds the buoy at Brennvik", kind="company")
    assert tend(memory, script(fact()), nobody).read == 0
    memo(memory)
    assert tend(memory, script(fact()), nobody).joined == 1


def test_one_run_reads_the_bank_once_however_many_names_changed(memory, monkeypatch):
    for i in range(12):
        say(memory, f"Thing{i} Alpha", f"Thing{i} Alpha hums{i}", kind="project")
    loads = []
    real = same_name_doubts.pairs
    monkeypatch.setattr(same_name_doubts, "pairs", lambda m: loads.append(1) or real(m))
    tend(memory, script(WAIT), script({"pairs": []}))
    assert len(loads) <= 2


def test_a_plan_limit_leaves_the_names_for_the_next_run(memory):
    from api.services import engine_errors

    memo(memory)

    async def stop(system, prompt):
        raise engine_errors.EngineThrottled("limit")

    report = run(two_names.run_tail(memory, _Settings(memory), user_triggered=True, judge=stop, screen=screen_all(), today=TODAY))
    assert "plan_limit" in report.skipped and pages(memory) == {"memo", "guillermo-ibarra"}
    assert tend(memory, script(fact())).joined == 1


def test_a_dry_run_writes_and_remembers_nothing(memory):
    memo(memory)
    rows = []
    tend(memory, script(fact()), dry_run=True, trace=rows.append, ids=["memo"])
    assert rows[0]["outcome"].what == "join" and pages(memory) == {"memo", "guillermo-ibarra"}
    assert not two_names._state_file(memory).exists() and _git(memory, "status", "--porcelain").strip() == ""


def test_what_is_remembered_holds_no_name(memory):
    memo(memory)
    tend(memory, script(WAIT))
    text = json.dumps(two_names._state(memory))
    assert "tram" not in text and "Guillermo" not in text


# --------------------------------------------------------------------------- one account, one other person (`two_name_proofs`)


def on_x(*handles: str) -> list[dict]:
    return [{"ref": f"https://x.com/{h}", "kind": "url", "predicate": "x", "added_by": "user", "added_at": "2026-11-01"} for h in handles]


def person(name: str, *handles: str, **fm) -> two_names.Thing:
    return two_names.Thing(name.lower().replace(" ", "-"), name, [name, *fm.pop("names", [])], fm.pop("kind", "person"), True, [],
                           {"sources": on_x(*handles), **fm})


def shared(a, b, *others) -> str:
    return two_names.Names(Path("."), {t.id: t for t in (a, b, *others)}).account(a, b)


ONE = {"verdict": "one", "leaning": "one", "how": "other", "said": None, "here": None, "there": None, "reason": "r"}


def test_one_personal_account_on_both_is_seen():
    assert shared(person("Kit Moreau", "kitmor9"), person("Kit", "KitMor9")) == "@kitmor9 on X"
    assert shared(person("Kit Moreau", "kitmor9"), person("Kit", names=["@kitmor9"])) == "@kitmor9 on X"
    assert shared(person("Kit Moreau", "kitmor9"), person("Kit (kitmor9)")) == "@kitmor9 on X"
    assert shared(person("Kit Moreau", "kitmor9"), person("Kit", names=["kitmor9"])) == "@kitmor9 on X"
    assert shared(person("Kit Moreau", "kitmor9"), person("Kit", names=["Kitty"])) == ""
    assert shared(person("Kit Moreau (2024)"), person("Kit (2024)")) == ""


@pytest.mark.parametrize("what,a,b,others", [
    ("a team's", person("Mara Holt", "lumenteam"), person("Mara", "lumenteam"), ()),
    ("a team's with her name", person("Mara Holt", "marateam"), person("Mara", "marateam"), ()),
    ("a family's", person("Jonas Thorsen", "thorsenfamily"), person("Jonas", "thorsenfamily"), ()),
    ("a company holds it", person("Kit Moreau", "kitmor9"), person("Kit", "kitmor9"), (person("Kitworks", "kitmor9", kind="company"),)),
    ("somebody else holds it", person("Kit Moreau", "kitmor9"), person("Kit", "kitmor9"), (person("Tilda", "kitmor9"),)),
    ("names that do not fit", person("Kit Moreau", "kitmor9"), person("Tilda", "kitmor9"), ()),
    ("nearly the same", person("Kit Moreau", "kitmor9"), person("Kit", "kitmor8"), ()),
    ("another account on the same site", person("Kit Moreau", "kitmoreau"), person("Kit", "kitmor9"), ()),
])
def test_an_account_that_proves_nothing(what, a, b, others):
    assert shared(a, b, *others) == "", what


def test_a_proposed_a_removed_and_a_works_at_link_are_nobodys_own():
    link = on_x("kitmor9")[0]
    for source in ({**link, "added_by": "cicada", "proposed": True}, {**link, "predicate": "works-at"},
                   {**link, "ref": "https://x.com/kitmor9/status/12"}):
        assert shared(person("Kit Moreau", "kitmor9"), person("Kit", sources=[source])) == ""
    assert shared(person("Kit Moreau", "kitmor9"), person("Kit", names=["@kitmor9"], sources_removed=[link])) == ""


def test_a_held_names_own_post_gives_its_account_only_when_its_line_says_so():
    from api.services import two_name_proofs
    from types import SimpleNamespace as NS

    def held(name, fact):
        line = NS(description="", summary="", key_facts=[fact], links=[{"url": "https://x.com/kitmor9/status/12"}])
        return two_names.Thing("h", name, [name], "person", False, [], {}, line)

    assert two_name_proofs.accounts(held("Kit", "Posts on X as kitmor9.")) == {("x", "kitmor9")}
    assert two_name_proofs.accounts(held("Kit", "Kit's x.com handle is @kitmor9.")) == {("x", "kitmor9")}
    assert two_name_proofs.accounts(held("Kit", "Won a prize, says a post by somebody.")) == frozenset()


def test_one_account_joins_when_both_reads_say_one_and_not_when_one_doubts(memory):
    say(memory, "Kit", "Kit posts about tide maps", sources=on_x("kitmor9"))
    say(memory, "Kit Moreau", "Kit Moreau measures the harbour", sources=on_x("kitmor9"))
    judge = script(ONE, WAIT)
    assert tend(memory, judge).joined == 0 and "ONE ACCOUNT" in judge.calls[0]
    say(memory, "Kit", "Kit posts about gauges", sources=on_x("kitmor9"))
    assert tend(memory, script(ONE)).joined == 1 and pages(memory) == {"kit-moreau"}


def test_an_account_written_as_a_name_on_both_pages_is_read_all_the_same(memory):
    say(memory, "Kit", "Kit posts about tide maps", aliases=["Kitty", "@kitmor9"])
    say(memory, "Kit Moreau", "Kit Moreau measures the harbour", aliases=["@kitmor9"])
    assert tend(memory, script(ONE)).joined == 1 and pages(memory) == {"kit-moreau"}


def test_any_other_name_on_both_pages_is_still_not_read(memory):
    say(memory, "Kit", "Kit posts about tide maps", aliases=["Red", "@kitmor9"])
    say(memory, "Kit Moreau", "Kit Moreau measures the harbour", aliases=["Red", "@kitmor9"])
    judge = script(ONE)
    assert tend(memory, judge).joined == 0 and judge.calls == []


def test_two_accounts_on_one_site_stop_a_shared_fact(memory):
    say(memory, "Memo", A_LINE, sources=on_x("memo_i"))
    say(memory, "Guillermo Ibarra", B_LINE, sources=on_x("gibarra"))
    assert tend(memory, script(fact())).joined == 0


FIRST = "This weekend Guillermo Ibarra and I are building at the Harbour Hack in Kiel"
THEN = "At the Harbour Hack Memo and me were locked in from the first hour"
BESIDE = {**ONE, "first": FIRST, "then": THEN}


def told(memory, turn: str) -> None:
    say(memory, "Guillermo Ibarra", "Guillermo Ibarra studies tide sensors")
    ep = say(memory, "Memo", "Memo is a good friend", said=turn) and None
    assert ep is None


def test_the_one_other_person_beside_the_speaker_joins(memory):
    told(memory, f"{FIRST}. {THEN}")
    assert tend(memory, script(BESIDE)).joined == 1 and pages(memory) == {"guillermo-ibarra"}


@pytest.mark.parametrize("turn", [
    f"Tilda, {FIRST[13:]}. {THEN}",                                            # a third one
    f"{FIRST}. {THEN}. Memo and Guillermo Ibarra had never met",               # a sentence with both
    f"{FIRST}. At the Harbour Hack Memo was locked in from the first hour",    # not beside the speaker
])
def test_a_turn_that_may_mean_two_people_joins_nothing(memory, turn):
    told(memory, turn)
    first = next(s for s in turn.split(". ") if "Ibarra and I" in s)
    then = next(s for s in turn.split(". ") if "locked in" in s)
    assert tend(memory, script({**ONE, "first": first, "then": then})).joined == 0


def test_the_short_name_somebody_else_could_have_stays_apart(memory):
    say(memory, "Guillermo Falk", "Guillermo Falk plays football")
    told(memory, f"{FIRST}. {THEN}")
    assert tend(memory, script(BESIDE)).joined == 0


def test_beside_the_speaker_reads_the_words():
    from api.services.two_name_proofs import beside_the_speaker as beside

    for text in ("Memo and I won", "yo y Memo ganamos", "Memo y yo perdimos", "me and Memo won", "But then Memo and me won"):
        assert beside(text, ["Memo"]), text
    for text in ("Tilda, Memo and I won", "Tilda and Memo and I won", "Memo and Ida won", "Memo and I and Tilda won", "I met Memo", "Memorial and I"):
        assert not beside(text, ["Memo"]), text


def test_a_short_last_word_ends_a_sentence_and_a_title_does_not():
    from api.services.two_name_proofs import breaths

    assert breaths("Just the two of us. And then Memo and me won. Really") == ["Just the two of us.", "And then Memo and me won.", "Really"]
    assert breaths("Guillermo Ibarra met Dr. Memo there") == ["Guillermo Ibarra met Dr. Memo there"]
    assert breaths("On the list:\nMemo\nGuillermo Ibarra") == ["On the list:\nMemo\nGuillermo Ibarra"]
    assert breaths("Éramos dos. Él ganó") == ["Éramos dos.", "Él ganó"]


# --------------------------------------------------------------------------- the switch, the list of joins, Undo on a copy


def held_name(memory, name: str, line: str, n: int = 1) -> None:
    """A name with no page of its own yet, held with one fact and its account's post."""
    from api.services import pending_store

    ep = say(memory, "Zed", f"Zed waits {n}")
    claim = Claim.from_dict({
        "id": f"clm_2026-11-02_aaaaaaa{n}", "text": line, "subject": name.lower().replace(" ", "-"), "predicate": "posts",
        "object": line, "object_kind": "literal", "observer": "agent", "confidence": 0.6, "valid_from": "2026-11-02",
        "source_episodes": [ep]})
    pending_store.upsert(memory, pending_store.PendingEntity(
        name=name, type="person", description=line, source_episode=ep, confidence=0.6, tags=[], history_entries=[],
        key_facts=["Posts on X as kitmor9."], links=[{"url": "https://x.com/kitmor9/status/12"}], held_claims=[claim.to_dict()]))
    _commit(memory)


def held_names(memory) -> list[str]:
    from api.services import pending_store

    return sorted(e.name for e in pending_store.load(memory))


def settled_items(memory) -> list[str]:
    return sorted(p.stem for p in (memory / "inbox" / "settled").glob("inbox-*.md"))


def test_the_switch_is_a_file_read_each_time_and_off_when_it_is_gone(memory, capsys):
    from api.scripts import two_names as cli

    off = _Settings(memory)
    off.two_names = False
    memo(memory)
    search_index.ensure_fresh(memory, wait=True, max_age_s=0)

    def night(judge):
        return run(two_names.run_tail(memory, off, user_triggered=True, judge=judge, screen=screen_all(), today=TODAY))

    assert not two_names.on(off) and night(script(fact())).looked == 0
    assert cli.main(["on"]) == 0 and two_names.on(off)
    assert night(script(fact())).joined == 1
    assert cli.main(["off"]) == 0 and not two_names.on(off) and cli.main(["status"]) == 0
    assert "two names: off" in capsys.readouterr().out


def test_turning_it_off_during_a_night_writes_nothing_more_and_the_pair_waits(memory):
    from api.scripts import two_names as cli

    cli.main(["on"])
    off = _Settings(memory)
    off.two_names = False
    memo(memory)
    search_index.ensure_fresh(memory, wait=True, max_age_s=0)
    judge = script(fact())

    async def turned_off_while_it_reads(system, prompt):
        cli.main(["off"])
        return await judge(system, prompt)

    report = run(two_names.run_tail(memory, off, user_triggered=True, judge=turned_off_while_it_reads, screen=screen_all(),
                                    today=TODAY))
    assert report.joined == 0 and pages(memory) == {"memo", "guillermo-ibarra"} and settled_items(memory) == []
    assert not two_names.has_work(memory)                   # off: nothing is kept back for it
    cli.main(["on"])
    assert two_names.has_work(memory)
    assert run(two_names.run_tail(memory, off, user_triggered=True, judge=judge, screen=screen_all(), today=TODAY)).joined == 1


def test_undo_gives_a_name_with_no_page_back_and_two_joins_into_one_page_go_newest_first(memory):
    say(memory, "Kit Moreau", "Kit Moreau measures the harbour", aliases=["@kitmor9"])
    held_name(memory, "Kit", "tide maps", 1)
    held_name(memory, "Kit Mor9", "gauges", 2)
    page = memory / "entities" / "kit-moreau.md"
    before = page.read_bytes()
    for _night in range(2):
        assert tend(memory, script(ONE), ids=["kit", "kit-mor9", "kit-moreau"]).joined == 1
    assert held_names(memory) == [] and b"tide maps" in page.read_bytes()
    first, second = settled_items(memory)
    with pytest.raises(inbox_tend.NotUndoable):
        inbox_tend.undo_committed(memory, first)
    inbox_tend.undo_committed(memory, second)
    inbox_tend.undo_committed(memory, first)
    bank_index.invalidate(memory)
    assert page.read_bytes() == before and held_names(memory) == ["Kit", "Kit Mor9"] and opened(memory) == []
    judge = script(ONE)
    assert tend(memory, judge, ids=["kit", "kit-mor9", "kit-moreau"]).joined == 0


def test_the_days_joins_are_listed_with_both_names_and_the_reason_and_nothing_is_written(memory, capsys):
    from api.scripts import two_names as cli

    memo(memory)
    tend(memory, script(fact()))
    item, = settled_items(memory)
    before = _git(memory, "rev-parse", "HEAD"), _git(memory, "status", "--porcelain", "--ignored")
    assert cli.main(["joins", "--memory", str(memory)]) == 0
    out = capsys.readouterr().out
    assert "1 join(s) by two names" in out and f"{item}  Memo  ->  Guillermo Ibarra" in out
    assert A_LINE[:30] in out and "went away" not in out
    assert cli.main(["joins", "--memory", str(memory), "--day", "2020-01-01"]) == 0 and "0 join(s)" in capsys.readouterr().out
    assert (_git(memory, "rev-parse", "HEAD"), _git(memory, "status", "--porcelain", "--ignored")) == before
    inbox_tend.undo_committed(memory, item)
    cli.main(["joins", "--memory", str(memory)])
    assert "[undone since]" in capsys.readouterr().out


def test_a_join_by_another_rule_is_listed_by_what_happened_and_a_settle_that_joined_nothing_is_not(memory):
    from api.scripts import two_names as cli

    say(memory, "Kit Moreau", "Kit Moreau measures the harbour")
    held_name(memory, "Kit", "tide maps", 1)
    store = memory / "pending_entities.jsonl"
    record = {"kind": "merge_suggestion", "entity_id": "kit", "entity_name": "Kit", "merge_target_hint": "kit-moreau",
              "settled": {"group": "sleep", "rule": "said_in_conversation", "answer": "Yes", "reason": "r"}}
    settled = memory / "inbox" / "settled"
    settled.mkdir(exist_ok=True)
    markdown_parser.write(settled / "inbox-901.md", record, "")
    _commit(memory)                                          # nothing went away: no join
    assert cli.joins(memory, date.today()) == ([], [])
    store.write_text("", encoding="utf-8")
    markdown_parser.write(settled / "inbox-902.md", record, "")
    _commit(memory)
    rows, gone = cli.joins(memory, date.today())
    assert [(r["item"], r["name"], r["into_id"]) for r in rows] == [("inbox-902", "Kit", "kit-moreau")] and gone == []


def test_undoing_two_pages_that_share_an_account_takes_the_account_off_both_and_the_check_says_so(memory, capsys, monkeypatch):
    """"Two people" (`uncross_aliases`): nobody can say whose the account is, so neither page keeps it as a name."""
    from api.scripts import two_names as cli

    say(memory, "Kit", "Kit posts about tide maps", aliases=["@kitmor9"])
    say(memory, "Kit Moreau", "Kit Moreau measures the harbour", aliases=["@kitmor9"])
    assert tend(memory, script(ONE)).joined == 1
    monkeypatch.setenv("CICADA_HOME", str(memory.parent / "home"))
    assert cli.main(["undo-check", "--memory", str(memory), "--item", settled_items(memory)[0]]) == 0
    out = capsys.readouterr().out
    assert out.count("not the same in these lines") == 2 and "@kitmor9" in out and "MISSING" not in out


@pytest.mark.parametrize("system", ["darwin", "linux"])      # each copies its own way: both are tried everywhere
def test_undo_is_tried_on_a_copy_and_the_memory_stays_as_it_is(memory, monkeypatch, capsys, system):
    from types import SimpleNamespace

    from api.scripts import two_names as cli

    monkeypatch.setattr(cli, "sys", SimpleNamespace(platform=system))
    memo(memory)
    tend(memory, script(fact()))
    item, = settled_items(memory)
    head = _git(memory, "rev-parse", "HEAD")
    monkeypatch.setenv("CICADA_HOME", str(memory.parent / "home"))     # put back after the script points it at its own
    assert cli.main(["undo-check", "--memory", str(memory), "--item", item]) == 0
    out = capsys.readouterr().out
    assert "entities/memo.md: as it was before the join" in out and "MISSING" not in out
    assert _git(memory, "rev-parse", "HEAD") == head and pages(memory) == {"guillermo-ibarra"} and settled_items(memory) == [item]


# --------------------------------------------------------------------------- Undo after a whole night

LINK = "https://www.linkedin.com/in/"


def _night(memory, monkeypatch, judge) -> None:
    """Sleep's WHOLE tail, as a real night runs it (2026-12-25), with every model scripted and nothing fetched."""
    from types import SimpleNamespace

    from api.services import engine_select, fact_class_pass, in_short, sleep_cycle

    real = two_names.run_tail

    async def names(mem, _settings, **_kw):
        search_index.ensure_fresh(mem, wait=True, max_age_s=0)
        return await real(mem, _Settings(mem), user_triggered=True, judge=judge, screen=screen_all(), today=TODAY)

    async def nothing(settings, **_kw):
        return settings, "none"

    async def engine(_settings, **_kw):
        return SimpleNamespace(), "claude-cli", "ok"

    async def classed(result, _resolved):
        for batch in result._batches:
            batch.attempted = batch.returned = True
            batch.answers = {f.claim_id: "evergreen" for f in batch.facts}
        result.answered = sum(len(b.facts) for b in result._batches)

    monkeypatch.setattr(two_names, "run_tail", names)
    monkeypatch.setattr(engine_select, "resolve_settings", nothing)
    monkeypatch.setattr(fact_class_pass, "engine_for", engine)
    monkeypatch.setattr(fact_class_pass, "read", classed)
    monkeypatch.setattr(in_short, "MIN_WORDS", 1)
    monkeypatch.setattr(in_short, "MIN_CONVERSATIONS", 1)
    monkeypatch.setattr(in_short, "WINDOW_DAYS", 36_500)
    monkeypatch.setattr(in_short, "engine_for", engine)
    monkeypatch.setattr(in_short, "default_llm_fn", lambda *_a, **_k: lambda **_kw: SimpleNamespace(
        model="small-test", choices=[SimpleNamespace(message=SimpleNamespace(content="Both of them restored a tram. You met them once."))]))
    settings = SimpleNamespace(memory_path=memory, llm_mode="byok", litellm_model="", in_short_per_run=10)
    run(sleep_cycle._run_engine_independent_tail(memory, settings, sleep_cycle._StageOutcome(committed=True)))
    bank_index.invalidate(memory)


def _two_with_a_past(memory) -> None:
    """Memo (the page that goes) and Guillermo Ibarra (the one that stays), each with an account the person gave, and in
    Guillermo Ibarra's conversation one that only the short name ties to him."""
    say(memory, "Memo", A_LINE, said=f"{A_LINE}\nMemo is {LINK}memotram")
    say(memory, "Guillermo Ibarra", B_LINE, decay_class="evergreen",
        said=f"{B_LINE}\nGuillermo Ibarra is {LINK}guillermo-ibarra-1a2b\nthe depot is on https://x.com/depot_memo_fans")


def _shown(memory, eid: str, rev: str = "") -> tuple[dict, list[dict], str]:
    from api.services.claims import parse_claims, strip_claims_block

    path = memory / "entities" / f"{eid}.md"
    if rev:
        path = memory.parent / "older.md"
        path.write_text(_git(memory, "show", f"{rev}:entities/{eid}.md"), encoding="utf-8", newline="\n")
    page = markdown_parser.parse_afresh(path)
    return page.frontmatter, [c.to_dict() for c in parse_claims(page.body)], strip_claims_block(page.body).strip()


def test_a_join_is_taken_back_after_the_whole_night_that_made_it(memory, monkeypatch):
    _two_with_a_past(memory)
    _night(memory, monkeypatch, script(fact()))
    item, = settled_items(memory)
    assert pages(memory) == {"guillermo-ibarra"}
    log = _git(memory, "log", "--format=%s", "--", "entities/guillermo-ibarra.md").split("\n")
    assert [s.split(" 20")[0].split(":")[0] for s in log[:4]] == [
        "Fact classes read", "In short", "Where to check", "Inbox settled by Sleep (merge_suggestion)"]
    fm, claims, _prose = _shown(memory, "guillermo-ibarra")
    his, theirs, fans = LINK + "guillermo-ibarra-1a2b", LINK + "memotram", "https://x.com/depot_memo_fans"
    assert fm["in_short"] and {s["ref"] for s in fm["sources"]} == {his, theirs, fans}
    assert [c.get("class_by") for c in claims] == ["model", "model"]
    join = _git(memory, "log", "-1", "--format=%H", "--", f"inbox/settled/{item}.md").strip()
    was = {eid: _shown(memory, eid, f"{join}^") for eid in ("memo", "guillermo-ibarra")}

    inbox_tend.undo_committed(memory, item)
    bank_index.invalidate(memory)
    assert pages(memory) == {"memo", "guillermo-ibarra"} and opened(memory) == [] and settled_items(memory) == []
    for eid, own in (("memo", theirs), ("guillermo-ibarra", his)):
        fm, claims, prose = _shown(memory, eid)
        before, facts, words = was[eid]
        assert [s["ref"] for s in fm.pop("sources", [])] in ([own], [])     # what this page gives alone; never the other's
        # What a fact fades by was read on the page that stayed: kept there, read again on the other.
        fading = {k: claims[0].pop(k) for k in list(claims[0]) if k in join_undo._FADING and claims[0][k] != facts[0].get(k)}
        assert (fading.get("class_by") == "model") is (eid != "memo")
        facts = [{k: v for k, v in f.items() if k not in fading} for f in facts]
        assert (fm, claims, prose) == (before, facts, words), eid
    assert _git(memory, "status", "--porcelain") == ""
    _night(memory, monkeypatch, script(fact()))                             # the next night: each finds its own, two for good
    assert pages(memory) == {"memo", "guillermo-ibarra"}
    assert {e: [s["ref"] for s in _shown(memory, e)[0]["sources"]] for e in pages(memory)} == {
        "memo": [theirs], "guillermo-ibarra": [his]}


def _step(memory, eid: str, change, trigger: str | None = "sleep/source-refresh") -> None:
    """``change(frontmatter, claims)`` on a page, committed as the step ``trigger`` commits (None: left uncommitted)."""
    from api.services.claims import parse_claims

    path = memory / "entities" / f"{eid}.md"
    page = markdown_parser.parse_afresh(path)
    fm, claims = page.frontmatter, parse_claims(page.body)
    change(fm, claims)
    markdown_parser.write(path, fm, write_claims(page.body, claims))
    if trigger is not None:
        _commit(memory, f"A step\n\nentities/{eid}.md: updated (source: n/a, trigger: {trigger})" if trigger else "A step")


def _new_fact(n: str, subject: str, line: str, **more) -> Claim:
    return Claim(id=f"clm_2026-11-20_{n}", text=line, subject=subject, predicate="did", object=line, object_kind="literal", **more)


@pytest.mark.parametrize("trigger", ["sleep/extraction", "agent/claude-code", "user/companion_app", "", None],
                         ids=["a-conversation-read", "an-agent", "the-person", "nobody-said-who", "a-hand-edit"])
def test_somebodys_later_words_on_the_joined_page_still_refuse_the_undo(memory, monkeypatch, trigger):
    _two_with_a_past(memory)
    _night(memory, monkeypatch, script(fact()))
    item, = settled_items(memory)
    _step(memory, "guillermo-ibarra",
          lambda fm, claims: claims.append(_new_fact("0a0a0a0a", "guillermo-ibarra", "Ibarra sold the tram")), trigger)
    page = memory / "entities" / "guillermo-ibarra.md"
    head, before = _git(memory, "rev-parse", "HEAD"), page.read_bytes()
    with pytest.raises(inbox_tend.NotUndoable):
        inbox_tend.undo_committed(memory, item)
    assert (_git(memory, "rev-parse", "HEAD"), page.read_bytes()) == (head, before) and settled_items(memory) == [item]


@pytest.mark.parametrize("ledger", [False, True], ids=["on-the-page", "in-its-ledger"])
def test_what_cicadas_steps_noted_on_the_joined_page_goes_back_with_the_page_it_is_about(memory, monkeypatch, ledger):
    """A source read again, a stated end passed, a wrong link removed: each on the fact or link of the page it came from."""
    from api.services import claims_ledger

    if ledger:
        monkeypatch.setattr(claims_ledger, "FENCE_MAX_CHARS", 300)
        monkeypatch.setattr(claims_ledger, "SPILL_TO", 150)
    shop, club, stale = "https://tram.example.org/memo", "https://club.example.org/ibarra", "https://old.example.org/memo"
    row = {"kind": "url", "predicate": "website", "added_by": "user", "added_at": "2026-11-01"}
    say(memory, "Memo", A_LINE, sources=[{"ref": shop, **row}, {"ref": stale, **row, "predicate": "blog", "added_by": "cicada"}])
    say(memory, "Guillermo Ibarra", B_LINE, sources=[{"ref": club, **row, "predicate": "club"}])
    assert tend(memory, script(fact())).joined == 1
    item, = settled_items(memory)
    was = {eid: _shown(memory, eid, "HEAD^") for eid in ("memo", "guillermo-ibarra")}
    if ledger:
        assert (memory / "entities" / "guillermo-ibarra.claims.jsonl").exists()

    def night(fm, claims):
        his, hers = sorted(claims, key=lambda c: c.object != B_LINE)
        his.valid_to = "2026-11-20"
        hers.valid_to, hers.superseded_by = "2026-11-20", "clm_2026-11-20_0b0b0b0b"
        claims.append(_new_fact("0b0b0b0b", "guillermo-ibarra", "sold the green tram"))
        claims.append(_new_fact("0c0c0c0c", "guillermo-ibarra", "chairs the club"))
        for s in fm["sources"]:
            s["refresh"] = {"at": "2026-11-20", "outcome": "read"}
        fm["sources"] = [s for s in fm["sources"] if s["ref"] != stale]
        fm["sources_removed"] = [{"ref": stale, "predicate": "blog", "by": "cicada", "at": "2026-11-20", "reason": "mismatch"}]

    _step(memory, "guillermo-ibarra", night)
    inbox_tend.undo_committed(memory, item)
    memo_fm, memo_facts, memo_words = _shown(memory, "memo")
    his_fm, his_facts, his_words = _shown(memory, "guillermo-ibarra")
    assert [(c["object"], c["subject"], c.get("valid_to")) for c in memo_facts] == [
        (A_LINE, "memo", "2026-11-20"), ("sold the green tram", "memo", None)]
    assert [(c["object"], c["subject"], c.get("valid_to")) for c in his_facts] == [
        (B_LINE, "guillermo-ibarra", "2026-11-20"), ("chairs the club", "guillermo-ibarra", None)]
    assert [(s["ref"], s["refresh"]["at"]) for s in memo_fm["sources"]] == [(shop, "2026-11-20")]
    assert [(s["ref"], s["refresh"]["at"]) for s in his_fm["sources"]] == [(club, "2026-11-20")]
    assert [t["ref"] for t in memo_fm["sources_removed"]] == [stale] and "sources_removed" not in his_fm
    assert (memo_words, his_words) == (was["memo"][2], was["guillermo-ibarra"][2])
    assert _git(memory, "status", "--porcelain") == ""


def test_a_held_name_joined_and_then_a_night_is_taken_back(memory):
    say(memory, "Kit Moreau", "Kit Moreau measures the harbour", aliases=["@kitmor9"])
    held_name(memory, "Kit", "tide maps", 1)
    page = memory / "entities" / "kit-moreau.md"
    before = page.read_bytes()
    assert tend(memory, script(ONE), ids=["kit", "kit-moreau"]).joined == 1
    item, = settled_items(memory)

    def night(fm, claims):
        for c in claims:
            c.class_by = "model"
        fm["in_short"] = {"text": "Kit makes tide maps.", "article": "x"}

    _step(memory, "kit-moreau", night, "sleep/fact-classes")
    inbox_tend.undo_committed(memory, item)
    bank_index.invalidate(memory)
    assert held_names(memory) == ["Kit"] and "tide maps" not in page.read_text(encoding="utf-8")
    assert page.read_text(encoding="utf-8").replace(', "class_by": "model"', "").rstrip() == before.decode("utf-8").rstrip()


def test_a_page_is_read_with_both_its_ledgers(memory):
    """A long page's older facts and claims stand beside it: a link in one of them is the page's own."""
    from api.services import facts_ledger, page_ledgers

    eid = say(memory, "Guillermo Ibarra", B_LINE)
    rel = f"entities/{eid}.md"
    claims, facts = page_ledgers.rels(rel)
    older = _new_fact("0d0d0d0d", eid, "raced a tram").to_dict()
    held = {claims: json.dumps(older) + "\n", facts: facts_ledger._line(facts_ledger.Fact(f"His page is {LINK}ibarra")) + "\n"}
    text = (memory / rel).read_bytes()
    page = join_undo._read(memory, rel, lambda r: text if r == rel else held[r].encode("utf-8"))
    assert [c["object"] for c in page.claims] == ["raced a tram", B_LINE] and f"{LINK}ibarra" in page.body


def test_a_page_that_only_named_the_joined_one_goes_back_too_and_a_lost_fact_is_never_passed_over(memory):
    say(memory, "Vallejo Depot", "The Vallejo depot opened late", kind="location", related=["Memo"])
    memo(memory)
    assert tend(memory, script(fact())).joined == 1
    item, = settled_items(memory)
    depot = memory / "entities" / "vallejo-depot.md"
    assert "Guillermo Ibarra" in depot.read_text(encoding="utf-8")

    def night(fm, claims):
        fm["related"] = [*fm["related"]]
        fm.pop("version")
        claims[0].valid_to = "2026-11-20"
        fm["in_short"] = {"text": "Where the tram stood.", "article": "x"}

    _step(memory, "vallejo-depot", night, "sleep/expiry")
    keep = _git(memory, "rev-parse", "HEAD").strip()
    join = _git(memory, "log", "-1", "--format=%H", "--", f"inbox/settled/{item}.md").strip()
    _step(memory, "guillermo-ibarra", lambda fm, claims: claims.pop(), "sleep/expiry")      # a step that lost a fact
    assert join_undo.plan(memory, join, "entities/guillermo-ibarra.md", "entities/memo.md", joined_page=True) is None
    _git(memory, "reset", "-q", "--hard", keep)
    inbox_tend.undo_committed(memory, item)
    fm, claims, _words = _shown(memory, "vallejo-depot")
    assert fm["related"] == ["Memo"] and claims[0]["valid_to"] == "2026-11-20"


def test_a_memory_in_a_format_this_cicada_does_not_know_is_not_copied(memory, tmp_path):
    from api.scripts import two_names as cli
    from api.services import private_store

    (memory / private_store.FORMAT_FILE).write_text('{"format": 99}', encoding="utf-8")
    private_store.forget_checks()
    with pytest.raises(private_store.UnknownFormat):
        cli._copy(memory, tmp_path / "copy")
    assert not (tmp_path / "copy").exists()
