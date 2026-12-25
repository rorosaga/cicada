"""Capture-channel derivation for ``GET /sources/channels`` (G62).

One list the Capture page can render from, derived from **persisted state
only** — never from the transient result of a button press:

* ``rss`` / ``calendar``  -> the subscription registries are non-empty
* ``chrome-bookmarks`` / ``safari-bookmarks`` / ``safari-tabs`` / ``notes``
  -> a ``sync_state.json`` entry exists (the two browser rows also read the
  legacy combined ``bookmarks`` entry, R4)
* ``telegram``            -> ``CICADA_TELEGRAM_BOT_TOKEN`` is configured
* ``chat-export:*`` / ``files`` -> origin counts / the saved-URL index
* ``folder:<id>`` -> one row per registered folder (G133), appended after the
  fixed ids (R-LS25)
* ``calendar-local`` -> Apple Calendar through EventKit (G142), always listed,
  appended after the fixed ids
* ``<browser>-bookmarks`` for Brave, Vivaldi, Comet, Dia -> once synced (round 4, C9)
* ``chrome-tab-groups`` -> Chrome's open tab groups, once synced (round 4, G160); ``tabs`` rides ``parts``
* ``chrome-youtube-history`` -> the YouTube videos watched in Chrome, once synced (G71, 2026-10-16); ``count`` is the
  videos memory's watch history holds
* ``contacts-local`` -> macOS Contacts (G154), always listed; ``people`` rides ``parts``
* ``imessage`` -> the Messages conversations the person ticked (G179), once one is ticked or it has synced
* ``reminders-local`` -> Apple Reminders through EventKit (G219), always listed, after Contacts; whether the reader
  is on (Connect, and at least one list ticked) is this Mac's own switch, so the app's catalogue answers Off
* ``notion`` -> a Notion export imported through the one intake (G219), by origin count, like a chat export

Pure filesystem + one env flag passed in by the router. No network, no LLM,
never raises: a corrupt registry or a missing directory yields a
not-connected channel, never an error.
"""

from __future__ import annotations

from pathlib import Path

from api.services import (
    bookmark_sync,
    calendar_local,
    calendar_registry,
    contacts_local,
    feed_registry,
    folder_source,
    mail_source,
    media_ingestor,
    messages_source,
    origin_stats,
    source_overview,
    reminders_local,
    sync_state,
    tab_groups,
    watch_history,
    wispr_flow,
)
from api.services.connectors import ADAPTERS, base as connector_base

# Canonical order; the app sorts the *connected* rows by last_sync itself.
# The direct-API connector ids splice in from the shared registry (Task 15
# §1) at the position they've always occupied — between "calendar" and
# "telegram" — so adding a fourth adapter to ``ADAPTERS`` needs no edit here.
_NON_CONNECTOR_HEAD = (
    "chat-export:claude",
    "chat-export:chatgpt",
    "chat-export:gemini",
    "chrome-bookmarks",
    "safari-bookmarks",
    "safari-tabs",
    "notes",
    "rss",
    "substack-feeds",
    "calendar",
)
_NON_CONNECTOR_TAIL = (
    "telegram",
    "files",
)
CHANNEL_IDS = _NON_CONNECTOR_HEAD + tuple(ADAPTERS.keys()) + _NON_CONNECTOR_TAIL

#: Folded into `GET /sources/channels`' ETag. Bump it whenever the rows this
#: module always emits change for the same bank files — the app reloads its
#: `.channels` domain from the on-disk cache WITH its ETag, so an unchanged tag
#: 304s the old list until some component moves, which on a quiet or demo bank
#: can be never. Same rule as `graph.NODE_SHAPE` / `git_service.AUTHOR_SHAPE`;
#: "g142" is the always-listed Apple Calendar row (round 4 final review #3);
#: "r4-sources" adds `parts` and the rows that appear once synced — round 4, R-SR14;
#: "r4-contacts" is the always-listed Contacts row (G154) — its own PR, so its own bump (R-SR19);
#: "connectors-honest" (2026-10-23): a feed row is connected only while feeds are fetched, Messages only while a
#: conversation is ticked, Wispr Flow only while it is on, Telegram only once a message has arrived.
#: "g219" (2026-10-23): the always-listed Apple Reminders row and the Notion export row.
#: "book-scan" (2026-11-04): the always-listed Book scans row (G233).
#: "g89-publications" (2026-11-05): the followed Substack publications count on `substack-feeds`, out of `rss`.
#: "mail" (2026-12-01): the always-listed Apple Mail row (G155).
#: "sources-truth" (2026-11-06): `files` counts the links the person saved, not every indexed item.
#: "no-site-passwords" (2026-12-25, ruling 128): a connector with no way to connect in this build offers no `connect`.
CHANNELS_SHAPE = "no-site-passwords"


# R-S5 — there is deliberately no `_plural` here any more. It baked
# `f"{n:,}"` into every `detail` line and the app printed that verbatim, so a
# server-side `en_US` grouping ("1,035") sat in the same window as the app's
# own locale-correct one ("1.035" for a Spanish reader) — critique B1. The
# count now rides `count` + `count_noun` (the SINGULAR noun) + `count_is_delta`
# and `ChannelDetailLine.text` composes the line client-side, which is the only
# place that knows the reader's locale. `detail` keeps its non-numeric clauses
# only; a branch with nothing to count ships `count_noun: None`, so
# "0 pins · Last sync failed" is unrepresentable rather than merely unlikely.


def _short_date(iso: str | None) -> str:
    """`2026-08-29T10:00:00Z` / `2026-08-29` -> `2026-08-29`; '' when absent."""
    return (iso or "").split("T", 1)[0]


#: Round 4 (R-SR14): extra counts a sync stamps beside `count` (`sync_state`'s
#: `extra`), shipped as `parts` with a kebab key. A key not listed, a zero, a
#: bool or a non-int is not a part — the app owns the words for these four only.
PART_KEYS = ("reading_list", "favorites", "tabs", "people")


def _parts(entry: dict) -> list[dict]:
    out = []
    for key in PART_KEYS:
        value = entry.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            out.append({"key": key.replace("_", "-"), "count": value})
    return out


def _latest(values: list[str | None]) -> str | None:
    present = sorted(v for v in values if v)
    return present[-1] if present else None


#: What a subscribed feed row says while this backend does not fetch feeds (the opt-in gate, `network.md`): nothing
#: will arrive, so the row is not connected and the person reads why — never "Connected" over a poll that never runs.
#: The one action is the person's own switch (`outbound.FEEDS`), whichever way the backend was started.
FEED_FETCH_OFF = "Feeds and calendar links aren't being checked: turn on Feeds and calendars in Settings → Privacy & data."


def _subscription_channel(
    channel_id: str, label: str, records: list[dict], noun: str, *, fetch_allowed: bool = True,
) -> dict:
    count = len(records)
    last = _latest([r.get("last_polled") for r in records if isinstance(r, dict)])
    detail = None
    error = None
    if count:
        detail = f"polled {_short_date(last)}" if last else "not polled yet"
        if not fetch_allowed:
            error = FEED_FETCH_OFF
            detail = "Not checked"
    return {
        "id": channel_id,
        "label": label,
        "connected": count > 0 and fetch_allowed,
        "count": count,
        "last_sync": last,
        "last_error": error,
        "detail": detail,
        "count_noun": noun if count else None,
        # Every branch ships both keys, so a consumer never has to tell an
        # absent flag from a false one; only `_connector_channel` sets it True.
        "count_is_delta": False,
        "actions": ["poll", "manage"],
    }


def _with_substack_note(channel: dict, substack: int) -> dict:
    """The RSS row's detail names the followed Substack publications it also polls (ROR-138)."""
    if substack and channel.get("detail") and channel.get("count"):
        noun = "publication" if substack == 1 else "publications"
        channel["detail"] = f"{channel['detail']} · {substack} Substack {noun}"
    return channel


def _sync_channel(
    channel_id: str, label: str, state: dict, noun: str, *, legacy_key: str | None = None
) -> dict:
    """A local-file sync row. ``legacy_key`` (R4): the browser rows read the
    pre-split combined ``bookmarks`` entry when they have none of their own,
    so an existing bank stays "connected" until each browser syncs on its
    own — a read-time fallback, never a write to ``sync_state.json``.
    Disclosed asymmetry: until then both browser rows show the same legacy
    count, since the old entry never said which browser it came from."""
    entry = state.get(channel_id) or (state.get(legacy_key) if legacy_key else None) or {}
    last = entry.get("last_sync") or None
    count = int(entry.get("count") or 0)
    connected = bool(last)
    detail = f"synced {_short_date(last)}" if connected else None
    return {
        "id": channel_id,
        "label": label,
        "connected": connected,
        "count": count,
        "last_sync": last,
        "detail": detail,
        # A running total, unlike a connector's per-run delta below.
        "count_noun": noun if connected else None,
        "count_is_delta": False,
        "parts": _parts(entry) if connected else [],
        "actions": ["sync"],
    }


def _connector_channel(
    channel_id: str, label: str, state: dict, noun: str, *, connected: bool,
    price_note: str | None = None, can_connect: bool = True, ended: str | None = None,
) -> dict:
    """A direct-API connector row (G71 §2).

    ``can_connect``: this build has a way to connect it; without one an unconnected row offers no Connect and has no
    failure to fix. ``ended`` is why Cicada itself ended the connection (ruling 128), and is then the row's one line.

    ``connected`` is credential presence, passed in by the router — it lives in
    ``$CICADA_HOME/secrets.env``, outside the bank, so this module stays pure
    filesystem-over-the-bank. A recorded failure wins the detail line: a channel
    whose last poll 401'd must not keep advertising a week-old success.

    ``price_note`` (Task 14, X's cost-honesty requirement) is appended to
    whatever detail line the state above produces — and stands in for it
    entirely when there is otherwise none, so a pay-per-use connector's cost
    model is visible even before the user connects it, not only after.

    A gate-skipped background poll (final-review H2, ``sync_state.record_skip``)
    renders too, same "wins the detail line" priority as a failure —
    ``record_error``/``record_skip`` merge onto the entry (so an old error
    and a newer skip can coexist; whichever is more recent wins the line),
    while ``record_sync`` REPLACES it wholesale, deliberately clearing both:
    a success means the channel is working again, same as the feed/calendar
    channels' "the last thing that actually happened" rule.
    """
    entry = state.get(channel_id) or {}
    last = entry.get("last_sync") or None
    count = int(entry.get("count") or 0)
    error = entry.get("last_error") or None
    error_at = entry.get("last_error_at") or ""
    skip_reason = entry.get("last_skip_reason") or None
    skip_at = entry.get("last_skip") or ""

    if not connected and (ended or not can_connect):
        error, error_at, skip_reason = ended, "", None

    show_error = bool(error) and (not skip_reason or error_at >= skip_at)

    count_noun: str | None = None
    count_is_delta = False
    if show_error:
        detail = error if error == ended else f"Last sync failed · {error}"
    elif skip_reason:
        detail = f"Last sync skipped · {skip_reason}"
    elif connected and last:
        # L2 (final review): `count` is "items pulled THIS run", not the
        # channel total (unlike `_sync_channel`'s bookmarks/notes rows, which
        # really do report a running total) — "+N {noun} this sync" says so,
        # instead of implying "N {noun} exist" the way a bare count read.
        # R-S5: those words moved to the client with the number itself;
        # `count_is_delta` is what carries their meaning across the wire, and
        # it is true in this branch ONLY.
        detail = f"synced {_short_date(last)}"
        count_noun, count_is_delta = noun, True
        # A tier-2 sync's own line (`tier2.Batch.words`: a cap reached, repositories no longer starred), said on the row.
        if entry.get("words"):
            detail = f"{detail} · {entry['words']}"
    elif connected:
        detail = "Connected · not synced yet"
    else:
        detail = None

    if price_note:
        detail = f"{detail} · {price_note}" if detail else price_note

    return {
        "id": channel_id,
        "label": label,
        "connected": connected,
        "count": count,
        "last_sync": last,
        "last_error": error,
        # The typed code beside the words (sync_state `last_error_kind`): the app tells a refused account (`sign-in`)
        # from a rate limit, the network or the service's own trouble by this, never by reading the sentence.
        "last_error_code": ("other" if error == ended else entry.get("last_error_kind") or None) if error else None,
        "detail": detail,
        "count_noun": count_noun,
        "count_is_delta": count_is_delta,
        "actions": ["sync", "disconnect"] if connected else ["connect"] if can_connect else [],
    }


def _origin_channel(
    channel_id: str, label: str, origin: str, by_origin: dict, noun: str
) -> dict:
    stat = by_origin.get(origin) or {}
    count = int(stat.get("episodeCount") or 0)
    last = stat.get("lastSeen") or None
    detail = f"imported {_short_date(last)}" if count else None
    return {
        "id": channel_id,
        "label": label,
        "connected": count > 0,
        "count": count,
        "last_sync": last,
        "detail": detail,
        "count_noun": noun if count else None,
        "count_is_delta": False,
        "actions": ["import"],
    }


def _local_channel(channel_id: str, label: str, state: dict, noun: str) -> dict:
    """A source the APP reads and posts (G133 folders, G134 note-takers).

    `_sync_channel`'s shape with two differences: the row can be managed
    (`manage` opens its settings on the Sources page), and a recorded
    failure wins the detail line (`_connector_channel`'s rule —
    `record_sync` replaces the entry, so an error present is newer than the
    last success). Appended after `CHANNEL_IDS` rather than listed in it
    (R-LS25): the fixed list and its four mirrors stay what they are.
    """
    entry = state.get(channel_id) or {}
    last = entry.get("last_sync") or None
    error = entry.get("last_error") or None
    connected = bool(last)
    if error:
        detail = f"Last sync failed · {error}"
    elif connected:
        detail = f"synced {_short_date(last)}"
    else:
        detail = "Not synced yet"
    return {
        "id": channel_id,
        "label": label,
        "connected": connected,
        "count": int(entry.get("count") or 0),
        "last_sync": last,
        "last_error": error,
        "detail": detail,
        "count_noun": noun if connected and not error else None,
        "count_is_delta": False,
        "parts": _parts(entry) if connected else [],
        "actions": ["sync", "manage"],
    }


def build_channels(
    memory_path: Path,
    *,
    telegram_enabled: bool,
    connectors_connected: dict[str, bool] | None = None,
    feed_fetch_allowed: bool = True,
) -> list[dict]:
    memory_path = Path(memory_path)
    state = sync_state.read_sync_state(memory_path)
    by_origin = {o["origin"]: o for o in origin_stats.aggregate_origins(memory_path)}
    connected_map = connectors_connected or {}

    # The links and files the person saved — not every item `ingest_batch` ever wrote: a saved-list post, a bookmark, a
    # pin or a feed item is another source's, and counting it made Files & links read Connected over someone who never
    # added one (sources-truth). The same set the Files & links page lists (`source_overview.files_media_count`).
    try:
        saved_count = source_overview.files_media_count(memory_path)
    except Exception:
        saved_count = 0

    telegram_count = int((by_origin.get("telegram") or {}).get("episodeCount") or 0)

    feeds = feed_registry.list_feeds(memory_path)
    channels = {
        "chat-export:claude": _origin_channel(
            "chat-export:claude", "Claude chat export", "claude-export", by_origin, "conversation"),
        "chat-export:chatgpt": _origin_channel(
            "chat-export:chatgpt", "ChatGPT chat export", "chatgpt-export", by_origin, "conversation"),
        # Track I (R-IA14): a Takeout entry is one prompt and its reply, so the
        # noun is "prompt"; before this row the Gemini card rested on episodes alone.
        "chat-export:gemini": _origin_channel(
            "chat-export:gemini", "Gemini chat export", "gemini-export", by_origin, "prompt"),
        # R4: one row per browser — the catalog has one tile per browser and a
        # channel must map to exactly one tile, so the old shared
        # "Chrome & Safari bookmarks" row could no longer be honest.
        "chrome-bookmarks": _sync_channel(
            "chrome-bookmarks", "Chrome bookmarks", state, "bookmark", legacy_key="bookmarks"),
        "safari-bookmarks": _sync_channel(
            "safari-bookmarks", "Safari bookmarks", state, "bookmark", legacy_key="bookmarks"),
        # 2026-09-02 brief: the iPhone's open tabs are their own channel — a
        # different file, a different question ("what is open right now")
        # and its own sync_state entry, written by `safari_tabs.sync_tabs`.
        "safari-tabs": _sync_channel("safari-tabs", "Safari iCloud tabs", state, "tab"),
        "notes": _sync_channel("notes", "Apple Notes", state, "note"),
        # ROR-138 (owner 2026-11-06): a Substack publication is followed through its public RSS feed, so RSS lists and
        # counts every followed feed, and says how many are Substack's; Substack's own row is the view of those.
        "rss": _with_substack_note(
            _subscription_channel("rss", "RSS feeds", feeds, "feed", fetch_allowed=feed_fetch_allowed),
            sum(1 for f in feeds if feed_registry.is_substack(f))),
        # G89 (owner 2026-11-05): a followed Substack publication counts on Substack's row; RSS still polls it.
        "substack-feeds": {
            **_subscription_channel("substack-feeds", "Publications",
                                    [f for f in feeds if feed_registry.is_substack(f)], "publication",
                                    fetch_allowed=feed_fetch_allowed),
            "actions": [],
        },
        "calendar": _subscription_channel(
            "calendar", "Calendars", calendar_registry.list_calendars(memory_path), "calendar",
            fetch_allowed=feed_fetch_allowed),
        "telegram": {
            "id": "telegram",
            "label": "Telegram bot",
            # 2026-10-23: a token alone is not a connection — the bot reaches Cicada only through a webhook on a
            # public address Cicada never opens, so the row is connected once a message has actually arrived.
            "connected": bool(telegram_enabled) and telegram_count > 0,
            "count": telegram_count,
            "last_sync": (by_origin.get("telegram") or {}).get("lastSeen") or None,
            "detail": ("Bot configured" if telegram_count else "Bot configured · no message has reached Cicada yet")
            if telegram_enabled else None,
            # R-S5 reorders this one line — the client composes
            # "<count phrase> · <detail>", so a configured bot with captures
            # now reads "1 capture · Bot configured" rather than the reverse.
            # A configured bot with NOTHING captured yet ships no noun at all
            # (rather than the old "· 0 captures"): same rule as a failed poll
            # — a branch with nothing to count says nothing about a count.
            "count_noun": "capture" if telegram_enabled and telegram_count else None,
            "count_is_delta": False,
            "actions": [],
        },
        "files": {
            "id": "files",
            "label": "Files & links",
            "connected": saved_count > 0,
            "count": saved_count,
            "last_sync": None,
            # The whole line was the count, so nothing non-numeric is left:
            # `detail` is None and the client renders the phrase alone.
            "detail": None,
            "count_noun": "saved item" if saved_count else None,
            "count_is_delta": False,
            "actions": ["import"],
        },
    }
    for cid, adapter in ADAPTERS.items():
        channels[cid] = _connector_channel(
            cid, adapter.LABEL, state, adapter.CHANNEL_NOUN,
            connected=bool(connected_map.get(cid)),
            price_note=getattr(adapter, "PRICE_NOTE", None),
            can_connect=connector_base.can_connect(adapter), ended=connector_base.ended_words(adapter),
        )
    rows = [channels[cid] for cid in CHANNEL_IDS]
    # G142 (round 4 D2, C6): Apple Calendar through EventKit — a standing
    # connection the APP reads and posts, so `_local_channel`'s shape. Always
    # listed, so the Sources page and the Welcome can offer it before the
    # first sync; appended after the fixed ids like every local source (R-LS25:
    # the fixed list and its mirrors stay what they are).
    rows.append(_local_channel(calendar_local.CHANNEL_ID, calendar_local.LABEL, state, "event"))
    # G154 (round 4, R-SR15): macOS Contacts — a standing connection the app reads and posts. Always listed, so
    # Integrations can offer Connect before the first sync; `people` (the pages it enriched) rides `parts`.
    rows.append(_local_channel(contacts_local.CHANNEL_ID, contacts_local.LABEL, state, "contact"))
    # G219: Apple Reminders — a standing connection the app reads and posts (the ticked lists). Always listed, so the
    # Sources page can offer Connect before the first sync.
    rows.append(_local_channel(reminders_local.CHANNEL_ID, reminders_local.LABEL, state, "reminder"))
    # G155: Apple Mail — a standing connection the app reads and posts (the ticked accounts). Always listed, so the
    # Sources page can offer Connect before the first sync; the Mac's own switch decides whether it is on (Reminders).
    rows.append(_local_channel(mail_source.CHANNEL_ID, mail_source.LABEL, state, "thread"))
    # G219: a Notion export, imported through the one intake — connected once an import fed memory, like a chat export.
    rows.append(_origin_channel("notion", "Notion export", "notion-export", by_origin, "page"))
    # G233: a Goodreads export, imported by the person — connected once an import fed memory, like a Notion export.
    from api.services import goodreads_export

    rows.append(_origin_channel(goodreads_export.CHANNEL_ID, "Goodreads export", "goodreads", by_origin, "book"))
    rows.append(_origin_channel("book-scan", "Book scans", "book-scan", by_origin, "book"))
    # Round 4 (C9, R-SR15): a Chromium-family browser beyond Chrome gets its row
    # once it has synced — the app's `BrowserInventory` offers it before that, so
    # an install without Brave never carries a Brave row. Appended like every
    # local source (R-LS25: the fixed list and its mirrors stay what they are).
    for browser, name in bookmark_sync.CHROMIUM_BROWSERS.items():
        channel = bookmark_sync.channel_for(browser)
        if browser != "chrome" and state.get(channel):
            rows.append(_sync_channel(channel, f"{name} bookmarks", state, "bookmark"))
    # Round 4 (G160 first slice, R-SR15): a browser's open tab groups, once synced — the switch under Chrome in
    # Integrations offers the row before that. `tabs` rides `parts`.
    for browser, name in tab_groups.BROWSERS.items():
        channel = tab_groups.channel_id(browser)
        if state.get(channel):
            rows.append(_local_channel(channel, f"{name} tab groups", state, "tab group"))
    # G71 (2026-10-16): the YouTube videos watched in a browser, once synced — the switch under Chrome offers it before.
    for browser, name in watch_history.BROWSERS.items():
        channel = watch_history.channel_id(browser)
        if state.get(channel):
            rows.append(_local_channel(channel, f"YouTube history from {name}", state, "video"))
    for folder in folder_source.list_folders(memory_path):
        rows.append(_local_channel(folder_source.channel_for(folder), str(folder.get("label") or "Folder"), state,
                                   "meeting" if folder_source.is_meetings(folder) else "note"))
    # G134: shown once the person turned it on (or it has ever synced), so an
    # unused note-taker is not a disconnected row on every install (R-LS25).
    # 2026-10-23: turned off, it keeps its row and what came in, but is no longer connected — nothing more arrives.
    wispr_on = bool(wispr_flow.load_settings(memory_path)["enabled"])
    if wispr_on or state.get(wispr_flow.CHANNEL_ID):
        rows.append(_switched(_local_channel(wispr_flow.CHANNEL_ID, "Wispr Flow", state, "capture"), on=wispr_on,
                              off_detail="Turned off"))
    # G39: Apple Books — the Wispr Flow rule: a row once the person turned it on or it ever synced.
    from api.services import apple_books

    books_on = bool(apple_books.load_settings(memory_path)["enabled"])
    if books_on or state.get(apple_books.CHANNEL_ID):
        rows.append(_switched(_local_channel(apple_books.CHANNEL_ID, apple_books.LABEL, state, "book"), on=books_on,
                              off_detail="Turned off"))
    # G179: shown once a conversation is ticked (or it has ever synced) — an untouched Messages is no row. With every
    # conversation unticked nothing is read, so it is not connected (2026-10-23).
    ticked = messages_source.any_ticked(memory_path)
    if ticked or state.get(messages_source.CHANNEL_ID):
        rows.append(_switched(_local_channel(messages_source.CHANNEL_ID, messages_source.LABEL, state, "conversation"),
                              on=ticked, off_detail="No conversation ticked"))
    # G179 (2026-10-28): WhatsApp and Telegram chats, the Messages rule — a row once a chat is ticked or it ever synced.
    from api.services import chat_live, telegram_source, whatsapp_source

    for spec in (whatsapp_source.SPEC, telegram_source.SPEC):
        on = chat_live.any_ticked(memory_path, spec)
        if on or state.get(spec.channel):
            rows.append(_switched(_local_channel(spec.channel, spec.label, state, "conversation"), on=on,
                                  off_detail="No chat ticked"))
    return rows


def _switched(row: dict, *, on: bool, off_detail: str) -> dict:
    """A local row whose reader the person can switch off from the bank's own settings: off, it is not connected and
    says so, whatever synced before (the count and the last sync stay — what came in is kept)."""
    if on:
        return row
    return {**row, "connected": False, "detail": off_detail, "count_noun": None}
