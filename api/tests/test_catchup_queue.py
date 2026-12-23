"""Phone parity slice 4 (6 Dec 2026, G261, owner D2): `GET /inbox/catchup/queue` and a paired phone answering Sleep's
questions. The table half mirrors `HomeQuestionsTests.swift` row for row (the askable filter, one row per page in the
server's order, a chain asked once, the one-tap answers); the route half pins the phone's reach (the exact routes, a
refused neighbour), the stamp on its answers, and that an agent is still refused what only the person answers.
Synthetic bank, placeholder names."""
from __future__ import annotations

import subprocess

import pytest
from fastapi.testclient import TestClient

from api.services import auth, catchup_queue, inbox_service
from api.tests.test_inbox_catchup import bank, item, page  # noqa: F401 (fixtures)

STILL = [{"key": "a", "label": "Org Gamma"}, {"key": "neither", "label": "Not anymore"}]


def q(bank, num, *, kind="conflict", page_id="alpha-project", name="Alpha Project", options=STILL, **fm):
    spoken = {"spoken_question": f"Plain {num}?", "spoken_reason": f"Because {num}."}
    return item(bank, num, kind=kind, entity_id=page_id, entity_name=name, title=f"t {num}", options=options,
                allow_defer=True, allow_other=True, **fm) and spoken


def served(bank):
    return {i.id: i for i in inbox_service.load_inbox(bank)}


# ------------------------------------------------------------------------------------------ the table (Swift's)

def test_one_page_per_row_in_the_servers_order_with_its_plain_question(bank):
    for n, (pid, name) in enumerate([("alpha-project", "Alpha Project"), ("alpha-project", "Alpha Project"),
                                     ("beta", "Beta"), ("", ""), ("gamma", "Gamma"), ("delta", "Delta")], start=1):
        if pid:
            page(bank, pid, name=name, type_="project", convs=1)
        item(bank, n, entity_id=pid, entity_name=name, title=f"t {n}", options=STILL, allow_defer=True,
             allow_other=True)
    got = catchup_queue.build(list(served(bank).values()))
    assert got["total"] == 6 and got["pages"] == 5
    ids = [e["itemId"] for e in got["items"]]
    assert sorted(ids) == [f"inbox-00{n}" for n in range(1, 7)]
    by_page = {e["entityId"]: e["onPage"] for e in got["items"]}
    assert by_page["alpha-project"] == 2 and by_page["beta"] == 1
    first = got["items"][0]
    assert first["line"] and set(first) >= {"itemId", "kind", "variant", "entityName", "line", "reason", "onPage",
                                           "options", "taps", "words", "mergeSame", "mergeDifferent"}


def test_only_questions_asked_in_a_sentence_are_asked_the_rest_stay_in_the_macs_list(bank):
    info = item(bank, 1, options=STILL)
    request = item(bank, 2, kind="agent_request", required_input="none", options=[])
    no_target = item(bank, 3, kind="merge_suggestion", options=[], required_input="merge")
    pair = item(bank, 4, kind="merge_suggestion", options=[], required_input="merge", merge_target_hint="beta")
    fold = item(bank, 5, kind="normalization", options=STILL)
    done = item(bank, 6, status="resolved", options=STILL)
    every = served(bank)
    # G98: informational is derived at read from the predicate's vocabulary; a shown-never-asked conflict says so.
    every[info] = every[info].model_copy(update={"informational": True})
    got = catchup_queue.build(list(every.values()))
    ids = [e["itemId"] for e in got["items"]]
    assert ids == [pair], "a fold, a shown-never-asked conflict, an agent's request and a merge with no other side wait"
    assert {info, request, no_target, fold, done}.isdisjoint(ids)


def test_a_taps_are_the_inboxs_own_resolutions(bank):
    q1 = item(bank, 1, options=STILL, allow_defer=True, allow_other=True)
    pair = item(bank, 2, kind="merge_suggestion", options=[], required_input="merge", merge_target_hint="beta",
                allow_defer=False)
    every = served(bank)
    taps = catchup_queue.taps(every[q1], list(every.values()))
    assert [t["label"] for t in taps] == ["Org Gamma", "Not anymore", "Not now", "Skip"]
    assert taps[0]["resolution"] == {"action": "resolve", "optionKey": "a"}
    assert taps[0]["noted"] == "Noted: Org Gamma"
    assert taps[2]["resolution"] == {"action": "defer", "remindDays": 7} and taps[2]["role"] == "notNow"
    assert taps[3]["resolution"] is None and taps[3]["role"] == "skip" and "noted" not in taps[3]
    merge = catchup_queue.taps(every[pair], list(every.values()))
    assert [t["resolution"] for t in merge[:2]] == [
        {"action": "merge", "mergeTarget": "beta", "mergeSurvivor": "beta"},
        {"action": "reject", "mergeTarget": "beta"}]
    assert [t["label"] for t in merge[:2]] == ["Yes, the same", "No, different"]
    assert merge[0]["noted"] == "Noted: one and the same" and merge[1]["noted"] == "Noted: kept apart"


def test_a_name_question_offers_to_decline_and_takes_words_and_a_decay_is_yes_or_no(bank):
    name = item(bank, 1, kind="clarification", asks="name", required_input="freetext",
                options=[{"key": "rather_not_say", "label": "I'd rather not say"}], allow_defer=False)
    decay = item(bank, 2, kind="decay", options=[], required_input="choice", allow_defer=True)
    every = served(bank)
    # The served decay carries its own yes and no as options; the legacy shape (an older inbox) has none.
    every[decay] = every[decay].model_copy(update={"options": []})
    all_items = list(every.values())
    n = catchup_queue.taps(every[name], all_items)
    assert [t["label"] for t in n] == ["I'd rather not say", "Skip"]
    assert n[0]["resolution"] == {"action": "resolve", "optionKey": "rather_not_say"}
    assert catchup_queue.own_words(every[name]) == {"action": "resolve"}
    d = catchup_queue.taps(every[decay], all_items)
    assert [t["resolution"] for t in d[:2]] == [{"action": "keep_active"}, {"action": "archive"}]
    assert [t["noted"] for t in d[:2]] == ["Noted: Keep active", "Noted: Archive"]
    assert catchup_queue.own_words(every[decay]) is None, "a yes or no takes no typed words"


def test_typed_words_settle_as_the_list_would(bank):
    closed = item(bank, 1, options=STILL, allow_other=True)
    shut = item(bank, 2, options=[{"key": "a", "label": "A"}], allow_other=False)
    free = item(bank, 3, kind="clarification", options=[], required_input="freetext", allow_other=True)
    legacy = item(bank, 4, kind="clarification", options=[], required_input="freetext", allow_other=False)
    every = served(bank)
    assert catchup_queue.own_words(every[closed]) == {"action": "resolve", "optionKey": "neither"}
    assert catchup_queue.own_words(every[shut]) is None
    assert catchup_queue.own_words(every[free]) == {"action": "answer"}
    assert catchup_queue.own_words(every[legacy]) == {"action": "answer"}


def test_a_chain_is_one_question_asked_once_and_answered_pair_by_pair(bank):
    ids = [item(bank, n, kind="merge_suggestion", options=[], required_input="merge",
                merge_target_hint=f"p{n}") for n in (1, 2)]
    every = served(bank)
    chain = [ids[0], ids[1]]
    pairs = [{"id": ids[0], "a": "Ana", "b": "Ana B"}, {"id": ids[1], "a": "Ana B", "b": "Ana C"}]
    every = {k: v.model_copy(update={"chain": chain, "chain_question": "Are Ana, Ana B and Ana C the same person?",
                                      "chain_reason": "They came up together.", "chain_pairs": pairs})
             for k, v in every.items()}
    got = catchup_queue.build(list(every.values()))
    assert [e["itemId"] for e in got["items"]] == [ids[0]], "only the first open member stands for the chain"
    lead = got["items"][0]
    assert lead["line"] == "Are Ana, Ana B and Ana C the same person?" and lead["reason"] == "They came up together."
    assert [t["label"] for t in lead["taps"]] == ["Ana is Ana B", "Ana isn't Ana B", "Ana B is Ana C",
                                                  "Ana B isn't Ana C", "Skip"]
    assert lead["taps"][2]["itemId"] == ids[1] and lead["taps"][2]["resolution"]["mergeTarget"] == "p2"
    assert lead["taps"][0]["noted"] == "Noted: Ana is Ana B"
    assert lead["chain"] == chain and len(lead["pairs"]) == 2


def test_an_older_inbox_without_plain_words_falls_back_to_the_stored_question(bank):
    page(bank, "beta", name="Beta", type_="tool")
    made = item(bank, 1, kind="decay", options=[], entity_id="beta", entity_name="Beta")
    one = served(bank)[made]
    old = one.model_copy(update={"spoken_question": None, "question": None, "title": "Still tracking Beta?"})
    assert catchup_queue.ask_text(old) == "Still tracking Beta?"
    assert catchup_queue.ask_text(old.model_copy(update={"spoken_question": "Plain?"})) == "Plain?"


# ------------------------------------------------------------------------------------------ the phone's reach

from test_capture_queue import _auth, _pair, server  # noqa: E402,F401 (fixtures)


def test_the_phones_routes_are_exact():
    for method, path in (("GET", "/inbox/catchup/queue"), ("POST", "/inbox/catchup/turn"),
                         ("POST", "/inbox/catchup/record"), ("POST", "/inbox/inbox-012/resolve")):
        assert auth.capture_route(method, path), path
    for method, path in (("GET", "/inbox"), ("GET", "/inbox/settled"), ("POST", "/inbox/settled/inbox-012/undo"),
                         ("POST", "/inbox/tidy"), ("POST", "/inbox/web-check"), ("PUT", "/inbox/catchup/queue"),
                         ("GET", "/inbox/inbox-012/resolve"), ("POST", "/inbox/agentreq-1/resolve"),
                         ("POST", "/inbox/inbox-012/resolve/x"), ("POST", "/inbox/catchup/resolve"),
                         ("POST", "/inbox/inbox-/resolve"), ("POST", "/people/numbers/reveal")):
        assert not auth.capture_route(method, path), path


def _write(memory, num, **fm):
    from api.tests._inbox_shapes import _item

    base = {"kind": "conflict", "required_input": "choice", "entity_id": "alpha-project", "entity_name": "Alpha Project",
            "title": f"t {num}", "options": STILL}
    _item(memory, f"inbox-{num:03d}", **{**base, **fm})
    subprocess.run(["git", "add", "-A"], cwd=memory, check=False, capture_output=True)
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", f"seed {num}"],
                   cwd=memory, check=False, capture_output=True)


def test_a_phone_reads_the_queue_and_is_refused_the_macs_list_beside_it(server):
    client, master, memory = server
    _, token = _pair(client, master, "Phone A")
    _write(memory, 1)
    got = client.get("/inbox/catchup/queue", headers=_auth(token))
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["total"] == 1 and body["items"][0]["itemId"] == "inbox-001"
    assert [t["label"] for t in body["items"][0]["taps"]][-1] == "Skip"
    for method, path in (("GET", "/inbox"), ("GET", "/inbox/settled"), ("POST", "/inbox/tidy")):
        assert client.request(method, path, headers=_auth(token)).status_code == 403, path
    assert client.get("/inbox/catchup/queue").status_code == 401
    assert client.get("/inbox/catchup/queue", headers=_auth(master)).status_code == 200


def _log(memory):
    return subprocess.run(["git", "log", "--format=%B"], cwd=memory, capture_output=True, text=True).stdout


def test_a_phones_answer_is_stamped_as_the_phones_in_the_commit_and_the_macs_is_not(server):
    client, master, memory = server
    device, token = _pair(client, master, "Phone A")
    _write(memory, 1)
    _write(memory, 2)
    r = client.post("/inbox/inbox-001/resolve", json={"action": "resolve", "optionKey": "a", "viaDevice": "forged"},
                    headers=_auth(token))
    assert r.status_code == 200, r.text
    assert f"Cicada-Via: phone {device['id']}" in _log(memory)
    # The Mac's own answer carries no stamp, whatever the body says.
    r = client.post("/inbox/inbox-002/resolve", json={"action": "resolve", "optionKey": "a",
                                                       "deviceId": "forged", "via": "phone"}, headers=_auth(master))
    assert r.status_code == 200, r.text
    assert "Cicada-Via: phone forged" not in _log(memory)
    assert _log(memory).count("Cicada-Via") == 1


def test_the_phone_answers_what_only_the_person_answers_and_an_agent_still_may_not(server):
    client, master, memory = server
    _, token = _pair(client, master, "Phone A")
    _write(memory, 3, kind="page_edit", required_input="none", options=[{"key": "dismiss", "label": "Leave it"}])
    _write(memory, 4, kind="page_edit", required_input="none", options=[{"key": "dismiss", "label": "Leave it"}])
    agent = client.post("/inbox/inbox-003/resolve", json={"action": "dismiss", "via": "agent"}, headers=_auth(master))
    assert agent.status_code == 403
    relayed = client.post("/inbox/inbox-003/resolve", json={"action": "dismiss", "relayedBy": "an-agent"},
                          headers=_auth(master))
    assert relayed.status_code == 403
    # A phone cannot pass for an agent to be refused, nor as the Mac: it is the person's own tap.
    mine = client.post("/inbox/inbox-004/resolve", json={"action": "dismiss", "via": "agent"}, headers=_auth(token))
    assert mine.status_code != 403, mine.text


def test_the_queue_says_what_is_stopped_until_the_person_says_and_never_how_many():
    """Ruling 120: the one line Home may show, the Mac's `HomeCannotWait`: held-back text before an app's request."""
    def row(n, kind, status="pending"):
        return inbox_service.InboxItem(id=f"inbox-{n:03d}", kind=kind, required_input="choice", title="t", body="", status=status, priority=0.5,
                         created_date="2026-12-20")

    def said(*items):
        return catchup_queue.build(list(items))["stopped"]

    assert said() is None and said(row(1, "followup")) is None
    assert said(row(1, "agent_request")) == "agent_request"
    assert said(row(1, "agent_request"), row(2, "sensitive"), row(3, "sensitive")) == "sensitive"
    assert said(row(2, "sensitive", status="resolved")) is None
