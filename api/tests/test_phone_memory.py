"""Ruling 117 (owner 2026-12-21): a paired phone may search, ask and list page names. Names, titles and what Ask wrote
reach it, never a conversation's text; an answer is kept for the phone that asked and nobody else. Synthetic bank."""
from __future__ import annotations

import logging
import threading
import time

import pytest
from test_capture_detail import _auth, _pair, server  # noqa: F401

from api.services import auth, bank_index, markdown_parser, phone_memory

RESULT = {"answer": "It ships in May.", "confidence": 0.8, "gaps": ["No budget is recorded."],
          "used_entities": ["alpha-project"], "failure": None, "resets_at": None,
          "citations": [{"entity_id": "alpha-project", "entity_name": "Alpha Project", "file_path": "/secret/alpha-project.md",
                         "snippet": "SNIPPET", "source_episodes": ["ep_2026-12-02_900", "ep_gone"],
                         "evidence": [{"episode": "ep_2026-12-02_900", "quote": "QUOTE"}]}],
          "conversations": [{"episode_id": "ep_2026-12-18_001", "title": "x", "day": "2026-12-18"}]}


def _page(memory, stem, name, kind, heard, status="active"):
    markdown_parser.write(memory / "entities" / f"{stem}.md",
                          {"name": name, "type": kind, "status": status, "last_referenced": heard}, f"# {name}\n")


@pytest.fixture
def bank(server):  # noqa: F811
    client, master, memory = server
    for args in (("alpha-project", "Alpha Project", "project", "2026-12-01"), ("beta-project", "Beta Project", "project", "2026-12-20"),
                 ("old-project", "Old Project", "project", "2026-01-01", "archived"), ("bob-example", "Bob Example", "person", "2026-12-10")):
        _page(memory, *args)
    for eid, title in (("ep_2026-12-02_900", "Kickoff"), ("ep_2026-12-18_001", "Bench notes")):
        markdown_parser.write(memory / "episodes" / f"{eid}.md",
                              {"id": eid, "title": title, "timestamp": f"{eid[3:13]}T10:00:00Z"}, "user: SECRET WORDS\n")
    bank_index.invalidate()
    phone_memory.asks.__init__()
    return client, master, memory


def _wait(client, token, ask_id):
    for _ in range(200):
        got = client.get(f"/capture/ask/{ask_id}", headers=_auth(token)).json()
        if got["state"] == "done":
            return got["answer"]
        time.sleep(0.02)
    raise AssertionError("no answer")


def test_the_routes_are_the_phones_exactly():
    for method, path in (("GET", "/capture/memory"), ("GET", "/capture/memory/people"), ("POST", "/capture/find"),
                         ("POST", "/capture/ask"), ("GET", "/capture/ask/0a1b2c3d-1")):
        assert auth.capture_route(method, path), path
        assert (method, path) not in auth.UNBOUND_PHONE_ROUTES
    for method, path in (("GET", "/capture/find"), ("GET", "/capture/ask"), ("DELETE", "/capture/ask/0a1b2c3d-1"),
                         ("GET", "/capture/ask/a/b"), ("GET", "/capture/memory/people/x"), ("POST", "/ask"), ("GET", "/search")):
        assert not auth.capture_route(method, path), path


def test_a_phone_lists_page_names_most_recently_heard_first(bank):
    client, master, _ = bank
    _, token = _pair(client, master, "Phone A")
    groups = {g["key"]: g for g in client.get("/capture/memory", headers=_auth(token)).json()["groups"]}
    assert [p["name"] for p in groups["projects"]["pages"]] == ["Beta Project", "Alpha Project"]   # archived is not listed
    assert groups["projects"]["count"] == 2
    assert groups["people"]["pages"] == [{"id": "bob-example", "name": "Bob Example", "type": "person", "lastHeard": "2026-12-10"}]
    part = client.get("/capture/memory/projects?offset=1&limit=1", headers=_auth(token)).json()
    assert [p["id"] for p in part["pages"]] == ["alpha-project"] and part["count"] == 2
    assert client.get("/capture/memory/episodes", headers=_auth(token)).status_code == 404


def test_find_answers_pages_by_name_and_nothing_else(bank):
    client, master, _ = bank
    _, token = _pair(client, master, "Phone A")
    got = client.post("/capture/find", json={"query": "alph"}, headers=_auth(token))
    assert got.status_code == 200, got.text
    assert got.json()["pages"][0] == {"id": "alpha-project", "name": "Alpha Project", "type": "project"}
    assert client.post("/capture/find", json={"query": "  "}, headers=_auth(token)).json() == {"pages": []}
    assert client.post("/capture/find", json={"query": "x" * 501}, headers=_auth(token)).status_code == 422


def test_an_answer_is_cut_to_words_names_and_titles_and_is_the_askers_alone(bank, monkeypatch, caplog):
    client, master, _ = bank
    monkeypatch.setattr("api.services.ask_loop.ask", lambda *a, **k: dict(RESULT))
    (phone, token), (_, other) = _pair(client, master, "Phone A"), _pair(client, master, "Phone B")
    with caplog.at_level(logging.DEBUG):
        sent = client.post("/capture/ask", json={"id": "question-1", "query": "When does zebrafish ship?"}, headers=_auth(token))
        assert sent.status_code == 202, sent.text
        answer = _wait(client, token, "question-1")
    assert answer["text"] == "It ships in May." and answer["gaps"] == ["No budget is recorded."]
    assert answer["pages"] == [{"id": "alpha-project", "name": "Alpha Project"}]
    assert answer["conversations"] == [{"title": "Bench notes", "day": "2026-12-18"}, {"title": "Kickoff", "day": "2026-12-02"}]
    body = client.get("/capture/ask/question-1", headers=_auth(token)).text
    assert not any(w in body for w in ("SNIPPET", "QUOTE", "SECRET", "/secret", "ep_2026", "zebrafish"))
    assert "zebrafish" not in caplog.text
    assert client.get("/capture/ask/question-1", headers=_auth(other)).status_code == 404
    client.delete(f"/devices/{phone['id']}", headers=_auth(master))
    assert client.get("/capture/ask/question-1", headers=_auth(token)).status_code == 401


def test_the_same_question_sent_twice_is_asked_once_and_a_fault_is_said_in_words(bank, monkeypatch):
    client, master, _ = bank
    calls, go = [], threading.Event()

    def slow(*a, **k):
        calls.append(1)
        go.wait(5)
        raise RuntimeError("engine")

    monkeypatch.setattr("api.services.ask_loop.ask", slow)
    _, token = _pair(client, master, "Phone A")
    ask = lambda i: client.post("/capture/ask", json={"id": i, "query": "q"}, headers=_auth(token))  # noqa: E731
    assert ask("question-1").json()["state"] == "working"
    assert ask("question-1").status_code == 202
    assert ask("question-2").status_code == 202
    assert ask("question-3").status_code == 429   # two at once
    go.set()
    answer = _wait(client, token, "question-1")
    assert answer["failure"] == "error" and answer["text"] == phone_memory.FAILED
    _wait(client, token, "question-2")
    assert len(calls) == 2


def test_an_answer_goes_after_its_time_or_when_the_memory_changes_and_questions_are_bounded_by_the_hour(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    now = [0.0]
    asks = phone_memory.Asks(clock=lambda: now[0], wall=lambda: now[0])
    asks.start("d", "question-1", "/a")
    asks.finish("d", "question-1", {"text": "x"})
    assert asks.get("d", "question-1", "/a")["state"] == "done"
    assert asks.get("d", "question-1", "/b") is None
    now[0] = phone_memory.KEEP_S + 1
    assert asks.get("d", "question-1", "/a") is None
    for i in range(phone_memory.PER_HOUR - 1):
        asks.start("d", f"q-{i:08}", "/a")
        asks.finish("d", f"q-{i:08}", {})
    with pytest.raises(phone_memory.TooMany):
        asks.start("d", "one-too-many", "/a")
    again = phone_memory.Asks(clock=lambda: 0.0, wall=lambda: now[0])   # Cicada restarted: the hour goes on
    with pytest.raises(phone_memory.TooMany):
        again.start("d", "one-too-many", "/a")
    assert asks.start("other", "question-1", "/a")
    now[0] += 3601
    assert asks.start("d", "question-9", "/a")


def test_a_phone_asks_two_hundred_questions_a_day_and_is_told_so(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    now = [0.0]
    make = lambda: phone_memory.Asks(clock=lambda: now[0], wall=lambda: now[0])  # noqa: E731
    asks = make()
    for i in range(phone_memory.PER_DAY):
        now[0] = i * 100.0   # 36 an hour, under the hourly limit
        asks.start("d", f"q-{i:08}", "/a")
        asks.finish("d", f"q-{i:08}", {})
    now[0] += 3601
    for one in (asks, make()):   # and after a restart
        with pytest.raises(phone_memory.TooMany, match="200 questions from this phone in the last day"):
            one.start("d", "one-too-many", "/a")
    assert asks.start("other", "question-1", "/a")
    now[0] = 24 * 3600 + 1
    assert asks.start("d", "question-9", "/a")


def test_never_more_than_two_run_at_once_however_many_are_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    asks = phone_memory.Asks()
    asks.start("d", "slow-one", "/a")
    for i in range(phone_memory.KEPT_MAX + 2):
        asks.start("d", f"q-{i:08}", "/a")
        asks.finish("d", f"q-{i:08}", {})
    asks.start("d", "slow-two", "/a")
    with pytest.raises(phone_memory.TooMany):
        asks.start("d", "slow-three", "/a")
    asks.finish("d", "slow-one", {"text": "late"})
    assert asks.get("d", "slow-one", "/a")["answer"] == {"text": "late"}


def test_an_answer_names_no_episode_id(tmp_path):
    # 2020 ids: their days always carry the year, whatever day this runs.
    text = ("It ships in May (ep_2020-12-02_900, ep_2020-12-18_001). In ep_2020-12-02_900 he said so [`ep_2020-12-02_900`]; "
            "the conversation ep_2020-12-18_001 agrees. See (May, June) and step_1.")
    got = phone_memory.shown(tmp_path, {"answer": text, "gaps": ["Episode ep_x.y says nothing since 2020-12-18."]})
    assert got["text"] == ("It ships in May. In a conversation from December 2nd, 2020 he said so; "
                           "a conversation from December 18th, 2020 agrees. See (May, June) and step_1.")
    assert got["gaps"] == ["a conversation says nothing since December 18th, 2020."]


@pytest.mark.parametrize("path, body", [("/capture/ask", {"id": "question-1", "query": "\ud83d quaggaword"}),
                                        ("/capture/find", {"query": "\ud83d quaggaword"}),
                                        ("/capture/note", {"id": "note-1", "text": "\ud83d quaggaword"})])
def test_half_an_emoji_is_refused_without_repeating_or_logging_what_was_said(bank, caplog, capfd, path, body):
    import json

    client, master, _ = bank
    _, token = _pair(client, master, "Phone A")
    with caplog.at_level(logging.DEBUG):
        got = client.post(path, content=json.dumps(body), headers={**_auth(token), "Content-Type": "application/json"})
    assert got.status_code == 422, got.text
    out = capfd.readouterr()
    assert "quaggaword" not in got.text + caplog.text + out.out + out.err
    assert got.json()["detail"][0]["loc"] and got.json()["detail"][0]["msg"]


def test_an_open_question_about_the_answers_subject_comes_with_it_whole_and_once(bank, monkeypatch):
    """Ruling 120: the phone shows it under the answer with its own answers, so it carries all a tap needs."""
    client, master, memory = bank
    markdown_parser.write(memory / "inbox" / "inbox-001.md", {
        "kind": "conflict", "status": "pending", "required_input": "choice", "priority": 0.5, "entity_id": "alpha-project",
        "entity_name": "Alpha Project", "predicate": "has-budget", "title": "Does Alpha Project have a budget?",
        "question": "Does Alpha Project have a budget?", "created_date": "2026-12-01", "allow_defer": True, "allow_other": True,
        "options": [{"key": "a", "label": "Yes"}, {"key": "b", "label": "No"}]}, "ctx")
    bank_index.invalidate()
    monkeypatch.setattr("api.services.ask_loop.ask", lambda *a, **k: dict(RESULT))
    (_, token) = _pair(client, master, "Phone A")

    def asked(ask_id, **more):
        client.post("/capture/ask", json={"id": ask_id, "query": "Does Alpha Project have a budget?", **more}, headers=_auth(token))
        return _wait(client, token, ask_id)

    assert "question" not in asked("question-1"), "a phone from before it is answered as it was"
    got = asked("question-2", withQuestion=True)["question"]
    listed = client.get("/inbox/catchup/queue", headers=_auth(token)).json()["items"]
    assert got["item"] == listed[0] and got["item"]["itemId"] == "inbox-001", "the same question the list has"
    assert [t["label"] for t in got["item"]["taps"] if t["role"] == "answer"] == ["Yes", "No"]
    assert set(got["gaps"]) <= set(RESULT["gaps"])
    assert asked("question-3", withQuestion=True, skipQuestions=["inbox-001"])["question"] is None, "shown once in a conversation"
