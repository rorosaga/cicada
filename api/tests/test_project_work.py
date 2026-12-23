"""Ruling 119: a project's Work list and the strip of days come from one rule (`project_work`). Synthetic banks and
placeholder names only."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank, _entity
from api import config, main
from api.services import bank_index, evidence, handshake, markdown_parser, progress, project_ownership, project_work
from api.services.claims import Claim, Evidence, write_claims

ALPHA = "alpha-project"


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setattr(handshake, "local_timezone", lambda: "UTC")
    _entity(memory, "owner-example", type="person", owner=True)
    bank_index.invalidate()
    return memory


def _talk(bank, eid, *turns, origin="claude-code", sid=None, title="Working on it", tie=True, **fm):
    """One conversation: ``turns`` are ``(instant, words)`` of the person's, each with its stored time."""
    body, stamps = "", []
    for ts, words in turns:
        stamps.append({"offset": len(body), "ts": ts, "speaker": "user"})
        body += f"user: {words}\n"
    head = {"id": eid, "timestamp": turns[0][0], "processed": True, "origin": origin, "title": title, **fm}
    if origin in ("claude-code", "codex"):
        head["harness"] = origin
    if sid:
        head = {"project_dir": "/tmp/alpha", **head, "session_id": sid}
    markdown_parser.write(bank / "episodes" / f"{eid}.md", {**head, "turns": stamps}, body)
    bank_index.invalidate()
    if tie:
        project_ownership.tie(bank, ALPHA, eid)
        bank_index.invalidate()
    return eid


def _happened(bank, text, day, *, ep=None, quote=None, origin="telegram", status="done"):
    return progress.record_happening(
        bank, subject=ALPHA, text=text, status=status, observer="owner-example", origin=origin,
        authored_by="user" if origin == "companion_app" else "gpt-test", day=date.fromisoformat(day), date_basis="person",
        evidence=[{"episode": ep, "quote": quote or text}] if ep else None, today=date.fromisoformat(day), tz_name="UTC",
        now=datetime.fromisoformat(f"{day}T15:00:00+00:00"))


def _work(bank, **kw):
    bank_index.invalidate()
    return project_work.build(bank, ALPHA, tz_name=kw.pop("tz", "UTC"), transcript_exists=lambda *_: False, **kw)


def _every_page(bank, limit=1):
    rows, before = [], None
    while True:
        page = _work(bank, before=before, limit=limit)
        rows += page.rows
        if (before := page.next_before) is None:
            return rows


def test_a_session_worked_on_for_three_days_lights_three(bank):
    _talk(bank, "ep_2026-10-01_001", ("2026-10-01T09:00:00Z", "start the arm"), ("2026-10-01T09:20:00Z", "more"),
          ("2026-10-01T14:00:00Z", "back"), ("2026-10-02T10:00:00Z", "again"), ("2026-10-03T11:00:00Z", "done"))
    work = _work(bank)
    assert [(d.day, d.n) for d in work.days] == [("2026-10-01", 1), ("2026-10-02", 1), ("2026-10-03", 1)]
    assert [r.day for r in work.rows] == ["2026-10-03", "2026-10-02", "2026-10-01"]
    assert work.total == work.conversations == 1                       # one conversation, whatever its days
    assert work.rows[-1].minutes == 20                                 # the hours away are nobody's work
    assert work.rows[-1].at == "2026-10-01T14:00:00Z"


def test_the_day_is_the_persons_own(bank):
    _talk(bank, "ep_2026-10-01_001", ("2026-10-02T02:30:00Z", "late at night"))
    assert [d.day for d in _work(bank, tz="America/Caracas").days] == ["2026-10-01"]


def test_every_lit_day_opens_on_its_rows_and_no_other_day_does(bank):
    for n in range(1, 8):
        _talk(bank, f"ep_2026-10-0{n}_001", (f"2026-10-0{n}T09:00:00Z", f"part {n}"),
              origin=("claude-code", "telegram", "chatgpt-export")[n % 3], title=f"Part {n}")
    _talk(bank, "ep_2026-10-05_002", ("2026-10-05T10:00:00Z", "a"), ("2026-10-06T10:00:00Z", "b"))
    _happened(bank, "Ordered the gripper", "2026-09-20", origin="companion_app")
    _happened(bank, "The frame was cut", "2026-09-12", ep="ep_2026-10-05_002", quote="a")
    work = _work(bank)
    assert {d.day for d in work.days} >= {"2026-09-20", "2026-09-12"}
    for d in work.days:
        opened = _work(bank, day=d.day).rows
        assert opened and all(r.day == d.day for r in opened) and sum(r.conversations or 1 for r in opened) == d.n
    assert _work(bank, day="2026-10-20").rows == []
    paged = _every_page(bank)
    assert sum(r.conversations or 1 for r in paged) == sum(d.n for d in work.days)
    assert {r.day for r in paged} == {d.day for d in work.days}


def test_the_line_is_what_is_on_record_else_the_title(bank):
    _talk(bank, "ep_2026-10-01_001", ("2026-10-01T09:00:00Z", "the ribbed pad holds best"), title="Pads")
    _talk(bank, "ep_2026-10-02_001", ("2026-10-02T09:00:00Z", "hm"), title="Not read yet", processed=False)
    _happened(bank, "Compared three pads", "2026-10-01", ep="ep_2026-10-01_001", quote="the ribbed pad holds best")
    unread, read = _work(bank).rows
    assert (unread.text, unread.said, unread.claim_id) == ("Not read yet", "title", None)
    assert (read.text, read.said, read.kind) == ("Compared three pads", "sleep", "conversation")
    assert read.claim_id


def test_the_persons_own_line_is_theirs_word_for_word(bank):
    _happened(bank, "The demo uses the 30 cm trays", "2026-10-04", origin="companion_app")
    work = _work(bank)
    row = work.rows[0]
    assert (row.kind, row.said, row.text, row.conversations) == ("line", "person", "The demo uses the 30 cm trays", 0)
    assert work.total == 1 and work.conversations == 0


def test_a_thing_told_later_is_on_the_day_it_happened_and_said_once(bank):
    _talk(bank, "ep_2026-10-05_001", ("2026-10-05T09:00:00Z", "the frame was cut last month"), title="Catching up")
    _happened(bank, "The frame was cut", "2026-09-12", ep="ep_2026-10-05_001", quote="the frame was cut last month")
    rows = _work(bank).rows
    assert [(r.day, r.kind, r.text) for r in rows] == [("2026-10-05", "conversation", "Catching up"),
                                                       ("2026-09-12", "happening", "The frame was cut")]
    assert rows[1].at is None and rows[1].conversation.episode_id == "ep_2026-10-05_001"


def test_one_apps_day_folds_and_its_day_opens_every_conversation(bank):
    for n in range(1, 6):
        _talk(bank, f"ep_2026-10-01_00{n}", (f"2026-10-01T0{n}:00:00Z", "x"), title=f"Session {n}", sid=f"ses_{n}")
    _talk(bank, "ep_2026-10-01_006", ("2026-10-01T08:00:00Z", "x"), origin="telegram", title="Carol Example")
    _talk(bank, "ep_2026-10-01_007", ("2026-10-01T09:00:00Z", "x"), origin="telegram", title="Bob Example")
    rows = _work(bank).rows
    assert [(r.app, r.conversations) for r in rows] == [("telegram", 1), ("telegram", 1), ("claude-code", 5)]
    assert len(_work(bank, day="2026-10-01").rows) == 7


def test_a_day_opens_every_thing_a_conversation_put_on_record(bank):
    _talk(bank, "ep_2026-10-01_001", ("2026-10-01T09:00:00Z", "pads compared"), ("2026-10-01T10:00:00Z", "servo picked"))
    _happened(bank, "Compared the pads", "2026-10-01", ep="ep_2026-10-01_001", quote="pads compared")
    _happened(bank, "Picked a servo", "2026-10-01", ep="ep_2026-10-01_001", quote="servo picked")
    (row,) = _work(bank).rows
    assert (row.text, row.lines) == ("Picked a servo", 2)              # the newest leads
    opened = _work(bank, day="2026-10-01").rows
    assert [r.text for r in opened] == ["Picked a servo", "Compared the pads"]
    assert len({r.id for r in opened}) == 2


def test_what_the_person_untied_is_gone_from_both(bank):
    _talk(bank, "ep_2026-10-01_001", ("2026-10-01T09:00:00Z", "not this one"))
    _happened(bank, "Bought a lamp", "2026-10-01", ep="ep_2026-10-01_001", quote="not this one")
    assert _work(bank).days
    project_ownership.tie(bank, ALPHA, "ep_2026-10-01_001", remove=True)
    work = _work(bank)
    assert (work.days, work.rows, work.total) == ([], [], 0)


def test_a_due_date_is_a_goal_the_reader_words_and_a_chat_never_repeats_its_line(bank):
    """A `due` fact reads "... due 2026-10-20" on its page: the row carries the day apart, so nobody reads an ISO date."""
    ep = _talk(bank, "ep_2026-10-01_001", ("2026-10-01T09:00:00Z", "the demo is due on 20 October"), title="Demo", origin="telegram")
    quote, path = "the demo is due on 20 October", bank / "entities" / f"{ALPHA}.md"
    said = markdown_parser.parse(bank / "episodes" / f"{ep}.md").body
    page = markdown_parser.parse(path)
    due = Claim(id="clm_due", text="Alpha Project due 2026-10-20", subject=ALPHA, predicate="due", object="2026-10-20",
                object_kind="literal", valid_from="2026-10-01", recorded_at="2026-10-01",
                evidence=[Evidence(episode=ep, start=said.index(quote), end=said.index(quote) + len(quote), kind="user",
                                   hash=evidence.body_hash(said))])
    markdown_parser.write(path, page.frontmatter, write_claims(page.body, [due]))
    row = _work(bank).rows[0]
    assert (row.goal.name, row.goal.target, row.goal.status) == ("Alpha Project", "2026-10-20", "planned")
    assert row.chat == "Demo"
    _talk(bank, "ep_2026-10-02_001", ("2026-10-02T09:00:00Z", "the gripper slips"), title="the gripper slips", origin="telegram")
    _happened(bank, "the gripper slips on glass", "2026-10-02", ep="ep_2026-10-02_001", quote="the gripper slips")
    assert _work(bank).rows[0].chat is None


def test_an_answer_about_something_under_way_says_so(bank):
    under_way = _happened(bank, "Calibrating the camera", "2026-10-01", origin="companion_app", status="ongoing")
    progress.record_happening(bank, subject=ALPHA, text="Calibrating the camera", status="done", settles=under_way["claim_id"],
                              observer="owner-example", origin="companion_app", authored_by="user", day=date(2026, 10, 5),
                              date_basis="person", today=date(2026, 10, 5), tz_name="UTC")
    rows = _work(bank).rows
    assert [(r.day, r.settled) for r in rows] == [("2026-10-05", "done"), ("2026-10-01", None)]


def test_the_newest_conversation_that_can_be_reopened_is_offered(bank):
    _talk(bank, "ep_2026-10-01_001", ("2026-10-01T09:00:00Z", "x"), sid="ses_a", title="Older")
    _talk(bank, "ep_2026-10-02_001", ("2026-10-02T09:00:00Z", "x"), sid="ses_b", title="Newer")
    _talk(bank, "ep_2026-10-03_001", ("2026-10-03T09:00:00Z", "x"), origin="telegram", title="Chat")
    assert _work(bank).resume is None                                  # no transcript on this computer
    bank_index.invalidate()
    got = project_work.build(bank, ALPHA, tz_name="UTC", transcript_exists=lambda *_: True)
    assert got.resume.text == "Newer" and got.resume.conversation.resumable


def test_the_route_answers_its_days_and_a_304(bank, monkeypatch):
    _talk(bank, "ep_2026-10-01_001", ("2026-10-01T09:00:00Z", "x"), title="First")
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    from api.services import search_index
    assert search_index.ensure_fresh(bank, wait=True, max_age_s=0) == "ready"
    client = TestClient(main.app)
    got = client.get(f"/projects/{ALPHA}/work")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["days"] == [{"day": "2026-10-01", "n": 1}] and body["rows"][0]["text"] == "First"
    assert client.get(f"/projects/{ALPHA}/work", headers={"If-None-Match": got.headers["etag"]}).status_code == 304
    assert client.get(f"/projects/{ALPHA}/work?day=soon").status_code == 400
    assert client.get("/projects/no-such-page/work").status_code == 404


@pytest.mark.parametrize("tz", ["Pacific/Pago_Pago", "America/Caracas", "UTC", "Pacific/Auckland"])
def test_the_list_the_open_day_and_the_strip_agree_on_the_persons_own_clock(bank, tz):
    """Far from UTC and across midnight: every row's instant falls on the day it is listed under, by the person's
    clock, and the open day gives the same instants the list does (main, 2026-12-22)."""
    from zoneinfo import ZoneInfo

    # 02:30Z is the evening before in the Americas; 11:30Z is the next day in Auckland, and still the day before in Pago Pago's 00:30.
    _talk(bank, "ep_2026-10-01_001", ("2026-10-01T02:30:00+00:00", "Fit the pads"), ("2026-10-01T11:30:00+00:00", "They hold"),
          origin="telegram", title="Pads")
    _talk(bank, "ep_2026-10-01_002", ("2026-10-01T10:45:00+00:00", "Order the servo"), title="Servo")
    wanted = {}
    for stamp in ("2026-10-01T02:30:00+00:00", "2026-10-01T11:30:00+00:00", "2026-10-01T10:45:00+00:00"):
        wanted.setdefault(datetime.fromisoformat(stamp).astimezone(ZoneInfo(tz)).date().isoformat(), set()).add(stamp)
    page = _work(bank, tz=tz)
    assert {d.day for d in page.days} == set(wanted) == {r.day for r in page.rows}
    for r in page.rows:
        assert datetime.fromisoformat(r.at).astimezone(ZoneInfo(tz)).date().isoformat() == r.day
    for day in wanted:
        assert {(r.id, r.at) for r in _work(bank, tz=tz, day=day).rows} == {(r.id, r.at) for r in page.rows if r.day == day}


# --- working now (slice 2) ----------------------------------------------------

SID = "44444444-2222-4333-8444-555555555555"
NOW = datetime.fromisoformat("2026-10-05T12:00:00+00:00")


@pytest.fixture
def sessions(bank, tmp_path, monkeypatch):
    from api.services import continuity_sessions as cs

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))

    def tell(sid=SID, harness="claude-code", **events):
        assert cs.apply(bank, bank_paths=(bank,), harness=harness, session_id=sid, events=events, deadline=None,
                        now=NOW) == "ok"
    return tell


def test_a_tied_conversation_shows_as_working_until_its_turn_ends(bank, sessions):
    _talk(bank, "ep_2026-10-05_001", ("2026-10-05T11:00:00+00:00", "Fit the ribbed pads"), sid=SID, title="Fitting pads")
    sessions(last_prompt_at="2026-10-05T11:50:00+00:00")
    [w] = _work(bank, now=NOW).working
    assert (w.app, w.since[:16], w.conversation.title) == ("claude-code", "2026-10-05T11:50", "Fitting pads")
    assert _work(bank, now=NOW, day="2026-10-05").working == []
    sessions(ended_at="2026-10-05T11:55:00+00:00")
    assert _work(bank, now=NOW).working == []


def test_a_session_about_something_else_or_taken_out_never_shows(bank, sessions):
    ep = _talk(bank, "ep_2026-10-05_001", ("2026-10-05T11:00:00+00:00", "Something else"), sid=SID, tie=False)
    sessions(last_prompt_at="2026-10-05T11:50:00+00:00")
    assert _work(bank, now=NOW).working == []
    project_ownership.tie(bank, ALPHA, ep)
    assert len(_work(bank, now=NOW).working) == 1
    project_ownership.tie(bank, ALPHA, ep, remove=True)
    assert _work(bank, now=NOW).working == []


def test_a_first_prompt_is_the_projects_by_its_repository_alone_and_says_no_words(bank, sessions):
    from api.services import workspace_identity

    seen = {"cwd_hash": workspace_identity.digest("/tmp/alpha-project"), "observed_at": "2026-10-05T10:00:00+00:00",
            "family_hash": "a" * 16, "checkout_hash": "b" * 16}
    _talk(bank, "ep_2026-10-05_001", ("2026-10-05T10:00:00+00:00", "Fit the pads"), sid="22222222-2222-4333-8444-555555555555",
          tie=False, project_dir="/tmp/alpha-project", workspace_identity=seen)
    new = {**seen, "observed_at": "2026-10-05T11:50:00+00:00"}
    sessions(last_prompt_at="2026-10-05T11:50:00+00:00", workspace_identity=new)
    [w] = _work(bank, now=NOW).working
    assert w.app == "claude-code" and w.conversation is None
    sessions(sid="33333333-2222-4333-8444-555555555555", last_prompt_at="2026-10-05T11:51:00+00:00",
             workspace_identity={**new, "family_hash": "c" * 16})
    assert len(_work(bank, now=NOW).working) == 1, "another repository is another project's"


def test_hooks_that_never_told_an_end_are_ended_by_the_turn_kept_since(bank, sessions):
    _talk(bank, "ep_2026-10-05_001", ("2026-10-05T11:00:00+00:00", "Fit the pads"), sid=SID,
          last_turn_at="2026-10-05T11:55:00+00:00")
    sessions(last_prompt_at="2026-10-05T11:50:00+00:00")
    assert _work(bank, now=NOW).working == []
