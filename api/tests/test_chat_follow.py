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


def test_one_question_per_person_and_source_with_no_message_words(bank):
    episode(bank, "ep_1", "user: Zed Example on WhatsApp keeps asking about the contract clause 7\n")
    assert chat_follow.after_capture(bank, "ep_1") == "raised"
    items = list((bank / "inbox").glob("inbox-*.md"))
    assert len(items) == 1
    fm = markdown_parser.parse(items[0]).frontmatter
    assert fm["kind"] == "chat_follow" and fm["entity_id"] == "zed-example" and fm["source"] == "whatsapp"
    assert fm["title"] == "Read your WhatsApp chat with Zed Example?"
    assert "clause" not in items[0].read_text()
    assert [o["key"] for o in fm["options"]] == ["yes", "not_now", "never"]
    # The same mention again asks nothing new.
    episode(bank, "ep_2", "user: Zed Example on WhatsApp again\n")
    bank_index.invalidate()
    chat_follow.after_capture(bank, "ep_2")
    assert len(list((bank / "inbox").glob("inbox-*.md"))) == 1
    assert chat_follow.load(bank)["follows"]["whatsapp:zed-example"]["state"] == "asked"


def test_telegram_asks_for_the_other_persons_agreement(bank):
    title, question, options = chat_follow.question_words("Zed Example", "telegram")
    assert "agreed" in question and options[0]["label"] == "Yes, Zed Example agreed"
    with pytest.raises(chat_follow.FollowError):
        chat_follow.set_allow_all(bank, "telegram", True)


def test_answers(bank):
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    raised = chat_follow.raise_requests(bank, [hit], set(), episode="ep_1", now=NOW)
    item = bank / raised.paths[0]
    fm = markdown_parser.parse(item).frontmatter
    paths = chat_follow.answer(bank, item, fm, "not_now", now=NOW)
    assert not item.exists() and paths[0].startswith("inbox/")
    rec = chat_follow.load(bank)["follows"]["whatsapp:zed-example"]
    assert rec["state"] == "declined"
    # Not now: not asked again within a week, asked again after.
    assert chat_follow.raise_requests(bank, [hit], set(), now=NOW + timedelta(days=3)).asked == []
    again = chat_follow.raise_requests(bank, [hit], set(), now=NOW + timedelta(days=8))
    assert again.asked == ["whatsapp:zed-example"]
    item = bank / again.paths[0]
    chat_follow.answer(bank, item, markdown_parser.parse(item).frontmatter, "never", now=NOW + timedelta(days=8))
    assert chat_follow.raise_requests(bank, [hit], set(), now=NOW + timedelta(days=90)).asked == []


def test_allow_all_approves_without_a_question(bank):
    chat_follow.set_allow_all(bank, "whatsapp", True)
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    raised = chat_follow.raise_requests(bank, [hit], set(), now=NOW)
    assert raised.approved == ["whatsapp:zed-example"] and not list((bank / "inbox").glob("inbox-*.md"))
    rec = chat_follow.load(bank)["follows"]["whatsapp:zed-example"]
    assert rec["state"] == "approved" and rec["decided_by"] == "allow_all"


# --- Follow and stop -----------------------------------------------------------------------------------------------


def _approved(bank, source="whatsapp"):
    hit = chat_follow.Hit("zed-example", "Zed Example", source, "said")
    raised = chat_follow.raise_requests(bank, [hit], set(), now=NOW)
    item = bank / raised.paths[0]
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


def test_quiet_and_unticked_stops(bank):
    key = _approved(bank)
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    assert chat_follow.quiet_keys(bank, NOW + timedelta(days=6)) == []
    # A mention of the person in a captured conversation keeps it live.
    chat_follow.raise_requests(bank, [], {"zed-example"}, now=NOW + timedelta(days=5))
    assert chat_follow.quiet_keys(bank, NOW + timedelta(days=11)) == []
    assert chat_follow.quiet_keys(bank, NOW + timedelta(days=12)) == [(key, "quiet")]
    chat_follow.tend(bank, NOW + timedelta(days=12))
    rec = chat_follow.load(bank)["follows"][key]
    assert rec["state"] == "stopped" and rec["stopped_why"] == "quiet"
    # Quiet-stopped, a new mention with the source asks again at once.
    hit = chat_follow.Hit("zed-example", "Zed Example", "whatsapp", "said")
    assert chat_follow.raise_requests(bank, [hit], set(), now=NOW + timedelta(days=13)).asked == [key]


def test_the_persons_untick_ends_the_follow(bank):
    key = _approved(bank)
    chat_follow.follow_chat(bank, key, CHAT, now=NOW)
    chat_live.update_settings(bank, whatsapp_source.SPEC, {"id": CHAT, "ticked": False})
    assert chat_follow.rows(bank)[0]["state"] == "stopped"
    assert chat_follow.quiet_keys(bank, NOW) == [(key, "unticked")]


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
    raised = chat_follow.raise_requests(bank, [hit], set(), now=NOW)
    item_id = raised.paths[0].removeprefix("inbox/").removesuffix(".md")
    bank_index.invalidate()
    refused = client.post(f"/inbox/{item_id}/resolve", json={"action": "resolve", "optionKey": "yes", "via": "agent"})
    assert refused.status_code == 403
    assert client.post(f"/inbox/{item_id}/resolve", json={"action": "resolve", "optionKey": "yes"}).status_code == 200
    listed = client.get("/sources/chat-follow").json()
    row = listed["follows"][0]
    assert row["state"] == "approved" and "Zeddy" in row["names"] and listed["allowAll"] == {"whatsapp": False,
                                                                                               "imessage": False}
    key = row["key"]
    assert client.post(f"/sources/chat-follow/{key}/unmatched").json()["follows"][0]["state"] == "no_chat"
    after = client.post(f"/sources/chat-follow/{key}/chat", json={"id": CHAT, "name": "Zed"}).json()
    assert after["follows"][0]["state"] == "following" and after["follows"][0]["conversation"] == CHAT
    assert client.post(f"/sources/chat-follow/{key}/stop").json()["follows"][0]["state"] == "stopped"
    assert client.put("/sources/chat-follow/allow-all", json={"source": "telegram", "on": True}).status_code == 422
    assert client.put("/sources/chat-follow/allow-all",
                      json={"source": "whatsapp", "on": True}).json()["allowAll"]["whatsapp"] is True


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
