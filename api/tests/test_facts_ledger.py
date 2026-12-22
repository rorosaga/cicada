"""A very long page keeps the facts that matter most now; the rest stand beside it and every reader still has them (G290).
Synthetic pages only."""
from __future__ import annotations

import json
import re
import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.scripts import move_older_facts
from api.services import (
    entity_merge, episode_forget, fact_policy, facts_ledger, facts_rank, facts_move, git_service, markdown_parser,
    page_change, page_edits, search_index, search_service,
)
from api.services.claims import Claim, parse_claims, write_claims

PAGE = "alpha-project"


def _git(bank: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=bank, check=True,
                          capture_output=True, text=True).stdout


def _day(i: int) -> str:
    return f"2026-{1 + i % 11:02d}-{1 + i % 27:02d}"


def _facts(n: int) -> list[str]:
    return [f"Alpha part {i:04d} weighs {i} grams" for i in range(n)]


def _body(facts: list[str]) -> str:
    listed = "\n".join(f"- {f}" for f in facts)
    text = f"## Summary\nA synthetic project.\n\n## Key Facts\n{listed}\n\n## History\n- 2026-01-01: started\n"
    return write_claims(text, [Claim(id="clm_1", text="alpha uses beta", subject=PAGE, predicate="uses", object="beta",
                                     valid_from="2026-01-01", source_episodes=["ep_2026-01-01_001"])]).strip()


def _provenance(facts: list[str], episodes) -> dict:
    """The page's own record, each fact said in the conversations ``episodes(i)`` names."""
    sources: dict[str, str] = {}
    rows = {}
    for i, fact in enumerate(facts):
        key, guard = facts_ledger._keys(fact)
        tokens = []
        for ep in episodes(i):
            at = sources.setdefault(f"{ep} aaaaaaaaaaaa", f"s{len(sources)}")
            tokens.append(f"{at}:1:5:u")
        if tokens:
            rows[key] = " ".join([guard, *tokens])
    return {"v": 1, "sources": {v: k for k, v in sources.items()}, "sections": {"key_facts": rows}}


def _write(bank: Path, facts: list[str], *, page: str = PAGE, episodes=lambda i: [f"ep_{_day(i)}_001"]) -> Path:
    path = bank / "entities" / f"{page}.md"
    markdown_parser.write(path, {"name": page.replace("-", " ").title(), "type": "project", "status": "active",
                                 "section_provenance": _provenance(facts, episodes)}, _body(facts))
    return path


def _raw(bank: Path, facts: list[str], **kwargs) -> Path:
    """A page as an older version of Cicada left it: the whole list in the file."""
    with facts_ledger.go(False):
        return _write(bank, facts, **kwargs)


def _listed(path: Path, **kwargs) -> list[str]:
    body = markdown_parser.parse(path, **kwargs).body
    return [e.text for e in facts_ledger._list(body)[2] if isinstance(e, facts_ledger.Fact)]


HELD = facts_ledger.held


@pytest.fixture
def bank(tmp_path, monkeypatch) -> Path:
    b = tmp_path / "bank"
    for sub in ("entities", "episodes", "inbox", "hubs"):
        (b / sub).mkdir(parents=True)
    monkeypatch.setattr(facts_ledger, "FACTS_MAX", 20)
    monkeypatch.setattr(facts_ledger, "SPILL_TO", 10)
    monkeypatch.setattr(facts_ledger, "held", lambda entities: False)   # a memory whose first run is behind it
    return b


@pytest.fixture
def before_the_run(monkeypatch):
    monkeypatch.setattr(facts_ledger, "held", HELD)


@pytest.fixture
def repo(bank) -> Path:
    _git(bank, "init", "-q")
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t")):   # the run commits by itself
        _git(bank, "config", key, value)
    return bank


def _commit(bank: Path) -> None:
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "start")


# --------------------------------------------------------------------------- nothing lost


def test_a_long_list_splits_and_reads_back_whole_in_order_with_its_sources(bank):
    facts = _facts(60)
    path = _write(bank, facts)
    on_page, beside = _listed(path, ledger=False), [f.text for f in facts_ledger.read_facts(path)]
    assert len(on_page) == 10 and len(beside) == 50
    assert sorted(on_page + beside) == sorted(facts)
    whole = markdown_parser.parse(path)
    assert _listed(path) == facts
    assert facts_ledger.rows_of(whole.frontmatter) == facts_ledger.rows_of(
        {"section_provenance": _provenance(facts, lambda i: [f"ep_{_day(i)}_001"])})
    assert [c.id for c in parse_claims(whole.body)] == ["clm_1"]


def test_writing_a_page_back_changes_no_byte(bank):
    path = _write(bank, _facts(60))
    before = [p.read_bytes() for p in (path, facts_ledger.path_for(path))]
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body)
    assert [p.read_bytes() for p in (path, facts_ledger.path_for(path))] == before


def test_a_writer_that_read_the_page_alone_never_drops_an_older_fact(bank):
    path = _write(bank, _facts(60))
    beside = [f.text for f in facts_ledger.read_facts(path)]
    alone = markdown_parser.parse(path, ledger=False)
    markdown_parser.write(path, alone.frontmatter, "## Summary\nRewritten.\n\n## Key Facts\n- One new line\n")
    assert [f.text for f in facts_ledger.read_facts(path)] == beside
    assert sorted(_listed(path)) == sorted([*beside, "One new line"])


def test_a_writer_that_read_the_whole_list_can_change_and_remove_an_older_fact(bank):
    path = _write(bank, _facts(60))
    older = [f.text for f in facts_ledger.read_facts(path)]
    parsed = markdown_parser.parse(path)
    body = parsed.body.replace(f"- {older[0]}\n", "").replace(older[1], "Alpha part changed")
    markdown_parser.write(path, parsed.frontmatter, body)
    listed = _listed(path)
    assert older[0] not in listed and older[1] not in listed and "Alpha part changed" in listed
    assert len(listed) == 59


def test_a_crash_between_the_files_leaves_every_fact_once(bank):
    facts = _facts(60)
    path = _raw(bank, facts)
    whole_page = path.read_bytes()
    with facts_ledger.go(True):
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, parsed.frontmatter, parsed.body)
    split_page, ledger = path.read_bytes(), facts_ledger.path_for(path).read_bytes()
    # the ledger is written first: the old page stands beside it
    path.write_bytes(whole_page)
    assert sorted(_listed(path)) == sorted(facts)
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body)
    assert sorted(_listed(path)) == sorted(facts)
    # and a page in the new form with both copies of one fact reads it once
    path.write_bytes(split_page.replace(b"## Key Facts\n", b"## Key Facts\n- " + facts[0].encode() + b"\n"))
    facts_ledger.path_for(path).write_bytes(ledger)
    assert sorted(_listed(path)) == sorted(facts)


def test_a_damaged_line_beside_the_page_is_kept(bank):
    path = _write(bank, _facts(60))
    ledger = facts_ledger.path_for(path)
    ledger.write_text(ledger.read_text(encoding="utf-8") + '{"fact": "cut sho\n', encoding="utf-8")
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body + "\n")
    assert '{"fact": "cut sho' in ledger.read_text(encoding="utf-8")
    assert len(_listed(path)) == 60


# --------------------------------------------------------------------------- what stays


def _order(rows: list[tuple[str, list[str]]], today="2026-12-22", **kwargs) -> list[str]:
    facts = [facts_ledger.Fact(text, "g", tuple(f"ep_{d}_001 h 1:2:u" for d in days)) for text, days in rows]
    return [facts[i].text for i in facts_rank.stays_first(facts, today=date.fromisoformat(today), **kwargs)]


def test_what_stays_is_what_was_said_last_and_most():
    assert _order([("old", ["2026-01-05"]), ("said again and again", ["2026-08-01", "2026-09-01", "2026-10-01"]),
                   ("new", ["2026-12-01"]), ("recent once", ["2026-11-01"])]) == [
        "new", "said again and again", "recent once", "old"]


def test_a_day_still_ahead_stays_and_a_bare_question_goes_first():
    assert _order([("Flies on 2027-02-12", ["2026-02-01"]), ("Bob asked whether beta is free", ["2026-12-20"]),
                   ("Uses beta", ["2026-12-01"])]) == ["Flies on 2027-02-12", "Uses beta", "Bob asked whether beta is free"]


def test_a_request_is_no_bare_question_and_is_ranked_by_its_day():
    assert _order([("Uses beta", ["2026-12-01"]), ("Bob asked for the teal frame instead of the red one", ["2026-12-20"])]) == [
        "Bob asked for the teal frame instead of the red one", "Uses beta"]


def test_introducing_the_owner_again_never_takes_a_place_however_often_it_is_said():
    days = ["2026-12-01", "2026-12-05", "2026-12-20"]
    facts = [("Owner of this memory; builds beta", days), ("Bob is the owner of this memory, who builds beta", days),
             ("Lives in the teal house", ["2026-05-01", "2026-06-01"]), ("Bob met the owner of this memory bank idea", ["2026-04-01"])]
    assert _order(facts) == ["Lives in the teal house", "Bob met the owner of this memory bank idea",
                             "Bob is the owner of this memory, who builds beta", "Owner of this memory; builds beta"]


def test_a_fact_with_no_known_day_never_outranks_one_just_said():
    assert _order([("dated", ["2026-12-01"]), ("unknown", []), ("dated later", ["2026-11-20"])]) == [
        "dated", "dated later", "unknown"]


def test_a_lasting_fact_outlives_a_passing_one_said_later():
    rows = [("Owns a teal robot arm", ["2026-12-02"]), ("Wanted a reply about the gate at seven", ["2026-12-18"])]
    assert _order(rows, paces=[0.5, 2.0])[0] == "Owns a teal robot arm"
    assert _order(rows)[0] == "Wanted a reply about the gate at seven"     # no classes in the memory: by day alone


def test_of_near_copies_the_newest_takes_the_place_and_the_rest_go_first():
    rows = [("Bob is building Beta, a memory for one person", ["2026-12-20"]), ("Lives in the teal house", ["2026-03-01"]),
            ("Bob is building Beta, with four helpers", ["2026-12-21"]), ("Plays the cello in a quartet on Sundays", ["2026-02-01"]),
            ("Plays the cello in a quartet", ["2026-01-01"])]
    assert _order(rows, names=frozenset({"bob"})) == [
        "Bob is building Beta, with four helpers", "Plays the cello in a quartet on Sundays", "Lives in the teal house",
        "Bob is building Beta, a memory for one person", "Plays the cello in a quartet"]


def test_many_lines_about_one_thing_leave_room_for_the_rest():
    days = ["2026-12-20"]
    busy = [(f"Beta {a} {b}", days) for a in ("server", "window", "parser", "ledger", "socket") for b in
            ("restarted overnight", "gained tests", "lost its cache", "was renamed again", "needs review", "shipped early")]
    order = _order([("Plays the cello", ["2026-12-01"]), *busy])
    assert order.index("Plays the cello") < 15


def test_a_thing_said_in_other_words_over_many_weeks_ages_slower():
    rows = [("Has a teal boat", ["2026-06-01"]), ("Has a teal boat in the harbour", ["2026-07-01"]),
            ("Has a teal boat moored", ["2026-08-01"]), ("Bought four red lanterns", ["2026-09-15"])]
    assert _order(rows)[:2] == ["Has a teal boat moored", "Bought four red lanterns"]


def _claim(n: int, predicate: str, thing: str, cls: str, day: str = "2026-10-01") -> str:
    return json.dumps({"id": f"clm_{n}", "text": f"Bob {predicate} {thing}", "subject": "bob-example", "predicate": predicate,
                       "object": thing, "decay_class": cls, "class_by": "model", "source_episodes": [f"ep_{day}_001"]})


@pytest.mark.parametrize("lasting, passing", [("owns", "asked-for"), ("posee", "pidió"), ("besitzt", "fragte-nach")])
def test_the_memorys_own_classes_say_which_words_last_in_any_language(bank, lasting, passing):
    claims = [_claim(i, *((lasting, f"thing-{chr(97 + i % 26)}x", "durable") if i % 2 else
                          (passing, f"item-{chr(97 + i % 26)}y", "volatile"))) for i in range(240)]
    page = bank / "entities" / "bob-example.md"
    markdown_parser.write(page, {"name": "Bob Example", "type": "person", "owner": True},
                          "## Summary\nA person.\n\n## Claims\n```claims\n" + "\n".join(claims) + "\n```\n")
    facts = [facts_ledger.Fact(f"Bob {lasting} una lámpara"), facts_ledger.Fact(f"Bob {passing.replace('-', ' ')} una lámpara")]
    slow, fast = facts_rank.weigh(bank / "entities" / "alpha-project.md", {"name": "Alpha Project"}, "", facts)["paces"]
    assert slow < 0.8 < 1.5 < fast


def test_a_memory_with_no_classes_ranks_by_day(bank):
    facts = [facts_ledger.Fact("Owns a boat"), facts_ledger.Fact("Asked for a boat")]
    assert facts_rank.weigh(bank / "entities" / "alpha-project.md", {"name": "Alpha"}, "", facts)["paces"] == [1.0, 1.0]


def test_the_basics_keep_their_plainest_line_however_old():
    eps = ["ep_2025-01-01_001", "ep_2026-03-01_001"]
    claims = [Claim(id="a", text="", predicate="lives-in", object="teal-town", decay_class="durable", source_episodes=eps),
              Claim(id="b", text="", predicate="asked-for", object="lantern", decay_class="volatile", source_episodes=eps),
              Claim(id="c", text="", predicate="plays", object="cello", decay_class="durable", source_episodes=eps[:1])]
    texts = ["Bob lives in Teal Town", "Bob lives near the harbour of Teal Town, by the red gate and two cranes",
             "Asked for a lantern", "Plays the cello"]
    facts = [facts_ledger.Fact(t, "g", ("ep_2025-01-01_001 h 1:2:u",)) for t in texts]
    names = frozenset({"bob"})
    assert facts_rank.basics(facts, claims, names) == [0]                 # lasting, and heard twice
    order = facts_rank.stays_first(facts, basics=[0], names=names, today=date(2026, 12, 22))
    assert order[0] == 0 and order[-1] == 1                               # its near-copy goes with the copies


def test_once_is_enough_for_who_is_who_and_for_a_place_or_date_true_for_life():
    said = ["ep_2025-01-01_001"]

    def claim(predicate, obj, cls="evergreen", **kw):
        return Claim(id=predicate, text="", predicate=predicate, object=obj, decay_class=cls, source_episodes=said, **kw)

    types = {"dora-example": "person", "rex-example": "person", "teal-town": "location", "zorblex-app": "project"}
    rows = [(claim("sister-of", "dora-example"), "Sister of Dora Example", True),
            (claim("has-as-a-dog", "rex-example", "durable"), "Has a dog named Rex Example; got him in spring", True),
            (claim("birthday-is", "December 15", object_kind="literal"), "Bob's birthday is on December 15, so he books early", True),
            (claim("born-in", "teal-town"), "Born in Teal Town", True),
            (claim("lunch-in", "teal-town", "durable"), "Had lunch in Teal Town", False),        # a place, but not for life
            (claim("built", "zorblex-app"), "Built the Zorblex app", False),                     # for life, but not who or where
            (claim("friend-of", "dora-example"),                                                 # a mention of her, not the fact
             "Planned a week of long walks near the harbour with a friend of Dora Example", False)]
    for one, line, stays in rows:
        fact = facts_ledger.Fact(line, "g", ("ep_2025-01-01_001 h 1:2:u",))
        found = facts_rank.basics([fact], [one], frozenset({"bob"}), person=True, type_of=lambda i: types.get(i, ""))
        assert found == ([0] if stays else []), line
    kept = claim("built", "zorblex-app", class_by="user")
    fact = facts_ledger.Fact("Built the Zorblex app", "g", ())
    assert facts_rank.basics([fact], [kept], frozenset(), person=True) == [0]                    # the person's keep wins


def test_a_fact_takes_the_class_of_the_claim_it_states():
    claim = Claim(id="c", text="", predicate="owns", object="teal-boat", decay_class="durable", source_episodes=["ep_2026-10-01_001"])
    said, elsewhere = (("ep_2026-10-01_001 h 1:2:u",), ("ep_2026-10-02_001 h 1:2:u",))
    facts = [facts_ledger.Fact("Bob owns a teal boat", "g", said), facts_ledger.Fact("Bob owns a teal boat", "g", elsewhere),
             facts_ledger.Fact("Bob painted a teal boat", "g", said)]
    assert facts_rank._claimed(facts, [claim], frozenset({"bob"})) == ["durable", None, None]


def test_confidence_never_decides_what_stays():
    import inspect

    assert "confidence" not in inspect.getsource(facts_rank).split('"""', 2)[-1]


def test_a_fact_said_again_in_a_new_conversation_comes_back_to_the_page(bank):
    path = _write(bank, _facts(60))
    fact = facts_ledger.read_facts(path)[0].text
    parsed = markdown_parser.parse(path)
    fm = parsed.frontmatter
    record = json.loads(json.dumps(fm["section_provenance"]))
    record["sources"]["s999"] = "ep_2026-12-20_001 bbbbbbbbbbbb"
    record["sections"]["key_facts"][facts_ledger._keys(fact)[0]] += " s999:1:5:u"
    markdown_parser.write(path, {**fm, "section_provenance": record}, parsed.body)
    assert fact in _listed(path, ledger=False)
    assert fact not in [f.text for f in facts_ledger.read_facts(path)]
    assert len(_listed(path)) == 60


# --------------------------------------------------------------------------- an existing memory waits for the person


def test_an_existing_memory_moves_nothing_until_the_person_runs_it(repo, before_the_run, capsys, monkeypatch):
    monkeypatch.setattr(move_older_facts, "backend_running", lambda: False)
    facts = _facts(60)
    path = _raw(repo, facts)
    _raw(repo, _facts(5), page="beta-project")
    _commit(repo)
    before = path.read_bytes()
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body)          # Sleep's ordinary write, new version of the app
    assert not facts_ledger.path_for(path).exists() and path.read_bytes() == before

    def run(*flags) -> dict:
        assert move_older_facts.main(["--bank", str(repo), *flags]) == 0
        return json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    dry = run()
    assert (dry["facts_before"], dry["facts_after"], dry["facts_moved"], dry["written"]) == (65, 65, 50, 0)
    assert path.read_bytes() == before

    done = run("--apply")
    assert (done["facts_before"], done["facts_after"], done["facts_moved"], done["committed"]) == (65, 65, 50, True)
    assert _listed(path) == facts and len(_listed(path, ledger=False)) == 10
    assert _git(repo, "status", "--porcelain") == ""
    assert "Cicada-Author: cicada" in _git(repo, "log", "-1", "--format=%B")
    assert run("--apply")["written"] == 0

    parsed = markdown_parser.parse(path)                                  # used after the run, then undone
    markdown_parser.write(path, parsed.frontmatter, parsed.body.replace("- 2026-01-01: started", "- 2026-01-02: began"))
    _commit(repo)
    assert run("--undo")["facts_moved"] == 50
    assert not facts_ledger.path_for(path).exists()
    assert _listed(path, ledger=False) == facts
    assert _git(repo, "status", "--porcelain") == ""
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body)
    assert not facts_ledger.path_for(path).exists()                       # undone stays undone


def test_a_page_that_grows_past_the_limit_before_the_first_run_moves_nothing(bank, before_the_run):
    path = _write(bank, _facts(18))                                       # nothing in this memory is past the limit yet
    for n in (20, 21, 45, 60):
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, {**parsed.frontmatter, "section_provenance": _provenance(
            _facts(n), lambda i: [f"ep_{_day(i)}_001"])}, _body(_facts(n)))
        assert _listed(path, ledger=False) == _facts(n)
    fresh = _write(bank, _facts(60), page="beta-project")                 # nor a page born long
    assert _listed(fresh, ledger=False) == _facts(60)
    assert not list((bank / "entities").glob("*.facts.jsonl"))
    with facts_ledger.go(True):
        _write(bank, _facts(60), page="beta-project")
    markdown_parser.write(path, (p := markdown_parser.parse(path)).frontmatter, p.body)
    assert len(_listed(path, ledger=False)) == 10                         # after it, a long page keeps itself short


def test_a_run_that_stopped_before_its_commit_is_finished_and_someone_elses_change_is_left(repo):
    mine, theirs = _raw(repo, _facts(60)), _raw(repo, _facts(40), page="beta-project")
    _commit(repo)
    with facts_ledger.go(True):
        parsed = markdown_parser.parse(mine)
        markdown_parser.write(mine, parsed.frontmatter, parsed.body)
    theirs.write_text(theirs.read_text(encoding="utf-8").replace("A synthetic project.", "Typed by hand."), encoding="utf-8")
    result = facts_move.run(repo, sleep_running=lambda: False)
    assert (result.resumed, result.dirty, result.written) == (1, 1, 0)
    assert _git(repo, "status", "--porcelain").split() == ["M", "entities/beta-project.md"]


def test_the_move_is_refused_while_sleep_runs(repo):
    path = _raw(repo, _facts(60))
    before = path.read_bytes()
    with pytest.raises(facts_move.SleepRunning):
        facts_move.run(repo, sleep_running=lambda: True)
    assert path.read_bytes() == before


def test_a_page_that_does_not_read_back_the_same_is_put_back(repo, monkeypatch):
    path = _raw(repo, _facts(60))
    _commit(repo)
    before = path.read_bytes()
    real = facts_ledger.split

    def lossy(page, fm, body, **kwargs):
        fm, body, data = real(page, fm, body, **kwargs)
        return fm, body, data and data.split(b"\n", 1)[1]

    monkeypatch.setattr(facts_ledger, "split", lossy)
    result = facts_move.run(repo, sleep_running=lambda: False)
    assert (result.failed_check, result.written, result.committed) == (1, 0, False)
    assert path.read_bytes() == before and not facts_ledger.path_for(path).exists()


# --------------------------------------------------------------------------- every reader and writer


def test_an_older_fact_is_still_found_by_search_recall_and_detail(bank, monkeypatch):
    from api.services import mcp_tools

    monkeypatch.setattr(facts_rank, "stays_first", lambda facts, **_: list(reversed(range(len(facts)))))
    path = _write(bank, [*_facts(40), "The zorblex valve is teal", *_facts(80)[40:]], episodes=lambda i: [
        "ep_2025-01-01_001" if i == 40 else f"ep_{_day(i)}_001"])
    assert "zorblex" not in path.read_text(encoding="utf-8")
    search_index.ensure_fresh(bank, wait=True)
    hits = search_service.search(bank, "zorblex valve", embed_fn=None)
    assert PAGE in json.dumps(hits, default=str)
    said = mcp_tools._render_entity_summary(bank / "entities", {"entity_id": PAGE}, query="which colour is the zorblex valve?")
    assert "The zorblex valve is teal" in said
    text = mcp_tools._with_ledger(path, path.read_text(encoding="utf-8"))
    assert "## Older facts" in text and "- The zorblex valve is teal" in text


def test_an_edit_of_an_older_fact_lands_and_keeps_the_claims(bank):
    path = _write(bank, _facts(60))
    older = facts_ledger.read_facts(path)[3].text
    parsed = page_edits.read(path)
    request = page_edits.parse_request(edits=[{"old": older, "new": "Alpha part re-weighed"}])
    outcome = page_edits.plan(parsed.frontmatter, parsed.body, request, author="user")
    page_edits.write(path, outcome)
    listed = _listed(path)
    assert "Alpha part re-weighed" in listed and older not in listed and len(listed) == 60
    assert [c.id for c in parse_claims(markdown_parser.parse(path).body)] == ["clm_1"]


def test_a_commit_naming_the_page_takes_both_files_and_the_undo_of_one(repo):
    path = _raw(repo, _facts(60))
    _commit(repo)
    rel = f"entities/{PAGE}.md"
    with facts_ledger.go(True):
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, parsed.frontmatter, parsed.body)
    git_service.commit_paths_sync(repo, "split", [rel])
    assert _git(repo, "status", "--porcelain") == ""
    with facts_ledger.go(False):
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, parsed.frontmatter, parsed.body)
    git_service.commit_paths_sync(repo, "together", [rel])
    assert _git(repo, "status", "--porcelain") == "" and len(_git(repo, "ls-files").split()) == 1


def test_a_move_is_not_a_change_of_the_page_and_a_new_fact_is(bank):
    path = _raw(bank, _facts(60))
    old = path.read_text(encoding="utf-8")
    with facts_ledger.go(True):
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, parsed.frontmatter, parsed.body)
    new, beside = path.read_text(encoding="utf-8"), facts_ledger.path_for(path).read_text(encoding="utf-8")
    assert page_change.classify(old, new, (None, None), (None, beside)).kind == page_change.BOOKKEEPING
    cut = beside.split("\n", 1)[1]
    assert page_change.classify(new, new, (None, beside), (None, cut)).kind == page_change.SUBSTANCE


def test_a_merge_takes_the_older_facts_and_leaves_no_file_behind(bank):
    loser = _write(bank, [f"Beta part {i} is blue" for i in range(30)], page="beta-project")
    _write(bank, _facts(5))
    entity_merge.merge_entities(bank, loser_id="beta-project", winner_id=PAGE)
    assert not loser.exists() and not facts_ledger.path_for(loser).exists()
    assert len(_listed(bank / "entities" / f"{PAGE}.md")) == 35


def test_forgetting_a_conversation_reaches_the_older_facts(bank):
    gone = "ep_2026-01-01_001"
    rows = {0: [gone], 1: [gone, "ep_2026-01-02_001"]}
    path = _write(bank, _facts(60), episodes=lambda i: rows.get(i, [f"ep_{_day(i + 40)}_002"]))
    ledger = facts_ledger.path_for(path)
    text = ledger.read_text(encoding="utf-8")
    assert gone in text
    out, counts = episode_forget.older_facts_text(text, episode_forget.Plan(episodes=[gone]))
    assert counts["lines_removed"] == 1 and gone not in out
    assert "Alpha part 0000" not in out and "Alpha part 0001" in out
    assert episode_forget.transform(f"entities/{ledger.name}", text, episode_forget.Plan(episodes=[gone]))[0] == out


def test_the_card_counts_older_facts_and_serves_them_newest_first(bank):
    import asyncio

    from api.routers import entities
    from api.services import page_redirects

    path = _write(bank, _facts(60))
    beside = [f.text for f in facts_ledger.read_facts(path)]
    settings = SimpleNamespace(memory_path=bank)
    answer = asyncio.run(entities.get_older_facts(PAGE, offset=5, limit=10, settings=settings))
    assert answer.total == 50 and answer.facts == beside[::-1][5:15]
    page_redirects.add(bank, "merged-away", PAGE)                                    # a merged page's old id
    moved = asyncio.run(entities.get_older_facts("merged-away", offset=5, limit=10, settings=settings))
    assert (moved.id, moved.facts) == (PAGE, answer.facts)


def test_a_phone_reads_what_matters_now_and_the_older_facts_last_when_it_asks_for_the_whole(bank):
    from api.routers.capture import _phone_page

    path = _write(bank, _facts(60))
    beside = [f.text for f in facts_ledger.read_facts(path)]
    short, whole = _phone_page(bank, PAGE, False)["prose"], _phone_page(bank, PAGE, True)["prose"]
    assert beside[0] not in short and "Older facts" not in short
    assert whole.split("## Older facts\n")[1].split("\n") == [f"- {t}" for t in reversed(beside)]


def test_every_module_that_names_the_claims_ledger_file_is_known():
    """A page's ledgers are listed once (``page_ledgers``). A module that spells the claims ledger's name for a page's files
    leaves its facts behind; the ones here read or write claims alone."""
    claims_only = {"claims_ledger", "coexist_reopen", "past_roles_repair", "correspondent_repair", "hook_recall", "hub_pages",
                   "page_relevance", "project_ownership", "question_order", "source_spans", "storage_usage", "page_blocks",
                   "bank_index", "episode_forget", "mcp_tools"}
    services = Path(facts_ledger.__file__).parent
    named = {p.stem for p in services.rglob("*.py")
             if re.search(r"[\"'}]\.?claims\.jsonl|\.claims\.jsonl[\"']|claims_ledger\.SUFFIX|LEDGER_SUFFIX\b",
                          p.read_text(encoding="utf-8"))}
    assert named - {"page_ledgers"} <= claims_only, "use page_ledgers for a page's files"


# --------------------------------------------------------------------------- a question is not a fact


@pytest.mark.parametrize("fact", [
    "Asked about the zorblex valve", "Bob Example asked whether beta-app works offline",
    "On 2026-12-01, asked how to install [[beta-app]]", "The user asked the assistant which kettle is best",
    "Later asked if the form had a deadline"])
def test_a_bare_question_is_not_written_as_a_fact(fact):
    assert fact_policy.only_a_question(fact)


@pytest.mark.parametrize("fact", [
    "Asked about the valve because the kettle leaks", "Asked whether beta works; it does not",
    "Asked for a refund on 2026-12-01", "Bob asked Alice about the flat and rented it", "Uses beta-app to ask questions",
    "Decided to buy the teal kettle", "Was asked to lead the zorblex team"])
def test_a_fact_that_says_something_is_kept(fact):
    assert not fact_policy.only_a_question(fact)
