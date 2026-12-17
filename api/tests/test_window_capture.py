"""Ruling 96 (owner 2026-12-03, G255): the Claude app's chat read from its window by the Mac app. The backend's half:
the person's switch, the window episode (the person's bubble is their own words, a reply the assistant's), one episode
per conversation with nothing repeated, a regenerated reply replacing its predecessor, the local relay stepping aside,
and an export the person imports later upgrading the episode in place. Every conversation here is synthetic."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.tests import _clock
from api import config
from api.services import (
    authorship, entity_extractor, episode_staging, evidence, markdown_parser, relay_capture, turn_capture,
    window_capture,
)

pytestmark = pytest.mark.usefixtures("pinned_clock")

TODAY = _clock.PINNED_DAY.isoformat()
SID = "session_0123456789abcdefABCDEF01"
FIRST = "Help me plan the alpha-project launch for next week, starting with the checklist."
REPLY = "Here is a checklist for the alpha-project launch: scope, owners, dates."
REPLY_AGAIN = "A shorter checklist for the alpha-project launch: scope and dates."
SECOND = "Add a rollback step after the dates please."
REPLY2 = "Added a rollback step after the dates."
THIRD = "Bob Example will own the rollback, and it ships on Friday."
REPLY3 = "Noted: Bob Example owns the rollback."


@pytest.fixture
def memory(tmp_path, monkeypatch):
    bank = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CICADA_CAPTURE", raising=False)
    config.get_settings.cache_clear()
    yield bank
    config.get_settings.cache_clear()


@pytest.fixture
def on(memory):
    window_capture.set_enabled("claude", True)
    return memory


def _post(memory, turns, turn_id, *, sid=SID, device=None, harness="claude-desktop"):
    return turn_capture.capture_turns(memory, harness=harness, session_id=sid,
                                      turns=[turn_capture.Posted(s, t) for s, t in turns], turn_id=turn_id,
                                      bank=memory.name, device=device)


def _window_episodes(memory):
    return [p for p in sorted((memory / "episodes").glob("ep_*.md"))
            if markdown_parser.parse(p).frontmatter.get("capture") == "window"]


# ── the switch ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_switch_is_off_until_the_person_turns_it_on_and_off_refuses_every_window_turn(memory):
    assert window_capture.enabled("claude") is False
    result = _post(memory, [("user", FIRST)], "w1")
    assert result.status == "refused" and result.reason == "window_off"
    assert _window_episodes(memory) == []
    window_capture.set_enabled("claude", True)
    assert _post(memory, [("user", FIRST)], "w1").status == "created"
    window_capture.set_enabled("claude", False)
    assert _post(memory, [("user", SECOND)], "w2").status == "refused"


def test_only_the_allowlisted_app_has_a_switch_and_a_damaged_file_is_off(memory, tmp_path):
    with pytest.raises(ValueError):
        window_capture.set_enabled("some-other-app", True)
    assert window_capture.enabled("some-other-app") is False
    (tmp_path / "home").mkdir(exist_ok=True)
    (tmp_path / "home" / window_capture.SWITCH_FILE).write_text("{not json", encoding="utf-8")
    assert window_capture.enabled("claude") is False
    assert window_capture.state() == {app: {"on": False, "at": None} for app in ("claude", "claude-web", "chatgpt-web", "gemini-web")}


def test_another_computers_window_turn_is_that_computers_to_allow(memory):
    """The switch file is this Mac's; a device token's post was allowed by that device's own app."""
    assert _post(memory, [("user", FIRST)], "w1", device="dev_abc").status == "created"


def test_the_route_sets_and_reads_the_switch_and_refuses_an_unknown_app_or_a_device(memory, monkeypatch):
    from api import main

    client = TestClient(main.app)
    assert client.get("/sources/chat-window").json() == {
        "apps": {app: {"on": False, "at": None} for app in ("claude", "claude-web", "chatgpt-web", "gemini-web")}}
    got = client.put("/sources/chat-window", json={"app": "claude", "on": True})
    assert got.status_code == 200 and got.json()["on"] is True
    assert window_capture.enabled("claude") is True
    assert client.put("/sources/chat-window", json={"app": "notes", "on": True}).status_code == 422
    monkeypatch.setattr("api.routers.local_sources.request_device", lambda _r: SimpleNamespace(id="d", kind="full"))
    assert client.put("/sources/chat-window", json={"app": "claude", "on": False}).status_code == 403
    assert window_capture.enabled("claude") is True


# ── the episode ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_one_episode_per_conversation_the_bubble_the_persons_own_and_the_reply_the_assistants(on):
    assert _post(on, [("user", FIRST)], "w1").status == "created"
    assert _post(on, [("user", FIRST), ("assistant", REPLY)], "w1").status == "updated"
    assert _post(on, [("user", SECOND)], "w2").status == "updated"
    assert _post(on, [("user", SECOND), ("assistant", REPLY2)], "w2").status == "updated"
    [path] = _window_episodes(on)
    stored = markdown_parser.parse(path)
    fm, body = stored.frontmatter, stored.body
    assert fm["harness"] == "claude-desktop" and fm["session_id"] == SID
    assert fm["capture"] == "window" and fm["window"]["app"] == "claude"
    assert fm["window"]["first"] == turn_capture.relay_match_key(FIRST)
    assert "evidence_kind" not in fm and "relay" not in fm          # heard, not relayed
    assert authorship.of(fm) is None
    assert evidence.verify(None, path.stem, FIRST, text=body).kind == "user"
    assert evidence.verify(None, path.stem, REPLY2, text=body).kind == "assistant"
    assert entity_extractor.assistant_observer(fm) == "external:claude-desktop"
    assert [t.marker for t in evidence.turns(body) if t.marker] == ["user", "assistant", "user", "assistant"]


def test_a_reread_window_adds_nothing(on):
    """A re-render, a scroll or a reopen posts what the episode already holds: unchanged, never a second copy."""
    _post(on, [("user", FIRST), ("assistant", REPLY)], "w1")
    [path] = _window_episodes(on)
    before = path.read_bytes()
    for _ in range(3):
        assert _post(on, [("user", FIRST), ("assistant", REPLY)], "w1").status == "unchanged"
    assert path.read_bytes() == before


def test_a_regenerated_reply_replaces_the_one_it_regenerates(on):
    _post(on, [("user", FIRST), ("assistant", REPLY)], "w1")
    _post(on, [("user", SECOND), ("assistant", REPLY2)], "w2")
    assert _post(on, [("user", FIRST), ("assistant", REPLY_AGAIN)], "w1").status == "updated"
    [path] = _window_episodes(on)
    body = markdown_parser.parse(path).body
    assert REPLY not in body and REPLY_AGAIN in body
    assert body.index(REPLY_AGAIN) < body.index(SECOND)             # still after its own prompt


def test_an_edited_prompt_is_a_new_turn_after_what_is_held(on):
    """The window shows only the branch on screen: an edited prompt arrives under its own id and is kept after the
    turns the episode already holds; the original stays, as said."""
    _post(on, [("user", FIRST), ("assistant", REPLY)], "w1")
    edited = FIRST.replace("next week", "the week after")
    _post(on, [("user", edited), ("assistant", REPLY_AGAIN)], "w1e")
    body = markdown_parser.parse(_window_episodes(on)[0]).body
    assert body.index(FIRST) < body.index(edited)


def test_code_in_a_reply_is_cleaned_like_a_transcript(on):
    reply = "Run this:\n```python\nprint('hello from the synthetic fixture')\n```\nThen restart."
    _post(on, [("user", FIRST), ("assistant", reply)], "w1")
    body = markdown_parser.parse(_window_episodes(on)[0]).body
    assert "print('hello" not in body and "Run this:" in body and "Then restart." in body


# ── the relay steps aside ──────────────────────────────────────────────────────────────────────────────────────────

def test_the_local_relay_is_not_offered_while_the_window_is_read(memory, monkeypatch):
    for name in ("CLAUDE_CODE_SESSION_ID", "CICADA_SESSION_ID", "CICADA_SESSION_HARNESS"):
        monkeypatch.delenv(name, raising=False)
    assert relay_capture.local_relay_allowed("claude-ai", "unknown") is True
    window_capture.set_enabled("claude", True)
    assert relay_capture.local_relay_allowed("claude-ai", "unknown") is False
    # Another machine's door is not this Mac's window.
    assert relay_capture.local_relay_allowed("claude-ai", "unknown", env={}) is True


# ── the export upgrade ─────────────────────────────────────────────────────────────────────────────────────────────

def _export(*turns, sid="conv-uuid-1", source="claude"):
    stamp = f"{TODAY}T08:00:00+00:00"
    return episode_staging.EpisodeDraft(
        title="Launch plan", source=source, source_id=sid, timestamp=stamp, original_date=stamp[:10],
        turns=[episode_staging.Turn(text=text, speaker=speaker, ts=stamp) for speaker, text in turns])


def test_an_export_upgrades_the_window_episode_in_place_and_keeps_what_it_lacks(on):
    """The window saw the conversation from its second prompt on (history before it is the export's); the export was
    taken before the third prompt. One episode: the export's words, then the window's later turns, still the person's."""
    _post(on, [("user", SECOND), ("assistant", REPLY2)], "w2")
    _post(on, [("user", THIRD), ("assistant", REPLY3)], "w3")
    [path] = _window_episodes(on)
    result = episode_staging.stage([_export(("user", FIRST), ("assistant", REPLY), ("user", SECOND),
                                            ("assistant", REPLY2))], on / "episodes")
    assert result.updated == 1 and result.created == 0
    assert _window_episodes(on) == [path]
    stored = markdown_parser.parse(path)
    fm, body = stored.frontmatter, stored.body
    assert body.index(FIRST) < body.index(SECOND) < body.index(THIRD) < body.index(REPLY3)
    assert body.count(SECOND) == 1
    assert fm["window"]["upgraded_by"] == "claude" and fm["window"]["tail_at"] == body.index("user: " + THIRD)
    assert "hook_turns" not in fm and fm["processed"] is False
    assert evidence.verify(None, path.stem, THIRD, text=body).kind == "user"     # the tail is still theirs

    # A later window turn joins the same episode after the tail, the person's own; a re-read adds nothing.
    later = "Also add a note for the support team please."
    assert _post(on, [("user", later)], "w4").status == "updated"
    assert _post(on, [("user", later)], "w4").status == "unchanged"
    stored = markdown_parser.parse(path)
    assert stored.body.rstrip().endswith("user: " + later)
    assert _window_episodes(on) == [path]
    # The later turns are kept under the window's own record, so the same export again is a plain skip.
    assert set(stored.frontmatter) & {"relay", episode_staging._turn_key(later)} == set()
    again = episode_staging.stage([_export(("user", FIRST), ("assistant", REPLY), ("user", SECOND),
                                           ("assistant", REPLY2))], on / "episodes")
    assert again.skipped == 1 and again.updated == 0


def test_an_export_of_another_conversation_is_never_merged(on):
    _post(on, [("user", SECOND), ("assistant", REPLY2)], "w2")
    result = episode_staging.stage([_export(("user", "A different synthetic question about gardening tools."),
                                            ("assistant", "A synthetic answer."))], on / "episodes")
    assert result.created == 1
    [path] = _window_episodes(on)
    assert "upgraded_at" not in markdown_parser.parse(path).frontmatter["window"]


# ── the sites (G255, 2026-12-06) ───────────────────────────────────────────────────────────────────────────────────

WEB_SID = "6a0f0000-0000-4000-8000-000000000001"


@pytest.mark.parametrize(("app", "harness", "product"), [("claude-web", "claude-web", "Claude"),
                                                         ("chatgpt-web", "chatgpt", "ChatGPT"),
                                                         ("gemini-web", "gemini-web", "Gemini")])
def test_a_site_has_its_own_switch_and_its_turns_are_kept_under_its_connectors_harness(memory, app, harness, product):
    """claude.ai and chatgpt.com read in the browser: each has its own switch (the Claude app's does not open it), and a
    turn is kept under the harness the site's remote connector already stamps, the person's bubble their own words."""
    window_capture.set_enabled("claude", True)
    refused = _post(memory, [("user", FIRST)], "w1", sid=WEB_SID, harness=harness)
    assert refused.status == "refused" and refused.reason == "window_off"
    window_capture.set_enabled(app, True)
    assert _post(memory, [("user", FIRST), ("assistant", REPLY)], "w1", sid=WEB_SID, harness=harness).status == "created"
    [path] = _window_episodes(memory)
    stored = markdown_parser.parse(path)
    fm = stored.frontmatter
    assert fm["harness"] == harness and fm["session_id"] == WEB_SID and fm["window"]["app"] == app
    assert "evidence_kind" not in fm and "relay" not in fm
    assert evidence.verify(None, path.stem, FIRST, text=stored.body).kind == "user"
    assert entity_extractor.assistant_observer(fm) == f"external:{harness}"
    from api.services import episode_title
    assert episode_title.PRODUCT[harness] == product
    assert window_capture.app_of(harness) == app


def test_a_chatgpt_export_upgrades_a_chatgpt_window_episode_and_never_a_claude_one(memory):
    window_capture.set_enabled("chatgpt-web", True)
    window_capture.set_enabled("claude-web", True)
    _post(memory, [("user", SECOND), ("assistant", REPLY2)], "w2", sid=WEB_SID, harness="chatgpt")
    _post(memory, [("user", SECOND), ("assistant", REPLY2)], "w2", sid="6a0f0000-0000-4000-8000-000000000002",
          harness="claude-web")
    gpt, claude = sorted(_window_episodes(memory),
                         key=lambda p: markdown_parser.parse(p).frontmatter["harness"] != "chatgpt")
    result = episode_staging.stage([_export(("user", FIRST), ("assistant", REPLY), ("user", SECOND),
                                            ("assistant", REPLY2), source="chatgpt")], memory / "episodes")
    assert result.updated == 1 and result.created == 0
    assert markdown_parser.parse(gpt).frontmatter["window"]["upgraded_by"] == "chatgpt"
    assert "upgraded_at" not in markdown_parser.parse(claude).frontmatter["window"]


def test_gemini_is_read_under_its_connectors_harness_and_its_export_never_upgrades_a_window_episode(memory):
    """gemini.google.com (G255, 2026-12-09): turns kept under ``gemini-web``, the harness the Gemini connector stamps
    (so a relay from Gemini ties to the window's episode), named Gemini. Gemini's export is My Activity, one prompt per
    record, never a whole conversation, so it never upgrades a window episode: it is staged on its own."""
    from api.remote import catalog
    from api.services import agent_name, window_join

    assert catalog.APPS["gemini"].harness == window_capture.APPS["gemini-web"]
    assert window_join.family(catalog.APPS["gemini"].id) == ("gemini-web",)
    assert agent_name.label("gemini-web") == "Gemini"
    assert "gemini" not in episode_staging.WINDOW_UPGRADES and "gemini_export" not in episode_staging.WINDOW_UPGRADES
    window_capture.set_enabled("gemini-web", True)
    _post(memory, [("user", FIRST), ("assistant", REPLY)], "w1", sid="4f1c2a9b8d7e6f50", harness="gemini-web")
    result = episode_staging.stage([_export(("user", FIRST), ("assistant", REPLY), source="gemini_export")],
                                   memory / "episodes")
    assert result.updated == 0
    [path] = _window_episodes(memory)
    assert "upgraded_at" not in markdown_parser.parse(path).frontmatter["window"]
