"""Remote access v2 (owner 2026-11-30), the home's side: Cicada's own agent asks another of the person's computers that lets
it read (`cicada jobs on read` there) when its own private session found nothing, and only located quotes come back; the
same gates decide. The other computer is a fake transaction (no network, no model); synthetic bank, placeholder names."""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import pytest

from api.services import harness_agent as ha, harness_questions as hq, markdown_parser
from benchmarks.consolidation import harness_battery as hb

SENTENCE = "Zephyr's current stable release is 4.2."
DEVICE = ("dev1", "server-example")


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("api.services.pair_evidence.FRESH_S", 0.0)
    m = hb.new_bank(tmp_path)
    hb.git(m, "add", "-A")
    hb.git(m, "commit", "-qm", "seed")
    return m


class _Req:
    def __init__(self, state="done", result=None):
        self.id, self.state, self.result = "r1", state, result or {}
        self.finished = threading.Event()
        self.finished.set()


def _sender(result, state="done", seen=None):
    def send(device_id, subject, payload, requester):
        if seen is not None:
            seen.append({"device": device_id, "subject": subject, "payload": payload})
        return _Req(state, result)
    return send


def _runner(**by):
    seen = []

    def runner(argv, prompt, *, cwd, env=None, on_call=None, expected_tools=None, compartment="", folders=(), copies_dir=""):
        seen.append(compartment)
        s = by.get(compartment) or ha.Session(answer={"status": "not_found", "confidence": 1, "why": "", "evidence": []})
        s.compartment = compartment
        return s
    runner.seen = seen
    return runner


def _work(bank, path, *, sender, device=DEVICE, public=False, apply=True, runner=None):
    fm = dict(markdown_parser.parse(path).frontmatter)
    return asyncio.run(hq.work_one(bank, hb.Settings(bank), path, fm, "haiku", apply=apply, roots=(), refused=(),
                                   public=public, runner=runner or _runner(), device=device, device_sender=sender))


def _found(where="/srv/notes/zephyr.md", quote=SENTENCE, text=None):
    return {"state": "done", "calls": 3,
            "findings": [{"where": where, "quote": quote, "text": text or f"Notes\n{quote}\nMore."}],
            "answer": {"status": "answered", "option": "b", "confidence": 0.9,
                       "evidence": [{"where": where, "quote": quote}]}}


def test_the_device_is_read_after_this_computers_private_session_and_before_the_web():
    assert hq.plan_for("conflict", True, False, True) == (ha.PRIVATE, ha.DEVICE, ha.WEB)
    assert hq.plan_for("clarification", False, False, True)[:2] == (ha.PRIVATE, ha.DEVICE)
    assert ha.DEVICE not in hq.plan_for("merge_suggestion", False, False, True)       # a pair's evidence is the copies here
    assert ha.DEVICE not in hq.plan_for("conflict", True, False, False)


def test_a_quote_the_other_computer_located_settles_and_says_where_it_was_read(bank):
    path = hb.conflict(bank, "zephyr", "Zephyr", "tool", "version", "Which version is current?", "4.1", "4.2")
    seen: list = []
    out = _work(bank, path, sender=_sender(_found(), seen=seen))
    assert out.what == "settled", out
    [sent] = seen
    assert sent["device"] == "dev1" and sent["payload"]["model"] == "haiku" and "Zephyr" in sent["payload"]["prompt"]
    assert "server-example" in sent["payload"]["prompt"] and sent["payload"]["deadline"] > 0
    record = markdown_parser.parse(bank / "inbox" / "settled" / "inbox-001.md").frontmatter["settled"]
    assert record["answer"] == "4.2"
    assert record["found"][0]["where"] == "server-example:/srv/notes/zephyr.md"
    assert record["found"][0]["quote"] == SENTENCE and record["found"][0].get("read_on") == "server-example"


def test_a_quote_not_in_what_the_other_computer_read_is_never_stored(bank):
    path = hb.conflict(bank, "zephyr", "Zephyr", "tool", "version", "Which version is current?", "4.1", "4.2")
    lying = _found(text="Notes about something else entirely.")
    out = _work(bank, path, sender=_sender(lying))
    assert out.what.startswith("left") and (bank / "inbox" / "inbox-001.md").exists()


def test_a_refusal_or_no_answer_leaves_the_question_and_says_why(bank):
    path = hb.conflict(bank, "zephyr", "Zephyr", "tool", "version", "Which version is current?", "4.1", "4.2")
    out = _work(bank, path, sender=_sender({"state": "refused", "outcome": "switched_off", "words": "no"}, state="refused"))
    assert out.what.startswith("left") and any(c["in"] == ha.DEVICE and c["stopped"] == "device_refused"
                                               for c in out.compartments)
    assert "did not let it read" in ha.STOPPED_WORDS["device_refused"]      # the stored trail's words for the stop
    trail = hq._trail([ha.Session(compartment=ha.DEVICE, stopped="device_refused")])   # noqa: SLF001
    assert trail == [{"tool": "skip", "what": ha.STOPPED_WORDS["device_refused"], "in": ha.DEVICE}]


def test_with_no_computer_that_allows_it_nothing_is_sent(bank):
    path = hb.conflict(bank, "zephyr", "Zephyr", "tool", "version", "Which version is current?", "4.1", "4.2")
    seen: list = []
    runner = _runner()
    out = _work(bank, path, sender=_sender(_found(), seen=seen), device=None, runner=runner)
    assert seen == [] and ha.DEVICE not in runner.seen and out.what.startswith("left")


def test_what_the_device_read_never_reaches_the_web_brief(bank):
    path = hb.conflict(bank, "zephyr", "Zephyr", "tool", "version", "Which version is current?", "4.1", "4.2")
    canary = "DEVICE-NOTE-CANARY-5521"
    nothing = {"state": "done", "findings": [{"where": "/srv/n.md", "quote": canary, "text": canary}],
               "answer": {"status": "not_found", "confidence": 0.9, "evidence": []}}
    seen_prompts = []

    def web_runner(argv, prompt, *, cwd, env=None, on_call=None, expected_tools=None, compartment="", folders=(), copies_dir=""):
        seen_prompts.append((compartment, prompt, " ".join(argv)))
        return ha.Session(answer={"status": "not_found", "confidence": 1, "why": "", "evidence": []}, compartment=compartment)

    _work(bank, path, sender=_sender(nothing), public=True, runner=web_runner)
    web = [p for c, p, a in seen_prompts if c == ha.WEB]
    assert web and canary not in json.dumps(seen_prompts)
