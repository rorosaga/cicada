"""The mail importance filter (owner 2026-12-01): his own mail and the threads he answered, and received mail only when it
is addressed to him, is no bulk or robot mail, and shows a sign it matters. Every address is invented."""

from __future__ import annotations

import pytest

from api.services import mail_importance as mi
from api.services.mail_importance import Message

ME = frozenset({"me@example.com", "me@uni.example.edu"})


def _decide(msg, **kw):
    return mi.decide(msg, mine=ME, **kw)


def test_his_own_mail_and_a_thread_he_answered_are_kept_whatever_else_it_is():
    assert _decide(Message(sender="Me <me@example.com>", labels=frozenset({"CATEGORY_PROMOTIONS"}), sent=True)) == (
        True, "sent")
    reply = Message(sender="news@shop.example.com", to=["me@example.com"], thread_has_his_reply=True,
                    headers={"list-id": "x"})
    assert _decide(reply) == (True, "replied-thread")


@pytest.mark.parametrize("msg, why", [
    (Message(sender="ana@example.org", to=["me@example.com"], labels=frozenset({"CATEGORY_PROMOTIONS", "IMPORTANT"})),
     "bulk-category"),
    (Message(sender="ana@example.org", to=["me@example.com"], labels=frozenset({"SPAM"})), "bulk-category"),
    (Message(sender="ana@example.org", to=["me@example.com"], labels=frozenset({"IMPORTANT"}),
             headers={"list-unsubscribe": "<mailto:u@example.org>"}), "list-or-robot-header"),
    (Message(sender="ana@example.org", to=["me@example.com"], labels=frozenset({"IMPORTANT"}),
             headers={"precedence": "bulk"}), "list-or-robot-header"),
    (Message(sender="ana@example.org", to=["me@example.com"], labels=frozenset({"IMPORTANT"}),
             headers={"auto-submitted": "auto-replied"}), "list-or-robot-header"),
    (Message(sender="GitHub <notifications@github.example>", to=["me@example.com"], labels=frozenset({"IMPORTANT"})),
     "robot-sender"),
    (Message(sender="no-reply@bank.example", to=["me@example.com"], labels=frozenset({"IMPORTANT"})), "robot-sender"),
    (Message(sender="ana@example.org", to=["group@example.org"], labels=frozenset({"IMPORTANT"})),
     "not-addressed-to-him"),
    (Message(sender="ana@example.org", to=["me@example.com"]), "no-sign-it-matters"),
])
def test_received_mail_that_fails_a_gate_is_skipped(msg, why):
    assert _decide(msg) == (False, why)


def test_received_mail_addressed_to_him_is_kept_on_any_sign_it_matters():
    base = dict(sender="Ana Example <Ana@Example.org>", to=["Me <ME@example.com>"])
    assert _decide(Message(**base, labels=frozenset({"IMPORTANT"}))) == (True, "marked")
    assert _decide(Message(**base, labels=frozenset({"STARRED"}))) == (True, "marked")
    assert _decide(Message(sender=base["sender"], cc=["me@uni.example.edu"], labels=frozenset({"VIP"}))) == (True, "marked")
    assert _decide(Message(**base), correspondents={"ana@example.org"}) == (True, "correspondent")
    assert _decide(Message(**base), known={"ana@example.org"}) == (True, "known-person")


def test_a_role_address_he_writes_to_is_a_person_not_a_robot():
    msg = Message(sender="team@startup.example", to=["me@example.com"])
    assert _decide(msg) == (False, "robot-sender")
    assert _decide(msg, correspondents={"team@startup.example"}) == (True, "correspondent")


def test_addresses_reads_every_form_a_header_takes():
    assert mi.addresses(["A <a@x.example>, b@y.example", "C <C@Z.example>"]) == ["a@x.example", "b@y.example",
                                                                                "c@z.example"]
    assert mi.address("no address here") == ""


def test_a_from_of_his_own_address_in_the_inbox_is_received_mail_not_his():
    """Mail "from yourself" is a common forgery: only the mailbox saying he sent it makes it his."""
    forged = Message(sender="Me <me@example.com>", to=["me@example.com"], headers={"list-unsubscribe": "<x>"})
    assert _decide(forged) == (False, "list-or-robot-header")
    plain = Message(sender="me@example.com", to=["me@example.com"])
    assert _decide(plain) == (False, "no-sign-it-matters")
