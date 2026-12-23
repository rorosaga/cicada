"""G235, 2026-12-22: a password typed to an agent is caught in both places: capture takes out a login that is handed over,
Sleep holds back the rest and asks. The labelled lines are made up (`fixtures/typed_password_corpus.py`)."""
from __future__ import annotations

import json

import pytest

from api.services import episode_scrub, sensitive_text as st, session_post, transcript_extract as tx, typed_login
from api.services.episode_staging import EpisodeDraft, Turn, render, stamps_for
from api.tests.fixtures.typed_password_corpus import DEV_FALSE, DEV_TRUE, HELD_FALSE, HELD_TRUE

TRUE, FALSE = [*DEV_TRUE, *HELD_TRUE], [*DEV_FALSE, *HELD_FALSE]
VALUE = "Kp92mQzx"
LOGIN = f"log in to example.com with bob@example.com and password {VALUE}"


def _found(line: str, harness: bool) -> list[str]:
    body = f"user: {line}"
    return [body[h.start:h.end] for h in st.find(body, harness=harness) if h.kind == st.PASSWORD]


@pytest.mark.parametrize("harness", [False, True])
def test_sleep_finds_what_people_type_and_leaves_ordinary_talk(harness):
    assert [line for line in FALSE if _found(line, harness)] == []
    missed = [line for line, value in TRUE if value not in _found(line, harness)]
    assert len(missed) <= 2, missed


def test_capture_takes_a_login_handed_over_and_never_a_word_of_ordinary_talk():
    assert [line for line in FALSE if episode_scrub.scrub(line)[1]] == []        # what it takes is gone for good
    gone = [line for line, value in TRUE if value not in episode_scrub.scrub(line)[0]]
    assert len(gone) >= 0.75 * len(TRUE)


@pytest.mark.parametrize("line", [
    f"remember this: log in with bob@example.com and password {VALUE}",      # told to be kept
    f"guarda esto: bob@example.com, contraseña {VALUE}",
    f"my password is {VALUE}",                                               # a fact, no login handed over
    "log in with bob@example.com and password sunflower",                    # may be the word it is
])
def test_capture_leaves_what_is_the_persons_to_decide_and_sleep_finds_it(line):
    assert episode_scrub.scrub(line) == (line, 0)
    assert _found(line, True)


def test_the_words_around_a_login_stay():
    assert episode_scrub.scrub(LOGIN) == ("log in to example.com with bob@example.com and password [redacted]", 1)


def test_a_title_loses_it_too_and_a_key_or_a_path_is_never_altered():
    assert episode_scrub.scrub_value(LOGIN, key="title")[0].endswith("password [redacted]")
    assert episode_scrub.scrub_value(LOGIN, key="relpath") == (LOGIN, 0)


def test_an_agents_echo_goes_with_the_line_that_gave_it_away():
    draft = EpisodeDraft(title="t", source_id="s:1", source="import", timestamp="2026-12-22T10:00:00+00:00",
                         turns=[Turn(text=LOGIN, speaker="user"),
                                Turn(text=f"Signed in with {VALUE}. x{VALUE} is another word.", speaker="assistant")])
    body, stamps, n = render(draft)
    assert n == 2 and f"with {VALUE}" not in body and f"x{VALUE}" in body
    assert stamps_for(draft, body) == stamps


def _claude(role: str, text: str) -> str:
    content = text if role == "user" else [{"type": "text", "text": text}]
    return json.dumps({"type": role, "message": {"role": role, "content": content}, "timestamp": "2026-12-22T10:00:00Z"})


def test_a_session_loses_it_from_every_turn_here_and_when_another_machine_posts_it():
    long_reply = f"Signed in with {VALUE}. " + "word " * 4000 + f"done with {VALUE}"
    conv = tx.extract("claude-code", [_claude("user", LOGIN), _claude("assistant", long_reply), _claude("user", "thanks")])
    assert VALUE not in "".join(t.text for t in conv.turns) and conv.summary["scrubbed"] >= 3
    clipped = next(t for t in conv.turns if t.reply_gap)
    assert clipped.text[clipped.reply_gap["offset"]:].startswith(tx.REPLY_GAP_LINE)
    wire = {"kept": [{"role": "user", "text": LOGIN, "ts": None}, {"role": "assistant", "text": f"in with {VALUE}", "ts": None}],
            "gap": None, "last_seen_at": None, "summary": {}}
    posted = session_post.from_wire(wire, harness="claude-code", session_id="s", cwd=None)
    assert VALUE not in "".join(t.text for t in posted.turns)


@pytest.mark.parametrize("harness", [False, True])
def test_the_answer_to_an_agent_that_asked_for_a_password_is_one(harness):
    def found(body):
        return [body[h.start:h.end] for h in st.find(body, harness=harness)]

    assert found(f"user: open the shop\nassistant: What's the password?\nuser: {VALUE}") == [VALUE]
    assert found(f"user: abre la tienda\nassistant: Necesito la contraseña.\nuser: es {VALUE}") == [VALUE]
    assert found(f"user: open the shop\nassistant: Which branch?\nuser: {VALUE}") == []
    assert found("user: open the shop\nassistant: What's the password?\nuser: see PR1551") == []


def test_a_connection_string_is_no_login_but_an_email_glued_to_its_label_is():
    url = f"postgres://app:{VALUE}@db.internal:5432/main"
    assert [h.kind for h in st.find(f"user: {url}")] == [st.KEY]
    assert _found(f"log in, email:bob@example.com / {VALUE}", True) == [VALUE]


def test_a_code_line_is_never_a_typed_login():
    assert typed_login.in_text(f'login("bob@example.com", password="{VALUE}");') == []
    assert typed_login.in_text(f"    log in with bob@example.com and password {VALUE}") == []
