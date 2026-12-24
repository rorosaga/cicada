"""What came in, by name — the items a capture channel brought in (G161).

Every source row says *how many* came in (``sync_state`` → ``channel_registry``
→ the app's count line); this module says *which*: each item's own title and
day, newest first, a page at a time. It reads the same set the row's count
means wherever the bank records it, and says so channel by channel below:

* ``notes`` — ``sources/notes_index.json``: one entry per note, pointing at the
  latest episode written for it (``notes_sync``). The index keeps a note the
  person deleted in Notes, so the list can run longer than the last sync's count.
* ``calendar-local`` / ``calendar`` — the event episodes (``source_id``
  ``calendar-local:…`` / ``origin: calendar``), never a tombstoned one; the day
  is the event's own start. An event that left the synced window stays, as the
  stager keeps it.
* ``<browser>-tab-groups`` — the snapshot episodes keyed ``tab-group:<browser>:…``,
  never a tombstoned one.
* ``contacts-local`` — the ``person`` pages the Contacts sync matched (an
  ``addressbook://`` source Cicada added, or its photo mark): **the page's name
  only**. Never an address, a number, a note or the address-book id.
* ``<browser>-bookmarks`` — the URL hashes the last sync saw in the browser
  (``sources/bookmark_seen.json``) joined to the saved-URL index, then the
  links Cicada kept after they left the browser, each with ``left`` (G191 v4);
  a bank synced before that file existed falls back to the browser's media pages.
* ``rss`` — as the next line says, each row also filed under the followed feed that brought it in (ROR-108,
  :func:`_feed_rows`, the page's list of feeds :func:`_feed_tree`): the feed a poll stamped on its ``url_index`` row;
  with no stamp yet, the one followed feed on the item's host; else *Other* (a pasted feed, an unfollowed one).
* ``safari-tabs``, the connectors, ``rss``, ``files`` — the media pages stamped
  with the channel's origins (``source_overview.CATALOG``); ``files`` also takes
  the pages written before writers stamped an origin, as its card does.
* the chat exports, ``wispr-flow``, ``telegram`` — the episodes of the origin;
  an episode that saved a link is listed as its media page.
* ``folder:<id>`` — one row per file of the folder (its episodes by
  ``folder_id``; a long file's sections are one row), by the file's own name.

* ``youtube-history`` / ``tiktok-history`` — the watched days, one episode
  each (captured, never a save; indexed only, ruling 30), each with
  ``videos``, how many were watched that day; the month summaries are not
  listed (they are counted from these days). A day opens to its videos through
  :func:`watched_day` (Sources v4, owner 2026-10-19: "what I watched in one
  day: a dropdown and you see all the videos I watched that day").
* ``apple-books``, ``goodreads``, ``book-scan`` (G39, G233) — one row per book that door's records hold, a ``page`` row
  once it has its book page (a book page's own origin is ``book``, so the media-origin lists never find it, and it has
  no saved link, so the Feed holds no row for it to open).
* ``imessage``, ``whatsapp``, ``telegram-chats`` (chats-ux-v2) — one row per chat (``kind: chat``), titled by **who the chat is
  with** (its sittings' ``correspondent`` record), dated by its newest sitting,
  with ``sittings`` and ``chat``: the app's conversation hash, that name, and
  the stored photo's hash when the chat shares one (Sources v4). A chat opens to
  its sittings through :func:`chat_sittings`.
* the saved sources with no channel (``instagram``, ``youtube``, ``linkedin``,
  ``tiktok``: one-shot imports, ``source_overview.CATALOG``) — listed by their
  Sources row id, as the media pages stamped with the row's origins.

A saved link's row (``kind: media``) also carries, for Sources v3 (owner
2026-10-19: "in two clicks … I can see all the things that I've saved in
Chrome"): ``host``, the bare host of the URL the person saved (``www.``
dropped; never the URL, its path or query), ``site``, the key its mark is
asked under (:func:`_site`), and ``why``,
the newest answer the person gave to "What made you save this?"
(``saved_why`` on the link's episode: the reasons' labels and their own
words), when there is one.

``place`` (G161, ROR-111) says that an item can be opened where it lives and what kind of place that is (``notes``,
``github``, ``web``); absent when none is known. A list still never carries the URL or a note's id: :func:`place`
answers them for one item, when the person clicks.

Titles only on the wire (scrubbed, one line, ≤ 120 characters), never a body.
Engine-free, read-only, never outside the bank, and never a Store domain: the
router ETags each page and the app keeps it in memory, like provenance. The
``total`` is this list's own count — it is not promised to equal the row's
number (the drifts above are real and disclosed).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import date, datetime, timezone
from functools import cached_property
from pathlib import Path
from urllib.parse import urlsplit

from api.services import (
    bank_index,
    bookmark_seen,
    bookmark_sync,
    books,
    calendar_local,
    episode_ids,
    episode_time,
    contacts_local,
    reminders_local,
    episode_scrub,
    fact_sources,
    feed_registry,
    folder_source,
    history_index,
    media_ingestor,
    media_preview,
    messages_source,
    notes_sync,
    reading_hosts,
    save_accounts,
    save_dates,
    saved_posts,
    saved_why,
    source_collections,
    source_overview,
    tab_groups,
    text_fold,
    watch_history,
    wispr_flow,
)
from api.services.channel_registry import CHANNEL_IDS
from api.services import sensitive_titles

#: Folded into the route's ETag: bump it when the body changes for the same bank files.
#: `g161-2`: a bookmark channel also lists the links that left the browser, with `left` (G191 v4).
#: `g161-3`: a saved link's row carries `site` and `why`; channel-less saved sources list by their row id (Sources v3).
#: `g161-4`: Sources v4 — a title says its day once; Messages lists one row per chat (`kind: chat`, `sittings`, `chat`);
#: a watched day carries `videos` and the month summaries are not listed.
#: `g161-6`: marks-2 — a saved YouTube video's row carries `video` (its still is asked by the page's id), and a saved
#: link still waiting for Sleep (an episode row) carries `host`/`site` (its icon is asked by the episode's id).
#: `g161-7`: ruling 39 — a row whose item came in days after its own date carries `received` (that day).
#: `g161-8`: ruling 47 tier 2 — the Readwise and live Notion rows list their episodes.
#: `g161-9`: G32 — the Spotify listening row lists its days.
#: `g161-10`: chats-ux-v2 — WhatsApp and Telegram list one row per chat too; a chat row carries `messages` and `group`.
#: `g161-11`: source-page-v3, on top of `g161-10` — a page carries `all` and `latest`, and `q` narrows it (the route
#: folds `q` into the ETag's extra).
#: `g161-12`: 2026-11-03 — a chat row carries `ticked`, `pinned`, `last_at`, `synced_at` and its face's `picture`;
#: pinned chats list first.
#: `g161-13`: G230 — the GitHub row lists its repository pages.
#: `g161-14`: G39, G233 — Apple Books, Goodreads and book scans list their books.
#: `g161-15`: 2026-11-04 — a meeting row carries `duration_s`; `collection` narrows a page to one calendar, list or
#: Notes folder (`collections`).
#: `g161-17`: G161 (ROR-111) — a row whose item records where it lives carries `place`, the kind of that place.
#: `g161-18`: ROR-108 — `collection` narrows RSS to one followed feed; `collections` lists the feeds.
#: `g161-19`: ROR-108 — a followed feed's row carries the mark it wears: `mark` (a bundled one) or `site`.
#: `g161-20`: G89 — a followed Substack publication lists on `substack-feeds`; `rss` lists only the other feeds.
#: `g161-21`: ROR-15 — a Notes row the person pinned in Notes carries `pinned` (pinned rows list first, as a chat's do).
#: `g161-22`: a saved link's `site` key is its own host, not its registrable domain (owner 2026-11-23).
#: `g161-23`: G245 — `stream` and `folder` narrow a page to one list (and one of its folders); a saved-list row carries
#: `lists`, `folders`, `depth` (`kept` | `asked` | `read` | `watched`, ruling 80 adds `empty` and `record`) and `posted`.
#: `g161-24`: A.4 (G245) — a Notes folder is a tree (`collections` gives each folder its `path`, `parent`, `children`, `depth`
#: and `total`, in Notes' own order, and `pinsRead`), a note's row carries `modifiedAt`, a one-line `snippet` and sorts by its
#: modified instant, and Notion's live pages are filed by database or parent page and sort by last edited.
#: `g161-25`: G245 — a saved-list row carries `author` when the record tool stored who wrote the post (the page's `media.channel`).
#: Ruling 80 (no new shape: the name is another client's to read): `depth` says where a saved-list row stands: `read`,
#: `kept` (not read yet), `empty` (nothing to read yet), `record` (kept, never read), `asked` or `watched`; `kept` no
#: longer means "no model reads it".
#: `g161-26`: G245 (2026-12-21): a saved link's `day` is the day it was saved, or null: never the day a list was read;
#: `posted` also comes from the post's own id.
#: g161-27 (G291): a row's `savedFrom` and the `account` filter.
SHAPE = "g161-27"
LIMIT_DEFAULT = 50
LIMIT_MAX = 200
TITLE_CAP = 120

#: A chat export's channel id → the origin its episodes carry (`channel_registry._origin_channel`).
_ORIGIN_CHANNELS = {
    "chat-export:claude": ("claude-export",),
    "chat-export:chatgpt": ("chatgpt-export",),
    "chat-export:gemini": ("gemini-export",),
    "wispr-flow": (wispr_flow.ORIGIN,),
    "telegram": ("telegram",),
    "imessage": ("imessage",),
    "apple-mail": ("apple-mail",),
    "whatsapp": ("whatsapp",),
    "telegram-chats": ("telegram-chats",),
    "notion": ("notion-export",),
    # Ruling 47 tier 2: what the person's own connection brought in (a live Notion page).
    "notion-api": ("notion-api",),
    # ROR-115: a Linear issue and its comments.
    "linear-api": ("linear-api",),
    # 2026-12-01: a ClickUp task and its comments.
    "clickup-api": ("clickup-api",),
    # 2026-12-01: a Fireflies meeting (transcript and summary).
    "fireflies-api": ("fireflies-api",),
    "otter-api": ("otter-api",),
    "read-ai-api": ("read-ai-api",),
    "wispr-flow-api": ("wispr-flow-api",),
    "circleback-api": ("circleback-api",),
    "granola-api": ("granola-api",),
    # G155: a Gmail thread, its kept messages.
    "gmail-api": ("gmail-api",),
    # G155: a Google Calendar event, one episode each (the event's own link rides it).
    "google-calendar": ("google-calendar",),
    # G155: a Google Doc, one episode each.
    "google-drive": ("google-drive",),
    # G32: a Spotify download's listening days, one row each (index-only, opened in the Reader).
    "spotify-listening": ("spotify-history",),
}
#: A channel whose items are media pages, by the origins its catalog row owns. G230: GitHub's row lists the
#: repository pages (starred or added); the repositories the person owns are offered in its own panel.
_MEDIA_CHANNELS = ("safari-tabs", "pinterest", "reddit", "x", "rss", "files", "github")
#: Sources v3 — a saved source with no channel (a one-shot import): listed by its Sources row id, by its origins.
_SAVED_SOURCE_ROWS = {spec.id: spec.origins for spec in source_overview.CATALOG
                      if spec.channel is None and spec.id in source_overview.SAVED_SOURCES}
#: Sources v3 (re-review of #347) — a watch-history row (captured, never a save) lists its days: one episode per day
#: watched, by its own title, opening in the Reader. Indexed, never read by a model (ruling 30); titles only, as ever.
_HISTORY_ROWS = {spec.id: spec.origins for spec in source_overview.CATALOG
                 if spec.channel is None and spec.id.endswith("-history")}
#: The why's own words on a row: one line, at most this many characters (the full answer is on the item's page).
WHY_CAP = 160


def _catalog_origins(channel_id: str) -> tuple[str, ...]:
    for spec in source_overview.CATALOG:
        if spec.channel == channel_id:
            return spec.origins
    return ()


def known(memory_path: Path, channel_id: str) -> bool:
    """A channel id this bank can list: every fixed row, the always-listed local
    sources, each browser's bookmarks and tab groups, and every registered folder."""
    if (channel_id in CHANNEL_IDS or channel_id in _ORIGIN_CHANNELS or channel_id in _SAVED_SOURCE_ROWS
            or channel_id in _HISTORY_ROWS or channel_id in books.DOORS):
        return True
    if channel_id in (calendar_local.CHANNEL_ID, contacts_local.CHANNEL_ID, reminders_local.CHANNEL_ID):
        return True
    if channel_id in {bookmark_sync.channel_for(b) for b in bookmark_sync.CHROMIUM_BROWSERS}:
        return True
    if channel_id in {tab_groups.channel_id(b) for b in tab_groups.BROWSERS}:
        return True
    if (folder_id := folder_source.folder_id_of(channel_id)) is not None:
        folder = folder_source.get_folder(memory_path, folder_id)
        return folder is not None and folder_source.channel_for(folder) == channel_id
    return False


# --- small readers -----------------------------------------------------------


def _title(raw, fallback: str = "Untitled") -> str:
    """One line, scrubbed, at most `TITLE_CAP` characters — never a body."""
    text = " ".join(str(raw or "").split())
    if not text:
        return fallback
    text, _ = episode_scrub.scrub(text)
    return text if len(text) <= TITLE_CAP else text[: TITLE_CAP - 1].rstrip() + "…"


def _instant(raw) -> datetime | None:
    """Any of the bank's three timestamp shapes, or a bare date, as an aware UTC instant."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, tzinfo=timezone.utc)
    else:
        text = str(raw).strip()
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                d = date.fromisoformat(text[:10])
            except ValueError:
                return None
            return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.astimezone()   # a naive stamp is the writer's LOCAL time (source_overview._activity_day)
    return dt.astimezone(timezone.utc)


def _day(raw) -> str | None:
    """A bare date stays that date; an instant is the person's own day (``episode_ids.local_day``, ruling 34)."""
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw.isoformat()
    text = str(raw or "").strip()
    if len(text) == 10:
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return None
    at = _instant(raw)
    return at.astimezone().date().isoformat() if at else None


def _row(kind: str, item_id: str, title: str, day: str | None, sort_at: datetime | None) -> dict:
    return {"kind": kind, "id": item_id, "title": title, "day": day,
            "_sort": (sort_at or datetime.min.replace(tzinfo=timezone.utc)).timestamp()}


def _with_received(row: dict, received: str | None) -> dict:
    """Ruling 39: a row whose item Cicada received days after its own date says that day too (``received``, the
    Sources page's day rule) — a feed's back catalogue, an old bookmark; absent otherwise, so the common row says its
    one day once."""
    day = _day(received) if received else None
    if day:
        row["received"] = day
    return row


def _without_day(title: str, day: str | None) -> str:
    """Sources v4 (owner 2026-10-19: "avoid repetition") — a title that ends with the row's own day (a Messages
    sitting's "… · 2026-10-19", a watched day's) drops it: the row already shows that day, once, on its right."""
    if day:
        for sep in (" · ", " - ", " \u2014 "):
            if title.endswith(sep + day) and len(title) > len(sep + day):
                return title[: -len(sep + day)].rstrip()
    return title


#: The name a source writes at the head of its own episode titles ("Mail · Lab schedule · 2026-11-20"). On that source's
#: own page every row would open with it, so the row drops it (a title says its source once, on the page's head).
_OWN_NAME = {"apple-mail": "Mail"}


def _without_own_name(title: str, origin) -> str:
    """Polish (2026-12-01): "Mail · Lab schedule" is "Lab schedule" on Mail's own page, as Notion's and Linear's rows
    are their pages' and issues' titles alone. Only the exact "<name> · " opener goes, and never the whole title."""
    name = _OWN_NAME.get(str(origin or ""))
    if name:
        opener = f"{name} · "
        if title.startswith(opener) and len(title) > len(opener):
            return title[len(opener):].lstrip()
    return title


#: Rows already built, by what they were built from (source page speed, 2026-10-29): a title's scrub and a stamp's
#: parse are most of a long list's time, and an unchanged header is the same object between reads (`bank_index`), so
#: ``(key) -> (the inputs, held, the row)`` answers it by identity. The inputs are held, so an id is never reused while
#: its entry lives; the local zone rides the check (a naive stamp is read in it). Bounded: cleared past the cap.
_ROWS: dict[tuple, tuple] = {}
_ROWS_MAX = 100_000


def _memo_row(key: tuple, inputs: tuple, build) -> dict:
    """A copy of the row ``build()`` made from ``inputs`` (compared by identity, and the zone by value)."""
    stamp = (time.timezone, time.altzone, time.daylight)
    hit = _ROWS.get(key)
    if hit is not None and hit[1] == stamp and len(hit[0]) == len(inputs) and all(
            a is b for a, b in zip(hit[0], inputs)):
        return dict(hit[2])
    row = build()
    if len(_ROWS) >= _ROWS_MAX:
        _ROWS.clear()
    _ROWS[key] = (inputs, stamp, dict(row))
    return row


def _episode_row(fm: dict, stem: str, *, when_key: str | None = None) -> dict:
    """An episode by its own title. The day is `when_key`'s value when given (an event's start), else the
    day the source dated it (`original_date`), else the day Cicada captured it."""
    return _memo_row(("episode", stem, when_key), (fm,), lambda: _build_episode_row(fm, stem, when_key=when_key))


def _build_episode_row(fm: dict, stem: str, *, when_key: str | None = None) -> dict:
    own = fm.get(when_key) if when_key else None
    when = own or fm.get("original_date") or fm.get("timestamp")
    # An event's day is its own calendar day as written (`2026-10-01T09:00:00-05:00` is Oct 1), never shifted to UTC.
    day = _day(str(own)[:10]) if own and len(str(own)) >= 10 else _day(when)
    row = _row("episode", str(fm.get("id") or stem),
               _without_own_name(_without_day(sensitive_titles.title_shown(_title(fm.get("title")), fm), day), fm.get("origin")), day,
               _instant(when) or _instant(fm.get("timestamp")))
    return _with_received(row, episode_time.received_after(when, fm.get(episode_ids.RECEIVED_KEY)))


# --- the indexes a list reads (source page speed, 2026-10-29) ---------------------------------------------------------
# A source's list used to walk every episode (and every page, and parse the url index) on each read: ~65 ms for an
# empty source on a 9k-episode bank. These indexes are derived from `bank_index`'s cached headers and kept until that
# folder's cache changes (`bank_index.derived`), so a list reads only its own source's files. Disposable, process-local.

#: `source_id` families a list selects by prefix: a calendar's events, the reminders, each browser's tab groups.
_FAMILIES = (calendar_local.SOURCE_PREFIX, reminders_local.SOURCE_PREFIX,
             *(f"{tab_groups.SOURCE_PREFIX}{browser}:" for browser in tab_groups.BROWSERS))


class _EpisodeIndex:
    """The episode headers by what a list selects on — origin, ``source_id`` family, id, chat, folder — each bucket in
    the folder's own (name) order, so a list sees its files in the order a full walk did."""

    def __init__(self, entries):
        self.by_origin: dict[str, list] = {}
        self.by_family: dict[str, list] = {}
        self.by_id: dict[str, list] = {}
        self.by_conversation: dict[str, list] = {}
        self.by_folder: dict[str, list] = {}
        for f in entries:
            fm = f.frontmatter or {}
            self.by_origin.setdefault(str(fm.get("origin") or ""), []).append(f)
            self.by_id.setdefault(str(fm.get("id") or f.stem), []).append(f)
            sid = str(fm.get("source_id") or "")
            for prefix in _FAMILIES:
                if sid.startswith(prefix):
                    self.by_family.setdefault(prefix, []).append(f)
            if cid := str(fm.get("conversation") or ""):
                self.by_conversation.setdefault(cid, []).append(f)
            if fm.get("origin") == folder_source.ORIGIN:
                self.by_folder.setdefault(str(fm.get("folder_id") or ""), []).append(f)

    def origins(self, origins) -> list:
        """The files of any of ``origins``, in name order."""
        buckets = [self.by_origin.get(o, []) for o in dict.fromkeys(origins)]
        if len(buckets) == 1:
            return buckets[0]
        return sorted((f for b in buckets for f in b), key=lambda f: f.path.name)


def _episode_index(memory_path: Path) -> _EpisodeIndex:
    return bank_index.derived(memory_path, "episodes", "channel_items", _EpisodeIndex)


def source_author(fm: dict | None) -> str | None:
    """Who posted a saved link, as its page keeps it (``media.channel``: a video's channel, a list row's author)."""
    media = (fm or {}).get("media")
    return (" ".join(str(media.get("channel") or "").split())[:60] or None) if isinstance(media, dict) else None


class _MediaPages:
    """The media pages (``pages``: id -> frontmatter, in the folder's order) and their ids by stamped origin."""

    def __init__(self, entries):
        self.pages = {f.stem: f.frontmatter or {} for f in entries if (f.frontmatter or {}).get("type") == "media"}
        self.by_origin: dict[str, list[str]] = {}
        self.position = {}
        for i, (entity_id, fm) in enumerate(self.pages.items()):
            self.by_origin.setdefault(str(fm.get("origin") or "").strip(), []).append(entity_id)
            self.position[entity_id] = i


def _media_pages(memory_path: Path) -> _MediaPages:
    return bank_index.derived(memory_path, "entities", "channel_items.media", _MediaPages)


def media_pages(memory_path: Path) -> dict[str, dict]:
    """Every media page's frontmatter by id (kept between reads; read-only)."""
    return _media_pages(memory_path).pages


def _person_pages(memory_path: Path) -> list:
    return bank_index.derived(memory_path, "entities", "channel_items.people",
                              lambda entries: [f for f in entries if (f.frontmatter or {}).get("type") == "person"])


#: bank -> ((mtime_ns, size, inode) of `sources/url_index.json`, (by_hash, by_entity)). The index is written by an
#: atomic rename (`media_ingestor.save_url_index`), so the stamp moves with every write.
_URL_INDEX: dict[str, tuple[tuple, tuple[dict, dict]]] = {}


def _url_index(memory_path: Path) -> tuple[dict, dict]:
    path = Path(memory_path) / "sources" / "url_index.json"
    try:
        st = path.stat()
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        stamp = None
    hit = _URL_INDEX.get(str(memory_path))
    if stamp is not None and hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        index = media_ingestor.load_url_index(Path(memory_path))
    except Exception:
        index = {}
    by_hash = index if isinstance(index, dict) else {}
    by_entity: dict[str, dict] = {}
    for entry in by_hash.values():
        if isinstance(entry, dict) and entry.get("media_entity_id") and not entry.get("alias_of"):
            by_entity.setdefault(str(entry["media_entity_id"]), entry)
    if stamp is not None:
        _URL_INDEX[str(memory_path)] = (stamp, (by_hash, by_entity))
    return by_hash, by_entity


class _Media:
    """The saved-URL index and the media pages (both kept between reads, read-only here), each read on first use: a
    chat export's list that saved no link never lists the pages."""

    def __init__(self, memory_path: Path):
        self._memory_path = memory_path

    @cached_property
    def _pages(self) -> _MediaPages:
        return _media_pages(self._memory_path)

    @property
    def pages(self) -> dict[str, dict]:
        return self._pages.pages

    @cached_property
    def by_hash(self) -> dict:
        return _url_index(self._memory_path)[0]

    @cached_property
    def by_entity(self) -> dict:
        return _url_index(self._memory_path)[1]

    @cached_property
    def when(self) -> dict:
        return save_dates.every(self._memory_path)

    def row(self, entity_id: str) -> dict | None:
        fm = self.pages.get(entity_id)
        if fm is None or source_overview.is_hidden(fm):
            return None   # the Feed hides it too (F6), so a click would land nowhere
        held = self.by_entity.get(entity_id)
        when = self.when.get(entity_id) or save_dates.When(save_dates.UNDATED)
        return _memo_row(("media", entity_id), (fm, held, when),
                         lambda: self._build_row(entity_id, fm, held or {}, when))

    @staticmethod
    def _build_row(entity_id: str, fm: dict, entry: dict, when: save_dates.When) -> dict:
        own = entry.get("content_saved_at") or entry.get(episode_time.PUBLISHED_KEY)
        title = entry.get("title") or fm.get("name") or entry.get("url") or entity_id
        # G245 (owner 2026-12-21): the day it was saved or none, never the day a list was read (`save_dates`).
        row = {**_row("media", entity_id, _title(title), when.day, None), "_sort": when.sort,
               "_came": _day(entry.get("saved_at") or fm.get("created")), "_posted_day": when.posted,
               "_author": source_author(fm)}
        # Ruling 39: the url index's `saved_at` is when Cicada took the link in; shown only beside an own date.
        _with_received(row, episode_time.received_after(own, entry.get("saved_at")) if own else None)
        # Read only for the page served (`items`): the site and the why are per-row file reads at thousands of rows.
        row["_url"] = entry.get("url") or fm.get("url")
        row["_episode"] = entry.get("episode_id")
        row["_feed"] = entry.get("feed")
        row["_publication"] = fm.get("channel")
        return row

    def by_origins(self, origins: tuple[str, ...], *, unstamped: bool = False) -> list[dict]:
        wanted = list(dict.fromkeys(origins))
        if unstamped and "" not in wanted:
            wanted.append("")
        buckets = [self._pages.by_origin.get(o, []) for o in wanted]
        ids = buckets[0] if len(buckets) == 1 else sorted((i for b in buckets for i in b),
                                                          key=self._pages.position.__getitem__)
        rows = []
        for entity_id in ids:   # the pages' own order, as a walk of every page took them
            if (row := self.row(entity_id)) is not None:
                rows.append(row)
        return rows


def _site(url) -> dict:
    """Where a saved URL lives, as a row may name it — never the URL itself: ``host``, its bare host (``www.``
    dropped, sanitized), and ``site``, the key a site's mark is asked under (``reading_hosts.site_of``: a walled
    family's name, else the registrable domain). The app asks ``GET /reading/sites/{site}/icon``, which serves only
    a site the reading list already holds and looks nothing else up, then draws a bundled family mark or a monogram."""
    raw = str(url or "")
    host = reading_hosts.display_host(reading_hosts.host_of(raw))
    if not host:
        return {}
    out = {"host": host}
    if site := reading_hosts.mark_key(raw):
        out["site"] = site
    return out


#: ROR-108 — the RSS channel, and the collection holding what no followed feed accounts for.
FEED_CHANNEL = "rss"
#: G89 (owner 2026-11-05): the followed Substack publications, on the Substack page; how their posts arrive is RSS's.
SUBSTACK_FEEDS = "substack-feeds"
FEED_CHANNELS = (FEED_CHANNEL, SUBSTACK_FEEDS)
FEED_OTHER = "other"


def _bare_host(url) -> str:
    return reading_hosts.display_host(reading_hosts.host_of(str(url or ""))) or ""


def _followed(memory_path: Path) -> dict[str, dict]:
    """The followed feeds by id, in subscription order."""
    out: dict[str, dict] = {}
    for record in feed_registry.list_feeds(memory_path):
        if isinstance(record, dict) and record.get("url"):
            out.setdefault(feed_registry.feed_id(str(record["url"])), record)
    return out


def _feed_mark(record: dict) -> str | None:
    """The bundled mark a followed feed wears, nothing asked of anyone."""
    return "substack" if feed_registry.is_substack(record) else None


def _feed_mark_fields(record: dict) -> dict:
    """What a feed's row draws before its name: its bundled mark, else the key of its own site."""
    if mark := _feed_mark(record):
        return {"mark": mark}
    site = reading_hosts.mark_key(_feed_home(record))
    return {"site": site} if site else {}


def _feed_home(record: dict) -> str:
    """A feed's site for its mark: the registrable domain of its URL. A feed is often served from a plumbing host
    (``feeds.…``, ``rss.…``) with no face of its own, so — unlike a saved page (owner 2026-11-23) — it keeps its
    site's icon, never its host's."""
    return reading_hosts.site_of(str(record.get("url") or ""))


def feed_site(memory_path: Path, feed: str) -> str | None:
    """The one site a followed feed's own icon may be asked of: the registrable domain of THAT feed's own URL
    (`logo_service.own_site_domain`), only for a feed the person follows and only when no bundled mark draws it — else
    None, and the route answers 404 with nothing asked. Never a name the caller supplies."""
    from api.services import logo_service

    record = _followed(Path(memory_path)).get(feed)
    if record is None or _feed_mark(record):
        return None
    home = _feed_home(record)
    return logo_service.own_site_domain(f"https://{home}/") if home else None


def _feed_filer(followed: dict[str, dict]):
    """Which followed feed an item belongs to, by its stamp and URL. The host is asked only of an item with no usable
    stamp: a host two feeds share names neither."""
    hosts: dict[str, list[str]] = {}
    for fid, record in followed.items():
        hosts.setdefault(_bare_host(record["url"]), []).append(fid)

    def file(stamp, url) -> str:
        if stamp in followed:
            return stamp
        owners = hosts.get(_bare_host(url), [])
        return owners[0] if len(owners) == 1 else FEED_OTHER

    return file


def _substack_feeds(followed: dict[str, dict]) -> set[str]:
    return {fid for fid, record in followed.items() if feed_registry.is_substack(record)}


def _feed_rows(memory_path: Path, media: "_Media", channel_id: str = FEED_CHANNEL) -> list[dict]:
    """One feed channel's rows, each filed under its feed (``_collection``): a Substack publication's on
    ``substack-feeds``, every other's, and what no followed feed claims, on RSS (G89, owner 2026-11-05)."""
    followed = _followed(memory_path)
    substack, file = _substack_feeds(followed), _feed_filer(followed)
    rows = []
    # Ruling 62: a feed item is an episode and an index row, never a page (`media_ingestor.is_pageless`); a page an older
    # poll made lists as before, and the episode that has one is listed as that page, once.
    for row in [*media.by_origins(_catalog_origins(FEED_CHANNEL)), *_feed_episode_rows(memory_path, media)]:
        row["_collection"] = file(row.get("_feed"), row.get("_url"))
        # ROR-138: RSS is how a Substack publication is followed, so RSS lists every followed feed's items and the
        # Substack row only its own publications' (the second a view of the first).
        if channel_id == FEED_CHANNEL or row["_collection"] in substack:
            rows.append(row)
    return rows


def _feed_episode_rows(memory_path: Path, media: "_Media") -> list[dict]:
    """The feed items that have no page: one row each, by the episode's own title, filed by the feed the poll stamped on
    the item's ``url_index`` row (the page's route, :func:`_feed_rows`)."""
    rows = []
    for f in _episode_index(memory_path).origins((FEED_CHANNEL,)):
        fm = f.frontmatter or {}
        if not _live(fm) or str(fm.get("media_entity_id") or "").strip():
            continue
        url = str(fm.get("url") or "").strip()
        row = _episode_row(fm, f.stem)
        held = media.by_hash.get(media_ingestor.url_hash(url)) if url else None
        row["_url"], row["_episode"] = url or None, row["id"]
        row["_feed"] = held.get("feed") if isinstance(held, dict) else None
        rows.append(row)
    return rows


def pageless_feed_episodes(memory_path: Path) -> dict[str, str]:
    """Episode id -> the feed channel its row is on (``rss``, or ``substack-feeds`` for a followed publication's), for
    the feed items with no page — the Sources overview's split of the two rows."""
    media = _Media(Path(memory_path))
    followed = _followed(Path(memory_path))
    substack, file = _substack_feeds(followed), _feed_filer(followed)
    return {row["id"]: SUBSTACK_FEEDS if file(row.get("_feed"), row.get("_url")) in substack else FEED_CHANNEL
            for row in _feed_episode_rows(Path(memory_path), media)}


def substack_feed_pages(memory_path: Path) -> set[str]:
    """The media pages a followed Substack publication brought in, hidden ones too: an episode's row follows its page
    wherever the page is listed (`source_overview`), so the two rows partition the feeds' episodes."""
    followed = _followed(Path(memory_path))
    substack = _substack_feeds(followed)
    if not substack:
        return set()
    media, file = _Media(Path(memory_path)), _feed_filer(followed)
    out: set[str] = set()
    for entity_id in media._pages.by_origin.get(FEED_CHANNEL, []):
        entry = media.by_entity.get(entity_id) or {}
        url = entry.get("url") or (media.pages.get(entity_id) or {}).get("url")
        if file(entry.get("feed"), url) in substack:
            out.add(entity_id)
    return out


def _feed_tree(memory_path: Path, channel_id: str = FEED_CHANNEL) -> dict:
    """Every feed this channel lists, one collection each with nothing in it included, then *Other* when anything is
    there. A feed's name: its record's title, else the publication its newest item names, else its host. ``problem``
    says a failed last poll in words, ``polled`` is that poll's day; neither is asked of the network."""
    held: dict[str, list[dict]] = {}
    for row in _collect(memory_path, channel_id):
        held.setdefault(row["_collection"], []).append(row)
    feeds = []
    for fid, record in _followed(memory_path).items():
        if channel_id == SUBSTACK_FEEDS and not feed_registry.is_substack(record):
            continue
        mine = held.pop(fid, [])
        newest = max(mine, key=lambda r: r["_sort"], default={})
        name = record.get("title") or newest.get("_publication") or _bare_host(record["url"]) or record["url"]
        feeds.append({"id": fid, "name": _title(name), "count": len(mine), "latest": _latest(mine),
                      "url": str(record["url"]), "polled": record.get("last_polled"),
                      "problem": feed_registry.problem_words(record), **_feed_mark_fields(record)})
    feeds.sort(key=lambda c: (str(c["name"]).casefold(), c["id"]))
    other = [row for rows in held.values() for row in rows]
    if other:
        feeds.append({"id": FEED_OTHER, "name": "Other", "count": len(other), "latest": _latest(other)})
    count = sum(c["count"] for c in feeds)
    accounts = [{"name": None, "provider": None, "count": count, "collections": feeds}] if feeds else []
    return {"channel": channel_id, "accounts": accounts}


def _live(fm: dict) -> bool:
    return not fm.get("source_deleted_at")


# --- one reader per family -----------------------------------------------------


def _notes(memory_path: Path) -> list[dict]:
    path = Path(memory_path) / "sources" / notes_sync.NOTES_INDEX_FILENAME
    try:
        index = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception:
        index = {}
    # 2026-11-04 — each note's account and folder as the index keeps them (`notes_sync._placement`).
    placed = {str(v.get("episode_id")): v for v in (index.values() if isinstance(index, dict) else [])
              if isinstance(v, dict) and v.get("episode_id")}
    by_id = _episode_index(memory_path).by_id
    found = sorted((f for w in placed for f in by_id.get(w, ())), key=lambda f: f.path.name)
    rows = []
    for f in found:
        fm = f.frontmatter or {}
        if history_index.kind(fm) == "locked":
            continue   # G234: never a row, never in a folder's count
        row = _episode_row(fm, f.stem)
        entry = placed.get(str(fm.get("id") or f.stem)) or {}
        account = str(entry.get("account") or fm.get("account") or "").strip()
        folder = str(entry.get("folder") or fm.get("folder") or "").strip()
        names = tuple(notes_sync.clean_path(entry.get(notes_sync.FOLDER_PATH_KEY) or fm.get(notes_sync.FOLDER_PATH_KEY),
                                            folder)) or ((folder,) if folder else ())
        row["_account"], row["_folder"], row["_path"] = account, folder, names
        row["_collection"] = note_collection_id(account, folder, names)
        row["_note"] = entry.get("note_id") or fm.get("note_id")
        row["_snippet_of"] = f.stem
        # A.4: "recently modified" is the modified INSTANT, not the bare day the row says (same-day notes tied and fell
        # back to title order). The last time Notes touched the note, else when its words last moved.
        if at := _instant(fm.get("source_updated_at")) or _instant(fm.get("timestamp")):
            row["_sort"] = at.timestamp()
            row["modifiedAt"] = at.isoformat().replace("+00:00", "Z")
        if fm.get("pinned") is True:
            row["pinned"] = True
        rows.append(row)
    return rows


def _notion_chain(fm: dict) -> tuple:
    """A live Notion page's place as ``((id, title), …)``, outermost first: the parents it was read under that the person
    shared or chose, then its database (`notion_mcp._chain`). Empty for a page read before this was kept."""
    ids, names = fm.get("notion_path_ids"), fm.get("notion_path")
    if not (isinstance(ids, list) and isinstance(names, list)) or len(ids) != len(names):
        return ()
    return tuple((str(i), _title(n, fallback="Untitled")) for i, n in zip(ids, names) if str(i).strip())


def notion_collection_id(chain: tuple) -> str:
    """A Notion folder's id: its page or database ids all the way down, so a page moved elsewhere is another folder."""
    return "np-" + hashlib.sha256("\0".join(k for k, _ in chain).encode()).hexdigest()[:12]


def _notion_filing(row: dict, fm: dict) -> None:
    chain = _notion_chain(fm)
    row["_account"], row["_chain"] = "", chain
    row["_collection"] = notion_collection_id(chain) if chain else ""
    if fm.get("notion_last_edited"):
        row["editedAt"] = str(fm["notion_last_edited"])


def note_collection_id(account: str, folder: str, path: tuple | list | None = None) -> str:
    """A Notes folder's collection id: opaque and stable. A top-level folder keeps the id it always had (the same account
    and folder name give the same id), so nothing already filed moves; a nested one is its account and its whole path, so
    two folders of one name in different places are two collections (A.4)."""
    names = tuple(path or ())
    if len(names) > 1:
        return "nf-" + hashlib.sha256((f"{account}\0" + "\0".join(names)).encode()).hexdigest()[:12]
    return "nf-" + hashlib.sha256(f"{account}\0{folder}".encode()).hexdigest()[:12]


def _snippet(memory_path: Path, stem: str, title: str) -> str | None:
    """A note's one-line preview (A.4): the first line of its text after its title, scrubbed and clipped — nothing for a
    locked stub or a note of one line. Read from the episode only for the rows a page serves."""
    f = bank_index.file(Path(memory_path), "episodes", f"{stem}.md")
    if f is None or history_index.kind(f.frontmatter or {}) == "locked":
        return None
    lines = [ln.strip() for ln in str(f.body() or "").splitlines()]
    lines = [ln for ln in lines if ln]
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    if lines and lines[0].startswith("**Folder:**"):
        lines = lines[1:]
    if lines and text_fold.fold(lines[0]) == text_fold.fold(title):
        lines = lines[1:]   # Notes' own text starts with the title line
    if not lines:
        return None
    from api.services import sensitive_text

    if any(h.sure for h in sensitive_text.find(lines[0])):
        return None   # G235: a line that holds what may be sensitive is never repeated in a list
    return _title(lines[0], fallback="") or None


def _episodes(memory_path: Path, keep, *, among, when_key: str | None = None,
              media: _Media | None = None, collection_key: str | None = None, decorate=None) -> list[dict]:
    """The live episodes ``keep`` takes, read from ``among`` (the index bucket that holds every one of them).
    ``collection_key`` (2026-11-04): the frontmatter key naming the collection an item lives in (a calendar's id, a
    Reminders list's id), kept on the row for :func:`collections` and the ``collection`` filter."""
    rows: list[dict] = []
    seen_media: set[str] = set()
    for f in among:
        fm = f.frontmatter or {}
        if not _live(fm) or not keep(fm):
            continue
        media_id = str(fm.get("media_entity_id") or "").strip()
        if media_id and media is not None:
            # A saved link is listed as its page, once — the Feed's item, not its capture episode.
            if media_id not in seen_media and (row := media.row(media_id)) is not None:
                seen_media.add(media_id)
                rows.append(row)
            continue
        row = _episode_row(fm, f.stem, when_key=when_key)
        if collection_key:
            row["_collection"] = str(fm.get(collection_key) or "")
        if decorate is not None:
            decorate(row, fm)
        # marks-2 — a saved link Sleep has not made a page of yet still names its site, so its row asks that site's
        # icon by the episode's id (`GET /sources/saved/episodes/{id}/site-icon`) instead of drawing a letter.
        if url := saved_episode_url(fm):
            row["_url"] = url
        row["_place_url"] = fm.get("url")
        rows.append(row)
    return rows


def _contacts(memory_path: Path) -> list[dict]:
    rows = []
    for f in _person_pages(memory_path):
        fm = f.frontmatter or {}
        if fm.get("type") != "person" or fm.get("status") == "dropped":
            continue
        mine = [s for s in fact_sources.as_sources(fm.get("sources"))
                if str(s.get("ref") or "").startswith(contacts_local.REF_SCHEME)
                and s.get("added_by") == contacts_local.ADDED_BY]
        if not mine and not fm.get(contacts_local.FRONTMATTER_KEY):
            continue
        added = sorted(str(s.get("added_at")) for s in mine if s.get("added_at"))
        day = _day(added[0]) if added else None
        # The page's name and nothing else from the card (G154's rule; the address-book id never travels).
        name = fm.get("name") or f.stem.replace("-", " ").title()
        rows.append(_row("page", f.stem, _title(name), day, _instant(day)))
    return rows


def _bookmarks(memory_path: Path, channel_id: str, media: _Media) -> list[dict]:
    """The links in the browser at the last sync, then (G191 v4) the ones Cicada kept after they left it, each with
    ``left`` — the sync instant that first saw it gone — so the list says "No longer in Chrome"."""
    entry = bookmark_seen.read_seen(memory_path).get(channel_id)
    origin = channel_id[: -len("s")] if channel_id.endswith("-bookmarks") else channel_id
    if not isinstance(entry, dict):
        return media.by_origins((origin,))
    rows, seen = [], set()
    left = bookmark_seen.left_of(entry)
    for h, gone_at in [(h, None) for h in entry.get("hashes") or []] + sorted(left.items()):
        indexed = media.by_hash.get(str(h))
        if not isinstance(indexed, dict):
            continue
        entity_id = str(indexed.get("media_entity_id") or "")
        if entity_id and entity_id not in seen and (row := media.row(entity_id)) is not None:
            seen.add(entity_id)
            if gone_at:
                row["left"] = gone_at
            rows.append(row)
    return rows


def _collect(memory_path: Path, channel_id: str) -> list[dict]:
    """Every row of a channel: what it brought in (:func:`_collect_own`), and — only while ``saved_posts.HIDE_POSTS`` is on,
    for a post site's own channel — the site's posts it holds on its "Saved another way" stream, so the whole of the
    source's page is the sum of its streams (G246, ruling 81)."""
    rows = _collect_own(memory_path, channel_id)
    if not saved_posts.HIDE_POSTS or not saved_posts.is_post_site(channel_id):
        return rows
    from api.services import source_streams

    held = source_streams.another_way(memory_path).get(channel_id)
    if not held:
        return rows
    have = {r.get("id") for r in rows}
    media = _Media(memory_path)
    return rows + [row for entity_id in sorted(held - have) if (row := media.row(entity_id)) is not None]


def _collect_own(memory_path: Path, channel_id: str) -> list[dict]:
    if channel_id == "notes":
        return _notes(memory_path)
    if channel_id == calendar_local.CHANNEL_ID:
        return _episodes(memory_path,
                         lambda fm: str(fm.get("source_id") or "").startswith(calendar_local.SOURCE_PREFIX),
                         when_key="event_start", collection_key="calendar_id",
                         among=_episode_index(memory_path).by_family.get(calendar_local.SOURCE_PREFIX, ()))
    if channel_id == "calendar":
        return _episodes(memory_path, lambda fm: fm.get("origin") == "calendar", when_key="event_start",
                         among=_episode_index(memory_path).origins(("calendar",)))
    if channel_id == contacts_local.CHANNEL_ID:
        return _contacts(memory_path)
    if channel_id == reminders_local.CHANNEL_ID:
        return _episodes(memory_path,
                         lambda fm: str(fm.get("source_id") or "").startswith(reminders_local.SOURCE_PREFIX),
                         collection_key="reminder_list_id", among=_episode_index(memory_path).by_family.get(reminders_local.SOURCE_PREFIX, ()))
    for browser in tab_groups.BROWSERS:
        if channel_id == tab_groups.channel_id(browser):
            prefix = f"{tab_groups.SOURCE_PREFIX}{browser}:"
            return _episodes(memory_path, lambda fm: str(fm.get("source_id") or "").startswith(prefix),
                             among=_episode_index(memory_path).by_family.get(prefix, ()))
    media = _Media(memory_path)
    if channel_id in {bookmark_sync.channel_for(b) for b in bookmark_sync.CHROMIUM_BROWSERS} \
            or channel_id == "safari-bookmarks":
        return _bookmarks(memory_path, channel_id, media)
    if channel_id in FEED_CHANNELS:
        return _feed_rows(memory_path, media, channel_id)
    if channel_id in _MEDIA_CHANNELS:
        return media.by_origins(_catalog_origins(channel_id), unstamped=channel_id == "files")
    if channel_id in books.DOORS:
        return _book_rows(memory_path, channel_id, media)
    if channel_id in _SAVED_SOURCE_ROWS:
        return media.by_origins(tuple(_SAVED_SOURCE_ROWS[channel_id]))
    if channel_id in _HISTORY_ROWS:
        return _watched_days(memory_path, set(_HISTORY_ROWS[channel_id]))
    if channel_id in CHAT_CHANNELS:
        return _chat_rows(memory_path, CHAT_CHANNELS[channel_id])
    if channel_id == "notion-api":
        # A.4: a live Notion page is listed by when it was last edited (not the day it was created) and filed by its
        # database or parent page.
        return _episodes(memory_path, lambda fm: str(fm.get("origin") or "") == "notion-api", media=media,
                         when_key="notion_last_edited", decorate=_notion_filing,
                         among=_episode_index(memory_path).origins(_ORIGIN_CHANNELS[channel_id]))
    if channel_id in _ORIGIN_CHANNELS:
        origins = set(_ORIGIN_CHANNELS[channel_id])
        return _episodes(memory_path, lambda fm: str(fm.get("origin") or "") in origins, media=media,
                         among=_episode_index(memory_path).origins(_ORIGIN_CHANNELS[channel_id]))
    if (folder_id := folder_source.folder_id_of(channel_id)) is not None:
        return _folder(memory_path, folder_id)
    return []


def _book_rows(memory_path: Path, channel_id: str, media: "_Media") -> list[dict]:
    """A door's books, one row each. A book has no saved link, so the Feed holds no row for it: its row opens the book's
    page and carries its cover when it has one (ruling 61; an acted-on scan is no save, so it is found by its
    ``book_entity_id``). One whose page waits stays its episode."""
    rows: list[dict] = []
    seen: set[str] = set()
    for f in _episode_index(memory_path).origins((channel_id,)):
        fm = f.frontmatter or {}
        if fm.get("origin") != channel_id or not _live(fm):
            continue
        page = str(fm.get("book_entity_id") or fm.get("media_entity_id") or "").strip()
        if not page:
            # A scan whose number is still being looked up is no item of its own: the book appears when it resolves.
            rows.append({**_episode_row(fm, f.stem), "kind": "unknown", "title": "Looking it up…"}
                        if channel_id == books.SCAN_ORIGIN else _episode_row(fm, f.stem))
        elif page not in seen and (row := media.row(page)) is not None:
            seen.add(page)
            cover = media_preview.preview_path(page, media.pages.get(page) or {})
            rows.append({**row, "kind": "page", "book": True, **({"cover": cover} if cover else {})})
    return rows


def _watched_days(memory_path: Path, origins: set[str]) -> list[dict]:
    """One row per watched day (never the month summaries, which are counted from these days), with `videos`."""
    rows = []
    for f in _episode_index(memory_path).origins(sorted(origins)):
        fm = f.frontmatter or {}
        if str(fm.get("origin") or "") not in origins or not _live(fm) or history_index.kind(fm) == "month":
            continue
        row = _episode_row(fm, f.stem)
        try:
            row["videos"] = max(0, int(fm.get("videos") or len(watch_history.stored_rows(memory_path, fm))))
        except (TypeError, ValueError):
            row["videos"] = 0
        rows.append(row)
    return rows


#: chats-ux-v2 (owner 2026-10-29: "so much repetition") — every chat source lists one row per chat: its channel → the
#: origin its sittings carry. Messages since Sources v4; WhatsApp and Telegram listed one row per sitting, each
#: "Telegram with <name>" beside a compact age, so two chats read as a dozen identical rows.
CHAT_CHANNELS = {"imessage": messages_source.ORIGIN, "whatsapp": "whatsapp", "telegram-chats": "telegram-chats"}
CHAT_ORIGINS = frozenset(CHAT_CHANNELS.values())
#: A chat with the person themselves (WhatsApp's "message yourself", `self_chat`) is named for what it is.
SELF_CHAT_TITLE = "Notes to yourself"
#: A ticked chat with no name kept and nothing stored yet.
UNNAMED_CHAT_TITLE = "Unnamed chat"


def _chat_settings(memory_path: Path, origin: str) -> dict[str, dict]:
    """Each chat's settings entry for a chat source (its name, tick and pin), keyed by the chat's id."""
    from api.services import chat_live, telegram_source, whatsapp_source

    if origin == messages_source.ORIGIN:
        return messages_source.load_settings(memory_path)["conversations"]
    spec = {s.origin: s for s in (whatsapp_source.SPEC, telegram_source.SPEC)}.get(origin)
    if spec is None:
        return {}
    return chat_live.load_settings(memory_path, spec)["conversations"]


def _chat_names(memory_path: Path, origin: str) -> dict[str, str]:
    """The name the person sees for each chat of a live chat source (a group's own name too), from its settings."""
    if origin == messages_source.ORIGIN:
        return {}
    return {cid: c["name"] for cid, c in _chat_settings(memory_path, origin).items() if c.get("name")}


def _iso(at: datetime | None) -> str | None:
    return at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if at else None


def _owner_page(memory_path: Path) -> str | None:
    """The bank's ``owner: true`` page when ``_state.md`` names none yet (a bank before its first Sleep): the first by
    id, the `owner_identity.owner_page_id` tie-break without its observer read."""
    owners = sorted(f.stem for f in bank_index.files(memory_path, "entities")
                    if (f.frontmatter or {}).get("owner") is True)
    return owners[0] if owners else None


def _chat_pictures(memory_path: Path, self_chats: set[str], newest: dict[str, tuple[str, dict]]) -> dict[str, str]:
    """2026-11-03 (owner, on a self-chat's monogram beside the picker's photo: "then why doesnt the pfp appear") — the
    picture a chat's face draws by the one precedence (`entity_picture.resolve_page`) when the chat stands for a page:
    the person's own chat → the owner's page; a one-to-one chat whose newest sitting's correspondent record resolves to
    a page (`messages_photos.chat_pages`, Stage 2's rule) → that page, so the person's own choice and a Contacts photo
    outrank the chat's own photo there too. ``{chat id: an API path on Cicada}``; a chat with no page, or a page with no
    picture, keeps the chat's own photo or its monogram. Reads only pages already on the record; nothing is fetched."""
    from api.services import entity_picture, everyday_names, messages_photos

    pages: dict[str, str] = {}
    owner = (everyday_names.owner_id(memory_path) or _owner_page(memory_path)) if self_chats else None
    if owner:
        pages.update({cid: owner for cid in self_chats})
    try:
        for cid, page in messages_photos.chat_pages(memory_path, set(newest) - set(self_chats), newest=newest).items():
            pages.setdefault(cid, page)
    except Exception:  # noqa: BLE001 — a face without a page's picture keeps its own photo or monogram
        pass
    out: dict[str, str] = {}
    resolved: dict[str, str | None] = {}
    shared: dict = {}
    if pages:
        # The bank's logo sets, people-photo index and chat links, read once for every page (the graph builder's way).
        from api.services import logo_service, person_photo

        try:
            bank = logo_service.bank_name(memory_path)
            shared = {"cached": logo_service.cached_ids(bank), "missed": logo_service.missed_ids(bank),
                      "photos": person_photo.read_meta(bank), "chats": messages_photos.links(memory_path)}
        except Exception:  # noqa: BLE001 — each page then reads its own, as a single-page caller does
            shared = {}
    for cid, page in pages.items():
        if not page or "/" in page or page.startswith("."):
            continue
        if page not in resolved:
            f = bank_index.file(memory_path, "entities", f"{page}.md")
            url = None
            if f is not None:
                try:
                    url = entity_picture.resolve_page(memory_path, page, f.frontmatter or {}, "",
                                                      page_mtime=f.mtime_ns / 1e9, **shared)[0].url
                except Exception:  # noqa: BLE001 — the same: never a failed list for a picture
                    url = None
            resolved[page] = url
        if resolved[page]:
            out[cid] = resolved[page]
    return out


def _count(raw) -> int:
    try:
        return max(0, int(raw or 0))
    except (TypeError, ValueError):
        return 0


def _chat_rows(memory_path: Path, origin: str = messages_source.ORIGIN) -> list[dict]:
    """One row per chat (review of #358: "one row per chat, newest day, N sittings"; every chat source since
    chats-ux-v2), titled by who it is with — the sittings' ``correspondent`` record, else the chat's own name (a
    group's), else the title — dated by its newest sitting, carrying the chat, how many sittings and messages it holds
    and whether it is a group. A sitting with no chat hash (never written today) stays its own episode row.

    2026-11-03 (owner: the synced chats "in the same order as the apps themselves", "right click → pin", "a green dot
    for chats that are synced, and a last synced text") — each chat also says whether it is ticked now (``ticked``)
    and pinned (``pinned``; pinned rows list first, `items`), when its newest stored message was said (``last_at``, the
    apps' order) and when Cicada last stored its words (``synced_at``: the newest write of any of its sittings), and
    its face's ``picture`` when the chat stands for a page (`_chat_pictures`)."""
    photos = source_overview._chat_photos(memory_path)
    states = _chat_settings(memory_path, origin)
    names = _chat_names(memory_path, origin)
    chats: dict[str, dict] = {}
    selves: set[str] = set()
    records: dict[str, tuple[str, dict]] = {}   # each chat's newest sitting's correspondent record
    rows = []
    for f in _episode_index(memory_path).origins((origin,)):
        fm = f.frontmatter or {}
        if fm.get("origin") != origin or not _live(fm):
            continue
        row = _episode_row(fm, f.stem)
        cid = str(fm.get("conversation") or "")
        if not messages_source.CONVERSATION_ID_RE.match(cid):
            rows.append(row)
            continue
        record = fm.get("correspondent") if isinstance(fm.get("correspondent"), dict) else {}
        name = ((SELF_CHAT_TITLE if fm.get("self_chat") else "") or _title(record.get("name"), fallback="")
                or _title(names.get(cid), fallback=""))
        if fm.get("self_chat"):
            selves.add(cid)
        last = str(fm.get("sitting_last_at") or fm.get("timestamp") or "")
        if not fm.get("source_deleted_at") and (cid not in records or last >= records[cid][0]):
            records[cid] = (last, record)
        held = chats.get(cid)
        if held is None:
            chats[cid] = held = {**_row("chat", cid, name or row["title"], row["day"], None), "sittings": 0,
                                 "messages": 0}
            held["_sort"] = row["_sort"]
            held["_last"] = held["_synced"] = None
        held["sittings"] += 1
        held["messages"] += _count(fm.get("message_count"))
        if fm.get("group"):
            held["group"] = True
        said = _instant(fm.get("sitting_last_at")) or _instant(fm.get("timestamp"))
        if said and (held["_last"] is None or said > held["_last"]):
            held["_last"] = said
        written = datetime.fromtimestamp(f.mtime_ns / 1e9, tz=timezone.utc)
        if held["_synced"] is None or written > held["_synced"]:
            held["_synced"] = written
        if row["_sort"] >= held["_sort"]:
            held["_sort"], held["day"] = row["_sort"], row["day"]
            if name:
                held["title"] = name
    pictures = _chat_pictures(memory_path, selves, records) if chats else {}
    for cid, held in chats.items():
        held["chat"] = {"id": cid, "label": held["title"], "photo": photos.get(cid)}
        if pictures.get(cid):
            held["chat"]["picture"] = pictures[cid]
        if not held["messages"]:
            del held["messages"]       # sittings written before counts were kept: no number rather than a false 0
        state = states.get(cid) or {}
        held["ticked"] = bool(state.get("ticked"))
        if state.get("pinned"):
            held["pinned"] = True
        last, synced = held.pop("_last"), held.pop("_synced")
        if last:
            held["last_at"] = _iso(last)
            held["_sort"] = max(held["_sort"], last.timestamp())
        if synced:
            held["synced_at"] = _iso(synced)
        rows.append(held)
    # 2026-11-03 — a chat the person ticked lists at once, before its first message is stored (live from the tick):
    # its name from its settings, "Synced", no recency; it opens to an empty conversation. Ids and names only.
    for cid, state in states.items():
        if cid in chats or not state.get("ticked") or not messages_source.CONVERSATION_ID_RE.match(cid):
            continue
        title = _title(state.get("name"), fallback="") or UNNAMED_CHAT_TITLE
        row = {**_row("chat", cid, title, None, None), "sittings": 0, "ticked": True}
        row["chat"] = {"id": cid, "label": title, "photo": photos.get(cid)}
        if state.get("group"):
            row["group"] = True
        if state.get("pinned"):
            row["pinned"] = True
        rows.append(row)
    return rows


def chat_sittings(memory_path: Path, conversation: str) -> dict | None:
    """One chat's sittings, newest first — what its row opens to: each sitting's episode (its stored conversation, read
    with `GET /episodes/{id}/text`), its day and how many messages it holds. Titles are not repeated: the row above
    already names the chat. Any chat source's chat (each reader hashes its own ids). None for an id that is not a chat
    hash, or a chat Cicada holds nothing of and the person has not ticked.

    2026-11-03 (G179's ticked-only rail, on the chat page's panel: an unticked chat shows its name, picture and recency,
    never its messages) — ``ticked`` says whether the chat is ticked now on any chat source, and an unticked chat
    lists no sittings, so no client of this route opens its words from the chat's page; what was stored stays in
    memory, read where it is cited (the Reader). A ticked chat with nothing stored yet answers an empty list."""
    from api.services import messages_photos

    if not messages_source.CONVERSATION_ID_RE.match(str(conversation or "")):
        return None
    ticked = conversation in messages_photos.ticked_chats(Path(memory_path))
    out = []
    for f in _episode_index(Path(memory_path)).by_conversation.get(conversation, ()):
        fm = f.frontmatter or {}
        if (fm.get("origin") not in CHAT_ORIGINS or not _live(fm)
                or str(fm.get("conversation") or "") != conversation):
            continue
        row = _episode_row(fm, f.stem)
        out.append({"id": row["id"], "day": row["day"], "messages": _count(fm.get("message_count")) or None,
                    "_sort": row["_sort"]})
    if not out and not ticked:
        return None
    out.sort(key=lambda r: (-r["_sort"], r["id"]))
    sittings = [{k: v for k, v in r.items() if k != "_sort"} for r in out] if ticked else []
    return {"conversation": conversation, "ticked": ticked, "sittings": sittings}


#: A watched day's videos on the wire: at most this many (a day keeps at most `watch_history.MAX_PER_DAY`).
DAY_VIDEOS_MAX = 400


def watched_day(memory_path: Path, episode_id: str) -> dict | None:
    """Sources v4 — one watched day's videos, in the order they were watched: each one's title, channel, the times it
    was watched, its URL (the provider's own watch page) and, for YouTube, its video id (the key its thumbnail is asked
    under, :func:`day_has_video`) and the saved page when the person also saved it (`media_entity_id`, so a click
    lands where a saved item opens). Read from the day's own record; nothing is fetched and no model reads it (ruling
    30). None for an id that is not a live watched day."""
    from api.services import video_urls

    f = bank_index.file(Path(memory_path), "episodes", f"{episode_id}.md")
    fm = (f.frontmatter or {}) if f is not None else {}
    if (str(fm.get("origin") or "") not in watch_history.HISTORY_ORIGINS or not _live(fm)
            or history_index.kind(fm) == "month"):
        return None
    media = _Media(Path(memory_path))
    videos = []
    for r in watch_history.stored_rows(Path(memory_path), fm)[:DAY_VIDEOS_MAX]:
        if not isinstance(r, dict) or not watch_history.watch_url(str(r.get("url") or "")):
            continue
        url = str(r["url"])
        ref = video_urls.resolve(url)
        indexed = media.by_hash.get(media_ingestor.url_hash(url))
        page = str(indexed.get("media_entity_id") or "") if isinstance(indexed, dict) else ""
        videos.append({
            "url": url,
            "title": _title(r.get("title"), fallback="Untitled video"),
            "channel": _title(r.get("channel"), fallback="") or None,
            "times": [str(t) for t in (r.get("times") or []) if t][: watch_history.MAX_TIMES],
            "video_id": ref.video_id if ref is not None and ref.provider == "youtube" else None,
            "media_entity_id": page if page and media.row(page) is not None else None,
        })
    return {"episode": str(fm.get("id") or episode_id), "day": str(fm.get("watched_on") or fm.get("original_date") or ""),
            "platform": str(fm.get("platform") or ""), "videos": videos}


def day_has_video(memory_path: Path, episode_id: str, video_id: str) -> bool:
    """Whether ``video_id`` is a YouTube video the watched day ``episode_id`` records — the only ids whose still the
    backend asks YouTube's own thumbnail host for (owner 2026-10-19), and only for a day the person opened (the route
    is keyed by the day). One file read, never a walk of the bank; never an id a request merely names."""
    from api.services import video_urls

    if not media_preview.youtube_id_ok(video_id):
        return False
    f = bank_index.file(Path(memory_path), "episodes", f"{episode_id}.md")
    fm = (f.frontmatter or {}) if f is not None else {}
    if str(fm.get("origin") or "") != watch_history.ORIGINS["youtube"] or not _live(fm):
        return False
    for r in watch_history.stored_rows(Path(memory_path), fm)[:DAY_VIDEOS_MAX]:
        if isinstance(r, dict) and video_id in str(r.get("url") or ""):
            ref = video_urls.resolve(str(r["url"]))
            if ref is not None and ref.provider == "youtube" and ref.video_id == video_id:
                return True
    return False


def saved_faces(memory_path: Path, list_id: str, *, limit: int = 3) -> tuple[list[dict], int]:
    """A saved source's faces, from the same set its list lists (review of #358: a row never says "Nothing saved"
    beside faces): the sites of its live saved pages — never a bookmark that left the browser — those whose own icon is
    already cached first, then the rest, each newest first, one face per site (`{id, label, site}`: the newest page of
    that site, its bare host, its site key), and how many more sites there are."""
    from api.services import logo_service

    rows = [r for r in _collect(Path(memory_path), list_id) if r.get("kind") == "media" and not r.get("left")]
    rows.sort(key=lambda r: (-r["_sort"], r["title"].casefold(), r["id"]))
    seen: dict[str, dict] = {}
    known: set[str] = set()
    hits = logo_service.own_site_hits(memory_path)
    for r in rows:
        where = _site(r.get("_url"))
        if where.get("site") and where["site"] not in seen:
            seen[where["site"]] = {"id": r["id"], "label": where["host"], "site": where["site"]}
            if logo_service.own_site_domain(str(r.get("_url") or "")) in hits:
                known.add(where["site"])
    # marks-2 (owner 2026-10-20: a letter where the site has its own picture) — the newest sites whose icon is already
    # cached come first, then the rest, newest first; the app asks those as they show (`SiteIconStore`).
    faces = sorted(seen.values(), key=lambda f: f["site"] not in known)
    return faces[:limit], max(0, len(faces) - limit)


def _folder(memory_path: Path, folder_id: str) -> list[dict]:
    """One row per file, as the row counts notes: a long file is staged as one episode per section
    (`folder_source.drafts_for_file`), and the list names the file once, by its own name, opening at its first
    section. The folder's label and the path are not repeated — the row already says which folder (DR-38)."""
    by_file: dict[str, tuple[str, dict, str]] = {}
    for f in _episode_index(memory_path).by_folder.get(folder_id, ()):
        fm = f.frontmatter or {}
        if fm.get("origin") != folder_source.ORIGIN or str(fm.get("folder_id") or "") != folder_id or not _live(fm):
            continue
        relpath = str(fm.get("relpath") or fm.get("source_id") or f.stem)
        sid = str(fm.get("source_id") or "")
        # The whole file (no `#section`) or its intro first, then the lowest source id: a stable first section.
        rank = "0" if "#" not in sid else ("1" if sid.endswith("#intro") else "2" + sid)
        held = by_file.get(relpath)
        if held is None or rank < held[0]:
            by_file[relpath] = (rank, fm, f.stem)
    rows = []
    for relpath, (_, fm, stem) in by_file.items():
        name = relpath.rsplit("/", 1)[-1]
        stem_name = name.rsplit(".", 1)[0] if "." in name.lstrip(".") else name
        row = _episode_row(fm, stem)
        if fm.get("folder_kind") != "meetings":   # a meeting is listed by its own title (G95), a note by its file
            row["title"] = _title(stem_name, fallback=row["title"])
        else:
            # 2026-11-04 (owner: "the view of meeting transcriptions") — a meeting row says how long it ran, when the
            # recorder wrote it down (`meeting_transcripts`' `duration_s`).
            meeting = fm.get("meeting") if isinstance(fm.get("meeting"), dict) else {}
            if isinstance(meeting.get("duration_s"), int) and meeting["duration_s"] > 0:
                row["duration_s"] = meeting["duration_s"]
        rows.append(row)
    return rows


def _why(memory_path: Path, episode_id) -> dict | None:
    """The newest answer to "What made you save this?" on the link's episode (`saved_why`, G191), as the row shows it:
    the reasons' labels (a stored project as "For <name>") and the person's own words, one line. None without one."""
    episode_id = str(episode_id or "").strip()
    if not episode_id:
        return None
    f = bank_index.file(memory_path, "episodes", f"{episode_id}.md")
    records = saved_why.records_of((f.frontmatter or {}) if f is not None else {})
    if not records:
        return _folder_why(memory_path, (f.frontmatter or {}) if f is not None else {})
    newest = saved_why.wire(records[-1], added_at=None) or {}
    labels = list(newest.get("labels") or [])
    if project := newest.get("project"):
        labels.append(f"For {saved_why._name_of(memory_path, project)}")
    text = " ".join(str(newest.get("text") or "").split())
    if text:
        text, _ = episode_scrub.scrub(text)
        text = text if len(text) <= WHY_CAP else text[: WHY_CAP - 1].rstrip() + "…"
    if not labels and not text:
        return None
    return {"labels": labels, "text": text or None}


def _folder_why(memory_path: Path, fm: dict) -> dict | None:
    """G221: a save with no answer of its own shows what its folders' reasons say, marked: ``fromFolders`` names the
    folders (said about them, never about this save), so a row never shows it as the person's answer about the save."""
    from api.services import save_folders

    held = save_folders.inherited(memory_path, fm)
    if not held:
        return None
    labels = list(dict.fromkeys(label for e in held for label in e["labels"]))
    text = " ".join(" ".join(str(e["text"]).split()) for e in held if e.get("text"))
    if text:
        text, _ = episode_scrub.scrub(text)
        text = text if len(text) <= WHY_CAP else text[: WHY_CAP - 1].rstrip() + "…"
    return {"labels": labels, "text": text or None, "fromFolders": [e["folder"] for e in held]}


#: What Notes itself calls a note (`id of note`). An id from an older shape, or a key made up when a dump had none,
#: is no place: Notes would only say it has no such note.
_NOTE_ID = re.compile(r"x-coredata://[A-Za-z0-9._/-]+\Z")
_WEB_SCHEMES = ("http", "https")
_GITHUB_HOSTS = ("github.com", "www.github.com")


def _web_place(raw) -> dict | None:
    """A stored URL is data: only a plain http(s) link with a host is a place. ``file:``, a custom scheme, a link
    carrying credentials and anything a browser and this parser could read differently (a backslash, a space, a control
    character) is none. The host is what says GitHub, so a look-alike is only a web link."""
    url = str(raw or "")
    if not url or any(c.isspace() or ord(c) < 32 or c == "\\" for c in url):
        return None
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme.lower() not in _WEB_SCHEMES or not host or parts.username or parts.password:
            return None
        parts.port   # raises on a malformed port
    except ValueError:
        return None
    return {"kind": "github" if host in _GITHUB_HOSTS else "web", "url": url}


def _row_place(row: dict) -> dict | None:
    """Where a listed item lives, from what its row already holds: nothing is fetched or looked up."""
    note = str(row.get("_note") or "")
    if _NOTE_ID.match(note):
        return {"kind": "notes", "note_id": note}
    return _web_place(row.get("_url")) or _web_place(row.get("_place_url"))


def place(memory_path: Path, channel_id: str, item_id: str) -> dict | None:
    """Where one item of this channel lives, or None: a channel it does not list, or no place known. Only what the
    channel lists can be asked, so a retired note or a hidden page never answers (G234 never lists them). Read when the
    person clicks; the Notes branch reads the id from a header, never a body."""
    memory_path = Path(memory_path)
    if not known(memory_path, channel_id):
        return None
    for row in _collect(memory_path, channel_id):
        if row.get("id") == item_id:
            return _row_place(row)
    return None


def _enrich(memory_path: Path, row: dict) -> dict:
    """A served saved-link row gains its `site` and its `why`, any row with a known place its kind; every private key
    is dropped."""
    out = {k: v for k, v in row.items() if not k.startswith("_")}
    if row.get("_snippet_of") and (snippet := _snippet(memory_path, row["_snippet_of"], str(row.get("title") or ""))):
        out["snippet"] = snippet
    if found := _row_place(row):
        out["place"] = found["kind"]
    if row.get("kind") == "episode" and row.get("_url"):
        out.update(_site(row["_url"]))
    if row.get("kind") == "media":
        out.update(_site(row.get("_url")))
        # marks-2 (owner 2026-10-20: "none of the YouTube stuff shows thumbnails") — a saved YouTube video's row draws
        # its still, asked by the page's id (`GET /sources/saved/{id}/still`); the id itself never rides the wire.
        if media_preview.youtube_video_id(str(row.get("_url") or "")):
            out["video"] = True
        if why := _why(memory_path, row.get("_episode")):
            out["why"] = why
    return out


#: source-page-v3 — the longest search a source page sends; past it the words are cut, never refused.
Q_MAX = 200


def _latest(rows: list[dict]) -> str | None:
    """The day the newest item came in — the source page's "last item <day>" (owner 2026-10-29: "a better status for
    when it's connected"). Ruling 39: when Cicada received an item days after its own date (``received``), that day
    counts, so an old chat's history read today says today, and a feed's back catalogue never reads as stale; so does the
    day a list was read, for a save nobody can date (``_came``, G245). A day
    still ahead (a calendar's coming event) is not an item that came in: it is never the answer. Days here are
    the person's own (:func:`_day`); an app from before that clamps to its own today, which changes nothing now."""
    today = episode_ids.own_today().isoformat()
    days = [d for r in rows for d in (r.get("received"), r.get("day"), r.get("_came")) if d and d <= today]
    return max(days) if days else None


def _haystack(row: dict) -> str:
    """What a source page's search reads of a row without opening anything: its title, a chat's name and the bare
    host of a saved link (never the URL's path or query)."""
    chat = row.get("chat") if isinstance(row.get("chat"), dict) else {}
    host = reading_hosts.display_host(reading_hosts.host_of(str(row.get("_url") or ""))) if row.get("_url") else ""
    return " ".join(str(x) for x in (row.get("title"), chat.get("label"), host, row.get("_author")) if x)


def _search(memory_path: Path, rows: list[dict], q: str) -> list[dict]:
    """The rows ``q`` finds (source-page-v3): every word in the row's own words (:func:`_haystack`, folded, AND), or —
    where the words index has them — in the words of the episode the row is (a note, a watched day, a sitting, a
    conversation), the saved link's episode, or any sitting of a chat. Order is kept; the query is never logged."""
    from api.services import search_index

    hits = search_index.episodes_with_words(memory_path, q) or set()
    chats: set[str] = set()
    if hits and any(r.get("kind") == "chat" for r in rows):
        for ep in hits:   # a chat row stands for its sittings: a sitting that matched finds its chat
            f = bank_index.file(memory_path, "episodes", f"{ep}.md")
            if f is not None and (cid := str((f.frontmatter or {}).get("conversation") or "")):
                chats.add(cid)
    out = []
    for r in rows:
        if text_fold.contains_all(_haystack(r), q):
            out.append(r)
        elif r.get("kind") == "chat":
            if r.get("id") in chats:
                out.append(r)
        elif r.get("id") in hits or (r.get("_episode") and r.get("_episode") in hits):
            out.append(r)
    return out


class UnknownStream(ValueError):
    """``stream`` names no stream (`source_streams`): the route answers 404, never an empty page."""


#: The keys of a url-index entry that carry a post's own day, when the list showed one (G245). A saved list's own record
#: keeps it in the episode's frontmatter (``posted``), which :func:`source_streams.row_fields` reads first. A saved list's own record
#: keeps it in the episode's frontmatter (``posted``), which :func:`source_streams.row_fields` reads first.
POSTED_KEYS = ("posted_at", episode_time.PUBLISHED_KEY)


def _posted(media: "_Media", row: dict) -> str | None:
    entry = media.by_entity.get(str(row.get("id") or "")) or {}
    for key in POSTED_KEYS:
        if day := _day(entry.get(key)):
            return day
    return row.get("_posted_day")   # the post's own id says it (`save_dates.posted_day`)


def filtered_rows(memory_path: Path, channel_id: str, *, collection: str | None = None, stream: str | None = None,
                  folder: str | None = None, account: str | None = None) -> list[dict]:
    """Every row of a known channel, kept to one collection, stream, folder or account of the person's own as :func:`items` documents — unpaged,
    unsorted and with their private keys, for :func:`serve_rows`. G260 S2: the saves grid (`saved_items`) reads every saved
    source's rows through this, so a source's "All N" and the grid filtered to it list the same set."""
    from api.services import source_streams

    rows = _collect(memory_path, channel_id)
    if collection:
        if channel_id in ("notes", "notion-api"):
            rows = [r for r in rows if collection in _folder_ids_of(channel_id, r)]   # A.4: a folder holds what is under it
        else:
            rows = [r for r in rows if r.get("_collection") == collection]
    if stream:
        if source_streams.spec_of(stream) is None:
            raise UnknownStream(stream)
        held = source_streams.stream_members(memory_path, stream)
        if held is not None:
            # The same membership the stream's count is made of: a post first kept by another door (a saved link) that
            # the list holds too is a row of it, so the list shows exactly what the count says.
            have = {r.get("id") for r in rows}
            rows = [r for r in rows if r.get("id") in held]
            if source_streams.spec_of(stream).channel == channel_id:
                media = _Media(memory_path)
                rows += [row for entity_id in sorted(held - have) if (row := media.row(entity_id)) is not None]
    if folder and text_fold.fold(folder).strip():
        rows = source_streams.folder_matches(memory_path, rows, _media_pages(memory_path).pages, folder)
    if account:
        labels = save_accounts.labels(memory_path)
        rows = [r for r in rows if any(save_accounts.same(name, account) for names in
                                       labels.get(str(r.get("_episode") or r.get("id") or ""), {}).values() for name in names)]
    return rows


def search_rows(memory_path: Path, rows: list[dict], q: str | None) -> list[dict]:
    """The rows a source page's one search finds (:func:`_search`); words that fold to nothing keep every row."""
    query = str(q or "").strip()[:Q_MAX]
    return _search(memory_path, rows, query) if text_fold.fold(query).strip() else rows


def latest(rows: list[dict]) -> str | None:
    """The day the newest of ``rows`` came in (:func:`_latest`)."""
    return _latest(rows)


def serve_rows(memory_path: Path, shown: list[dict]) -> list[dict]:
    """The served shape of one page of rows: each enriched (:func:`_enrich`) with its list fields
    (:func:`source_streams.row_fields`), every private key dropped."""
    from api.services import source_streams

    extras = source_streams.row_fields(memory_path, shown, _media_pages(memory_path).pages,
                                       lambda row, media=_Media(memory_path): _posted(media, row))
    mine = save_accounts.told_apart(memory_path, [str(r.get("_episode") or r.get("id") or "") for r in shown])
    return [{**_enrich(memory_path, r), **extras.get(r.get("id"), {}), **({"savedFrom": who} if who else {})}
            for r, who in zip(shown, mine)]


def items(memory_path: Path, channel_id: str, *, offset: int = 0, limit: int = LIMIT_DEFAULT,
          q: str | None = None, collection: str | None = None, stream: str | None = None,
          folder: str | None = None, account: str | None = None) -> dict | None:
    """One page of what `channel_id` brought in, newest first — or None for a channel this bank does not know.

    source-page-v3 (owner 2026-10-29): ``q`` narrows the list to what it finds (:func:`_search`); ``total`` is then
    the matches' count and ``all`` the channel's whole count, and ``latest`` is the day the newest item came in
    (:func:`_latest`, over the whole channel whatever ``q`` says). ``collection`` (2026-11-04) keeps one collection's
    items (a calendar, a Reminders list, a Notes folder — :func:`collections`' ids); ``all`` and ``latest`` are then
    that collection's.

    G245: ``stream`` (a stream id from ``GET /sources/streams``) keeps the rows that stream holds — list membership, so a
    post bookmarked first and liked later is in both — and ``folder`` one of the site's own folders (a bookmark folder, a
    collection, a playlist), by name; ``all`` is then that stream's or folder's. A stream that is the whole channel (a
    history, a notes list) keeps every row; an unknown stream raises :class:`UnknownStream`. A saved-list row gains
    ``lists``, ``folders``, ``depth`` and ``posted`` (:func:`source_streams.row_fields`). ``account`` (G291) keeps what came
    from one of the person's own accounts there; a row says which (``savedFrom``) only where they have several."""
    memory_path = Path(memory_path)
    if not known(memory_path, channel_id):
        return None
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), LIMIT_MAX))
    rows = filtered_rows(memory_path, channel_id, collection=collection, stream=stream, folder=folder, account=account)
    everything = len(rows)
    latest = _latest(rows)
    query = str(q or "").strip()[:Q_MAX]
    if text_fold.fold(query).strip():
        rows = _search(memory_path, rows, query)
    # A chat the person pinned lists first (2026-11-03, `_chat_rows`); every other row has no pin.
    rows.sort(key=lambda r: (not r.get("pinned"), -r["_sort"], r["title"].casefold(), r["id"]))
    page = serve_rows(memory_path, rows[offset:offset + limit])
    out = {"channel": channel_id, "total": len(rows), "all": everything, "latest": latest, "offset": offset,
           "limit": limit, "items": page}
    if channel_id == "notes":
        out["pinsRead"] = notes_sync.pins_read(memory_path)   # A.4: could the last read tell which notes are pinned?
    return out


#: 2026-11-04 — the channels whose items live in collections the way their own app files them.
COLLECTION_CHANNELS = ("notes", calendar_local.CHANNEL_ID, reminders_local.CHANNEL_ID, "notion-api")


def _folder_ids_of(channel_id: str, row: dict) -> set[str]:
    """A.4 (G245): the ids of every folder a Notes or Notion row sits in or under — its own and each ancestor's. A parent
    folder's page lists what the tree's ``total`` counts (the folder's own notes and everything under it), so the number
    beside a folder and the rows under it always agree; ``count`` stays what the folder holds itself. The ids are the tree's
    own (`note_collection_id`, `notion_collection_id`), so a collection id from ``collections`` always matches."""
    if channel_id == "notes":
        account, names = str(row.get("_account") or ""), tuple(row.get("_path") or ())
        return {note_collection_id(account, names[depth - 1], names[:depth]) for depth in range(1, len(names) + 1)} \
            or {str(row.get("_collection") or "")}
    chain = tuple(row.get("_chain") or ())
    return {notion_collection_id(chain[:depth]) for depth in range(1, len(chain) + 1)} or {str(row.get("_collection") or "")}


def _folder_tree(rows: list[dict], *, node_id, listed: list[tuple[str, tuple]] = ()) -> list[dict]:
    """A.4 (G245): a channel's folders as a tree, each account's folders flattened in display order (a folder, then
    everything under it).

    Each row names the folder it sits in as a chain of ``(key, name)`` segments (``_chain``, outermost first) and its
    account (``_account``). Every prefix of a chain is a folder — a parent with no note of its own is still one — and so
    is every folder ``listed`` (``[(account, chain)]`` in the owning app's own order, empty ones included). Siblings come
    in the order the list gives them, a folder it does not name after them by name; a flat list that puts a child before
    its parent is no matter, because only siblings are compared.

    Returns ``[{name, collections: [{id, name, count, total, latest, path, parent, children, depth}], unfiled}]`` in no
    particular account order (the caller orders accounts). ``count`` is what the folder itself holds, ``total`` with
    everything under it; ``unfiled`` is the account's rows with no chain."""
    accounts: dict[str, dict] = {}
    hints: dict[tuple, int] = {}

    def acct_of(account: str) -> dict:
        return accounts.setdefault(account, {"name": account or None, "nodes": {}, "unfiled": 0})

    def node(account: str, chain: tuple) -> dict:
        nodes = acct_of(account)["nodes"]
        keys = tuple(k for k, _ in chain)
        if keys not in nodes:
            nodes[keys] = {"chain": chain, "rows": [], "name": chain[-1][1]}
        return nodes[keys]

    def spread(account: str, chain: tuple) -> dict:
        for depth in range(1, len(chain)):
            node(account, chain[:depth])
        return node(account, chain)

    for position, (account, chain) in enumerate(listed):
        if chain:
            spread(account, tuple(chain))
            hints.setdefault((account, tuple(k for k, _ in chain)), position)
    for row in rows:
        account, chain = str(row.get("_account") or ""), tuple(row.get("_chain") or ())
        if chain:
            spread(account, chain)["rows"].append(row)
        else:
            acct_of(account)["unfiled"] += 1
    out = []
    for account, acct in accounts.items():
        nodes = acct["nodes"]
        kids: dict[tuple, list[tuple]] = {}
        for keys in nodes:
            kids.setdefault(keys[:-1], []).append(keys)

        def order(keys: tuple, account=account, nodes=nodes) -> tuple:
            at = hints.get((account, keys))
            return (0, at, "", "") if at is not None else (1, 0, str(nodes[keys]["name"]).casefold(),
                                                           node_id(account, nodes[keys]["chain"]))

        flat: list[dict] = []

        def walk(parent: tuple, account=account, nodes=nodes, kids=kids, order=order, flat=flat) -> int:
            total = 0
            for keys in sorted(kids.get(parent, ()), key=order):
                item = nodes[keys]
                chain = item["chain"]
                entry = {"id": node_id(account, chain), "name": item["name"], "count": len(item["rows"]), "total": 0,
                         "latest": _latest(item["rows"]), "path": [n for _, n in chain],
                         "parent": node_id(account, chain[:-1]) if len(chain) > 1 else None,
                         "children": [node_id(account, nodes[k]["chain"]) for k in sorted(kids.get(keys, ()), key=order)],
                         "depth": len(chain) - 1}
                flat.append(entry)
                entry["total"] = entry["count"] + walk(keys)
                total += entry["total"]
            return total

        walk(())
        out.append({"name": acct["name"], "collections": flat, "unfiled": acct["unfiled"]})
    return out


def collections(memory_path: Path, channel_id: str) -> dict | None:
    """Where a channel's items live, as their own app files them (owner 2026-11-04: "starting from those that are
    iCloud … then you go into it … you can see folders"): accounts, each holding its collections with how many items
    each holds and the day the newest came in — or None for a channel this bank does not know. A channel that files
    nothing this way (Contacts, a meeting folder) answers no accounts, and the page lists its items directly.

    Names come from where the bank already keeps them: a Notes folder and its account from the Notes index; a calendar
    and a Reminders list from what the channel's last sync named (`source_collections`). A collection the last sync no
    longer named (a calendar removed, a list unticked) keeps its items, under its id's last known name or, with none,
    the channel's own word. Accounts list in the order the apps put them — iCloud, then this Mac, then the rest by
    name; a collection by name. Every name is clipped and scrubbed of nothing new: they are titles the episodes'
    bodies already hold."""
    memory_path = Path(memory_path)
    if not known(memory_path, channel_id):
        return None
    if channel_id in FEED_CHANNELS:
        return _feed_tree(memory_path, channel_id)
    if channel_id not in COLLECTION_CHANNELS:
        return {"channel": channel_id, "accounts": []}
    rows = _collect(memory_path, channel_id)
    if channel_id == "notes":
        return _notes_tree(memory_path, rows)
    if channel_id == "notion-api":
        return _notion_tree(rows)
    named = source_collections.known(memory_path, channel_id)
    fallback = {calendar_local.CHANNEL_ID: "Calendar", reminders_local.CHANNEL_ID: "Reminders"}.get(channel_id, "Notes")
    groups: dict[str, dict] = {}
    for row in rows:
        cid = str(row.get("_collection") or "")
        record = named.get(cid) or {}
        account, title, kind = record.get("account") or "", record.get("title") or fallback, record.get("provider")
        acct = groups.setdefault(account, {"name": account or None, "provider": kind, "collections": {}})
        acct["provider"] = acct["provider"] or kind
        coll = acct["collections"].setdefault(cid, {"id": cid, "name": title, "count": 0, "_days": []})
        coll["count"] += 1
        coll["_days"].append(row)
    accounts = []
    for acct in groups.values():
        colls = [{"id": c["id"], "name": c["name"], "count": c["count"], "latest": _latest(c["_days"])}
                 for c in acct["collections"].values()]
        colls.sort(key=lambda c: (str(c["name"]).casefold(), c["id"]))
        accounts.append({"name": acct["name"], "provider": acct["provider"],
                         "count": sum(c["count"] for c in colls), "collections": colls})
    accounts.sort(key=_account_order)
    return {"channel": channel_id, "accounts": accounts}


def _notes_tree(memory_path: Path, rows: list[dict]) -> dict:
    """Apple Notes' folders as Notes draws them (A.4, owner 2026-11-24: "respect the folder structure"): each account's
    folders nested, in the order the app listed them in Notes, an empty folder included. A library the app has not sent
    paths for yet is the flat leaf list it was, by name. ``pinsRead`` says whether the last read could tell which notes
    are pinned (Full Disk Access), so the page can say when it could not. G234: how many locked notes the last read
    found, kept only as this count (`notes_sync.locked_count`)."""
    for row in rows:
        names = row.get("_path") or ()
        row["_chain"] = tuple((n, n) for n in names) or (("", "Notes"),)
    listed = [(f["account"], tuple((n, n) for n in f["path"])) for f in notes_sync.stored_folders(memory_path)]
    tree = _folder_tree(rows, listed=listed,
                        node_id=lambda account, chain: note_collection_id(account, chain[-1][0], [k for k, _ in chain]))
    accounts = [{"name": a["name"], "provider": None, "count": sum(c["count"] for c in a["collections"]),
                 "collections": a["collections"]} for a in tree]
    accounts.sort(key=_account_order)
    return {"channel": "notes", "accounts": accounts, "locked": notes_sync.locked_count(memory_path),
            "pinsRead": notes_sync.pins_read(memory_path)}


def _notion_tree(rows: list[dict]) -> dict:
    """The live Notion pages by the database or parent page they were read under (A.4). One unnamed account; a page read
    before its parents were kept is unfiled and still listed on the source's own page."""
    tree = _folder_tree(rows, node_id=lambda _account, chain: notion_collection_id(chain))
    accounts = [{"name": None, "provider": None,
                 "count": sum(c["count"] for c in a["collections"]) + a["unfiled"],
                 "collections": a["collections"], "unfiled": a["unfiled"]} for a in tree]
    return {"channel": "notion-api", "accounts": accounts}


def _account_order(account: dict) -> tuple:
    """iCloud first, then this Mac, then the other accounts by name, an unnamed one (an older sync's) last."""
    name = str(account.get("name") or "")
    kind = account.get("provider") or {"icloud": "icloud", "on my mac": "local"}.get(name.casefold())
    rank = 0 if kind == "icloud" else 1 if kind == "local" else 3 if not name else 2
    return rank, name.casefold()


def saved_episode_site(memory_path: Path, episode_id: str) -> str | None:
    """The one site a saved link's own icon may be asked of BEFORE Sleep made its page (owner 2026-10-20): a Waiting
    row of a bookmark or a saved post is an episode, with no media id yet. Same rule as :func:`saved_link_site`, read
    from the episode's own record: a live episode of a saved source (``intent_of`` its source key is ``saved``) whose
    frontmatter names the link (``url``) — the registrable domain of THAT URL (``logo_service.own_site_domain``), else
    None and nothing is asked. A conversation, a captured page, a tab group or a watched day never qualifies; the
    caller never supplies the site."""
    from api.services import episode_ids, logo_service

    if not episode_ids.EPISODE_ID_RE.fullmatch(episode_id or ""):
        return None
    f = bank_index.file(Path(memory_path), "episodes", f"{episode_id}.md")
    url = saved_episode_url((f.frontmatter or {}) if f is not None else {})
    return logo_service.own_site_domain(url) if url else None


def saved_episode_url(fm: dict) -> str | None:
    """The link a saved-source episode names (its frontmatter ``url``), for a live episode of a saved source that is
    not a conversation — else None. One predicate for the Waiting row's site key and its icon door."""
    if not fm or not _live(fm) or fm.get("session_id"):
        return None
    if source_overview.intent_of(source_overview.source_key(fm)) != "saved":
        return None
    return str(fm.get("url") or "").strip() or None


def is_saved_link_page(fm: dict) -> bool:
    """A live media page a `saved` source owns (an origin a `saved` row owns, or none, as Files & links takes) — the one
    predicate behind the media icon route and every row's ``siteKey`` (review of #372: a key on a page the route refuses
    would record a miss for the whole site)."""
    if not fm or fm.get("type") != "media" or source_overview.is_hidden(fm):
        return False
    origin = str(fm.get("origin") or "").strip()
    owner = source_overview.source_key({"origin": origin}) if origin else "files"
    return source_overview.intent_of(owner) == "saved"


def media_video_id(memory_path: Path, media_entity_id: str) -> str | None:
    """The YouTube video a saved link's page is (marks-2, owner direction 2026-10-19/20): the id `video_urls` resolves
    from THIS page's own URL (the url index's entry, else its frontmatter), only for a live media page a saved source
    owns (`is_saved_link_page`, the site-icon route's predicate) — else None and nothing is asked. Never an id the caller supplies; the still is keyed by it so a video watched and
    saved is asked once (`media_preview.ensure_video_still`)."""
    memory_path = Path(memory_path)
    f = bank_index.file(memory_path, "entities", f"{media_entity_id}.md")
    fm = (f.frontmatter or {}) if f is not None else {}
    if not is_saved_link_page(fm):   # security review of #387: a saved link's page, the media icon route's predicate
        return None
    try:
        index = media_ingestor.load_url_index(memory_path)
    except Exception:
        index = {}
    media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
    url = next((str(e.get("url") or "") for e in (index.values() if isinstance(index, dict) else [])
                if isinstance(e, dict) and str(e.get("media_entity_id") or "") == media_entity_id
                and not e.get("alias_of")), "") or str(fm.get("url") or media.get("url") or "")
    return media_preview.youtube_video_id(url) if url else None


def saved_link_site(memory_path: Path, media_entity_id: str) -> str | None:
    """The one site a saved link's own icon may be asked of (owner ruling 2026-10-19): the registrable domain of THIS
    link's own URL (`logo_service.own_site_domain`), only for a live media page a saved source lists (a bookmark, a
    saved post, a pasted link — an origin a `saved` row owns, or none, as Files & links takes) — else None, and the
    route answers 404 with nothing asked. Never a name the caller supplies: the site comes from the bank's record."""
    from api.services import logo_service

    memory_path = Path(memory_path)
    f = bank_index.file(memory_path, "entities", f"{media_entity_id}.md")
    if not is_saved_link_page((f.frontmatter or {}) if f is not None else {}):
        return None
    fm = f.frontmatter
    try:
        index = media_ingestor.load_url_index(memory_path)
    except Exception:
        return None
    url = next((str(e.get("url") or "") for e in (index.values() if isinstance(index, dict) else [])
                if isinstance(e, dict) and str(e.get("media_entity_id") or "") == media_entity_id
                and not e.get("alias_of")), "") or str(fm.get("url") or "")
    return logo_service.own_site_domain(url) if url else None
