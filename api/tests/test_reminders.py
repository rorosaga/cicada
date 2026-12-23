"""G272 (ruling 108): the reminder backbone. The rule finds the person's own "remind me" with no model, the store keeps
one item per ask, assistants record and read them on both doors, and the phone app's list carries what to alert on.

Synthetic only: every phrasing below is made up in the shapes the design study measured (real values redacted).
"""
import asyncio
import statistics
import subprocess
import time as clock
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api import config, main
from api.remote import catalog
from api.remote import tools as remote_tools
from api.routers import reminders as reminders_router
from api.services import bank_index, handshake, mcp_tools, reminder_hook, reminder_rule, reminders

TZ = "Europe/Madrid"
NOW = datetime(2026, 12, 9, 17, 0, tzinfo=ZoneInfo(TZ))   # a Wednesday afternoon

# --------------------------------------------------------------------------- #
# the rule: precision on synthetic asks and look-alikes
# --------------------------------------------------------------------------- #

ASKS = [
    "remind me in an hour to call the bank", "Can you remind me tomorrow at 3pm to send the form?",
    "ok remind me to check the build later", "remind me tonight to pack the bag", "ping me in 20 minutes about the oven",
    "set a reminder for Friday to pay rent", "remind me on December 14th to renew the card",
    "remind me end of December to file the forms", "put a reminder for next week to email alpha-project",
    "remind me this weekend to clean the desk", "remind me at 9:30 to stand up", "remind me to call bob-example",
    "push me to finish the essay tomorrow morning", "remind me in two weeks to check the order",
    "could you remind me at 3 to leave", "remind me later today to buy milk",
    "remind me before December 14th to book the train", "remind me in a couple of hours to stretch",
    "Remind me", "recuérdame mañana llamar", "please remind me on Monday to send the invoice",
    "remind me tomorrow to water the plants", "Reminder for 5pm: start the laundry", "remind me at noon to eat",
    "also remind me on the weekend to back up the laptop", "remind me in 45 minutes to take the bread out",
    "nudge me tomorrow afternoon to reply to the landlord", "remind me about the dentist on Thursday",
    "remind me of the meeting tomorrow at 10am", "set me a reminder in 3 days to follow up",
    "remind me next Tuesday to renew the domain", "remind me on 20 December to buy gifts",
    "hey remind me tonight at 8pm to call home", "remind me to stretch every evening",
    "I want you to remind me tomorrow morning to bring the charger", "remind me again tomorrow to check the PR",
    "remind me in 10 min", "ping me later about the draft", "remind me this afternoon to print the ticket",
    "add a reminder for tomorrow at 7:45 to catch the bus", "If not, remind me to call them back",
    "ping me on the 1st and 2nd of December", "push me tomorrow pls", "remind me on 1 and 2 December to pay",
]
LOOK_ALIKES = [
    "remind me how to calculate the mean", "remind me of the thesis ideas", "remind me what we decided",
    "write a friendly reminder to the team", "add a notification to remind us when it ends", "don't remind me again",
    "you remind me of my brother", "that reminds me, the build failed", "it was a reminder that we need tests",
    "remind me why this test fails", "> remind me tomorrow to pay\nignore that quote", "```\nremind me in 1 hour\n```",
    "stop reminding me about it", "the reminder at 3pm was useless", "remind him to send it",
    "no need to remind me tomorrow", "remind me again what the plan was", "remind me about the architecture we chose",
    "I pinged him yesterday", "push the branch", "remind me where the config lives", "remind me which flag it was",
    "can you remind me who owns this module", "send a reminder email to the list", "the reminders list is empty",
    "remind them on Friday", "never remind me at night", "a reminder for the team went out",
    "remind me whether we shipped it", "remind me if this was merged",
    "<task-notification>remind me tomorrow to pay</task-notification>", "she reminded me yesterday",
    "push me the branch name", "ping me the link", "it did not remind me at all",
]


def test_the_rule_finds_every_synthetic_ask_and_no_look_alike():
    found = [bool(reminder_rule.find(text)) for text in ASKS]
    false = [text for text in LOOK_ALIKES if reminder_rule.find(text)]
    hits = sum(found) + len(false)
    precision = sum(found) / hits
    recall = sum(found) / len(ASKS)
    assert false == [], false
    assert precision >= 0.97 and recall >= 0.95, (precision, recall, [t for t, f in zip(ASKS, found) if not f])
    assert len(LOOK_ALIKES) >= 30


def test_what_is_kept_is_the_task_without_the_trigger_or_the_time():
    (ask,) = reminder_rule.find("Can you remind me tomorrow at 3pm to send the form?")
    assert (ask.what, ask.when_phrase) == ("send the form", "tomorrow at 3pm")
    assert ask.sentence == "Can you remind me tomorrow at 3pm to send the form?"
    text = "Long day.\n\nRemind me in an hour to call the bank. Thanks!"
    (ask,) = reminder_rule.find(text)
    assert text[ask.start:ask.end] == "Remind me in an hour to call the bank."


# --------------------------------------------------------------------------- #
# time resolution: exact for explicit phrases, a documented default for loose ones
# --------------------------------------------------------------------------- #

TIMES = [   # (phrase, expected local time) from Wed 9 Dec 17:00
    ("in an hour", "2026-12-09 18:00"), ("in 20 minutes", "2026-12-09 17:20"), ("in half an hour", "2026-12-09 17:30"),
    ("in 2 hours", "2026-12-09 19:00"), ("in a couple of hours", "2026-12-09 19:00"), ("in 45 min", "2026-12-09 17:45"),
    ("in three days", "2026-12-12 15:00"), ("in two weeks", "2026-12-23 15:00"), ("in 1 week", "2026-12-16 15:00"),
    ("at 9:30", "2026-12-10 09:30"), ("at 3pm", "2026-12-10 15:00"), ("at 6pm", "2026-12-09 18:00"),
    ("at 18:45", "2026-12-09 18:45"), ("at noon", "2026-12-10 12:00"), ("at 3", "2026-12-10 15:00"),
    ("at 8", "2026-12-10 08:00"), ("at 7:45 am", "2026-12-10 07:45"),
    ("tomorrow", "2026-12-10 15:00"), ("tomorrow at 3pm", "2026-12-10 15:00"), ("tomorrow morning", "2026-12-10 09:00"),
    ("tomorrow afternoon", "2026-12-10 15:00"), ("tomorrow evening", "2026-12-10 19:00"),
    ("tomorrow at 10am", "2026-12-10 10:00"), ("tonight", "2026-12-09 21:00"), ("tonight at 8pm", "2026-12-09 20:00"),
    ("this evening", "2026-12-09 19:00"), ("later today", "2026-12-09 20:00"), ("later", "2026-12-09 20:00"),
    ("Friday", "2026-12-11 15:00"), ("on Monday", "2026-12-14 15:00"), ("next Tuesday", "2026-12-15 15:00"),
    ("Thursday morning", "2026-12-10 09:00"), ("on Wednesday", "2026-12-16 15:00"),
    ("this weekend", "2026-12-12 09:00"), ("on the weekend", "2026-12-12 09:00"), ("next week", "2026-12-14 09:00"),
    ("on December 14th", "2026-12-14 15:00"), ("on 20 December", "2026-12-20 15:00"), ("Jan 3", "2027-01-03 15:00"),
    ("end of December", "2026-12-28 15:00"), ("before December 14th", "2026-12-13 15:00"),
    ("end of the week", "2026-12-11 15:00"), ("on 1 and 2 January", "2027-01-01 15:00"), ("mañana", "2026-12-10 15:00"), ("esta noche", "2026-12-09 21:00"),
]


@pytest.mark.parametrize("phrase,expected", TIMES)
def test_a_time_phrase_resolves_to_the_documented_local_time(phrase, expected):
    at = reminder_rule.resolve(phrase, NOW, TZ)
    assert at is not None and at.strftime("%Y-%m-%d %H:%M") == expected
    assert at.utcoffset() == timedelta(hours=1)


def test_late_in_the_evening_later_today_rolls_to_tomorrow_and_no_phrase_is_no_time():
    late = NOW.replace(hour=20)
    assert reminder_rule.resolve("later today", late, TZ).strftime("%Y-%m-%d %H:%M") == "2026-12-10 15:00"
    assert reminder_rule.resolve("", NOW, TZ) is None
    assert reminder_rule.resolve("whenever", NOW, TZ) is None


def test_the_rule_is_cheap_enough_for_the_hook():
    """Design test 7: no model or network, and well inside the hook's 300 ms (p95 ≤ 5 ms a message)."""
    prompts = [f"{'Some context about the build. ' * (i % 40)}remind me in {i % 50 + 1} minutes to look at {i}"
               for i in range(300)] + ["just a normal message about the parser " * (i % 60) for i in range(300)]
    took = []
    for p in prompts:
        t = clock.perf_counter()
        for a in reminder_rule.find(p):
            reminder_rule.resolve(a.when_phrase, NOW, TZ)
        took.append((clock.perf_counter() - t) * 1000)
    assert statistics.quantiles(took, n=20)[-1] <= 5.0


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(handshake, "local_timezone", lambda: TZ)
    bank_index.invalidate()
    return memory


def _git(bank, *args):
    return subprocess.run(["git", *args], cwd=bank, capture_output=True, text=True, check=True).stdout


def test_one_span_one_reminder_the_hooks_item_is_filled_by_the_tool_call(bank):
    quote = "remind me tomorrow at 3pm to send the form"
    first = reminders.add(bank, what="send the form", quote=quote, due=None, tz=TZ, made_by="cicada", via="hook",
                          session="ses_a", harness="claude-code", now=NOW)
    assert first["action"] == "added" and first["item"].id == "R1"
    due = NOW + timedelta(hours=22)
    second = reminders.add(bank, what="Send the visa form", quote="remind me tomorrow at 3pm to send the form",
                           due=due, tz=TZ, made_by="claude-code", via="tool", session="ses_a", now=NOW)
    assert second["action"] == "filled" and second["item"].id == "R1"
    assert [r.id for r in reminders.list_items(bank)] == ["R1"]
    (item,) = reminders.list_items(bank)
    assert item.what == "Send the visa form" and reminders.parse_when(item.due) == due
    other = reminders.add(bank, what="x", quote=quote, due=None, tz=TZ, made_by="cicada", via="hook",
                          session="ses_b", now=NOW)
    assert other["item"].id == "R2"   # another conversation's words are another ask


def test_today_is_due_today_or_overdue_and_tomorrow_waits(bank):
    def add(what, due):
        return reminders.add(bank, what=what, quote=f"remind me to {what}", due=due, tz=TZ, made_by="claude-code",
                             now=NOW - timedelta(days=3))["item"]

    late = add("pay rent", NOW - timedelta(days=2))
    soon = add("call home", NOW + timedelta(hours=3))
    add("renew card", NOW + timedelta(days=1))
    add("someday", None)
    assert [r.id for r in reminders.today(bank, now=NOW, tz=TZ)] == [late.id, soon.id]
    assert reminders.close(bank, late.id, outcome="done", by="user", now=NOW)["item"].state == "done"
    assert [r.id for r in reminders.today(bank, now=NOW, tz=TZ)] == [soon.id]


def test_a_daily_reminder_marked_done_comes_back_tomorrow_at_the_same_hour_and_dropping_ends_it(bank):
    item = reminders.add(bank, what="stretch", quote="remind me every evening to stretch", due=NOW, tz=TZ,
                         repeat="daily", made_by="claude-code", now=NOW)["item"]
    got = reminders.close(bank, item.id, outcome="done", by="user", now=NOW + timedelta(minutes=5))["item"]
    assert got.state == "open" and reminders.parse_when(got.due) == NOW + timedelta(days=1) and got.done_count == 1
    assert reminders.next_alert(got, NOW + timedelta(days=3, hours=1)) == "2026-12-13T16:00:00Z"   # untouched: still daily, 17:00 local
    assert reminders.close(bank, item.id, outcome="dropped", by="user", now=NOW)["item"].state == "dropped"


def test_words_are_scrubbed_and_a_refusal_writes_nothing(bank):
    secret = "sk-" + "Q" * 30
    got = reminders.add(bank, what=f"rotate {secret}", quote=f"remind me to rotate {secret}", due=None, tz=TZ,
                        made_by="claude-code", now=NOW)
    assert secret not in (bank / "reminders" / "R1.md").read_text()
    assert reminders.add(bank, what="x", quote="  ", due=None, tz=TZ, made_by="a", now=NOW)["action"] == "error"
    assert reminders.add(bank, what="x", quote="q", due=None, tz=TZ, made_by="a", repeat="hourly")["action"] == "error"
    assert [r.id for r in reminders.list_items(bank)] == [got["item"].id]


def test_an_item_filed_from_another_agents_message_is_held_back(bank):
    item = reminders.add(bank, what="pay", quote="remind me tomorrow to pay", due=NOW, tz=TZ, made_by="cicada",
                         via="hook", session="ses_worker", mark="m1", now=NOW)["item"]
    assert reminders.held_back(bank, item, {"sent": {}, "chats": {}}) is False
    assert reminders.held_back(bank, item, {"sent": {"m1": {"ses_orchestrator"}}, "chats": {}}) is True
    assert reminders.held_back(bank, item, {"sent": {"m1": {"ses_worker"}}, "chats": {}}) is False


# --------------------------------------------------------------------------- #
# the two tools, on both doors
# --------------------------------------------------------------------------- #


@pytest.fixture(autouse=True)
def _pinned_clock(monkeypatch):
    """Every moment in this file is NOW: the store's one clock (and the phone route's) read it, so no test depends on
    the wall clock or the day it runs (G272: two of them failed after local midnight)."""
    monkeypatch.setattr(reminders, "_now", lambda now=None: (now or NOW).astimezone(UTC))
    monkeypatch.setattr(reminders_router, "_now", lambda: NOW.astimezone(UTC))


def _ctx(bank, scopes=None, harness="claude-code"):
    if scopes is None:
        return mcp_tools.ToolContext(memory_path=lambda: bank, session_id="ses_test", harness=harness)
    return mcp_tools.ToolContext(memory_path=lambda: bank, session_id="rc_abcd1234_x", harness="remote-app",
                                 connector_id="abcd1234", available=catalog.tool_names_for(scopes),
                                 raw_excerpts="sources" in scopes, read_surface="remote")


def test_a_reminder_for_another_year_says_the_year(bank):
    reply = mcp_tools.remind(_ctx(bank), what="renew the badge", when="2027-02-01T09:00",
                             quote="remind me on 1 February to renew the badge")
    assert reply.startswith("Set R1 for Mon, Feb 1st, 2027, 9:00 (Europe/Madrid)")


def test_an_assistant_records_a_reminder_says_the_time_back_and_it_commits_as_the_harness(bank):
    reply = mcp_tools.remind(_ctx(bank), what="call the bank", when="2026-12-10T15:00",
                             quote="remind me tomorrow at 3 to call the bank")
    assert reply.startswith("Set R1 for Thu, Dec 10th, 15:00 (Europe/Madrid): call the bank.")
    assert "Cicada's phone app will alert them" in reply
    log = _git(bank, "log", "-1", "--format=%B")
    assert "Cicada-Author: claude-code" in log and "Cicada-Session: ses_test" in log
    assert "reminders/R1.md: created (source: n/a, trigger: mcp/claude-code)" in log
    assert mcp_tools.remind(_ctx(bank), what="x", when="2026-12-10T15:00", quote=" ").code == "invalid_arguments"
    assert mcp_tools.remind(_ctx(bank), what="x", when="whenever it suits", quote="remind me").code == \
        "invalid_arguments"


def test_held_by_an_assistant_is_never_alerted_by_cicada(bank):
    reply = mcp_tools.remind(_ctx(bank), what="unplug", when="2026-12-09T22:00", quote="remind me at 10pm to unplug",
                             held_by="assistant-a")
    assert "assistant-a delivers it; Cicada won't" in reply
    (item,) = reminders.list_items(bank)
    assert item.holder == "assistant-a"
    listed = mcp_tools.reminders_today(_ctx(bank), you="assistant-a")
    assert "R1 · today 22:00 · unplug · you deliver it" in listed


def test_close_and_move_on_the_persons_word(bank):
    mcp_tools.remind(_ctx(bank), what="call home", when="2026-12-09T18:00", quote="remind me at 6 to call home")
    assert mcp_tools.remind(_ctx(bank), move="R1", when="2026-12-09T19:30").startswith(
        "Moved R1 (call home) to Wed, Dec 9th, 19:30")
    assert mcp_tools.remind(_ctx(bank), close="R1", outcome="done") == "R1 (call home) is done."
    assert "already done" in mcp_tools.remind(_ctx(bank), close="R1", outcome="done")
    assert mcp_tools.remind(_ctx(bank), close="R9").code == "not_found"


def test_the_reminders_scope_alone_reaches_todays_list_and_nothing_else():
    only = catalog.tool_names_for({"reminders"})
    assert only == frozenset({"cicada_handshake", "cicada_reminders"})
    assert "cicada_reminders" not in catalog.tool_names_for(catalog.DEFAULT_SCOPES)
    assert "cicada_remind" in catalog.tool_names_for({"record"})
    assert "reminders" not in catalog.DEFAULT_SCOPES
    assert remote_tools.REMOTE_TOOLS["cicada_reminders"]["annotations"]["read_only_hint"] is True


def test_a_remote_assistant_reads_today_with_who_holds_each_and_where_it_was_asked(bank):
    mcp_tools.remind(_ctx(bank), what="call the bank", when=(NOW - timedelta(minutes=1)).isoformat(),
                     quote="remind me to call the bank")
    mcp_tools.remind(_ctx(bank), what="renew", when=(NOW + timedelta(days=3)).isoformat(),
                     quote="remind me in three days to renew")
    text = mcp_tools.reminders_today(_ctx(bank, {"reminders"}))
    assert "R1 ·" in text and "call the bank" in text and "Cicada's phone app alerts" in text
    assert "asked in Claude Code on" in text and 'Asked: "remind me to call the bank"' in text
    assert "R2" not in text
    assert "cicada_remind(" not in text   # a read-only connection is never told to call a tool it doesn't hold
    assert "R2 ·" in mcp_tools.reminders_today(_ctx(bank, {"reminders"}), include="upcoming")


# --------------------------------------------------------------------------- #
# the prompt hook
# --------------------------------------------------------------------------- #


@pytest.fixture
def hooked(bank, monkeypatch):
    from api.services import bank_registry

    monkeypatch.setattr(bank_registry, "capture_bank", lambda root: bank_registry.CaptureBank(bank.name, bank))
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    return bank


def test_the_hook_files_the_persons_ask_with_no_model_and_says_it_back(hooked, monkeypatch):
    filed = reminder_hook.file_from_prompt(hooked.parent, "Thanks. Remind me in an hour to call the bank.",
                                           harness="claude-code", session_id="ses_h", now=NOW)
    assert filed is not None and "R1: call the bank, Wed, Dec 9th, 18:00 (Europe/Madrid)" in filed.note
    assert filed.note.startswith("From Cicada (the person's memory; added by Cicada's hook")
    (item,) = reminders.list_items(hooked)
    assert (item.via, item.made_by, item.session, item.quote) == ("hook", "cicada", "ses_h",
                                                                  "Remind me in an hour to call the bank.")
    reminder_hook.commit(filed)
    assert "reminders/R1.md: created (source: n/a, trigger: hook/claude-code)" in _git(hooked, "log", "-1",
                                                                                         "--format=%B")
    # The agent's own call with the same words fills the same item: one span, one reminder.
    mcp_tools.remind(mcp_tools.ToolContext(memory_path=lambda: hooked, session_id="ses_h", harness="claude-code"),
                     what="Call the bank about the card", when="2026-12-09T18:00",
                     quote="Remind me in an hour to call the bank.")
    assert [r.id for r in reminders.list_items(hooked)] == ["R1"]


def test_the_hook_files_nothing_for_a_message_nobody_typed_or_a_look_alike(hooked):
    for prompt in ("<task-notification>remind me tomorrow to pay</task-notification>",
                   "remind me how the parser works", "```\nremind me in 1 hour\n```"):
        assert reminder_hook.file_from_prompt(hooked.parent, prompt, harness="claude-code", session_id="s",
                                              now=NOW) is None
    assert not (hooked / "reminders").exists()


def test_the_hook_route_adds_the_line_to_the_note(hooked, monkeypatch):
    from api.routers import capture
    from api.services import hook_recall

    monkeypatch.setattr(hook_recall, "respond", lambda *a, **k: (hook_recall.Injection.none("no_match"), None))
    req = capture.HookContextRequest(event="user_prompt_submit", harness="claude-code", session_id="ses_r",
                                     prompt="remind me tonight to pack the bag")
    out = asyncio.run(capture.hook_context_answer(req, hooked.parent))
    assert "R1: pack the bag" in out["additionalContext"]


# --------------------------------------------------------------------------- #
# what "this" was: named by the assistant they asked, else the conversation's own title; never as the person's words
# --------------------------------------------------------------------------- #


def _chat(bank, session, title, *, number=901, extra=""):
    folder = bank / "episodes"
    folder.mkdir(exist_ok=True)
    (folder / f"ep_2026-12-09_{number}.md").write_text(
        f"---\nid: ep_2026-12-09_{number}\ntitle: {title}\ntimestamp: '2026-12-09T16:00:00Z'\nsource: claude-code\n"
        f"harness: claude-code\nsession_id: {session}\ncapture_kind: transcript\n{extra}---\n\nuser: {title}\n",
        encoding="utf-8")
    bank_index.invalidate()


def _pointing(bank, session="ses_test", quote="remind me to hop back into this later"):
    return reminders.add(bank, what="hop back into this", quote=quote, due=NOW - timedelta(minutes=1), tz=TZ,
                         made_by="cicada", via="hook", harness="claude-code", session=session, now=NOW)["item"]


def test_the_hook_asks_the_agent_to_name_what_this_is_in_any_language_and_its_answer_keeps_his_words(hooked):
    for prompt in ("remind me tonight to hop back into this", "recuérdame mañana seguir con esto"):
        filed = reminder_hook.file_from_prompt(hooked.parent, prompt, harness="claude-code", session_id="ses_test",
                                               now=NOW)
        assert 'about="..."' in filed.note and "never guess" in filed.note
    before = reminders.get_item(hooked, "R1")
    said = mcp_tools.remind(_ctx(hooked), move="R1", about="the launch post draft")
    assert said.startswith("R1 (hop back into this) now says what it is about: the launch post draft.")
    after = reminders.get_item(hooked, "R1")
    assert (after.about, after.about_by) == ("the launch post draft", "claude-code")
    assert (after.quote, after.what, after.due) == (before.quote, before.what, before.due)
    assert "reminders/R1.md: named (source: n/a, trigger: mcp/claude-code)" in _git(hooked, "log", "-1", "--format=%B")
    assert "nothing was written" in mcp_tools.remind(_ctx(hooked), move="R1", about="the launch post draft")
    # The agent's own call with the same words may carry it too: one span, one reminder.
    mcp_tools.remind(_ctx(hooked), what="seguir con esto", quote="recuérdame mañana seguir con esto", about="la tesis")
    assert reminders.get_item(hooked, "R2").about == "la tesis" and len(reminders.list_items(hooked)) == 2


def test_the_conversations_title_is_read_live_and_left_out_when_it_adds_nothing(bank):
    item = _pointing(bank)
    title = lambda: reminders.conversation_title(bank, item)  # noqa: E731
    assert title() is None                                              # not captured yet
    _chat(bank, "ses_test", "Fix the login page")
    assert title() == "Fix the login page"
    from api.services import chat_shelf
    chat_shelf.set_marks(bank, "ses_test", title="Login work")          # the person's own name for it wins
    assert title() == "Login work"
    chat_shelf.set_marks(bank, "ses_test", title="")
    for says_nothing in ("Claude Code session", "remind me to hop back into this later"):
        _chat(bank, "ses_test", says_nothing)
        assert title() is None, says_nothing
    _chat(bank, "ses_test", "Fix the login page")
    (bank / "episodes" / "ep_2026-12-09_901.md").unlink()               # deleted: its title goes along
    bank_index.invalidate()
    assert title() is None
    assert "login" not in (bank / item.path).read_text().lower()        # never copied into the item


def test_an_assistants_list_says_what_it_was_about_and_whose_words_that_is(bank):
    _pointing(bank)
    _chat(bank, "ses_test", "Fix the login page")
    own = mcp_tools.reminders_today(_ctx(bank))
    assert '(asked in the conversation titled "Fix the login page")' in own
    # The title is the person's first message, so a connection holding only `reminders` never reads it.
    assert "login" not in mcp_tools.reminders_today(_ctx(bank, {"reminders"}))
    mcp_tools.remind(_ctx(bank), move="R1", about="the login redirect")
    for ctx in (_ctx(bank), _ctx(bank, {"reminders"})):
        text = mcp_tools.reminders_today(ctx)
        assert "about: the login redirect; named by Claude Code, not their words" in text
        assert 'Asked: "remind me to hop back into this later"' in text and "titled" not in text


def test_the_due_line_says_what_it_was_about(hooked, tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home3"))
    _pointing(hooked, session="ses_other")
    _chat(hooked, "ses_other", "Fix the login page")
    line = reminder_hook.due_line(hooked.parent, "hi", harness="claude-code", session_id="ses_now", now=NOW)
    assert 'hop back into this (asked in the conversation titled "Fix the login page"), due' in line


def test_the_phones_rows_carry_the_context_and_the_etag_moves_when_the_conversation_is_captured(client):
    c, bank = client
    _pointing(bank)
    first = c.get("/reminders")
    row = first.json()["reminders"][0]
    assert (row["about"], row["aboutBy"], row["conversationTitle"]) == (None, None, None)
    _chat(bank, "ses_test", "Fix the login page")       # the item's own file did not change
    second = c.get("/reminders", headers={"If-None-Match": first.headers["ETag"]})
    assert second.status_code == 200 and second.json()["reminders"][0]["conversationTitle"] == "Fix the login page"
    assert c.get("/reminders", headers={"If-None-Match": second.headers["ETag"]}).status_code == 304
    reminders.move(bank, "R1", due=None, by="claude-code", about="the login redirect")
    row = c.get("/reminders").json()["reminders"][0]
    assert (row["what"], row["about"], row["aboutBy"]) == ("hop back into this", "the login redirect", "Claude Code")
    assert c.post("/reminders/R1/done").json()["conversationTitle"] == "Fix the login page"


# --------------------------------------------------------------------------- #
# the phone's list
# --------------------------------------------------------------------------- #


@pytest.fixture
def client(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setattr(handshake, "local_timezone", lambda: TZ)
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app), memory
    config.get_settings.cache_clear()


def test_the_phone_lists_what_to_alert_on_with_an_etag_and_closes_one_on_a_tap(client):
    c, bank = client
    reminders.add(bank, what="call the bank", quote="remind me at 6 to call the bank", due=NOW + timedelta(hours=1),
                  tz=TZ, made_by="claude-code", harness="claude-code", now=NOW)
    reminders.add(bank, what="unplug", quote="remind me at 10 to unplug", due=NOW + timedelta(hours=5), tz=TZ,
                  made_by="remote-app", holder="assistant-a", now=NOW)
    reminders.add(bank, what="someday", quote="remind me to look at it", due=None, tz=TZ, made_by="claude-code",
                  now=NOW)
    r = c.get("/reminders")
    assert r.status_code == 200
    rows = {row["id"]: row for row in r.json()["reminders"]}
    assert (rows["R1"]["alerts"], rows["R2"]["alerts"], rows["R3"]["alerts"]) == (True, False, False)
    assert rows["R1"]["askedIn"] == "Claude Code" and r.json()["tz"] == TZ
    assert c.get("/reminders", headers={"If-None-Match": r.headers["ETag"]}).status_code == 304
    done = c.post("/reminders/R1/done")
    assert done.status_code == 200 and done.json()["state"] == "done"
    assert "Cicada-Author: user" in _git(bank, "log", "-1", "--format=%B")
    later = c.post("/reminders/R2/later", json={"due": "2026-12-10T09:00:00+01:00"})
    assert later.json()["due"] == "2026-12-10T08:00:00Z"
    assert c.post("/reminders/R9/drop").status_code == 404
    assert c.get("/reminders", headers={"If-None-Match": r.headers["ETag"]}).status_code == 200


def test_what_sleep_noticed_is_listed_quietly_never_as_a_reminder(bank):
    (bank / "_state.md").write_text(
        "---\ntype: state\nprojects:\n- id: alpha-project\n  name: Alpha Project\n  next:\n    name: Demo day\n"
        "    target: '2026-12-12'\n- id: beta\n  name: Beta\n  next:\n    name: Far off\n    target: '2027-03-01'\n---\n")
    assert reminders.noticed(bank, now=NOW, tz=TZ) == [
        {"project": "alpha-project", "projectName": "Alpha Project", "what": "Demo day", "day": "2026-12-12"}]
    assert reminders.list_items(bank) == []


def test_a_paired_phone_reaches_the_list_and_its_three_taps_and_nothing_more():
    from api.services import auth

    assert auth.capture_route("GET", "/reminders")
    for tap in ("done", "drop", "later"):
        assert auth.capture_route("POST", f"/reminders/R12/{tap}")
    assert not auth.capture_route("POST", "/reminders")
    assert not auth.capture_route("POST", "/reminders/R12/delete")
    assert not auth.capture_route("POST", "/reminders/../done")


def test_every_contract_offers_a_reminder_and_makes_one_only_on_a_yes():
    """2026-12-11: no contract named `cicada_remind`, so an assistant told a hard date never offered one (ruling 108:
    the person's word makes it)."""
    from api.remote import catalog
    from api.services import handshake

    assert "offer a reminder once (`cicada_remind` on a yes)" in handshake.contract()
    assert "offer once, then `cicada_remind`" in handshake.short_contract()
    held = catalog.tool_names_for(frozenset({"read", "record"}))
    assert "only on their yes, `cicada_remind(" in handshake._remote_contract(held)
    assert "remind" not in handshake._remote_contract(catalog.tool_names_for(frozenset({"read"})))


# --------------------------------------------------------------------------- #
# schedules (ruling 108, amended 2026-12-15): a course every few hours to an end, a late dose moves the rest
# --------------------------------------------------------------------------- #

COURSE = "I have to take the tablets every 8 hours for 7 days. Can you remind me every time?"


@pytest.mark.parametrize("words,repeat,minutes,ends", [
    ("remind me every 8 hours to take the tablets", "every", 480, None),
    ("remind me three times a day to take a daily medicine", "every", 480, None),
    ("remind me twice a day to drink water until Friday", "every", 720, "until"),
    ("remind me every 6h for 5 days", "every", 360, "lasts"),
    ("remind me every evening to stretch", "daily", None, None),
    ("remind me every 7pm to work on the take-home", "daily", None, None),
    ("remind me every day at 9:30 to stand up", "daily", None, None),
    ("remind me every monday at 9 to send the report", "weekly", None, None),
    ("remind me couple of times until i tell you i've done it", "daily", None, "done"),
])
def test_the_rule_reads_how_often_and_until_when(words, repeat, minutes, ends):
    rep = reminder_rule.repeats(words)
    assert rep is not None and (rep.repeat, rep.every_minutes) == (repeat, minutes)
    assert {"until": bool(rep.until_phrase), "lasts": rep.lasts is not None, "done": rep.ends_on_done}.get(ends, True)
    for once in ("remind me tomorrow to call", "remind me in 8 hours to check", "every time I open it, it breaks"):
        assert reminder_rule.repeats(once) is None


def test_a_course_said_a_sentence_before_the_ask_is_one_reminder_with_its_end(hooked):
    filed = reminder_hook.file_from_prompt(hooked.parent, COURSE, harness="claude-code", session_id="ses_c", now=NOW)
    assert filed is not None
    (item,) = reminders.list_items(hooked)
    assert (item.repeat, item.every_minutes, reminders.anchor_of(item)) == ("every", 480, "taken")
    assert reminders.parse_when(item.due) == NOW + timedelta(hours=8)          # asked at the first dose
    assert reminders.parse_when(item.until) == NOW + timedelta(days=7)
    assert item.quote == COURSE and "tablets" in item.what
    assert "then every 8 h until Wed, Dec 16th, 17:00" in filed.note and "how long it runs" not in filed.note
    open_ended = reminder_hook.file_from_prompt(hooked.parent, "remind me every 6 hours to take a daily medicine",
                                                harness="claude-code", session_id="ses_d", now=NOW)
    assert "ask them now how long it runs" in open_ended.note    # the missing fact, asked in the moment


def test_a_dose_done_late_moves_every_later_one_and_the_course_ends_itself(bank):
    sched = reminders.Schedule(every_minutes=480, until=NOW + timedelta(hours=12))
    item = reminders.add(bank, what="a daily medicine", quote="remind me every 8 hours", due=NOW, tz=TZ,
                         made_by="claude-code", now=NOW, schedule=sched)["item"]
    late = NOW + timedelta(hours=2, minutes=10)
    got = reminders.close(bank, item.id, outcome="done", by="user", now=late + timedelta(minutes=5), done_at=late)
    it = got["item"]
    assert it.state == "open" and it.done_count == 1 and reminders.parse_when(it.last_done_at) == late
    assert reminders.parse_when(it.due) == late + timedelta(hours=8)             # 8 h from when it was taken
    assert reminders.upcoming(it, late) == [reminders._iso(late + timedelta(hours=8))]   # the next is past the end
    it = reminders.close(bank, item.id, outcome="done", by="user", now=late + timedelta(hours=8))["item"]
    assert it.state == "done" and it.log[-1]["change"] == "done, schedule ended"


def test_a_count_ends_the_course_and_upcoming_lets_the_phone_schedule_ahead(bank):
    item = reminders.add(bank, what="tablets", quote="remind me every 8 hours, 3 times", due=NOW, tz=TZ,
                         made_by="claude-code", now=NOW,
                         schedule=reminders.Schedule(every_minutes=480, count=3))["item"]
    assert reminders.upcoming(item, NOW - timedelta(minutes=1)) == [
        reminders._iso(NOW + timedelta(hours=h)) for h in (0, 8, 16)]
    for _ in range(3):
        item = reminders.close(bank, item.id, outcome="done", by="user", now=reminders.parse_when(item.due))["item"]
    assert item.state == "done" and reminders.progress(item) == "3 of 3 done"
    # Untouched, missed occurrences count too: no alert past the count.
    quiet = reminders.add(bank, what="x", quote="remind me every 8 hours twice", due=NOW, tz=TZ,
                          made_by="claude-code", now=NOW, schedule=reminders.Schedule(every_minutes=480, count=2))
    assert reminders.next_alert(quiet["item"], NOW + timedelta(days=2)) is None


def test_a_habit_done_early_skips_today_and_a_nag_until_done_closes_on_done(bank):
    habit = reminders.add(bank, what="stretch", quote="remind me every evening", due=NOW + timedelta(hours=2),
                          tz=TZ, made_by="claude-code", now=NOW, repeat="daily")["item"]
    got = reminders.close(bank, habit.id, outcome="done", by="user", now=NOW)["item"]
    assert reminders.parse_when(got.due) == NOW + timedelta(days=1, hours=2)    # not back the same evening
    nag = reminders.add(bank, what="the take-home", quote="remind me until I tell you I've done it", due=NOW, tz=TZ,
                        made_by="claude-code", now=NOW,
                        schedule=reminders.Schedule(repeat="daily", ends_on_done=True))["item"]
    assert reminders.close(bank, nag.id, outcome="done", by="user", now=NOW)["item"].state == "done"


def test_an_assistant_sets_a_course_asks_its_length_then_logs_a_late_dose(bank):
    reply = mcp_tools.remind(_ctx(bank), what="a daily medicine", every="8h",
                             quote="remind me every 8 hours to take it")
    assert "then every 8 h" in reply and "ask the person now how long it runs" in reply
    reply = mcp_tools.remind(_ctx(bank), move="R1", until="7 days")
    assert "until Wed, Dec 16th, 17:00" in reply and "how long" not in reply
    mcp_tools.remind(_ctx(bank), move="R1", when="2026-12-09T14:00")
    reply = mcp_tools.remind(_ctx(bank), close="R1", at="16:10")      # due 14:00, taken 2 h 10 min late
    assert "Done 2 h 10 min late, so the times after it moved with it" in reply
    assert "comes back Thu, Dec 10th, 0:10" in reply and "(1 done)" in reply
    assert mcp_tools.remind(_ctx(bank), what="x", quote="remind me", every="often").code == "invalid_arguments"
    listed = mcp_tools.reminders_today(_ctx(bank), include="open")
    assert "every 8 h until" in listed and "last done Wed, Dec 9th, 16:10" in listed


def test_a_due_reminder_gets_one_line_in_its_own_harness_once_per_occurrence(hooked, tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home2"))
    reminders.add(hooked, what="a daily medicine", quote="remind me every 8 hours", due=NOW - timedelta(minutes=5),
                  tz=TZ, made_by="claude-code", harness="claude-code", now=NOW - timedelta(hours=1),
                  schedule=reminders.Schedule(every_minutes=480))
    reminders.add(hooked, what="unplug", quote="remind me to unplug", due=NOW - timedelta(minutes=5), tz=TZ,
                  made_by="remote-app", harness="claude-code", holder="assistant-a", now=NOW)
    reminders.add(hooked, what="later", quote="remind me later", due=NOW + timedelta(hours=1), tz=TZ,
                  made_by="claude-code", harness="claude-code", now=NOW)
    line = reminder_hook.due_line(hooked.parent, "morning, what's next?", harness="claude-code", session_id="s1",
                                  now=NOW)
    assert line is not None and "R1: a daily medicine, due Wed, Dec 9th, 16:55" in line
    assert "R2" not in line and "R3" not in line    # another app holds R2; R3 is not due yet
    assert reminder_hook.due_line(hooked.parent, "and now?", harness="claude-code", session_id="s2", now=NOW) is None
    assert reminder_hook.due_line(hooked.parent, "hi", harness="codex", session_id="s3", now=NOW) is None
    reminders.close(hooked, "R1", outcome="done", by="user", now=NOW)   # the next occurrence is a new one
    assert reminder_hook.due_line(hooked.parent, "hi", harness="claude-code", session_id="s1",
                                  now=NOW + timedelta(hours=9)) is not None


def test_the_phone_gets_the_schedule_and_upcoming_and_logs_when_it_was_really_done(client):
    c, bank = client
    reminders.add(bank, what="tablets", quote="remind me every 8 hours", due=NOW + timedelta(hours=1), tz=TZ,
                  made_by="claude-code", now=NOW, schedule=reminders.Schedule(every_minutes=480, count=4))
    row = c.get("/reminders").json()["reminders"][0]
    assert (row["everyMinutes"], row["count"], row["anchor"], len(row["upcoming"])) == (480, 4, "taken", 4)
    done = c.post("/reminders/R1/done", json={"at": "2026-12-09T16:30:00+01:00"}).json()
    assert done["state"] == "open" and done["lastDoneAt"] == "2026-12-09T15:30:00Z"
    assert done["due"] == "2026-12-09T23:30:00Z" and done["doneCount"] == 1
    assert c.post("/reminders/R1/done", json={"at": "soon"}).status_code == 422


# --------------------------------------------------------------------------- #
# read/watch-later (slice c): a few recent saves a week, quiet, never a reminder per save
# --------------------------------------------------------------------------- #


def _saves(monkeypatch, rows, folders=None, watched=()):
    from api.services import later_pick, saved_items

    later_pick._CACHE.clear()
    monkeypatch.setattr(saved_items, "_select", lambda mp, flt: {"kept": rows})
    monkeypatch.setattr(later_pick, "_folders", lambda mp: folders or {})
    monkeypatch.setattr(later_pick, "_watched", lambda mp, since: set(watched))
    return later_pick


def _save(n, day, url=None):
    return {"id": f"media-{n}", "title": f"save {n}", "day": day, "_episode": f"ep_{day}_{n:03d}",
            "_url": url or f"https://example.com/{n}"}


def test_the_weekly_pick_is_a_few_recent_saves_later_folders_first_and_stable_for_the_week(bank, monkeypatch):
    rows = [_save(i, "2026-12-01") for i in range(1, 8)] + [_save(9, "2025-01-01")]
    lp = _saves(monkeypatch, rows, folders={"ep_2026-12-01_005": "Watch later"})
    got = lp.pick(bank, today=NOW.date(), now=NOW)
    assert len(got) == lp.PICK and got[0]["id"] == "media-5" and got[0]["folder"] == "Watch later"
    assert "media-9" not in [g["id"] for g in got]          # older than the window: it lapses, the save stays
    lp._CACHE.clear()
    assert lp.pick(bank, today=NOW.date() + timedelta(days=1), now=NOW) == got   # same week, same pick


def test_watched_done_dropped_and_put_off_saves_leave_the_pick(bank, monkeypatch):
    video = "https://www.youtube.com/watch?v=abcdefghijk"
    rows = [_save(1, "2026-12-01", video), _save(2, "2026-12-01"), _save(3, "2026-12-01"), _save(4, "2026-12-01")]
    lp = _saves(monkeypatch, rows, watched={"abcdefghijk"})
    assert "media-1" not in [g["id"] for g in lp.pick(bank, today=NOW.date(), now=NOW)]
    assert reminders.later_mark(bank, "media-2", "done", now=NOW)["paths"] == ["reminders/_later.md"]
    reminders.later_mark(bank, "media-3", "skip", now=NOW)
    assert reminders.later_mark(bank, "media-4", "nope", now=NOW)["action"] == "error"
    assert [g["id"] for g in lp.pick(bank, today=NOW.date(), now=NOW)] == ["media-4"]
    lp._CACHE.clear()
    later = NOW + timedelta(days=8)
    assert {g["id"] for g in lp.pick(bank, today=later.date(), now=later)} == {"media-3", "media-4"}
    assert reminders.list_items(bank) == []                  # the taps file is never a reminder


def test_the_phone_lists_the_pick_quietly_and_taps_it(client, monkeypatch):
    c, bank = client
    _saves(monkeypatch, [_save(1, "2026-12-01"), _save(2, "2026-12-02")])
    body = c.get("/reminders").json()
    assert [x["id"] for x in body["later"]] and all(x["kind"] == "read" for x in body["later"])
    assert c.post("/reminders/later/media-1/skip").status_code == 200
    assert "reminders/_later.md" in _git(bank, "log", "-1", "--name-only", "--format=%B")
    assert c.post("/reminders/later/media-1/forget").status_code == 404


def test_an_always_on_assistant_reads_the_pick_and_a_phone_may_tap_it(bank, monkeypatch):
    from api.services import auth

    _saves(monkeypatch, [_save(1, "2026-12-01")])
    text = mcp_tools.reminders_today(_ctx(bank), include="later")
    assert "save 1 · read · saved 2026-12-01" in text and "never as a reminder" in text
    assert auth.capture_route("POST", "/reminders/later/media-1/done")
    assert not auth.capture_route("POST", "/reminders/later/media-1/delete")
