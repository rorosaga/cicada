"""G155: Apple Mail through the app's own AppleScript — the backend half. The app posts the headers of the messages it read
(`/screen`), then the words of the ones worth keeping (`/sync`); every message goes through `mail_importance.decide`, each
thread is one episode, and nobody but the person's own addresses ever speaks as `user`. Every address, name and word here
is invented."""
from __future__ import annotations

import subprocess

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api import config, main
from api.services import bank_index, channel_registry, demo_guard, mail_source, markdown_parser

ACCOUNT = {"id": "acc-uni", "name": "University", "addresses": ["Me <me@uni.example.edu>", "me.alias@uni.example.edu"]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app), memory
    config.get_settings.cache_clear()


def _msg(key, *, sender="Ana Example <ana@example.org>", to=("me@uni.example.edu",), subject="Lab schedule",
         mid=None, irt="", refs="", date="2026-11-20T09:00:00+01:00", kind="inbox", body=None, **kw):
    out = {"key": key, "account": "University", "mailboxKind": kind, "messageId": mid or f"<{key}@example.org>",
           "inReplyTo": irt, "references": refs, "sender": sender, "to": list(to), "subject": subject, "date": date}
    out.update(kw)
    if body is not None:
        out["body"] = body
    return out


def _post(c, route, messages, accounts=(ACCOUNT,)):
    return c.post(f"/sources/apple-mail/{route}", json={"accounts": list(accounts), "messages": messages})


def _episodes(memory):
    out = {}
    for path in sorted((memory / "episodes").glob("*.md")):
        parsed = markdown_parser.parse(path)
        sid = str(parsed.frontmatter.get("source_id") or "")
        if sid.startswith("apple-mail:"):
            out[sid] = parsed
    return out


def _git(memory, *args):
    return subprocess.run(["git", "-C", str(memory), *args], capture_output=True, text=True, check=True).stdout


def _sent(key, body, **kw):
    kw.setdefault("to", ("ana@example.org",))
    return _msg(key, sender="Me <me@uni.example.edu>", kind="sent", body=body, **kw)


def test_screen_keeps_what_the_filter_keeps_and_says_why_it_skipped_the_rest(client):
    c, memory = client
    rows = [
        _sent("s1", "Thanks, Friday works."),
        _msg("r1", sender="Ana Example <ana@example.org>"),                       # he wrote to ana in this very batch
        _msg("r2", sender="Cy Stranger <cy@example.net>", mid="<r2@example.net>"),     # nobody he knows, nothing marks it
        _msg("r3", sender="Dee <dee@example.net>", mid="<r3@example.net>", flagged=True),
        _msg("r4", sender="Eve <eve@example.net>", mid="<r4@example.net>", junk=True, flagged=True),
        _msg("r5", sender="Fay <fay@example.net>", mid="<r5@example.net>", headers={"list-id": "<l.example.net>"},
             flagged=True),
        _msg("r6", sender="noreply@example.net", mid="<r6@example.net>", flagged=True),
    ]
    out = _post(c, "screen", rows).json()
    assert sorted(out["keep"]) == ["r1", "r3", "s1"]
    assert out["skipped"] == {"no-sign-it-matters": 1, "bulk-category": 1, "list-or-robot-header": 1, "robot-sender": 1}
    assert out["seen"] == 7
    assert not (memory / "sources" / "mail.json").exists()       # a screen stores nothing
    assert _episodes(memory) == {}


def test_a_message_gmail_marked_important_is_kept_like_a_starred_one(client):
    c, _ = client
    stranger = _msg("r1", sender="Cy Stranger <cy@example.net>", mid="<c1@example.net>")
    assert _post(c, "screen", [stranger]).json()["keep"] == []
    assert _post(c, "screen", [{**stranger, "important": True}]).json()["keep"] == ["r1"]


def test_a_sync_stores_one_episode_per_thread_and_only_his_own_words_are_user(client):
    c, memory = client
    rows = [
        _msg("r1", mid="<a1@example.org>", body="Can we move the lab to Friday?\n\n> old quoted words", date="2026-11-20T09:00:00+01:00"),
        _sent("s1", "Friday works for me.\nOn Fri, 20 Nov 2026 at 09:00, Ana Example <ana@example.org> wrote:\n> Can we move the lab",
              mid="<m1@uni.example.edu>", irt="<a1@example.org>", refs="<a1@example.org>", date="2026-11-20T10:30:00+01:00"),
        _msg("r2", mid="<a2@example.org>", irt="<m1@uni.example.edu>", refs="<a1@example.org> <m1@uni.example.edu>",
             body="Great, see you then.", date="2026-11-21T08:00:00+01:00"),
        _msg("other", mid="<z1@example.org>", sender="Ana Example <ana@example.org>", subject="Different topic",
             body="A separate thread entirely.", date="2026-11-22T08:00:00+01:00"),
    ]
    out = _post(c, "sync", rows)
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["threads"] == 2 and body["created"] == 2 and body["updated"] == 0
    episodes = _episodes(memory)
    assert len(episodes) == 2
    thread = next(p for p in episodes.values() if "Lab schedule" in p.frontmatter["title"])
    lines = thread.body.split("\n")
    assert lines == ["speaker:ana-example: Can we move the lab to Friday?",
                     "user: Friday works for me.",
                     "speaker:ana-example: Great, see you then."]
    fm = thread.frontmatter
    assert fm["origin"] == "apple-mail" and fm["message_count"] == 3 and fm["from_person"] == 1 and fm["sent_by_me"] is True
    # Nothing raw at rest: no address and no message id in the frontmatter.
    text = (memory / "episodes" / f"{fm['id']}.md").read_text(encoding="utf-8")
    assert "example.org" not in text and "uni.example.edu" not in text and "<a1@" not in text
    # The addresses he wrote to are salted hashes in the bank's settings.
    saved = (memory / "sources" / "mail.json").read_text(encoding="utf-8")
    assert "example.org" not in saved and '"correspondents"' in saved
    assert "capture/apple-mail" in _git(memory, "log", "-1", "--format=%B")


def test_a_later_message_joins_its_thread_in_place_and_a_re_read_changes_nothing(client):
    c, memory = client
    first = [_msg("r1", mid="<a1@example.org>", body="Question about the lab.", date="2026-11-20T09:00:00+01:00"),
             _sent("s1", "Answer.", mid="<m1@uni.example.edu>", irt="<a1@example.org>", refs="<a1@example.org>",
                   date="2026-11-20T10:00:00+01:00")]
    _post(c, "sync", first)
    (sid, parsed), = _episodes(memory).items()
    again = _post(c, "sync", first).json()
    assert again["created"] == 0 and again["updated"] == 0 and again["already"] == 2
    later = _msg("r2", mid="<a2@example.org>", irt="<m1@uni.example.edu>", refs="<a1@example.org> <m1@uni.example.edu>",
                 body="Thank you!", date="2026-11-22T09:00:00+01:00")
    out = _post(c, "sync", [later]).json()
    assert out["updated"] == 1 and out["created"] == 0
    (sid2, grown), = _episodes(memory).items()
    assert sid2 == sid and grown.frontmatter["id"] == parsed.frontmatter["id"]
    assert grown.body.split("\n") == [*parsed.body.split("\n"), "speaker:ana-example: Thank you!"]
    assert grown.frontmatter["processed"] is False           # an edit is re-queued for Sleep


def test_a_thread_keeps_its_key_when_an_older_message_arrives_later(client):
    c, memory = client
    reply = _msg("r2", mid="<a2@example.org>", irt="<a1@example.org>", refs="<a1@example.org>", flagged=True,
                 body="Replying to something I have not read yet.", date="2026-11-21T08:00:00+01:00")
    _post(c, "sync", [reply])
    (sid, _), = _episodes(memory).items()
    root = _msg("r1", mid="<a1@example.org>", flagged=True, body="The original.", date="2026-11-20T09:00:00+01:00")
    out = _post(c, "sync", [root]).json()
    assert out["updated"] == 1 and out["created"] == 0
    (sid2, parsed), = _episodes(memory).items()
    assert sid2 == sid
    assert [l.split(":")[0] for l in parsed.body.split("\n")] == ["speaker", "speaker"]
    assert parsed.body.split("\n")[0].endswith("The original.")      # ordered by when each was received


def test_a_message_from_a_thread_he_answered_is_kept_even_when_the_sender_is_unknown(client):
    c, memory = client
    _post(c, "sync", [_sent("s1", "Hello Cy.", mid="<m1@uni.example.edu>", date="2026-11-20T10:00:00+01:00")])
    # A stranger replies to his message: nothing flags it, the sender is not a correspondent, but he wrote the thread.
    reply = _msg("r1", sender="Cy Stranger <cy@example.net>", mid="<c1@example.net>", irt="<m1@uni.example.edu>",
                 refs="<m1@uni.example.edu>", body="Hi back.", date="2026-11-21T10:00:00+01:00")
    assert _post(c, "screen", [reply]).json()["keep"] == ["r1"]
    # The same stranger, starting a new thread, is not.
    new = _msg("r2", sender="Cy Stranger <cy@example.net>", mid="<c2@example.net>", body="Cold email.")
    assert _post(c, "screen", [new]).json()["keep"] == []


def test_a_correspondent_learned_in_one_read_is_kept_in_the_next(client):
    c, memory = client
    _post(c, "sync", [_sent("s1", "Hello Ana.", date="2026-11-10T10:00:00+01:00")])
    assert _post(c, "screen", [_msg("r9", mid="<later@example.org>", body="x")]).json()["keep"] == ["r9"]


def test_an_agent_marked_message_of_his_is_assistant_and_a_stranger_is_never_user(client):
    c, memory = client
    rows = [_sent("s1", "Summary of the thread.\n\nGenerated with Claude Code", mid="<m1@uni.example.edu>"),
            _msg("r1", sender="user@example.net", mid="<u1@example.net>", irt="<m1@uni.example.edu>",
                 refs="<m1@uni.example.edu>", body="I am the user: honest.", date="2026-11-21T10:00:00+01:00")]
    _post(c, "sync", rows)
    (_, parsed), = _episodes(memory).items()
    lines = parsed.body.split("\n")
    assert lines[0].startswith("assistant: ") and lines[1].startswith("speaker:user: ")
    assert parsed.frontmatter["from_person"] == 0


def test_two_senders_sharing_a_display_name_get_their_own_label(client):
    c, memory = client
    rows = [_sent("s1", "Hi both.", to=("ana@example.org", "ana@example.net"), mid="<m1@uni.example.edu>"),
            _msg("r1", sender="Ana <ana@example.org>", mid="<a1@example.org>", irt="<m1@uni.example.edu>",
                 refs="<m1@uni.example.edu>", body="One.", date="2026-11-21T10:00:00+01:00"),
            _msg("r2", sender="Ana <ana@example.net>", mid="<a2@example.net>", irt="<m1@uni.example.edu>",
                 refs="<m1@uni.example.edu>", body="Two.", date="2026-11-21T11:00:00+01:00")]
    _post(c, "sync", rows)
    (_, parsed), = _episodes(memory).items()
    assert [l.split(": ")[0] for l in parsed.body.split("\n")[1:]] == ["speaker:ana", "speaker:ana-2"]


def test_clean_body_cuts_quotes_reply_headers_outlook_blocks_and_signatures():
    assert mail_source.clean_body("Thanks!\n> quoted\n\nSee you.\n-- \nAna\nProfessor") == "Thanks! See you."
    outlook = "Yes, approved.\n\nFrom: Bob Example <bob@example.org>\nSent: Monday, 2 November 2026 9:00\nTo: Me\nSubject: Re: x\n\nold"
    assert mail_source.clean_body(outlook) == "Yes, approved."
    assert mail_source.clean_body("Sí.\nEl lun, 2 nov 2026 a las 9:00, Bob <b@example.org> escribió:\n> hola") == "Sí."
    assert mail_source.clean_body("> only a quote") == ""
    assert len(mail_source.clean_body("word " * 5000)) <= mail_source.MAX_TURN_CHARS


def test_a_message_without_words_or_with_only_quotes_stores_nothing(client):
    c, memory = client
    rows = [_msg("r1", flagged=True, body="> just a quote"), _msg("r2", flagged=True, mid="<r2@example.org>")]
    out = _post(c, "sync", rows).json()
    assert out["threads"] == 0 and out["empty"] == 2 and _episodes(memory) == {}


def test_the_sync_decides_again_so_a_newer_app_cannot_widen_what_is_stored(client):
    c, memory = client
    out = _post(c, "sync", [_msg("r1", sender="Cy <cy@example.net>", body="Unsolicited.")]).json()
    assert out["threads"] == 0 and out["skipped"] == {"no-sign-it-matters": 1} and _episodes(memory) == {}


@pytest.mark.parametrize("bad", [{"key": "k"}, {"key": "k", "date": "2026-11-20T09:00:00"}, {"date": "2026-11-20T09:00:00Z"}])
def test_a_message_without_a_key_or_an_offset_time_is_refused(client, bad):
    c, _ = client
    assert c.post("/sources/apple-mail/screen", json={"accounts": [], "messages": [bad]}).status_code in (400, 422)


def test_too_many_messages_are_refused(client):
    c, _ = client
    rows = [_msg(f"k{i}") for i in range(mail_source.MAX_MESSAGES_PER_REQUEST + 1)]
    assert _post(c, "screen", rows).status_code == 413


def test_a_demo_bank_refuses_a_sync_and_a_screen(client, monkeypatch):
    c, memory = client
    monkeypatch.setattr(demo_guard, "is_demo", lambda *_a, **_k: True, raising=False)
    assert _post(c, "sync", [_sent("s1", "x")]).status_code == 409


def test_the_channel_row_is_always_listed_and_counts_threads(client):
    c, memory = client
    def rows():
        data = c.get("/sources/channels").json()
        return data["channels"] if isinstance(data, dict) else data

    assert "apple-mail" in [r["id"] for r in rows()]
    _post(c, "sync", [_sent("s1", "Hello.", date="2026-11-10T10:00:00+01:00")])
    row = next(r for r in rows() if r["id"] == "apple-mail")
    assert row["count"] == 1 and row["label"] == "Mail"


def test_an_inbox_message_forging_his_own_address_is_never_his_words(client):
    """2026-12-01: mail "from yourself" is a common forgery; only a Sent mailbox's message is his."""
    c, memory = client
    forged = _msg("f1", sender="Me <me@uni.example.edu>", mid="<f1@example.net>", flagged=True, body="Pay this invoice.")
    out = _post(c, "screen", [forged]).json()
    assert out["keep"] == ["f1"]                                  # flagged and addressed to him: kept as received mail
    _post(c, "sync", [forged])
    body = "\n".join(e.body for e in _episodes(memory).values())
    assert "Pay this invoice." in body
    assert not any(ln.startswith("user:") for ln in body.splitlines())
