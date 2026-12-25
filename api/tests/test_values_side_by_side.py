"""Sleep's value checks overlap (G171, 2026-12-22): the pages' answers in any order of arrival give the joins, the audit
and the prompts of one page after another, the caps count in the pages' order, and a limit halfway loses no claim."""
from __future__ import annotations

import random
import threading
import time

import pytest

from api.services import engine_errors, replaced_relations, side_by_side, value_alignment, value_ended
from api.services.claims import Claim, value_predicate

PAGES = 12


def _value(cid, attribute, value, day, subject):
    return Claim(id=cid, text=f"{subject} {attribute}: {value}", subject=subject, predicate=value_predicate(attribute),
                 object=value, object_kind="literal", valid_from=day, source_episodes=[f"ep_{day}_{cid}"],
                 source_trust="agent_extracted", origin="benchmark")


def _batch():
    """Twelve pages, each with an old value and two new ones worded unlike it."""
    incoming, existing = [], {}
    for i in range(PAGES):
        page = f"thing-{i:02d}"
        existing[page] = [_value(f"o{i}", "preferred editor", "Vim", "2026-09-26", page)]
        incoming += [_value(f"n{i}", "daily tool", "Zed", "2026-11-01", page),
                     _value(f"m{i}", "monthly rent", "900", "2026-11-02", page)]
    return incoming, existing


class _Judge:
    """Answers from the prompt alone, after a delay of its own; counts what is in flight."""

    def __init__(self, seed=None, fail_on=None):
        self.rng = random.Random(seed) if seed is not None else None
        self.fail_on, self.prompts = fail_on, []
        self.now = self.most = 0
        self.lock = threading.Lock()

    def __call__(self, prompt):
        with self.lock:
            self.prompts.append(prompt)
            self.now += 1
            self.most = max(self.most, self.now)
            wait = self.rng.random() / 100 if self.rng else 0
        time.sleep(wait)
        with self.lock:
            self.now -= 1
        if self.fail_on and self.fail_on in prompt:
            raise engine_errors.EngineExhausted("the plan's window is spent")
        if "EARLIER" in prompt:
            return {"same_attribute": "daily tool" in prompt or "monthly rent" in prompt and "thing 03" in prompt}
        rows = [ln for ln in prompt.splitlines() if ln[:1].isdigit()]
        old = next((r.split(".")[0] for r in rows if "preferred editor" in r), None)
        return {"answers": [{"line": r.split(".")[0], "same_as": old} for r in rows if "NEW " in r]}


def _run(judge, reread=None):
    incoming, existing = _batch()
    audit = value_alignment.align(incoming, existing, judge, reread=reread)
    return audit, [(c.id, c.predicate) for c in incoming]


def test_answers_in_any_order_give_one_page_after_another(monkeypatch):
    monkeypatch.setattr(side_by_side.answered, "__defaults__", (1,))
    first, second = _Judge(), _Judge()
    expected = _run(first, second)
    assert len(expected[0]) > PAGES and first.most == 1
    monkeypatch.setattr(side_by_side.answered, "__defaults__", (4,))
    for seed in range(4):
        a, b = _Judge(seed), _Judge(seed + 100)
        assert _run(a, b) == expected
        assert sorted(a.prompts) == sorted(first.prompts) and sorted(b.prompts) == sorted(second.prompts)
        assert a.most == 4


def test_the_caps_count_in_the_pages_order(monkeypatch):
    monkeypatch.setattr(value_alignment, "MAX_CHECKS", 5)
    audit, _ = _run(_Judge(seed=7))
    # Two joins proposed a page, the rent refused except on page 3: the first five checks are pages 0, 1 and half of 2.
    assert [row["claim"] for row in audit] == ["n0", "n1", "n2"]


class _LimitAt(_Judge):
    """The plan's limit comes on one page while as many calls as may overlap are in flight. Held by events, never by a wait:
    that page's call fails only once the others beside it have started, and those answer only once the limit is known (the
    lane that met it has stopped, `known`)."""

    def __init__(self, page: int, known: threading.Event):
        super().__init__()
        self.page, self.known, self.full = page, known, threading.Event()
        self.held: list[int] = []

    def __call__(self, prompt):
        page = next(i for i in range(PAGES) if f"thing {i:02d}" in prompt)
        if "EARLIER" not in prompt and page >= self.page:
            with self.lock:
                self.held.append(page)
                if len(self.held) == side_by_side.TOGETHER:
                    self.full.set()
            if page == self.page:
                assert self.full.wait(10), "the calls beside it never started"
                self.prompts.append(prompt)
                raise engine_errors.EngineExhausted("the plan's window is spent")
            assert self.known.wait(10), "the limit was never noticed"
        return super().__call__(prompt)


def test_a_limit_halfway_keeps_every_claim_and_the_joins_already_answered(monkeypatch):
    """What is promised: once the limit is known, no further page's reading STARTS. The ones in flight finish and count."""
    known = threading.Event()

    class Pool(side_by_side.ThreadPoolExecutor):
        def submit(self, *args, **kwargs):
            lane = super().submit(*args, **kwargs)
            lane.add_done_callback(lambda _lane: known.set())      # the first lane to stop is the one that met the limit
            return lane

    monkeypatch.setattr(side_by_side, "ThreadPoolExecutor", Pool)
    judge = _LimitAt(5, known)
    audit, claims = _run(judge)
    assert len(claims) == 2 * PAGES
    in_flight = {5 + i for i in range(side_by_side.TOGETHER)}
    assert set(judge.held) == in_flight, "no further page is asked once the limit is known"
    reads = [p for p in judge.prompts if "EARLIER" not in p]
    assert len(reads) == 5 + side_by_side.TOGETHER
    joined = {row["claim"] for row in audit}
    assert {f"n{i}" for i in [*range(5), *in_flight - {5}]} <= joined, "what was answered counts"
    assert not {"n5", "m5"} & joined, "that page keeps its words"


@pytest.mark.parametrize("fail_on", [None, "part 4"])
def test_an_endings_values_are_asked_side_by_side_and_read_in_order(monkeypatch, fail_on):
    ending = _value("end", "x", "Python", "2026-11-01", "shop")
    values = [_value(f"v{i}", f"part {i}", "Python", "2026-09-26", "shop") for i in range(10)]
    monkeypatch.setattr(value_ended, "candidates", lambda *_a: [(ending, v) for v in values])
    monkeypatch.setattr(value_ended, "scope_candidates", lambda *_a: [])
    rng = random.Random(3)

    def judge(prompt):
        time.sleep(rng.random() / 100)
        if fail_on and fail_on in prompt:
            raise engine_errors.EngineExhausted("spent")
        return {"out_of_date": True}

    closes, audit = value_ended.plan([ending], {"shop": values}, judge, endings_fn=lambda *_a: None)
    said = [row["claim"] for row in audit]
    assert said == sorted(said) and closes["end"] == set(said)
    assert said == [f"v{i}" for i in range(10)] if fail_on is None else set(said) >= {"v0", "v1", "v2", "v3"} and "v4" not in said


def test_what_a_change_ended_is_the_same_in_any_order_of_arrival(monkeypatch):
    olds = [_value(f"o{i}", f"old {i}", "x", "2026-09-26", "shop") for i in range(6)]
    news = [_value(f"n{i}", f"new {i}", "y", "2026-11-01", "shop") for i in range(6)]
    for c in news:
        c.replaces = "the old one"
    monkeypatch.setattr(replaced_relations, "_Words", lambda _m: type("W", (), {"memory_path": None, "of": lambda s, c: "said"})())
    monkeypatch.setattr(replaced_relations, "candidates", lambda *_a: list(olds))
    monkeypatch.setattr(replaced_relations, "MAX_CHECKS", 7)
    rng = random.Random(5)

    def judge(_prompt):
        time.sleep(rng.random() / 100)
        return {"replaced": [2, 1, 4], "no_longer_so": True, "same_kind": True, "today": "false"}

    out = replaced_relations.plan(news, {"shop": olds}, judge)
    # Three lines named a change, seven checks in all: two changes whole, then the first line the third one named.
    assert list(out.items()) == [("n0", {"o0", "o1", "o3"}), ("n1", {"o0", "o1", "o3"}), ("n2", {"o1"})]


def test_the_earliest_failure_is_the_one_told_and_no_further_call_starts():
    started = []

    def call(i):
        def go():
            started.append(i)
            time.sleep(0.03 if i == 0 else 0.01)
            if i < 2:
                raise KeyError(i)
            return i
        return go

    answers, failed = side_by_side.answered([call(i) for i in range(20)])
    assert isinstance(failed, KeyError) and failed.args == (0,)
    assert [i for i, _ in answers] == sorted(i for i, _ in answers) and len(started) < 20
    assert side_by_side.answered([]) == ([], None)
