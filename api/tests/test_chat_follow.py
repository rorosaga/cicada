"""G251 (owner 2026-11-30): Cicada follows the real chat while a conversation is about one.

Invented people, chats and words only. Covers the no-model notice (a sentence naming a source beside one known person,
a pasted export, never the owner, never a name two pages share), the one question per person and source and its
answers, the person-only rail, "allow all" (never Telegram), the tick with a two-week read-back, the app's match
routes, Stop and the quiet stop keeping what was read, and the Messages window."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import (bank_index, chat_follow, chat_live, markdown_parser, messages_source, state_dictionary,
                          whatsapp_source)

NOW = datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc)
CHAT = chat_live.hash_id("15550000009@s.whatsapp.net")
OTHER_CHAT = chat_live.hash_id("15550000010@s.whatsapp.net")


def page(memory, pid, name, *, type="person", aliases=(), status="active"):
    markdown_parser.write_new(memory / "entities" / f"{pid}.md",
                              {"id": pid, "name": name, "type": type, "aliases": list(aliases), "status": status},
                              f"# {name}\n")


def episode(memory, eid, body):
    markdown_parser.write_new(memory / "episodes" / f"{eid}.md",
                              {"id": eid, "source": "claude-code", "processed": False}, body)


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources", "inbox"):
        (memory / sub).mkdir(parents=True)
    page(memory, "zed-example", "Zed Example", aliases=["Zeddy"])
    page(memory, "mara-quill", "Mara Quill")
    page(memory, "mara-stone", "Mara Stone")          # "Mara" alone is two people: never a hit
    page(memory, "ola-owner", "Ola Owner")
    page(memory, "alpha-tool", "Alpha Tool", type="tool")
    monkeypatch.setattr(state_dictionary, "read_state", lambda _m: {"owner_id": "ola-owner"})
    monkeypatch.setenv("CICADA_CHAT_FOLLOW", "on")
    bank_index.invalidate()
    return memory


def turns_of(text):
    return [text]


# --- Notice --------------------------------------------------------------------------------------------------------


def test_a_source_beside_one_known_person_is_a_hit(bank):
    hits, mentioned = chat_follow.detect_text(
        turns_of("I'm going back and forth with Zed on WhatsApp about the contract terms."), chat_follow.people(bank))
    assert [(h.page, h.source, h.why) for h in hits] == [("zed-example", "whatsapp", "said")]
    assert mentioned == {"zed-example"}


def test_alias_and_each_source_word(bank):
    table = chat_follow.people(bank)
    for text, source in (("zeddy texted me on telegram", "telegram"), ("Zed Example sent it by iMessage", "imessage"),
                         ("check my whats app with Zed Example", "whatsapp")):
        hits, _ = chat_follow.detect_text([text], table)
        assert [(h.page, h.source) for h in hits] == [("zed-example", source)], text


def test_no_hit_without_a_source_word_or_with_an_ambiguous_name(bank):
    table = chat_follow.people(bank)
    assert chat_follow.detect_text(["I talked with Zed Example about the contract."], table)[0] == []
    assert chat_follow.detect_text(["Mara said on WhatsApp it's fine."], table)[0] == []      # two Maras
    assert chat_follow.detect_text(["Mara Quill said on WhatsApp it's fine."], table)[0] != []
    # Two people in one sentence: which chat is not clear, so nothing is asked.
    assert chat_follow.detect_text(["Zed Example and Mara Quill on WhatsApp"], table)[0] == []
    # The owner's own page, a tool and a source word in another sentence are never a hit.
    assert chat_follow.detect_text(["Ola Owner on WhatsApp", "Alpha Tool on WhatsApp"], table)[0] == []
    assert chat_follow.detect_text(["Zed Example called. WhatsApp is down."], table)[0] == []


def test_a_pasted_export_names_its_other_sender(bank):
    pasted = ("what do you think of this?\n"
              "[30/11/2026, 4:17:23 PM] Ola O.: Sounds good, I can build that.\n"
              "[30/11/2026, 4:18:33 PM] Zed Example: great, send me the specs\n")
    hits, _ = chat_follow.detect_text([pasted], chat_follow.people(bank))
    assert [(h.page, h.source, h.why) for h in hits] == [("zed-example", "whatsapp", "pasted")]
    android = "30/11/2026, 16:17 - Zeddy: ok let's do it"
    assert [h.page for h in chat_follow.detect_text([android], chat_follow.people(bank))[0]] == ["zed-example"]


def test_only_the_persons_own_turns_are_read(bank):
    episode(bank, "ep_1", "user: what should I reply?\n\nassistant: Zed Example on WhatsApp seems keen.\n")
    assert chat_follow.person_turns(bank, "ep_1") == ["what should I reply?"]
    assert chat_follow.after_capture(bank, "ep_1") == "nothing"
    assert not list((bank / "inbox").glob("*.md"))


# --- Request -------------------------------------------------------------------------------------------------------


def offered(bank, hit, **kw):
    """A hit whose chat the app found live: the question it wrote."""
    raised = chat_follow.raise_requests(bank, [hit], set(), **kw)
    (key,) = raised.noticed
    assert raised.paths == ["sources/chat-follow.json"], "nothing is asked before the app looks"
    paths = chat_follow.settle_notice(bank, key, True, now=kw.get("now"))
    return bank / next(p for p in paths if p.startswith("inbox/"))


def test_one_question_per_person_and_source_with_no_message_words(bank):
    episode(bank, "ep_1", "user: Zed Example on WhatsApp keeps asking about the contract clause 7\n")
    assert chat_follow.after_capture(bank, "ep_1") == "raised"
    assert list((bank / "inbox").glob("inbox-*.md")) == []
    chat_follow.settle_notice(bank, "whatsapp:zed-example", True)
    items = list((bank / "inbox").glob("inbox-*.md"))
    assert len(items) == 1
    fm = markdown_parser.parse(items[0]).frontmatter
    assert fm["kind"] == "chat_follow" and fm["entity_id"] == "zed-example" and fm["source"] == "whatsapp"
    assert fm["title"] == "Follow your chat with Zed Example?"
    assert fm["question"] == "Last 2 weeks, then live"
    assert fm["details"] == chat_follow.DETAILS and "WhatsApp" not in fm["title"]
    assert fm["yes_label"] == "Follow"
    assert "clause" not in items[0].read_text()
    assert [o["key"] for o in fm["options"]] == ["today", "week", "month", "always", "until", "not_now", "never"]
    assert [o["label"] for o in fm["options"]] == ["Today", "1 week", "1 month", "Always", "Until a date", "Not now",
                                                   "Never"]
    # The same mention again asks nothing new.
    episode(bank, "ep_2", "user: Zed Example on WhatsApp again\n")
    bank_index.invalidate()
    chat_follow.after_capture(bank, "ep_2")
    assert len(list((bank / "inbox").glob("inbox-*.md"))) == 1
    assert chat_follow.load(bank)["follows"]["whatsapp:zed-example"]["state"] == "asked"


def test_telegram_asks_for_the_other_persons_agreement(bank):
    title, question, details, options = chat_follow.question_words("Zed Example", "telegram")
    assert "Zed Example agreed" in details and "can't check" in details
    assert chat_follow.yes_label("telegram") == "Follow, they agreed"
    _, _, whatsapp_details, whatsapp = chat_follow.question_words("Zed Example", "whatsapp")
    assert "agreed" not in whatsapp_details and chat_follow.yes_label("whatsapp") == "Follow"
    with pytest.raises(chat_follow.FollowError):
        chat_follow.set_allow_all(bank, "telegram", True)


def test_a_question_is_served_in_the_short_words_with_its_service_and_details_whatever_it_stored(bank):
    """A file written before the short wording (the long sentence, the service in the title) is served the new way."""
    from api.services import inbox_service

    path = offered(bank, chat_follow.Hit("zed-example", "Zed Example", "telegram", "said"), episode="ep_1", now=NOW)
    parsed = markdown_parser.parse(path)
    fm = dict(parsed.frontmatter)
    fm.update(title="Read your Telegram chat with Zed Example?", question="A long old sentence. " * 5)
    fm.pop("details", None)
    fm["options"] = [{"key": "yes", "label": "Yes, Zed Example agreed"}, {"key": "not_now", "label": "Not now"},
                     {"key": "never", "label": "Never for Zed Example"}]
    markdown_parser.write_file(path, fm, "old\n") if hasattr(markdown_parser, "write_file") else path.write_text(
        "---\n" + __import__("yaml").safe_dump(fm) + "---\nold\n")
    (item,) = inbox_service.load_inbox(bank)
    assert item.kind.value == "chat_follow" and item.chat_source == "telegram"
    assert item.title == "Follow your chat with Zed Example?" and item.question == "Last 2 weeks, then live"
    assert item.details.startswith(chat_follow.DETAILS) and "can't check" in item.details
    assert item.yes_label == "Follow, they agreed"
    assert [o.key for o in item.options] == ["today", "week", "month", "always", "until", "not_now", "never"]
    assert item.options[-2].label == "Not now" and item.options[-1].label == "Never"
    assert "long old sentence" not in item.model_dump_json() and "Telegram chat" not in item.title


def test_answers(bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    item = offered(bank, hit, episode="ep_1", now=NOW)
    fm = markdown_parser.parse(item).frontmatter
    paths = chat_follow.answer(bank, item, fm, "not_now", now=NOW)
    assert not item.exists() and paths[0].startswith("inbox/")
    rec = chat_follow.load(bank)["follows"]["whatsapp:zed-example"]
    assert rec["state"] == "declined"
    # Not now: not asked again within a week, asked again after.
    assert chat_follow.raise_requests(bank, [hit], set(), now=NOW + timedelta(days=3)).noticed == []
    item = offered(bank, hit, now=NOW + timedelta(days=8))
    chat_follow.answer(bank, item, markdown_parser.parse(item).frontmatter, "never", now=NOW + timedelta(days=8))
    assert chat_follow.raise_requests(bank, [hit], set(), now=NOW + timedelta(days=90)).noticed == []


def test_allow_all_approves_without_a_question(bank):
    chat_follow.set_allow_all(bank, "whatsapp", True)
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    chat_follow.raise_requests(bank, [hit], set(), now=NOW)
    chat_follow.settle_notice(bank, "whatsapp:zed-example", True, now=NOW)
    assert not list((bank / "inbox").glob("inbox-*.md"))
    rec = chat_follow.load(bank)["follows"]["whatsapp:zed-example"]
    assert rec["state"] == "approved" and rec["decided_by"] == "allow_all"
    assert rec["duration"] == "week" and rec["until"] == (NOW + timedelta(days=7)).isoformat(timespec="seconds")


def test_a_quiet_chat_is_dropped_without_asking_and_looked_at_again_on_a_later_mention(bank):
    """Owner 2026-12-21: a sentence about something said once, long ago, raised an offer to follow a silent chat."""
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    key = "whatsapp:zed-example"
    for allow_all in (False, True):               # "allow all" follows no quiet chat either
        chat_follow.set_allow_all(bank, "whatsapp", allow_all)
        assert chat_follow.raise_requests(bank, [hit], set(), now=NOW).noticed == [key]
        assert chat_follow.raise_requests(bank, [hit], set(), now=NOW).noticed == [], "one look is enough"
        chat_follow.settle_notice(bank, key, False, now=NOW)
        assert chat_follow.load(bank)["follows"][key]["state"] == "quiet"
        assert not list((bank / "inbox").glob("inbox-*.md"))
        with pytest.raises(chat_follow.FollowError):
            chat_follow.settle_notice(bank, key, True, now=NOW)
    # A question nobody answered goes when its chat does.
    chat_follow.set_allow_all(bank, "whatsapp", False)
    item = offered(bank, hit, now=NOW)
    assert chat_follow.settle_notice(bank, key, True, now=NOW) == [] and item.exists()
    paths = chat_follow.settle_notice(bank, key, False, now=NOW + timedelta(days=20))
    assert not item.exists() and paths[0] == f"inbox/{item.name}"


def test_a_notice_nobody_looked_at_in_a_week_is_no_longer_offered(bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "telegram", "said")
    chat_follow.raise_requests(bank, [hit], set(), now=NOW)
    rec = chat_follow.load(bank)["follows"]["telegram:zed-example"]
    late = NOW + timedelta(days=7)
    assert chat_follow.notice_waits(rec, NOW + timedelta(days=6)) and not chat_follow.notice_waits(rec, late)
    assert chat_follow.raise_requests(bank, [hit], set(), now=late).noticed == ["telegram:zed-example"]


# --- Follow and stop -----------------------------------------------------------------------------------------------


def _approved(bank, source="whatsapp"):
    hit = chat_follow.Hit("zed-example", "Zed Example", source, "said")
    item = offered(bank, hit, now=NOW)
    chat_follow.answer(bank, item, markdown_parser.parse(item).frontmatter, "yes", now=NOW)
    return f"{source}:zed-example"


def test_follow_ticks_and_reads_back_two_weeks_then_stop_keeps_the_record(bank):
    key = _approved(bank)
    with pytest.raises(chat_follow.FollowError):
        chat_follow.follow_chat(bank, "whatsapp:mara-quill", CHAT)
    chat_follow.follow_chat(bank, key, CHAT, "Zed", now=NOW)
    entry = chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]
    assert entry["ticked"] and entry["follow"]["key"] == key
    assert entry["reads_from"] == (NOW - timedelta(days=14)).isoformat(timespec="seconds")
    assert chat_follow.rows(bank)[0]["state"] == "following"
    paths, rec = chat_follow.stop(bank, key, now=NOW + timedelta(days=1))
    entry = chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]
    assert not entry["ticked"] and "follow" not in entry and rec["stopped_why"] == "person"
    assert "sources/whatsapp.json" in paths


def test_a_chat_ticked_before_stays_ticked_after_the_follow(bank):
    chat_live.update_settings(bank, whatsapp_source.SPEC, {"id": CHAT, "ticked": True, "history": True})
    key = _approved(bank)
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    entry = chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]
    assert entry["reads_from"] == chat_live.EPOCH          # the person's own history ask is never narrowed
    chat_follow.stop(bank, key, now=NOW)
    assert chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]["ticked"]


def test_a_follow_ends_when_the_time_granted_has_passed_and_never_before(bank):
    key = _approved(bank)                     # the legacy "yes": a week
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    week = NOW + timedelta(days=7)
    # No quiet rule: days with no message and no mention end nothing early.
    assert chat_follow.due_keys(bank, week - timedelta(seconds=1)) == []
    assert chat_follow.due_keys(bank, week) == [(key, "ended")]
    chat_follow.tend(bank, week)
    rec = chat_follow.load(bank)["follows"][key]
    assert rec["state"] == "stopped" and rec["stopped_why"] == "ended"
    assert not chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]["ticked"]
    # Its time ran out: a new mention with the source asks again.
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    assert chat_follow.raise_requests(bank, [hit], set(), now=week + timedelta(days=1)).noticed == [key]


def test_the_lengths_and_their_ends(bank):
    end = chat_follow.end_for
    assert end("week", now=NOW) == ("week", (NOW + timedelta(days=7)).isoformat(timespec="seconds"))
    assert end("month", now=NOW) == ("month", (NOW + timedelta(days=30)).isoformat(timespec="seconds"))
    assert end("yes", now=NOW)[0] == "week", "the legacy yes counts as a week"
    assert end("always", now=NOW) == ("always", None)
    evening = "2026-11-30T23:59:59-05:00"
    assert end("today", evening, now=NOW) == ("today", "2026-12-01T04:59:59+00:00")
    assert end("today", now=NOW)[1] == (NOW + timedelta(hours=24)).isoformat(timespec="seconds"), "no end: a day on"
    assert end("today", "2026-11-30T10:00:00+00:00", now=NOW)[1] == (NOW + timedelta(hours=24)).isoformat(
        timespec="seconds"), "an end already past falls back too"
    assert end("until", "2026-12-24T22:00:00+01:00", now=NOW) == ("until", "2026-12-24T21:00:00+00:00")
    for bad in (None, "", "tomorrow", "2026-11-29T10:00:00+00:00", "2026-12-24T22:00:00"):
        with pytest.raises(ValueError):
            end("until", bad, now=NOW)
    with pytest.raises(ValueError):
        end("forever", now=NOW)


def test_an_answer_stores_the_length_and_the_tick_carries_it(bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    item = offered(bank, hit, now=NOW)
    chat_follow.answer(bank, item, markdown_parser.parse(item).frontmatter, "month", now=NOW)
    key = "whatsapp:zed-example"
    rec = chat_follow.load(bank)["follows"][key]
    assert rec["state"] == "approved" and rec["duration"] == "month"
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    follow = chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]["follow"]
    assert follow["duration"] == "month" and follow["until"] == rec["until"]
    row = chat_follow.rows(bank)[0]
    assert row["duration"] == "month" and row["until"] == rec["until"]


def test_always_has_no_end_and_is_never_ended_by_time(bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    item = offered(bank, hit, now=NOW)
    chat_follow.answer(bank, item, markdown_parser.parse(item).frontmatter, "always", now=NOW)
    chat_follow.follow_chat(bank, "whatsapp:zed-example", CHAT, now=NOW)
    assert chat_follow.rows(bank)[0]["until"] is None
    assert chat_follow.due_keys(bank, NOW + timedelta(days=3650)) == []


def test_until_without_a_future_end_is_refused_and_changes_nothing(bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    item = offered(bank, hit, now=NOW)
    with pytest.raises(ValueError):
        chat_follow.answer(bank, item, markdown_parser.parse(item).frontmatter, "until", now=NOW)
    assert item.exists() and chat_follow.load(bank)["follows"]["whatsapp:zed-example"]["state"] == "asked"


def test_extend_moves_the_end_on_the_request_and_the_tick(bank):
    key = _approved(bank)
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    paths = chat_follow.extend(bank, key, "month", now=NOW + timedelta(days=5))
    assert "sources/whatsapp.json" in paths
    month = (NOW + timedelta(days=35)).isoformat(timespec="seconds")
    assert chat_follow.load(bank)["follows"][key]["until"] == month
    assert chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]["follow"]["until"] == month
    assert chat_follow.due_keys(bank, NOW + timedelta(days=8)) == [], "the week it was first granted no longer ends it"
    chat_follow.extend(bank, key, "always", now=NOW)
    assert chat_follow.rows(bank)[0]["until"] is None
    with pytest.raises(ValueError):
        chat_follow.extend(bank, key, "until", "2020-01-01T00:00:00+00:00", now=NOW)
    chat_follow.stop(bank, key, now=NOW)
    with pytest.raises(chat_follow.FollowError):
        chat_follow.extend(bank, key, "week", now=NOW)


def test_a_request_from_before_the_choice_counts_as_a_week_from_when_it_was_allowed(bank):
    key = _approved(bank)
    data = chat_follow.load(bank)
    for k in ("duration", "until"):
        data["follows"][key].pop(k, None)
    chat_follow._save(bank, data)
    row = chat_follow.rows(bank)[0]
    assert row["duration"] == "week" and row["until"] == (NOW + timedelta(days=7)).isoformat(timespec="seconds")
    assert chat_follow.due_keys(bank, NOW + timedelta(days=7)) == [(key, "ended")]


def test_earlier_messages_open_a_followed_chat_to_its_start(bank):
    for source in ("whatsapp", "imessage"):
        key = _approved(bank, source)
        with pytest.raises(chat_follow.FollowError):
            chat_follow.read_earlier(bank, key)            # nothing is opened before it is followed
        chat_follow.follow_chat(bank, key, CHAT, now=NOW)
        chat_follow.read_earlier(bank, key)
        assert chat_follow.load(bank)["follows"][key]["reads_from"] == chat_live.EPOCH
    entry = chat_live.load_settings(bank, whatsapp_source.SPEC)["conversations"][CHAT]
    assert entry["reads_from"] == entry["follow"]["reads_from"] == chat_live.EPOCH
    # Messages' own ingest drops what is older than the follow's window: open now, whatever its age.
    assert messages_source.load_settings(bank)["conversations"][CHAT]["follow"]["reads_from"] == chat_live.EPOCH
    key = _approved(bank, "telegram")
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    with pytest.raises(chat_follow.FollowError):
        chat_follow.read_earlier(bank, key)


def test_the_persons_untick_ends_the_follow(bank):
    key = _approved(bank)
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    chat_live.update_settings(bank, whatsapp_source.SPEC, {"id": CHAT, "ticked": False})
    assert chat_follow.rows(bank)[0]["state"] == "stopped"
    assert chat_follow.due_keys(bank, NOW) == [(key, "unticked")]


def test_messages_follow_drops_what_is_older_than_the_window(bank):
    key = _approved(bank, "imessage")
    cid = "ab" * 12
    chat_follow.follow_chat(bank, key, cid, now=NOW)
    entry = messages_source.load_settings(bank)["conversations"][cid]
    assert entry["ticked"] and entry["follow"]["reads_from"]
    apple = 978_307_200

    def row(guid, at, text):
        return {"guid": guid, "date": int((at.timestamp() - apple) * 1e9), "is_from_me": 1, "text": text}

    out = messages_source.ingest(bank, {"conversation": {"id": cid, "name": "Zed"}, "messages": [
        row("g-old", NOW - timedelta(days=30), "too old"), row("g-new", NOW - timedelta(days=2), "in the window")]})
    assert out["kept"] == 1


# --- Routes and the inbox ------------------------------------------------------------------------------------------


@pytest.fixture
def client(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_routes_and_the_person_only_answer(client, bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    item_id = offered(bank, hit, now=NOW).stem
    bank_index.invalidate()
    refused = client.post(f"/inbox/{item_id}/resolve", json={"action": "resolve", "optionKey": "week", "via": "agent"})
    assert refused.status_code == 403
    bad = client.post(f"/inbox/{item_id}/resolve", json={"action": "resolve", "optionKey": "until"})
    assert bad.status_code == 400, "until takes the person's own future end"
    soon = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(timespec="seconds")
    assert client.post(f"/inbox/{item_id}/resolve", json={"action": "resolve", "optionKey": "until",
                                                           "answer": soon}).status_code == 200
    listed = client.get("/sources/chat-follow").json()
    row = listed["follows"][0]
    assert row["duration"] == "until" and row["until"] == soon
    assert row["state"] == "approved" and "Zeddy" in row["names"] and listed["allowAll"] == {"whatsapp": False,
                                                                                               "imessage": False}
    key = row["key"]
    assert client.post(f"/sources/chat-follow/{key}/unmatched").json()["follows"][0]["state"] == "no_chat"
    after = client.post(f"/sources/chat-follow/{key}/chat", json={"id": CHAT, "name": "Zed"}).json()
    assert after["follows"][0]["state"] == "following" and after["follows"][0]["conversation"] == CHAT
    assert client.post(f"/sources/chat-follow/{key}/extend", json={"duration": "until"}).status_code == 400
    longer = client.post(f"/sources/chat-follow/{key}/extend", json={"duration": "month"}).json()["follows"][0]
    assert longer["duration"] == "month" and longer["until"] > soon
    assert client.post(f"/sources/chat-follow/{key}/stop").json()["follows"][0]["state"] == "stopped"
    assert client.post(f"/sources/chat-follow/{key}/extend", json={"duration": "week"}).status_code == 409
    assert client.put("/sources/chat-follow/allow-all", json={"source": "telegram", "on": True}).status_code == 422
    assert client.put("/sources/chat-follow/allow-all",
                      json={"source": "whatsapp", "on": True}).json()["allowAll"]["whatsapp"] is True


def test_the_app_looks_before_anything_is_asked(client, bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    chat_follow.raise_requests(bank, [hit], set())
    listed = client.get("/sources/chat-follow").json()
    assert listed["follows"] == [] and "Zeddy" in listed["noticed"][0]["names"]
    key = listed["noticed"][0]["key"]
    after = client.post(f"/sources/chat-follow/{key}/live", json={"live": True}).json()
    assert after["noticed"] == [] and after["follows"][0]["state"] == "asked" and after["follows"][0]["names"]
    after = client.post(f"/sources/chat-follow/{key}/live", json={"live": False}).json()
    assert after["noticed"] == [] and after["follows"] == []
    assert client.post(f"/sources/chat-follow/{key}/live", json={"live": True}).status_code == 409
    assert client.post(f"/sources/chat-follow/{key}/earlier").status_code == 409


def test_a_capture_queues_the_follow_read_on_its_own_switch(bank, monkeypatch):
    from api.services import awake_read

    awake_read.QUEUE.jobs.clear()
    monkeypatch.setenv("CICADA_AWAKE_READ", "off")
    awake_read.queue_follow(bank, "ep_1", status="created")
    assert [k[2] for k in awake_read.QUEUE.jobs] == ["follow"]
    awake_read.QUEUE.jobs.clear()
    monkeypatch.setenv("CICADA_CHAT_FOLLOW", "off")
    awake_read.queue_follow(bank, "ep_1", status="created")
    assert awake_read.QUEUE.jobs == {}
