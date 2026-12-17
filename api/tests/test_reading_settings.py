"""G166 (spec §7.2, ruling 14 amended 2026-09-30) — the person's reading settings: a machine
file outside every bank, a versioned acknowledgement before the switch, and per-site
permissions that start empty and are granted only for a site Cicada's reader could not read."""
from __future__ import annotations

import json
from datetime import date

import pytest

from api.services import reading_settings
from api.tests._modes import has_mode


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))


def test_the_default_is_off_and_empty():
    snap = reading_settings.snapshot()
    assert snap == {"agentEnabled": False, "allowedSites": {}, "ackedAt": None, "ackCurrent": False,
                    "exploreSignedIn": True, "neverExplore": {},
                    "youtubeLists": {"watchLater": False, "history": False, "playlists": False, "liked": False},   # G71: every list off by default
                    "savedLists": {"x": False, "x-likes": False, "x-reposts": False, "x-following": False, "instagram": False, "instagram-likes": False, "linkedin": False, "linkedin-connections": False, "reddit": False, "reddit-upvoted": False, "pinterest": False, "tiktok": False, "spotify": False, "goodreads": False},   # G206: all three off
                    "youtubeListsOff": {"watchLater": False, "history": False, "playlists": False, "liked": False},   # 2026-10-26: no off on record
                    "savedListsOff": {"x": False, "x-likes": False, "x-reposts": False, "x-following": False, "instagram": False, "instagram-likes": False, "linkedin": False, "linkedin-connections": False, "reddit": False, "reddit-upvoted": False, "pinterest": False, "tiktok": False, "spotify": False, "goodreads": False},
                    # G89 (2026-11-04): the Substack lists, off until the person turns one on.
                    "substackLists": {"saved": False, "liked": False, "history": False, "subscriptions": False},
                    "substackListsOff": {"saved": False, "liked": False, "history": False, "subscriptions": False}}
    assert not reading_settings.path().exists(), "reading never creates the file"


def test_turning_on_needs_the_acknowledgement():
    with pytest.raises(reading_settings.SettingsError) as err:
        reading_settings.update(agent_enabled_=True)
    assert "I understand" in str(err.value)
    assert reading_settings.agent_enabled() is False and not reading_settings.path().exists()


def test_the_acknowledgement_can_ride_the_same_call_and_is_dated():
    snap = reading_settings.update(agent_enabled_=True, acknowledge=True, today=date(2026, 9, 29))
    assert snap["agentEnabled"] is True and snap["ackedAt"] == "2026-09-29" and snap["ackCurrent"] is True
    data = json.loads(reading_settings.path().read_text())
    assert data["agent_ack"] == {"date": "2026-09-29", "v": reading_settings.ACK_VERSION}
    assert has_mode(reading_settings.path(), 0o600)


def test_a_new_wording_asks_again(monkeypatch):
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    monkeypatch.setattr(reading_settings, "ACK_VERSION", reading_settings.ACK_VERSION + 1)
    assert reading_settings.ack_current() is False
    assert reading_settings.agent_enabled() is False, "an old acknowledgement no longer counts"
    with pytest.raises(reading_settings.SettingsError):
        reading_settings.update(agent_enabled_=True)


def test_sites_start_empty():
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    assert reading_settings.allowed_sites() == {} and reading_settings.site_allowed("linkedin") is False


def test_site_patch_stamps_and_removes():
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    snap = reading_settings.update(sites={"linkedin": True, "paperfold.io": True}, surfaced={"linkedin", "paperfold.io"},
                                   today=date(2026, 9, 30))
    assert snap["allowedSites"] == {"linkedin": "2026-09-30", "paperfold.io": "2026-09-30"}
    # a grant keeps its first day; false removes
    snap = reading_settings.update(sites={"linkedin": True, "paperfold.io": False}, today=date(2026, 10, 2))
    assert snap["allowedSites"] == {"linkedin": "2026-09-30"}
    snap = reading_settings.update(sites={"linkedin": False})
    assert snap["allowedSites"] == {} and "agent_sites" not in json.loads(reading_settings.path().read_text())


def test_bad_site_key_refuses_whole():
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    with pytest.raises(reading_settings.SettingsError) as err:
        reading_settings.update(sites={"linkedin": True, "Not A Site": True}, surfaced={"linkedin"})
    assert "Not A Site" in str(err.value)
    assert reading_settings.allowed_sites() == {}
    with pytest.raises(reading_settings.SettingsError):
        reading_settings.update(sites={"t.co": True}, surfaced={"t.co"})  # never offered, whatever


def test_a_grant_for_a_site_that_was_never_surfaced_is_refused():
    """A permission for a site nothing has asked about would be a pre-picked list through the side door."""
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    with pytest.raises(reading_settings.SettingsError) as err:
        reading_settings.update(sites={"paperfold.io": True}, surfaced={"linkedin"})
    assert "paperfold.io" in str(err.value) and "nothing to allow" in str(err.value)
    assert reading_settings.allowed_sites() == {}
    # taking one back never needs it to be surfaced
    reading_settings.update(sites={"paperfold.io": False})


def test_a_grant_counts_only_while_the_master_is_on():
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    reading_settings.update(sites={"linkedin": True}, surfaced={"linkedin"})
    assert reading_settings.site_allowed("linkedin") is True
    reading_settings.update(agent_enabled_=False)
    assert reading_settings.site_allowed("linkedin") is False
    assert reading_settings.allowed_sites() == {"linkedin": reading_settings.allowed_sites()["linkedin"]}, "kept"
    assert reading_settings.update(agent_enabled_=True)["agentEnabled"] is True, "no second sheet"
    assert reading_settings.site_allowed("linkedin") is True


def test_a_site_grant_while_off_needs_the_sheet_and_the_acknowledgement_can_ride_along():
    with pytest.raises(reading_settings.SettingsError) as err:
        reading_settings.update(sites={"linkedin": True}, surfaced={"linkedin"})
    assert "I understand" in str(err.value) and not reading_settings.path().exists()
    snap = reading_settings.update(agent_enabled_=True, acknowledge=True, sites={"linkedin": True},
                                   surfaced={"linkedin"})
    assert snap["agentEnabled"] is True and "linkedin" in snap["allowedSites"], "one call from the sheet"
    # acknowledged already: a grant is stored while the switch is off, and counts once it is on
    reading_settings.update(agent_enabled_=False)
    reading_settings.update(sites={"linkedin": False})
    snap = reading_settings.update(sites={"linkedin": True}, surfaced={"linkedin"})
    assert snap["agentEnabled"] is False and "linkedin" in snap["allowedSites"]
    assert reading_settings.site_allowed("linkedin") is False


def test_ack_version_3_re_asks_an_earlier_acknowledgement():
    # 3 (owner 2026-10-14, D3): the sheet gained the exploring paragraph, so a v2 "I understand" no longer counts.
    assert reading_settings.ACK_VERSION == 3
    reading_settings.path().parent.mkdir(parents=True, exist_ok=True)
    reading_settings.path().write_text(json.dumps({"agent": True, "agent_ack": {"date": "2026-09-29", "v": 2}}))
    assert reading_settings.ack_current() is False
    assert reading_settings.agent_enabled() is False, "the switch reads off until they read the new sheet"
    assert reading_settings.snapshot()["ackCurrent"] is False


def test_a_stale_agent_hosts_key_grants_nothing_and_is_dropped_on_write():
    reading_settings.path().parent.mkdir(parents=True, exist_ok=True)
    reading_settings.path().write_text(json.dumps({"agent": True, "agent_hosts": ["x", "linkedin"],
                                                   "agent_ack": {"date": "2026-09-29", "v": 2}}))
    assert reading_settings.allowed_sites() == {} and reading_settings.site_allowed("x") is False
    reading_settings.update(agent_enabled_=False)
    assert "agent_hosts" not in json.loads(reading_settings.path().read_text())


def test_a_hand_edited_file_grants_nothing_for_an_invalid_key():
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    data = json.loads(reading_settings.path().read_text())
    data["agent_sites"] = {"linkedin": "2026-09-30", "Bad Key": "2026-09-30", "t.co": "2026-09-30", "a/b": "x"}
    reading_settings.path().write_text(json.dumps(data))
    assert reading_settings.allowed_sites() == {"linkedin": "2026-09-30"}


def test_no_op_patch_writes_nothing():
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    reading_settings.update(sites={"linkedin": True}, surfaced={"linkedin"})
    before = reading_settings.path().stat().st_mtime_ns
    reading_settings.update(sites={"linkedin": True})
    reading_settings.update(sites={"paperfold.io": False})
    assert reading_settings.path().stat().st_mtime_ns == before


def test_the_file_is_read_on_every_call():
    """Two processes read it (the backend and the stdio server): nothing is cached."""
    reading_settings.update(agent_enabled_=True, acknowledge=True)
    assert reading_settings.agent_enabled() is True
    data = json.loads(reading_settings.path().read_text())
    data["agent"] = False
    reading_settings.path().write_text(json.dumps(data))
    assert reading_settings.agent_enabled() is False


def test_a_corrupt_file_reads_as_off():
    reading_settings.path().parent.mkdir(parents=True, exist_ok=True)
    reading_settings.path().write_text("{not json")
    assert reading_settings.snapshot()["agentEnabled"] is False


def test_reading_is_on_by_default_only_behind_the_current_sheet(tmp_path, monkeypatch):
    """Owner 2026-10-22: on by default — but nothing reads until the current first-use sheet is accepted, and the
    person's off is stored and kept."""
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    assert reading_settings.agent_enabled() is False, "no sheet accepted yet: the ack gate holds"
    reading_settings.update(acknowledge=True)
    assert reading_settings.agent_enabled() is True
    reading_settings.update(agent_enabled_=False)
    assert reading_settings.agent_enabled() is False
    reading_settings.update(agent_enabled_=True)
    assert reading_settings.agent_enabled() is True
    assert "agent" not in reading_settings._load(), "on is the default, so it is not stored"


# --- saved lists on by default (owner 2026-10-26; ruling 39's dated line) ----------------------------------------------


def _acked():
    reading_settings.update(acknowledge=True, today=date(2026, 10, 26))


def test_an_off_is_remembered_and_an_on_clears_it():
    _acked()
    snap = reading_settings.update(saved_lists_={"x": False}, youtube_lists_={"history": False},
                                   today=date(2026, 10, 26))
    assert snap["savedListsOff"]["x"] is True and snap["youtubeListsOff"]["history"] is True
    assert snap["savedLists"]["x"] is False
    snap = reading_settings.update(saved_lists_={"x": True})
    assert snap["savedLists"]["x"] is True and snap["savedListsOff"]["x"] is False


def test_an_off_needs_no_acknowledgement():
    """Onboarding's unticked lists are recorded off even when the person ticked nothing at all."""
    snap = reading_settings.update(saved_lists_={"instagram": False})
    assert snap["savedListsOff"]["instagram"] is True and not reading_settings.ack_current()


def test_defaults_turn_on_only_detected_accounts_and_only_once_acknowledged():
    assert reading_settings.apply_list_defaults(detected={"youtube", "x"}) == [], "no consent, nothing turns on"
    _acked()
    changed = reading_settings.apply_list_defaults(detected={"youtube", "x"}, today=date(2026, 10, 26))
    assert changed == ["youtube:watch_later", "youtube:history", "saved:x"]
    snap = reading_settings.snapshot()
    assert snap["youtubeLists"] == {"watchLater": True, "history": True, "playlists": False, "liked": False}
    assert snap["savedLists"] == {**{"x": False, "x-likes": False, "x-reposts": False, "x-following": False, "instagram": False, "instagram-likes": False, "linkedin": False, "linkedin-connections": False, "reddit": False, "reddit-upvoted": False, "pinterest": False, "tiktok": False, "spotify": False, "goodreads": False}, "x": True}
    assert reading_settings.saved_list_allowed("x") and reading_settings.youtube_list_allowed("history")
    assert reading_settings.apply_list_defaults(detected={"youtube", "x"}) == [], "decided once"


def test_defaults_never_override_an_explicit_off():
    _acked()
    reading_settings.update(saved_lists_={"x": False})
    reading_settings.update(saved_lists_={"linkedin": True})
    assert reading_settings.apply_list_defaults(detected={"x", "linkedin"}) == []
    assert set(reading_settings.saved_lists()) == {"linkedin"}


def test_a_default_turned_off_stays_off():
    _acked()
    reading_settings.apply_list_defaults(detected={"instagram"})
    reading_settings.update(saved_lists_={"instagram": False})
    assert reading_settings.apply_list_defaults(detected={"instagram"}) == []
    assert not reading_settings.saved_list_allowed("instagram")


def test_a_list_read_before_with_no_switch_now_was_turned_off():
    """Before 2026-10-26 an off left no record; a list an agent read that holds no on was turned off by the person."""
    _acked()
    changed = reading_settings.apply_list_defaults(detected={"youtube"}, read_before={"youtube:history"})
    assert changed == ["youtube:watch_later", "youtube:history"]
    snap = reading_settings.snapshot()
    assert snap["youtubeLists"] == {"watchLater": True, "history": False, "playlists": False, "liked": False}
    assert snap["youtubeListsOff"]["history"] is True


def test_defaults_wait_while_the_master_switch_is_off():
    _acked()
    reading_settings.update(agent_enabled_=False)
    assert reading_settings.apply_list_defaults(detected={"x"}) == []
