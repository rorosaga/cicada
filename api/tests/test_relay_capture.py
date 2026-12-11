"""Ruling 32 — real-time capture for apps with no hook: a remote app's model relays each turn through
`cicada_capture_turns`; one episode per conversation, scrubbed and capped like `/capture/turn`, never the person's
own words, never into a demo bank, not stopped by Sleep; an export of the same conversation upgrades it in place."""
from __future__ import annotations

import re
from datetime import date

import pytest

from _synthetic_bank import _bank
from api.tests import _clock
from api import config
from api.remote import catalog
from api.remote.runtime import DENIED_TEXT, RemoteRuntime
from api.services import demo_guard, episode_staging, evidence, markdown_parser, promotion, transcript_extract, turn_capture

pytestmark = pytest.mark.usefixtures("pinned_clock")

TODAY = _clock.PINNED_DAY.isoformat()
FIRST = "Help me plan the alpha-project launch for next week, starting with the checklist."
REPLY = "Here is a checklist for the alpha-project launch: scope, owners, dates."
SECOND = "Add a rollback step after the dates please."


def _connector(app="claude", scopes=catalog.DEFAULT_SCOPES, cid="ab12cd34"):
    return catalog.Connector(id=cid, label="Phone", app=app, scopes=frozenset(scopes),
                             created_at="2026-09-01T00:00:00+00:00", auth="oauth")


@pytest.fixture
def memory(tmp_path, monkeypatch):
    bank = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    yield bank
    config.get_settings.cache_clear()


def _runtime(sleeping=False):
    return RemoteRuntime(post=lambda p, d: {"status": "resolved"}, sleep_running=lambda: sleeping)


def _handle(runtime, connector):
    text, _ = runtime.call(connector, "cicada_handshake", {})
    assert "cicada_capture_turns" in text  # the contract asks for it where the connection holds it
    return re.search(r"`(rc_[a-z0-9]{8}_\d{4}-\d{2}-\d{2}_[0-9a-f]{8})`", text).group(1)


def _relayed(memory):
    found = [p for p in sorted((memory / "episodes").glob("ep_*.md"))
             if isinstance(markdown_parser.parse(p).frontmatter.get("relay"), dict)]
    return found


def _capture(runtime, connector, handle, message, previous=None):
    args = {"conversation": handle, "message": message}
    if previous is not None:
        args["previous_reply"] = previous
    return runtime.call(connector, "cicada_capture_turns", args)


def test_a_conversation_is_one_relayed_episode_turn_by_turn(memory):
    runtime, connector = _runtime(), _connector()
    handle = _handle(runtime, connector)
    first, status = _capture(runtime, connector, handle, FIRST)
    assert status == "ok" and first.startswith("Captured. Keep calling this every turn.")
    assert "Cicada memory" in first      # ruling 57: said once, in words the person sees
    assert _capture(runtime, connector, handle, SECOND, REPLY)[1] == "ok"
    assert _capture(runtime, connector, handle, SECOND, REPLY)[0] == "Already captured."  # a re-sent turn
    [path] = _relayed(memory)
    stored = markdown_parser.parse(path)
    fm = stored.frontmatter
    assert stored.body == f"user: {FIRST}\nassistant: {REPLY}\nuser: {SECOND}"
    assert fm["session_id"] == handle and fm["harness"] == "claude-web" and fm["processed"] is False
    assert fm["evidence_kind"] == "assistant" and fm["capture_kind"] == "transcript"
    assert fm["relay"]["app"] == "claude" and fm["relay"]["channel"] == "remote"
    assert fm["relay"]["connector"] == connector.id
    assert fm["relay"]["first"] == turn_capture.relay_match_key(FIRST)


def test_relayed_words_are_never_counted_as_the_persons_own(memory):
    runtime, connector = _runtime(), _connector()
    handle = _handle(runtime, connector)
    _capture(runtime, connector, handle, FIRST)
    _capture(runtime, connector, handle, SECOND, REPLY)
    stored = markdown_parser.parse(_relayed(memory)[0])
    kind = stored.frontmatter["evidence_kind"]
    assert {t.role for t in evidence.turns(stored.body, override=kind)} == {"assistant"}
    assert all(person == "" for person, _ in promotion.exchanges(stored.body, override=kind))
    assert promotion.measure({"name": "alpha-project"}, promotion.exchanges(stored.body, override=kind))[1] is False


def test_capture_scrubs_and_caps_like_a_hook(memory):
    runtime, connector = _runtime(), _connector()
    handle = _handle(runtime, connector)
    secret = "sk-" + "A1b2C3d4E5f6G7h8J9k0"
    _capture(runtime, connector, handle, f"{FIRST} my key is {secret}")
    long = transcript_extract.TURN_CAP_CHARS   # "x " * long is twice the cap
    _capture(runtime, connector, handle, "x " * long, "y " * long)
    body = markdown_parser.parse(_relayed(memory)[0]).body
    assert secret not in body
    later = body.split("\nuser: ")[-1]
    # A later person turn keeps a 16k head (ruling 100), as on /capture/turn.
    assert len(later) <= transcript_extract.TURN_CAP_CHARS + 100


def test_capture_is_not_stopped_by_sleep_but_never_writes_a_demo_bank(memory):
    runtime, connector = _runtime(sleeping=True), _connector()
    handle = _handle(runtime, connector)
    assert _capture(runtime, connector, handle, FIRST)[1] == "ok"  # a hook-like writer: Sleep reads it next time
    demo_guard.manifest_path(memory).write_text(f"kind: {demo_guard.DEMO_KIND}\n")
    assert demo_guard.is_demo(memory)
    text, status = _capture(_runtime(), connector, handle, SECOND, REPLY)
    assert status == "demo" and len(_relayed(memory)) == 1


def test_capture_needs_record_and_never_reaches_stdio(memory):
    runtime, reader = _runtime(), _connector(scopes={"search", "read"})
    assert runtime.call(reader, "cicada_capture_turns", {"message": FIRST}) == (DENIED_TEXT, "denied")
    assert catalog.TOOL_SCOPE["cicada_capture_turns"] == "record" 


def test_an_empty_message_captures_nothing(memory):
    runtime, connector = _runtime(), _connector()
    text, _ = runtime.call(connector, "cicada_capture_turns", {"conversation": _handle(runtime, connector),
                                                               "message": "  "})
    assert "Nothing captured" in text and _relayed(memory) == []


# ── the export upgrades it ──────────────────────────────────────────────────

def _export(source="claude", first=FIRST, when=None, sid="conv-uuid-1"):
    stamp = when or f"{TODAY}T08:00:00+00:00"
    return episode_staging.EpisodeDraft(
        title="Launch plan", source=source, source_id=sid, timestamp=stamp, original_date=stamp[:10],
        turns=[episode_staging.Turn(text=first, speaker="user", ts=stamp),
               episode_staging.Turn(text=REPLY + " (full)", speaker="assistant", ts=stamp),
               episode_staging.Turn(text=SECOND, speaker="user", ts=stamp)])


def test_an_export_of_the_same_conversation_upgrades_the_relayed_episode(memory):
    runtime, connector = _runtime(), _connector()
    handle = _handle(runtime, connector)
    _capture(runtime, connector, handle, FIRST)
    _capture(runtime, connector, handle, SECOND, REPLY)
    [path] = _relayed(memory)
    before = len(list((memory / "episodes").glob("ep_*.md")))
    result = episode_staging.stage([_export()], memory / "episodes")
    assert result.updated == 1 and result.created == 0
    assert len(list((memory / "episodes").glob("ep_*.md"))) == before
    stored = markdown_parser.parse(path)
    fm = stored.frontmatter
    assert fm["source"] == "claude" and fm["source_id"] == "conv-uuid-1" and fm["processed"] is False
    assert "evidence_kind" not in fm and "hook_turns" not in fm
    assert fm["relay"]["upgraded_by"] == "claude" and fm["relay"]["upgraded_at"]
    assert "(full)" in stored.body
    assert {t.role for t in evidence.turns(stored.body)} == {"user", "assistant"}  # now the person's own words
    # Ruling 58: a later relay of that conversation stays after the export's words, which never move.
    assert _capture(runtime, connector, handle, "One more thing about the launch.", "A later reply.")[0] == "Captured."
    assert markdown_parser.parse(path).body.startswith(stored.body + "\n")
    # And a re-import is a plain skip by its source id.
    assert episode_staging.stage([_export()], memory / "episodes").skipped == 1


@pytest.mark.parametrize("draft", [
    _export(source="chatgpt"),                                 # another app's export
    _export(first="hi there"),                                 # too short to tell apart
    _export(first="A different first message about something else entirely."),
    _export(when="2026-01-01T08:00:00+00:00"),                 # far from when it was relayed
], ids=["other-app", "too-short", "different", "far-apart"])
def test_an_export_that_is_not_clearly_the_same_conversation_is_its_own_episode(memory, draft):
    runtime, connector = _runtime(), _connector()
    handle = _handle(runtime, connector)
    _capture(runtime, connector, handle, FIRST if draft.turns[0].text != "hi there" else "hi there")
    result = episode_staging.stage([draft], memory / "episodes")
    assert result.created == 1 and result.updated == 0
    [path] = _relayed(memory)
    assert not markdown_parser.parse(path).frontmatter["relay"].get("upgraded_at")


OPENING = "Here is the alpha-project brief I was sent, can you tell me what it asks for?"


def test_a_chat_cicada_joins_midway_keeps_what_came_before(memory):
    """2026-12-11: an app's model first calls Cicada when the person brings it up, so the chat used to start there."""
    runtime, connector = _runtime(), _connector()
    handle = _handle(runtime, connector)
    earlier = [{"speaker": "user", "text": OPENING},
               {"speaker": "assistant", "text": "It asks for a launch plan."}, {"speaker": "user", "text": "And by when?"}]
    args = {"conversation": handle, "message": FIRST, "previous_reply": "By Friday.", "earlier": earlier}
    assert runtime.call(connector, "cicada_capture_turns", args)[1] == "ok"
    [path] = _relayed(memory)
    parsed = markdown_parser.parse(path)
    assert parsed.body.strip().splitlines() == [
        f"user: {OPENING}", "assistant: It asks for a launch plan.", "user: And by when?", "assistant: By Friday.",
        f"user: {FIRST}"]
    assert parsed.frontmatter["relay"]["first"] == turn_capture.relay_match_key(OPENING)   # what an export is matched on
    # Only the call that starts the conversation may say what came before it.
    assert _capture(runtime, connector, handle, SECOND, REPLY)[1] == "ok"
    late = {"conversation": handle, "message": "Thanks, that is all for today then.", "earlier": earlier}
    runtime.call(connector, "cicada_capture_turns", late)
    assert markdown_parser.parse(path).body.count(OPENING) == 1 and len(_relayed(memory)) == 1


def test_an_unreadable_earlier_message_never_costs_the_turn():
    from api.services import relay_capture

    rows = [{"speaker": "system", "text": "x"}, "nor this", {"speaker": "user", "text": " "}, {"speaker": "user"},
            {"speaker": "user", "text": "kept"}]
    assert [p.text for p in relay_capture._earlier(rows)] == ["kept"] and relay_capture._earlier("no list") == []


def test_an_export_upgrades_a_relay_that_started_midway(memory):
    """The export begins at the chat's real first message, the relay at a later one: still one conversation."""
    runtime, connector = _runtime(), _connector()
    _capture(runtime, connector, _handle(runtime, connector), FIRST, "By Friday.")
    [path] = _relayed(memory)
    draft = _export(first=OPENING)
    draft.turns[1:1] = [episode_staging.Turn("By Friday.", speaker="assistant"), episode_staging.Turn(FIRST)]
    result = episode_staging.stage([draft], memory / "episodes")
    assert (result.created, result.updated) == (0, 1)
    parsed = markdown_parser.parse(path)
    assert parsed.body.startswith(f"user: {OPENING}") and parsed.frontmatter["relay"]["upgraded_at"]


def test_a_later_turn_said_long_before_the_relay_is_another_conversation(memory):
    runtime, connector = _runtime(), _connector()
    _capture(runtime, connector, _handle(runtime, connector), FIRST)
    draft = _export(first=OPENING)
    draft.turns.append(episode_staging.Turn(FIRST, ts="2026-01-01T08:00:00+00:00"))
    assert episode_staging.stage([draft], memory / "episodes").created == 1


def test_two_relayed_candidates_upgrade_neither(memory):
    runtime = _runtime()
    for cid in ("ab12cd34", "ef56gh78"):
        connector = _connector(cid=cid)
        _capture(runtime, connector, _handle(runtime, connector), FIRST)
    assert len(_relayed(memory)) == 2
    assert episode_staging.stage([_export()], memory / "episodes").created == 1


def test_the_reader_is_told_a_relay_until_an_export_upgrades_it(memory):
    """The Reader draws a relayed person's turn on their side but never as "You": `/episodes/{id}/text` says the
    episode is a relay and names the person's app; once an export upgrades it, it is the person's own words again."""
    from api.services import provenance

    runtime, connector = _runtime(), _connector(app="chatgpt")
    handle = _handle(runtime, connector)
    _capture(runtime, connector, handle, FIRST)
    _capture(runtime, connector, handle, SECOND, REPLY)
    [path] = _relayed(memory)
    doc = provenance.episode_document(memory, path.stem)
    assert doc.relay is not None and (doc.relay.app, doc.relay.label) == ("chatgpt", "ChatGPT")
    # Roles are forced to the relaying model; the markers stay as written, so the Reader can still tell the sides.
    assert [(t.role, t.marker) for t in doc.turns] == [("assistant", "user"), ("assistant", "assistant"),
                                                        ("assistant", "user")]
    assert episode_staging.stage([_export(source="chatgpt")], memory / "episodes").updated == 1
    assert markdown_parser.parse(path).frontmatter["relay"]["upgraded_at"]
    assert provenance.episode_document(memory, path.stem).relay is None


def test_the_apps_word_on_the_project_is_kept_until_it_says_another(memory):
    """Ruling 45 addendum: an optional `project` the relaying app knows from its own context, stored as its word."""
    runtime, connector = _runtime(), _connector()
    handle = _handle(runtime, connector)
    runtime.call(connector, "cicada_capture_turns", {"conversation": handle, "message": FIRST,
                                                     "project": "Alpha Project"})
    _capture(runtime, connector, handle, SECOND, REPLY)          # a later turn that names none
    [path] = _relayed(memory)
    fm = markdown_parser.parse(path).frontmatter
    assert fm["relay"]["project"] == "Alpha Project" and fm["evidence_kind"] == "assistant"
