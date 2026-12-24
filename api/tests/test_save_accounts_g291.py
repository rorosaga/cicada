"""G291 (owner 2026-12-22: "at least know from what account it came, and showcase it with the latest pfp of that account"):
a save says which of the person's own accounts it came from, two accounts' lists never touch each other, and what nobody
named an account for stays unlabelled. Made-up accounts, placeholder names."""
from __future__ import annotations

import base64
import io
import json
import zipfile
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from _reading_fixtures import reading  # noqa: F401 — a fixture
from test_another_accounts_list_g245 import FOLDERS, Two, _days_ago
from test_folders_follow_site_g245 import SITES
from test_messages_photos import png
from test_more_lists_g245 import _episode, _on
from api import main
from api.config import get_settings
from api.services import (channel_items, list_pages, media_ingestor, save_accounts, save_folders, saved_exports, saved_items,
                          saved_lists, source_streams)

ME, WORK = "alice_example", "alpha_project"
FIRST, SECOND = range(12), range(50, 56)


def _png(tag=b"\x01"):
    return png(64, 64, tag)


class Named(Two):
    def who(self, i):
        return save_accounts.of(_episode(self.memory, self.url(i)).frontmatter, saved_lists.base_of(self.key))

    def accounts(self):
        return {a["handle"]: a["count"] for a in save_accounts.known(self.memory, saved_lists.base_of(self.key))}


def _site(reading, monkeypatch, key):
    server, memory = reading
    monkeypatch.setattr(saved_lists, "DAILY_READS", 999)
    monkeypatch.setattr(list_pages, "start_sync", lambda *a, **k: False)
    _on(key)
    return Named(server, memory, key)


@pytest.fixture(params=sorted(SITES))
def site(request, reading, monkeypatch):  # noqa: F811
    return _site(reading, monkeypatch, request.param)


@pytest.fixture
def one(reading, monkeypatch):  # noqa: F811
    return _site(reading, monkeypatch, "instagram")


def _both(site):
    site.all(FIRST, FOLDERS, handle=ME)
    site.folder("Kitchen", range(6)), site.folder("Studio", range(6, 12))
    _days_ago(site.memory, 3)
    site.next_day()
    site.all(SECOND, [{"name": "Kitchen", "id": "9", "count": 6}], handle=WORK)
    site.folder("Kitchen", SECOND)
    site.next_day()


# --- the label -----------------------------------------------------------------------------------------------------------


def test_a_save_says_which_account_it_came_from(site):
    site.all(FIRST, handle=f"@{ME}")
    assert all(site.who(i) == [ME] for i in FIRST) and site.accounts() == {ME: 12}


def test_a_list_no_account_was_named_for_stays_unlabelled(site):
    out = site.all(FIRST)
    assert all(site.who(i) == [] for i in FIRST) and site.accounts() == {}
    assert "handle" in out, "the reply asks for it"


def test_a_name_that_comes_late_in_the_read_covers_what_it_already_showed(site):
    site.all(range(6))
    site.all(range(6, 12), handle=ME, continues=True)
    assert all(site.who(i) == [ME] for i in FIRST)


def test_a_second_account_named_late_in_its_read_is_still_the_second(site):
    site.all(FIRST, FOLDERS, handle=ME)
    _days_ago(site.memory, 3)
    site.next_day()
    site.all(range(50, 53))
    site.all(range(53, 56), handle=WORK, continues=True)
    assert site.accounts() == {ME: 12, WORK: 6} and site.gone(FIRST) == []


def test_a_slow_first_call_does_not_make_the_second_account_the_first_renamed(one):
    """The read's start is noted after its saves are written, so on a busy machine they are older than it."""
    one.all(FIRST, FOLDERS, handle=ME)
    _days_ago(one.memory, 3)
    one.next_day()
    one.all(range(50, 53))
    with saved_lists._locked() as data:
        held = data["banks"][saved_lists._bank_key(one.memory)][one.key]["pass"]
        held["started"] = (datetime.fromisoformat(held["started"]) + timedelta(seconds=20)).isoformat()
    one.all(range(53, 56), handle=WORK, continues=True)
    assert one.accounts() == {ME: 12, WORK: 6} and one.gone(FIRST) == []


def test_what_was_kept_before_names_were_is_named_only_when_a_read_shows_it(site):
    site.all(FIRST)
    site.next_day()
    site.all(range(4), handle=ME)
    assert [i for i in FIRST if site.who(i)] == [0, 1, 2, 3], "never guessed for the rest"


# --- two accounts ----------------------------------------------------------------------------------------------------------


def test_two_accounts_lists_never_touch_each_other(site):
    _both(site)
    assert site.accounts() == {ME: 12, WORK: 6}
    assert site.gone([*FIRST, *SECOND]) == []
    assert all("Kitchen" in site.of(i) for i in [*range(6), *SECOND]) and all("Studio" in site.of(i) for i in range(6, 12))
    # Back on the first account: its folders are read against its own saves, and what left it alone has left.
    for _ in range(2):
        site.all(range(11), FOLDERS, handle=ME)
        site.folder("Kitchen", range(5))
        site.next_day()
    assert "Kitchen" not in site.of(5) and all("Kitchen" in site.of(i) for i in SECOND)
    assert site.gone(SECOND) == [] and site.gone(FIRST) == [11]


def test_a_save_on_both_accounts_stays_until_it_leaves_both(site):
    _both(site)
    site.all([*SECOND, 0], handle=WORK)
    site.next_day()
    assert sorted(site.who(0)) == sorted([ME, WORK])
    for _ in range(2):
        site.all(range(1, 12), handle=ME)
        site.next_day()
    assert site.gone([0]) == [] and site.who(0) == [WORK]


def test_an_account_renamed_on_its_site_is_one_account(site):
    site.all(FIRST, handle=ME)
    assert save_accounts.store_picture(site.memory, site.key, ME, _png()) == "stored"
    site.next_day()
    site.all(FIRST, handle="alice_new_name")
    assert site.accounts() == {"alice_new_name": 12} and site.gone(FIRST) == []
    assert save_accounts.picture(site.memory, site.key, "alice_new_name") and not save_accounts.picture(site.memory, site.key, ME)


def test_a_wall_named_by_another_account_moves_nothing(one):
    _both(one)
    from test_more_lists_g245 import _record

    _record(one.server, one.key, outcome="needs_login", handle="someone_else")
    assert one.accounts() == {ME: 12, WORK: 6} and saved_lists.last(one.memory, one.key)["handle"] == WORK


# --- its picture -------------------------------------------------------------------------------------------------------------


def test_the_newest_picture_is_the_one_kept_and_only_for_an_account_he_has(one):
    one.all(FIRST, handle=ME)
    store = lambda data, who=ME: save_accounts.store_picture(one.memory, one.key, who, data)  # noqa: E731
    assert [store(_png()), store(_png()), store(_png(b"\x02"))] == ["stored", "same", "stored"]
    assert store(b"<html>") == "not_an_image" and store(_png(), "bob_example") == "not_an_account"
    root = save_accounts._root(one.memory)
    assert len([p for p in root.iterdir() if p.suffix != ".json"]) == 1, "the last one is not kept"
    assert one.memory not in root.parents, "outside the memory"


@pytest.fixture
def client(one, monkeypatch):
    _both(one)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(one.memory))
    get_settings.cache_clear()
    with TestClient(main.app) as c:
        yield c
    get_settings.cache_clear()


def test_the_page_shows_each_account_filters_by_it_and_serves_its_picture(one, client):
    sent = client.post("/sources/saved/tiles", json={"accounts": [
        {"platform": "instagram", "account": WORK, "image": base64.b64encode(_png()).decode()}]})
    assert sent.json() == {"counts": {}, "accountCounts": {"stored": 1}}
    row = next(s for s in client.get("/sources/streams").json()["sources"] if s["id"] == "instagram")
    accounts = {a["handle"]: a for a in row["accounts"]}
    assert accounts[ME]["count"] == 12 and accounts[ME]["picture"] is None and accounts[WORK]["name"] == f"@{WORK}"
    got = client.get(accounts[WORK]["picture"])
    assert got.status_code == 200 and got.headers["content-type"].startswith("image/")
    assert client.get(accounts[WORK]["picture"], headers={"If-None-Match": got.headers["etag"]}).status_code == 304
    assert client.get("/sources/accounts/picture", params={"site": "instagram", "handle": "../../x"}).status_code == 404

    page = client.get("/saved/items", params={"source": "instagram"})
    assert {a["handle"]: a["count"] for a in page.json()["accounts"]} == {ME: 12, WORK: 6}
    assert {tuple(i["savedFrom"]) for i in page.json()["items"]} == {(f"@{ME}",), (f"@{WORK}",)}
    mine = client.get("/saved/items", params={"source": "instagram", "account": WORK}).json()
    assert mine["total"] == 6 and {a["handle"] for a in mine["accounts"]} == {ME, WORK}, "the others stay to choose"
    assert client.get("/saved/items", params={"account": WORK}).status_code == 404
    save_accounts.store_picture(one.memory, "instagram", ME, _png())
    assert client.get("/saved/items", params={"source": "instagram"},
                      headers={"If-None-Match": page.headers["etag"]}).status_code == 200
    listed = client.get("/sources/channels/instagram/items", params={"account": ME}).json()
    assert listed["total"] == 12 and listed["items"][0]["savedFrom"] == [f"@{ME}"]


def test_with_one_account_nothing_extra_is_said(one):
    one.all(FIRST, handle=ME)
    body = saved_items.read(one.memory, saved_items.SavedFilter(source="instagram"))
    assert body["accounts"] == [] and all("savedFrom" not in i for i in body["items"])
    assert all("savedFrom" not in i for i in channel_items.items(one.memory, "instagram")["items"])
    row = next(s for s in source_streams.build(one.memory, channels=[])["sources"] if s["id"] == "instagram")
    assert [a["handle"] for a in row["accounts"]] == [ME]


# --- exports -----------------------------------------------------------------------------------------------------------------


def _x_like(n):
    return b"window.YTD.like.part0 = " + json.dumps([{"like": {
        "tweetId": str(1000 + n), "fullText": f"words {n}", "expandedUrl": f"https://x.com/i/web/status/{1000 + n}"}}]).encode()


X_ACCOUNT = b"window.YTD.account.part0 = " + json.dumps([{"account": {
    "email": "alice@example.com", "username": ME, "accountId": "1", "accountDisplayName": "Alice Example"}}]).encode()


def test_an_export_says_whose_it_is_and_nothing_else_of_it_is_kept():
    members = [("data/account.js", len(X_ACCOUNT), lambda: X_ACCOUNT), ("data/like.js", 99, lambda: _x_like(1))]
    out = saved_exports.parse_members(members)
    assert [i.account for i in out.items] == [ME] and "alice@example.com" not in repr(out)
    two = members + [("other/account.js", 99, lambda: X_ACCOUNT.replace(ME.encode(), b"bob_example"))]
    assert [i.account for i in saved_exports.parse_members(two).items] == [None], "two accounts' files: not guessed"
    assert [i.account for i in saved_exports.parse_members(members[1:]).items] == [None]


@pytest.mark.parametrize("path,data,said", [
    ("personal_information/personal_information.json", {"profile_user": [{"string_map_data": {
        "Email": {"value": "alice@example.com"}, "Username": {"value": ME}}}]}, ("instagram", ME)),
    ("user_data_tiktok.json", {"Profile": {"Profile Information": {"ProfileMap": {"userName": ME}}}}, ("tiktok", ME)),
    ("user_data_tiktok.json", {"Profile": {}}, None),
    ("statistics.csv", "statistic,value\naccount name,alice_example\nemail address,alice@example.com\n", ("reddit", ME)),
    ("account.js", "window.YTD.account.part0 = [", None),
])
def test_each_sites_own_account_file(path, data, said):
    raw = data if isinstance(data, str) else json.dumps(data)
    assert save_accounts.from_export(path, raw.encode()) == said


def test_an_export_labels_new_saves_and_the_ones_already_held(tmp_path):
    for folder in ("episodes", "entities"):
        (tmp_path / folder).mkdir()
    item = lambda account: media_ingestor.RawItem(url="https://x.com/i/web/status/1001", origin=saved_lists.PLATFORMS["x"].origin,  # noqa: E731
                                                  defer_enrich=True, account=account)
    idx = media_ingestor.load_url_index(tmp_path)
    media_ingestor.write_prepared(media_ingestor.PreparedItem(item(None), None), tmp_path, idx)
    assert save_accounts.known(tmp_path, "x") == []
    assert len(media_ingestor.add_accounts(tmp_path, [item(ME)], idx)) == 1
    assert media_ingestor.add_accounts(tmp_path, [item(ME)], idx) == []
    assert [a["count"] for a in save_accounts.known(tmp_path, "x")] == [1]


def test_a_chat_export_says_which_account_it_is():
    from api.routers import intake

    chats = [{"uuid": "c1", "name": "A chat", "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z",
              "chat_messages": [{"uuid": "m1", "sender": "human", "text": "hello there", "created_at": "2026-12-01T10:00:00Z"}]}]
    def parsed(users):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("conversations.json", json.dumps(chats))
            z.writestr("users.json", json.dumps(users))
        return intake._parse_zip(out.getvalue())
    one = parsed([{"uuid": "u", "full_name": "Alice Example", "email_address": "alice@example.com",
                   "verified_phone_number": "+15550100"}])
    assert [e.get("account") for e in one.episodes] == ["alice@example.com"]
    assert "Alice Example" not in repr(one.episodes) and "5550100" not in repr(one.episodes)
    team = parsed([{"email_address": "alice@example.com"}, {"email_address": "bob@example.com"}])
    assert [e.get("account") for e in team.episodes] == [None]


def test_a_saves_own_page_says_the_account_only_where_there_are_several(one, client):
    page = lambda i: client.get(f"/entities/{_media_id(one, i)}").json()["media"]["savedFrom"]  # noqa: E731
    assert page(0) == [f"@{ME}"] and page(50) == [f"@{WORK}"]


def _media_id(site, i):
    from test_more_lists_g245 import _entry

    return _entry(site.memory, site.url(i))["media_entity_id"]
