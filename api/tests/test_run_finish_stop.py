"""A finishing pass that is stopped keeps the work it has done (`run_finish.CALLS`, G237). The pass runs in a process of its
own that dies (``os._exit``) at a chosen point, as a Mac that shuts down or a killed backend does; then the same run is started
again and goes on by the product's own recovery. Made-up data and a made-up engine that writes down every call it gets."""
import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from api.services import claims, conflict_resolver as cr, inbox_tend, markdown_parser as md
from api.services import prose_owed, run_finish, run_habits
from api.tests import drain_harness as h, test_inbox_tend as ti
from api.tests.test_run_finish import HOT, SIDES, Engine, _facts, _update, wire

ROOT = Path(__file__).resolve().parents[2]
REPEATED = 50   # what a stop may cost
BATCHES, BIG = 6, 16   # conversations; facts one of them says about the big page, each said again by the next one


def _updates(i, ep):
    """One big page (its check alone is more calls than one commit makes) and twelve small ones, half of all facts said twice."""
    def fact(page, n):
        return (f"{page}: the server {n} holds the rack of {n}." if i % 2 == 0 else
                f"The rack {n} of {page} holds the server {n}.")

    first = i // 2 * 100 + 10
    return [_update(HOT, ep, [fact(HOT, first + k) for k in range(BIG * 2)], f"{HOT} was shown to group {i}."),
            *(_update(f"side-{c}", ep, [fact(f"side-{c}", i // 2 + 10)], f"It is on show {i}.") for c in SIDES)]


class Logged(Engine):
    """Every call goes to a file, so the calls of a process that died are counted too. ``die_at``: gone during that call."""

    def __init__(self, log: Path, die_at: int = 0):
        super().__init__()
        self.log, self.die_at, self.lock = log, die_at, threading.Lock()

    def _note(self, kind: str, prompt: str) -> None:
        with self.lock:   # pages are checked side by side: two appends at once spoil a line on Windows, and so does dying in one
            with self.log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps([kind, prompt]) + "\n")
            if self.die_at and len(self.log.read_text(encoding="utf-8").splitlines()) >= self.die_at:
                os._exit(9)

    async def text(self, **kw):
        self._note("text", kw["messages"][-1]["content"])
        return await super().text(**kw)

    def judge(self, prompt):
        self._note("repeats", prompt)
        return super().judge(prompt)


def _go(tmp: Path, monkeypatch, *, die_at: int = 0, calls: int | None = None):
    state = wire(tmp, monkeypatch, Logged(tmp / "calls.jsonl", die_at))
    if (tmp / "memory").exists():
        state.ids, state.memory = h.episode_ids(BATCHES), tmp / "memory"
    if calls is not None:
        monkeypatch.setattr(run_finish, "CALLS", calls, raising=False)
    return state.go(_updates, n=BATCHES)


def child(tmp: str, stop: str) -> None:
    """The process that dies: at a call (a number), or at a step of the commit."""
    monkeypatch = pytest.MonkeyPatch()
    if stop == "writing":       # half of a commit's pages are written, nothing is committed
        real, seen = cr.markdown_parser.write, []

        def write(path, fm, body, *a, **kw):
            if (Path(tmp) / "calls.jsonl").exists() and Path(path).parent.name == "entities":
                seen.append(path)
                if len(seen) == 5:
                    os._exit(9)
            return real(path, fm, body, *a, **kw)
        monkeypatch.setattr(cr.markdown_parser, "write", write)
    if stop == "committed":     # the habits are committed, the note that they were read is not
        monkeypatch.setattr(run_finish, "reads_paid", lambda *_a, **_k: os._exit(9))
    _go(Path(tmp), monkeypatch, die_at=int(stop) if stop.isdigit() else 0)


def _killed(tmp: Path, stop) -> None:
    code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from api.tests import test_run_finish_stop as t; t.child({str(tmp)!r}, {str(stop)!r})"
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, env=dict(os.environ))
    assert done.returncode == 9, done.stderr[-2000:]


def _calls(tmp: Path) -> list:
    path = tmp / "calls.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def _left(memory) -> dict:
    """What a reader of the memory finds: every page's text and record, less how many times it was written."""
    out = {}
    for page in (HOT, *(f"side-{c}" for c in SIDES)):
        doc = md.parse(memory / "entities" / f"{page}.md")
        out[page] = (claims.strip_claims_block(doc.body), {k: v for k, v in doc.frontmatter.items() if k != "version"})
    return out


@pytest.fixture(scope="module")
def uncut(tmp_path_factory):
    """The same run in one go and one commit: what every other run must leave."""
    tmp = tmp_path_factory.mktemp("uncut")
    with pytest.MonkeyPatch.context() as monkeypatch:
        state = _go(tmp, monkeypatch, calls=10 ** 6)
    left = _left(state.memory)
    assert len([f for f in _facts(state.memory) if "server" in f]) == BATCHES // 2 * BIG * 2, "each fact once"
    return left, len(_calls(tmp))


def _finishing(memory) -> int:
    return sum("(finishing)" in s for s in h.git(memory, "log", "--format=%s").splitlines())


def _whole(state, left) -> None:
    assert _left(state.memory) == left
    assert not run_finish.reads_waiting(state.memory)
    for page in left:
        fm = md.parse(state.memory / "entities" / f"{page}.md").frontmatter
        assert not prose_owed.owed(fm) and not run_finish.repeats(fm) and not run_finish.checked(fm)
    assert not h.git(state.memory, "status", "--porcelain").strip()


def test_a_long_pass_leaves_what_one_go_left_with_no_call_more(tmp_path, monkeypatch, uncut):
    left, calls = uncut
    state = _go(tmp_path, monkeypatch)
    _whole(state, left)
    assert len(_calls(tmp_path)) == calls > 2 * REPEATED
    assert _finishing(state.memory) <= calls // (REPEATED - 5) + 2


@pytest.mark.parametrize("stop", ["40", "75", "95", "writing", "committed"])
def test_a_pass_that_is_stopped_makes_at_most_fifty_calls_again(tmp_path, monkeypatch, uncut, stop):
    left, calls = uncut
    _killed(tmp_path, stop)
    before = len(_calls(tmp_path))
    state = _go(tmp_path, monkeypatch)
    twice = len(_calls(tmp_path)) - calls
    print(f"stopped at {stop}: {before} calls made, {twice} made again")
    assert twice <= REPEATED
    _whole(state, left)


def test_a_page_s_text_waits_for_the_end_of_its_check(tmp_path, monkeypatch, uncut):
    _killed(tmp_path, "75")
    fm = md.parse(tmp_path / "memory" / "entities" / f"{HOT}.md").frontmatter
    assert run_finish.repeats(fm) and run_finish.checked(fm) and prose_owed.owed(fm)
    assert not [p for kind, p in _calls(tmp_path) if kind == "text" and HOT in p]


def test_a_check_that_failed_is_not_asked_again_by_the_same_pass(tmp_path, monkeypatch):
    engine = Logged(tmp_path / "calls.jsonl")
    state = wire(tmp_path, monkeypatch, engine)
    real, asked = engine.judge, []

    def judge(prompt):
        asked.append(prompt)
        if "DROP:" not in prompt and len(asked) % 5 == 1:
            raise RuntimeError("one call lost")
        return real(prompt)

    engine.judge = judge
    state.go(_updates, n=BATCHES)
    fm = md.parse(state.memory / "entities" / f"{HOT}.md").frontmatter
    assert run_finish.repeats(fm) and not run_finish.checked(fm) and not prose_owed.owed(fm)
    asks = [p for p in asked if "DROP:" not in p]
    assert len(asks) == len(set(asks))
    engine.judge = real
    state.go(_updates, n=BATCHES)
    assert len([f for f in _facts(state.memory) if "server" in f]) == BATCHES // 2 * BIG * 2


def test_a_person_s_pause_keeps_what_was_committed(tmp_path, monkeypatch, uncut):
    from api.services import sleep_cycle

    left, calls = uncut
    engine = Logged(tmp_path / "calls.jsonl")
    state = wire(tmp_path, monkeypatch, engine)
    real = engine.judge

    def judge(prompt):
        if len(_calls(tmp_path)) == 70:
            sleep_cycle.request_cancel()
        return real(prompt)

    engine.judge = judge
    state.go(_updates, n=BATCHES)
    assert _finishing(state.memory) == 1 and run_finish.checked(md.parse(state.memory / "entities" / f"{HOT}.md").frontmatter)
    engine.judge = real
    state.go(_updates, n=BATCHES)
    assert len(_calls(tmp_path)) - calls <= REPEATED
    _whole(state, left)


# --------------------------------------------------------------------------- the conversations' two reads

memory = ti.memory


def test_questions_read_before_a_stop_are_not_read_again(memory):  # noqa: F811
    names = ["Red Kettle", "Blue Lantern", "Green Ladder", "Old Trumpet"]
    for n, name in enumerate(names, 1):
        page = name.lower().replace(" ", "-")
        ti._entity(memory, page, type="tool", name=name, status="active")
        ti._item(memory, f"inbox-00{n}", kind="clarification", entity_id=page, entity_name=name,
                 title=f"Who or what is {name}?", source_episode="ep_2026-09-01_001")
    first, later = "ep_2026-10-01_001", "ep_2026-10-02_001"
    ti._episode(memory, first, "user: " + " ".join(f"I moved {name} again." for name in names))
    ti._episode(memory, later, "user: I moved Red Kettle to the attic.")
    ti._commit(memory)
    calls: list = []
    answer = ti._fake({"answered": False}, calls)

    class Gone(BaseException):
        pass

    def dies(*a, **kw):
        if len(calls) == 3:
            raise Gone
        return answer(*a, **kw)

    def go(fn, batches):
        report = inbox_tend.Report()
        asyncio.run(inbox_tend.run_pass(memory, ti._Settings(memory), batches, report, llm_fn=fn))
        return report

    run_finish.owe_reads(memory, [first])
    with pytest.raises(Gone):
        go(dies, [[first]])
    assert len(calls) == 3
    run_finish.owe_reads(memory, [later])   # a new batch keeps the note, and what it said about one is still read
    report = go(answer, [[first], [later]])
    assert report.run_read and len(calls) == 5, "the one not reached, and the one something new was said about"
    run_finish.reads_paid(memory, run_finish.QUESTIONS)
    assert not run_finish.asked(memory)


def test_habits_past_one_commit_s_calls_go_on_in_the_next(tmp_path, monkeypatch):
    state = wire(tmp_path, monkeypatch, Engine())
    monkeypatch.setattr(run_habits, "CALL_CHARS", 10)   # a conversation a call
    monkeypatch.setattr(run_finish, "CALLS", 4)
    state.go(lambda i, ep: [_update(f"side-{SIDES[i]}", ep, [f"It has {i} doors."], "It is painted.")], n=6)
    assert state.engine.calls["habits"] == 6
    assert not run_finish.reads_waiting(state.memory)
    assert not h.git(state.memory, "status", "--porcelain").strip()
