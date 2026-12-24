"""The person's own agent keeps their saved lists on X, Instagram and LinkedIn — and, since G232 (2026-11-04), Reddit,
Pinterest and TikTok — current (G206, ruling 36; extends G166 and G71).

Owner, redesign 2026-10-22: the person's saved posts pile up where Cicada cannot see them, and the three sites are
walled (the backend never fetches a login-walled page, the ToS rail). The YouTube lists already come in through the
person's own agent in their signed-in browser (``youtube_lists``, owner 2026-10-16); this is the same shape per site:

* **X** — Bookmarks (``https://x.com/i/bookmarks``), saved as origin ``x-bookmarks``, folder ``Bookmarks`` (the X
  archive's own folder, so a bookmark the archive already brought in is the same row).
* **Instagram** — Saved (the profile's Saved tab), origin ``instagram-saved``, folder ``Saved``.
* **LinkedIn** — Saved posts (``https://www.linkedin.com/my-items/saved-posts/``), origin ``linkedin-saved``, folder
  ``Saved Items``.

All three origins are a platform's saved LIST (``history_index.save_shaped``): each item is saved where saved links go
and **read by Sleep** a few a night, newest first, as the post author's words (ruling 80, owner 2026-11-24: saving is
already a reason; ruling 30 had it indexed and never read by a model).
An item is a link the agent saw; dedup is by URL (``url_index``, with the other spellings of the same post as
aliases), and the platform's own ids are never asked for.

**The rails are G166's.** Cicada never spawns a browser, never signs in and never fetches a list page: it only
*offers* the task — lines in ``cicada_reading_queue`` (stdio only) and one in the recall hook's count — while agent
reading is on (its first-use sheet acknowledged) **and** the person turned that site's list on (``reading_settings
.saved_lists``, on by default since 2026-10-26 — asked once, pre-ticked, in onboarding, and on an existing install
turned on by ``list_defaults`` only for an account the memory shows, never over an off the person chose; a standing
ask for exactly that page, never a site grant). The agent records through
``cicada_record_saved_list`` (``record`` scope, stdio only). ``needs_login`` or ``blocked`` pauses THAT site's list for
a week (a sign-in on X says nothing about Instagram) and asks the person, through the G205 Inbox kind, to sign in;
turning the list on again lifts the pause (Try again). Bounds until measured (G206): one site's list offered at a time,
and at most :data:`DAILY_READS` recorded reads a UTC day per bank across the three — the LinkedIn profile read's bound.

**G245 (ruling 78b, 2026-11-24)** adds second lists of a site (``Platform.base``: X likes, Instagram likes, Reddit upvoted —
each off until turned on, sharing its site's address rules, handle, profile link and pause), the folder pass (a read is the
All page then up to 12 folders, its calls tied by ``continues`` and counted once against :data:`DAILY_READS`), catching up
(the first read scrolls deeper, a later one stops at what is kept) and a row's own ``posted`` day. See ``folder_pass``.

This module holds only the offer: when each list was last read for each bank, the pauses and the day's count. One
small file outside every bank (``$CICADA_HOME/saved_lists.json``, 0600, atomic, ``flock``ed — the backend and every
stdio server write it). Ids, enums, counts and times only; never a title or a URL of the person's.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

from api.services import oslock
from api.services import folder_pass, reading_settings
from api.services.auth import cicada_home

FILENAME = "saved_lists.json"


@dataclass(frozen=True)
class Platform:
    key: str
    #: The site's name, as the person knows it.
    name: str
    #: The list's name on that site.
    label: str
    #: Where the agent starts, and how it reaches the list from there (Instagram's Saved lives under a profile, whose
    #: name Cicada does not keep).
    url: str
    how: str
    origin: str
    folder: str
    #: The host an agent request names (G205), and the words it asks with.
    site: str
    reason: str
    #: The domains the person's own profile link may be on (ROR-114): the platform's own, never another site.
    profile_hosts: tuple[str, ...] = ()
    #: A list that is a second list of a site already here (G245: X likes beside X bookmarks) names that site's key. A
    #: key with a base shares the site's address rules (``canonical``), handle, profile link and pause (a login wall
    #: pauses every list of the site); its own switch, cadence and read are its own.
    base: str = ""
    #: Does the site file this list's posts in folders of their own (X bookmark folders, Instagram collections), each
    #: on its own page? Only then does a read include the folder pass (:data:`FOLDERS_PER_PASS`).
    folders: bool = False
    #: How the queue names those folders and says where the site keeps them (only read when :attr:`folders`). A site's
    #: own wording lives here, in the one table, never in the queue's code.
    folder_words: str = "collections"
    #: What the agent reads of each post, when the list shows less or more than words (Instagram's grid).
    reads: str = "its author as the page shows it, and the words the post shows"
    #: Does the page's list know whose post each row is? Then the record's reply says how many rows came without it.
    names_author: bool = True
    #: What the list holds (:data:`LIST_KINDS`). The record tool and the queue branch on this, never on a key.
    kind: str = "posts"
    #: How often this list is offered again; ``None``: :data:`CADENCE`. :func:`cadence_of` backs it off further after
    #: reads that found nothing new.
    cadence: timedelta | None = None
    #: A list with no end (the person's own profile timeline, where reposts are mixed in with everything else) is read
    #: only this many screens deep: the first read stops there and says so, a later read stops at known ground. ``0``: the
    #: list has an end, and :func:`whole` is the read that reached it. See :attr:`bounded`.
    max_screens: int = 0

    def __post_init__(self) -> None:
        if self.kind not in LIST_KINDS:
            raise ValueError(f"list kind must be one of {', '.join(LIST_KINDS)}, not {self.kind!r}")

    @property
    def bounded(self) -> bool:
        """Is this list read only to a screens bound (:attr:`max_screens`)? It is then a timeline, so a row the person
        wrote themselves can be among its rows (``mcp_tools.record_saved_list`` drops those)."""
        return self.max_screens > 0


#: What a list holds (:attr:`Platform.kind`): ``posts`` (links kept as saves), ``people`` (a directory outside every bank
#: that never makes a page), ``accounts`` (the accounts the person follows: never offered to an unattended read) or ``books``
#: (shelves held for the person's choice).
LIST_KINDS = ("posts", "people", "accounts", "books")

#: G245 (owner 2026-12-21): a grid of pictures writes no words on the page, but the page that drew it holds whose post each
#: tile is and what it says. The first reads were told to send the link alone, so thousands of saves had one title.
GRID_READS = ("the account that posted it and the words of its caption. The grid writes neither as text, so take them from "
              "what the page has already loaded for the list (a tile's alt text, the list data the page itself fetched as "
              "you scrolled), never by opening the post or requesting anything; leave out what is not there, never guess")

PLATFORMS: dict[str, Platform] = {
    # Seen live 2026-11-24: X now files Bookmarks under History, so this address redirects to ``/i/history``, a page titled
    # "History" with two tabs, Bookmarks and Likes, the Bookmarks tab carrying a menu (probably the folders). The words
    # below name the list by what it holds, give the address as the place to start, and say the site may show it as a
    # tab of a bigger page, so a redirect or a renamed page does not lose the agent. A live look must still confirm what
    # ``docs/architecture/mcp.md`` ("What a live look must still confirm") lists. Nothing here changes how a read is
    # recorded or matched: a post's own address did not change.
    "x": Platform("x", "X", "Bookmarks", "https://x.com/i/bookmarks",
                  ": the posts the person bookmarked. Start at that address: X may send it on to a page called History "
                  "(/i/history), where Bookmarks is one tab beside Likes; read the Bookmarks tab and no other, whatever "
                  "the address becomes. If it opens nothing like that, find Bookmarks in X's own menu",
                  "x-bookmarks", "Bookmarks", "x.com", "to read your bookmarks", ("x.com", "twitter.com"), folders=True,
                  folder_words="bookmark folders; X may list them in a menu on the Bookmarks tab, or behind a Folders "
                               "link on that page"),
    # G245 (ruling 78b, owner 2026-11-24): the person's own Likes tab — a page that holds only that list. Files under the
    # X archive's like.js origin and label, so a like the archive brought in and the same like read here are one row;
    # a post already kept from Bookmarks gains "Likes" on its page's `collections:` instead of a second page. Off until
    # the person turns it on.
    # Measured 2026-11-24: History's Likes tab is ``/i/history/likes``, a page of its own; the profile's Likes tab is
    # the way in where that address does not open.
    "x-likes": Platform("x-likes", "X", "Likes", "https://x.com/i/history/likes",
                        ", the posts the person liked: the Likes tab of the page X calls History, a page of its own that "
                        "holds only their likes. If that address does not open, or lands on Bookmarks, open History and "
                        "choose its Likes tab; failing that, the person's own profile, then its Likes tab. Read that tab "
                        "and no other",
                        "x-likes", "Likes", "x.com", "to read your likes", ("x.com", "twitter.com"), base="x"),
    # G245 (owner 2026-11-24, "Should reposts be kept as their own list?": "1. yes?"): the posts the person reposted. When
    # measured on 2026-11-24 X had no page that held only those; on 2026-11-26 the person's own profile showed a Reposts
    # tab that does (each row "You reposted"), so the words send the agent there first. Read either way, it is still
    # the one list that reads a timeline (ruling 79 amends "never a feed or timeline" for that page and those rows alone).
    # A timeline has no end: the first read stops at ``max_screens`` and never claims the end; a row the person wrote
    # themselves is dropped by their handle (``mcp_tools.record_saved_list``). Files under its own origin and label, which
    # ``history_index.LIST_ORIGINS`` makes index-only; a post also bookmarked or liked stays one page that gains "Reposts".
    # Off until turned on, read after every other list, and slower than the rest. One line to undo: delete this row (and its
    # key in ``reading_settings.SAVED_LISTS`` and the tool's enum); what was kept stays kept.
    "x-reposts": Platform(
        "x-reposts", "X", "Reposts", "https://x.com/",
        " (the person's own profile, on its Reposts tab, which holds only the posts they reposted, each marked \"You "
        "reposted\" (seen 2026-11-26); if the profile shows no such tab, the tab that shows their posts, where reposts sit "
        "between their own)", "x-reposts",
        "Reposts", "x.com", "to read your reposts", ("x.com", "twitter.com"), base="x",
        reads="the original post's author as the page shows it, and the words the post shows",
        cadence=timedelta(days=3), max_screens=folder_pass.FIRST_READ_SCREENS),
    # G245 (ruling 79 (b), owner 2026-11-24, "Should the accounts you follow be read?": "2. yes"): the accounts the person
    # follows on X, from their own Following page. ACCOUNTS, not posts: they are kept in a directory outside every bank
    # (``follows_people``), the way LinkedIn's connections are, attached to a page that already exists and never the reason
    # a page is made; no origin, no folder, no save, no model. Always a whole read (a row is gone only when two whole
    # reads in a row agree), with a row cap (``follows_people.SITES``), weekly, never offered to an unattended run
    # (``due``). Off until turned on. One line to undo: delete this row (and its key in ``reading_settings.SAVED_LISTS`` and
    # the tool's enum) and the site's ``follows-x.json``.
    "x-following": Platform(
        "x-following", "X", "Following", "https://x.com/",
        " (the person's own profile, then its Following list)", "", "", "x.com", "to read who you follow",
        ("x.com", "twitter.com"), base="x", kind="accounts", cadence=timedelta(days=7)),
    "instagram": Platform("instagram", "Instagram", "Saved", "https://www.instagram.com/",
                          ": open the person's profile, then Saved, then All posts", "instagram-saved", "Saved",
                          "instagram.com", "to read your saved posts", ("instagram.com",), folders=True,
                          reads=GRID_READS),
    # G245: the posts the person liked, from Your activity — under the export's own origin and label
    # (`liked_posts.json`: `instagram-saved`, "Liked posts"), index-only like every Instagram save.
    "instagram-likes": Platform("instagram-likes", "Instagram", "Likes",
                                "https://www.instagram.com/your_activity/interactions/likes/",
                                ": if it does not open, open Your activity, then Interactions, then Likes",
                                "instagram-saved", "Liked posts", "instagram.com", "to read your likes",
                                ("instagram.com",), base="instagram",
                                reads=GRID_READS),
    # Measured 2026-11-24 on a list of 76: five results showed no link to their post at all (only the author's
    # profile), so a read by links alone lost them; each result still names its post in its own urn.
    "linkedin": Platform("linkedin", "LinkedIn", "Saved posts", "https://www.linkedin.com/my-items/saved-posts/", "",
                         "linkedin-saved", "Saved Items", "linkedin.com", "to read your saved posts", ("linkedin.com",),
                         reads="its author as the page shows it, and the words the post shows (a result that shows no "
                               "link to its post still names it in its own `data-chameleon-result-urn`, "
                               "`urn:li:activity:<number>`: its link is then "
                               "`https://www.linkedin.com/feed/update/<that urn>/`)"),
    # G245 (ruling 78 (c), owner 2026-11-24: "who i have connected with and in chronological order which to me is super
    # important"): the person's connections, read from the connections page (sorted by recently added) into the people
    # directory OUTSIDE every bank (`linkedin_people.record_read`) — never a save, never a page, never a model's read, so
    # no origin and no folder label. It shares LinkedIn's address rules, handle, profile link and pause; off until turned on.
    "linkedin-connections": Platform(
        "linkedin-connections", "LinkedIn", "Connections", "https://www.linkedin.com/mynetwork/invite-connect/connections/",
        " (sorted by Recently added)", "", "", "linkedin.com", "to read your connections", ("linkedin.com",),
        base="linkedin", kind="people"),
    # G232 (owner 2026-11-04: "offer the website connection through browser harness, just like a toggle switch …
    # Same for TikTok, same for Pinterest, same for Reddit"). Each files under its export's own origin and folder, so
    # a post the export (or Reddit's connector) brought in is the same row, and every one is index-only (ruling 30).
    # ROR-128 (owner 2026-11-06) lifted Spotify's "never": a site's terms do not decide whether the person's own agent
    # reads their own list in their own browser. Spotify's library is a saved list like the rest; Goodreads' shelves
    # are books, held for the person's choice (`goodreads_waiting`) instead of saved as links.
    "reddit": Platform("reddit", "Reddit", "Saved", "https://www.reddit.com/user/me/saved/", "", "reddit-saved",
                       "Saved posts", "reddit.com", "to read your saved posts", ("reddit.com",)),
    # G245: the posts and comments the person upvoted — the export's `post_votes.csv` label on its own origin
    # (`history_index.LIST_FOLDERS` makes it index-only). Reddit has no folders.
    "reddit-upvoted": Platform("reddit-upvoted", "Reddit", "Upvoted", "https://www.reddit.com/user/me/upvoted/", "",
                               "reddit-saved", "Upvoted", "reddit.com", "to read your upvoted posts",
                               ("reddit.com",), base="reddit"),
    "pinterest": Platform("pinterest", "Pinterest", "Saved Pins", "https://www.pinterest.com/",
                          ": open the person's profile, then Saved, then All Pins", "pinterest-saved", "Saved",
                          "pinterest.com", "to read your saved Pins", ("pinterest.com",), names_author=False,
                          folders=True, folder_words="boards, listed on the same Saved page, each with its number of Pins"),
    "tiktok": Platform("tiktok", "TikTok", "Favorites", "https://www.tiktok.com/",
                       ": open the person's profile, then the Favorites tab (videos)", "tiktok-saved", "Favorites",
                       "tiktok.com", "to read your favorite videos", ("tiktok.com",), folders=True,
                       folder_words="collections, on the Favorites tab beside Videos"),
    "spotify": Platform("spotify", "Spotify", "Library", "https://open.spotify.com/",
                        ": open Your Library, then Liked Songs, then each playlist, album and podcast listed",
                        "spotify-saved", "Library", "spotify.com", "to read your library", ("spotify.com",),
                        names_author=False),
    "goodreads": Platform("goodreads", "Goodreads", "shelves", "https://www.goodreads.com/review/list", "",
                          "goodreads", "", "goodreads.com", "to read your shelves", ("goodreads.com",), kind="books"),
}
#: A list is offered again this long after its last read (the youtube lists' cadence), unless it names its own
#: (:attr:`Platform.cadence`).
CADENCE = timedelta(hours=20)
#: A whole list whose reads keep finding nothing new is offered less and less often: after this many reads in a row that
#: found nothing new, no sooner than this (never faster than the list's own cadence). The person's own "Check now" clears
#: the count (:func:`request_check`), and so does a read that finds something.
BACKOFF = ((2, timedelta(days=3)), (4, timedelta(days=7)))
#: Two reads of one site's lists in a row that failed (a page that would not read, not a login wall) pause the site this
#: long. ``failed`` is not a pausing outcome by itself (a soft block can look like one): without this a site that fails
#: would be offered again every cadence, for ever.
FAILED_PAUSE_AFTER = 2
FAILED_PAUSE = timedelta(days=3)
#: ``needs_login`` / ``blocked`` pause that site's list this long (the reading queue's own week).
PAUSE = timedelta(days=7)
PAUSING = ("needs_login", "blocked")
OUTCOMES = ("read", "needs_login", "blocked", "failed")
#: Recorded reads a UTC day per bank, across the three sites (G206: the LinkedIn profile read's bound until measured).
DAILY_READS = 10
#: G245: one *read* of a list is a pass — its All page, then up to :data:`FOLDERS_PER_PASS` folders — recorded in as many
#: calls as it takes (the agent sets ``continues`` on each after the first). The whole pass counts once against
#: :data:`DAILY_READS`: a call that continues an open pass is not counted again. A pass stays open this long after its
#: last call, and for at most :data:`PASS_CALLS` calls, so ``continues`` cannot be a way round the bound.
PASS_WINDOW = timedelta(hours=3)
PASS_CALLS = 20
#: Ruling 78 as amended 2026-11-24 (owner: "check also we capture all my saved x posts and linkedin posts at first
#: correctly"; measured that night on a real list of 377 posts: its end was about 190 screens down, so twenty screens
#: kept one post in ten and nothing ever fetched the rest). **A list is read to its end once**: until a read says it
#: reached the end (``reached_end``, kept as ``whole``), every read of the list is asked to go all the way, known posts
#: are no reason to stop, and its pass may take this many calls (200 posts each). After that a read only looks for what
#: is new. Still one pass, one read against the day.
WHOLE_PASS_CALLS = 500
#: The folders (X bookmark folders, Instagram collections) one read opens after the All page, least recently read first
#: (``folder_pass``).
FOLDERS_PER_PASS = folder_pass.FOLDERS_PER_PASS
#: How far a read scrolls and when it has caught up (``folder_pass``): the first read of a list goes deeper to catch up;
#: a later one stops at what is already kept (the record's reply says when it has). Older items still come with the
#: site's export.
FIRST_READ_SCREENS = folder_pass.FIRST_READ_SCREENS
LATER_READ_SCREENS = folder_pass.LATER_READ_SCREENS
FOLDER_SCREENS = folder_pass.FOLDER_SCREENS
KNOWN_RUN = folder_pass.KNOWN_RUN


def path() -> Path:
    return cicada_home() / FILENAME


def base_of(key: str) -> str:
    """The key whose site ``key`` shares (``x`` for ``x-likes``), or ``key`` itself for a site's first list."""
    platform = PLATFORMS.get(key)
    return (platform.base if platform is not None else "") or key


def siblings(key: str) -> list[str]:
    """Every key of ``key``'s site, its base first."""
    base = base_of(key)
    return [k for k in PLATFORMS if base_of(k) == base]


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)


def _parse(value) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _load() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".saved-lists-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@contextmanager
def _locked() -> Iterator[dict]:
    """Read-modify-write under an ``flock`` on a sidecar lock file (two processes write this file)."""
    lock = path().with_suffix(".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "a+") as handle:
        oslock.flock(handle.fileno(), oslock.LOCK_EX)
        try:
            data = _load()
            yield data
            _save(data)
        finally:
            oslock.flock(handle.fileno(), oslock.LOCK_UN)


def _bank_key(memory_path: Path) -> str:
    return Path(memory_path).name[:64]


def mtime() -> float:
    try:
        return path().stat().st_mtime
    except OSError:
        return 0.0


# --- what is allowed, paused and due -------------------------------------------------------------


def allowed(key: str) -> bool:
    """Does the person's switch for this site's list count right now? Off whenever agent reading is off."""
    return key in PLATFORMS and reading_settings.saved_list_allowed(key)


def pause_key(key: str) -> str:
    """The key a list's pause is kept under: its site's (:func:`base_of`). A login wall on a site pauses every list of
    it, and a read of any one proves the sign-in for all; a list with no ``base`` is its own."""
    return base_of(key)


def paused_until(key: str, now: datetime | None = None) -> datetime | None:
    """When ``key``'s pause ends. The pause is the site's: a login wall met on X likes pauses X bookmarks too, and only
    "I signed in" / Try again lifts it (G245: one rule for every list of a site, stored under the site's first key)."""
    until = _parse((_load().get("paused_until") or {}).get(pause_key(key)))
    return until if until is not None and until > _now(now) else None


def last(memory_path: Path, key: str) -> dict:
    banks = (_load().get("banks") or {}).get(_bank_key(memory_path)) or {}
    entry = banks.get(key)
    entry = dict(entry) if isinstance(entry, dict) else {}
    for sibling in siblings(key):
        # Every list of a site is the same person (ROR-114): the handle and profile link one of them recorded show on
        # all. Read, never written to another list's entry, so a list never looks read for want of a read.
        held = banks.get(sibling) if sibling != key else None
        if isinstance(held, dict):
            for who in ("handle", "profile_url"):
                if held.get(who) and not entry.get(who):
                    entry[who] = held[who]
    return entry


def account_entries(memory_path: Path, site: str) -> list[dict]:
    """What each list of ``site`` holds about each account it was read for: the one it was read for last, then the ones
    kept beside it (:func:`turn_to`)."""
    banks = (_load().get("banks") or {}).get(_bank_key(memory_path)) or {}
    out = []
    for key in siblings(site):
        entry = banks.get(key)
        if isinstance(entry, dict):
            out += [entry, *(e for e in (entry.get(OTHERS) or {}).values() if isinstance(e, dict))]
    return out


#: Where a list keeps the state of the person's other accounts, by the account's name; ``""`` is the list as it stood
#: before any read named one.
OTHERS = "others"


def scope(memory_path: Path, key: str) -> tuple[str | None, bool]:
    """``(handle, apart)``: whose list the state in force is, and whether it began beside another one, so that a save with no
    account is not taken for its own (``save_accounts.belongs``)."""
    entry = _entry(memory_path, key)
    return entry.get("handle") or None, bool(entry.get("apart"))


def _entry(memory_path: Path, key: str) -> dict:
    """The list's own entry, nothing borrowed from its site's other lists."""
    entry = ((_load().get("banks") or {}).get(_bank_key(memory_path)) or {}).get(key)
    return dict(entry) if isinstance(entry, dict) else {}


def set_aside(memory_path: Path, key: str) -> list[str]:
    """The names of the accounts whose state of this list is kept beside the one in force; ``""`` for a state nobody
    named."""
    return list(_entry(memory_path, key).get(OTHERS) or {})


def turn_to(memory_path: Path, key: str, handle: str, *, state: str | None = None) -> None:
    """The page now read is ``handle``'s list, not the one ``key``'s state is about (G291): that state (its end, its folders,
    its open checks) is set aside under its own account, and this account's is taken up, new if it was never read. A second
    account is then read to its own end, and nothing one list lacks is taken from the other's. ``state`` takes up the one kept
    under that name (``""``, the list from before any name) as this account's."""
    with _locked() as data:
        banks = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {})
        held = dict(banks.get(key) or {})
        others = {k: v for k, v in (held.pop(OTHERS, None) or {}).items() if isinstance(v, dict)}
        carried = held.pop("pass", None)
        asked = held.pop("check_requested_at", None)
        others[str(held.get("handle") or "").casefold()] = held
        entry = others.pop(handle.casefold() if state is None else state, None) or {"apart": True}
        entry.update(handle=handle, **{OTHERS: others}, **({"check_requested_at": asked} if asked else {}))
        if isinstance(carried, dict) and not carried.get("account"):
            entry["pass"] = {**carried, "full": not _is_whole(key, entry)}   # the read under way, unnamed until now
        banks[key] = entry


def rename_account(memory_path: Path, key: str, old: str, new: str) -> None:
    """The account has a new name on its site: every list of the site holds its state under it."""
    with _locked() as data:
        banks = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {})
        for name in siblings(key):
            entry = banks.get(name)
            if not isinstance(entry, dict):
                continue
            if str(entry.get("handle") or "").casefold() == old.casefold():
                entry["handle"] = new
                entry.pop("profile_url", None)   # the link held the old name
            others = entry.get(OTHERS) or {}
            if (moved := others.pop(old.casefold(), None)) is not None:
                moved["handle"] = new
                moved.pop("profile_url", None)
                others.setdefault(new.casefold(), moved)


def reads_today(memory_path: Path, now: datetime | None = None) -> int:
    day = ((_load().get("days") or {}).get(_bank_key(memory_path)) or {})
    return int(day.get(_now(now).date().isoformat()) or 0) if isinstance(day, dict) else 0


def cadence_of(memory_path: Path, key: str) -> timedelta:
    """How long after a read ``key``'s list is offered again: its own cadence (:attr:`Platform.cadence`, else
    :data:`CADENCE`), pushed out by :data:`BACKOFF` once reads of the whole list keep finding nothing new. Only a list read
    to its end (or its bound) backs off: a first read that found nothing new may only have started."""
    base = PLATFORMS[key].cadence or CADENCE
    entry = last(memory_path, key)
    if not _is_whole(key, entry):
        return base
    empty = int(entry.get("empty_reads") or 0)
    return max([base] + [after for reads, after in BACKOFF if empty >= reads])


#: Where a list stands in a read nobody is watching: what the person cares about most first. A list with a screens bound
#: (a timeline) is last whatever its kind. Only :func:`due`'s ``unattended`` mode ranks by it.
_UNATTENDED_ORDER = {"posts": 0, "people": 1, "books": 2}


def due(memory_path: Path, now: datetime | None = None, *, unattended: bool = False) -> list[str]:
    """The site whose list to offer the person's agent now — at most one (G206: one site's list at a time): allowed, not
    paused, past its own cadence (:func:`cadence_of`), and the day's reads not spent. A list the person asked to check
    (:func:`request_check`) goes first, whatever its cadence (the oldest request first); then the list read longest ago, a
    list never read before any (G245: the first key in table order no longer always wins, so a later list is not
    starved). Ties keep table order. A check never lifts a pause, and never goes past :data:`DAILY_READS`.

    ``unattended`` is for a read nobody is watching (``cicada_reading_queue(unattended)``, the person's own scheduler):
    it never offers a
    list that has not been read to its end (:func:`whole`: a first read takes many screens and minutes), never an
    ``accounts`` list, and orders posts, then people, then books, a timeline last (reposts share their site's pause, so a
    block met reading them must never come before bookmarks). The person's own read keeps the fair order above: with more
    lists on than a day's reads, a timeline last of all would never be read.

    One site's list at a time holds across Substack's lists too (``substack_lists``): whichever of the two tables ranks
    first by the same order is offered, the other waits — so a Substack list is no longer starved while any one of these
    sites is due (2026-11-26)."""
    if reads_today(memory_path, now) >= DAILY_READS:
        return []
    mine = candidate(memory_path, now, unattended=unattended)
    if mine is None:
        return []
    from api.services import substack_lists   # late: substack_lists imports this module

    theirs = substack_lists.candidate(memory_path, now, unattended=unattended)
    return [] if theirs is not None and theirs < mine else [mine[-1]]


#: Where each table stands in a tie, in :func:`candidate`'s rank: these sites' lists before Substack's.
TABLE_ORDER = 0


def candidate(memory_path: Path, now: datetime | None = None, *, unattended: bool = False) -> tuple | None:
    """The list :func:`due` would offer from this table alone, as its rank — ``(asked first, unattended rank, when,
    table, order, key)``, comparable with ``substack_lists.candidate`` — or ``None``. The day's bound is :func:`due`'s."""
    moment = _now(now)
    floor = datetime.min.replace(tzinfo=timezone.utc)
    ranked = []
    for order, key in enumerate(PLATFORMS):
        p = PLATFORMS[key]
        if not allowed(key) or paused_until(key, now) is not None:
            continue
        if unattended and (p.kind == "accounts" or not whole(memory_path, key)):
            continue
        entry = last(memory_path, key)
        at = _parse(entry.get("read_at"))
        asked = _parse(entry.get("check_requested_at"))
        if asked is None and at is not None and moment - at < cadence_of(memory_path, key):
            continue
        rank = (_UNATTENDED_ORDER.get(p.kind, 9) + (10 if p.bounded else 0)) if unattended else 0
        ranked.append((0 if asked is not None else 1, rank, asked or at or floor, TABLE_ORDER, order, key))
    return min(ranked) if ranked else None


def request_check(memory_path: Path, key: str, now: datetime | None = None) -> bool:
    """The person asked to check this list now (G245, ``POST /sources/streams/check``): stamp it so :func:`due` offers it
    first. Cicada opens no browser, so this is all a check can do for a list the person's own agent reads. Stamps only a
    list that is on and not paused — a pause is lifted only by the person's "I signed in" or Try again — and says whether
    it did. The next recorded attempt clears the stamp. The person's own click is also what ends a back-off
    (:data:`BACKOFF`): the list starts counting empty reads again from nothing."""
    if not allowed(key) or paused_until(key, now) is not None:
        return False
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        entry["check_requested_at"] = _now(now).isoformat()
        entry.pop("empty_reads", None)
    return True


def check_requested_at(memory_path: Path, key: str) -> str | None:
    return last(memory_path, key).get("check_requested_at") or None


def state_of(outcome) -> str:
    """Where a list stands, from its last attempt alone: ``read`` is the only healthy one, ``signed_out`` the agent met
    a login wall, ``couldnt_read`` it was blocked or failed, ``not_read`` no attempt yet. Cicada learns this only when
    an agent tries the page, and never reads a cookie."""
    return {"read": "read", "needs_login": "signed_out", "blocked": "couldnt_read",
            "failed": "couldnt_read"}.get(str(outcome or ""), "not_read")


def status(memory_path: Path, now: datetime | None = None) -> dict:
    """The Sources page's view: per site, the last read and its outcome, and its pause, if any."""
    lists = {}
    for key in PLATFORMS:
        entry = last(memory_path, key)
        until = paused_until(key, now)
        lists[key] = {"lastReadAt": entry.get("read_at"), "lastOutcome": entry.get("outcome"),
                      "lastAt": entry.get("at"), "items": int(entry.get("items") or 0),
                      "pausedUntil": until.isoformat() if until else None,
                      # ROR-114: how it is read (the app draws a browser-read source in its own colour), where it
                      # stands (only a last read that succeeded is healthy), and whose list it is.
                      "through": "browser",
                      # A pausing outcome whose pause is lifted (Try again, or the week is up) waits for its next read.
                      "state": "not_read" if entry.get("outcome") in PAUSING and until is None
                      else state_of(entry.get("outcome")),
                      "handle": entry.get("handle") or None, "profileUrl": entry.get("profile_url") or None}
    return {"readsToday": reads_today(memory_path, now), "dailyReads": DAILY_READS, "lists": lists}


# --- what the agent reported ------------------------------------------------------------------------


_HANDLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,38}")


def clean_handle(value) -> str | None:
    """The person's handle on the site as the page shows it, without its leading ``@``: one short token, or ``None``."""
    word = str(value or "").strip().lstrip("@")
    return word if _HANDLE.fullmatch(word) else None


def clean_profile_url(key: str, value) -> str | None:
    """The link to the person's own profile: ``https`` only, no credentials or port, on that platform's own host, the
    query and fragment dropped. ``None`` for anything else (a link is shown and opened on a click, so it is checked)."""
    try:
        parsed = urlparse(str(value or "").strip())
        port = parsed.port
    except ValueError:
        return None
    platform = PLATFORMS.get(key)
    host = (parsed.hostname or "").lower()
    if platform is None or parsed.scheme != "https" or parsed.username or parsed.password or port is not None:
        return None
    ok = bool(_PIN_HOST.fullmatch(host)) if key == "pinterest" else _host_in(host, platform.profile_hosts)
    if not ok or len(parsed.path) < 2 or len(parsed.path) > 200 or any(c.isspace() or ord(c) < 32 for c in parsed.path):
        return None
    return f"https://{host}{parsed.path}"


#: G260 S1 (owner 2026-12-05): the sites whose list tiles carry each post's picture (``TILES_WORDS``). A list of these
#: read to its end before tiles were kept is read to its end once more, through the same offer (the person's own yes),
#: so the posts already in memory get their pictures too; ``tiles`` on its entry marks that pass done.
TILE_SITES = frozenset({"x", "instagram", "linkedin", "reddit", "pinterest", "tiktok"})


def _tiles_pending(key: str, entry: dict) -> bool:
    p = PLATFORMS[key]
    return (base_of(key) in TILE_SITES and p.kind == "posts" and not p.bounded and entry.get("whole") is True
            and entry.get("tiles") is not True)


def tiles_pending(memory_path: Path, key: str) -> bool:
    """Was ``key``'s list read to its end before its tiles were kept, with no whole read since?"""
    return _tiles_pending(key, last(memory_path, key))


def _again(entry: dict) -> bool:
    """Is a read of the whole list asked for once more (:func:`ask_whole`), with none finished since?"""
    return bool(entry.get("whole_asked_at"))


def ask_whole(memory_path: Path, key: str, now: datetime | None = None, *, keep: bool = False) -> bool:
    """The person asked for ``key``'s list to be read to its end once more, folders too (G245, 2026-12-21: saves kept before
    a read took the account, the words and the folder gain them from one). Only on their word, never by itself. The
    list keeps what it knows (:data:`Platform`'s own ``whole`` stays, so nothing it shows turns new); ``False`` for a
    list that is off, paused, or not one of posts with an end. ``keep``: what this
    read finds is kept and searchable, never queued for Sleep (:func:`keeps_only`)."""
    p = PLATFORMS.get(key)
    if p is None or p.kind != "posts" or p.bounded or not request_check(memory_path, key, now):
        return False
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        entry["whole_asked_at"] = _now(now).isoformat()
        entry.pop("folder_whole", None)
        entry.pop("folder_count", None)
        entry.pop("keep_only", None)
        if keep:
            entry["keep_only"] = True
    return True


def keeps_only(memory_path: Path, key: str, *, continues: bool = False) -> bool:
    """Is the read being recorded the one the person asked to have kept and not read (:func:`ask_whole`'s ``keep``)? From
    their word until that read reached the end of the list and of each of its folders, over as many passes as it takes; a later,
    ordinary read is not it."""
    entry = last(memory_path, key)
    if entry.get("keep_only") is not True:
        return False
    return (_again(entry) or (continues and bool((entry.get("pass") or {}).get("asked")))
            or int(entry.get("folder_count") or 0) > len(entry.get("folder_whole") or ()))


def _is_whole(key: str, entry: dict) -> bool:
    return entry.get("whole") is True and not _tiles_pending(key, entry) and not _again(entry)


def whole(memory_path: Path, key: str) -> bool:
    """Has a read of ``key``'s list reached its end (:data:`WHOLE_PASS_CALLS`), since tiles are kept for a site that
    shows them (G260 S1)? Until one has, the list is not all in memory and the next read is asked to go to the end."""
    return _is_whole(key, last(memory_path, key))


def pass_calls(memory_path: Path, key: str) -> int:
    """The calls one pass of ``key``'s list may take: far more while the list has not been read to its end — never for a
    list with a screens bound, whose read cannot grow past it."""
    return PASS_CALLS if _few_calls(key, last(memory_path, key)) else WHOLE_PASS_CALLS


def _few_calls(key: str, entry: dict) -> bool:
    """Does a pass of ``key``'s list take :data:`PASS_CALLS` calls at most, rather than :data:`WHOLE_PASS_CALLS`? A list read to
    its end, or a timeline with a bound, can only grow by a little. An ``accounts`` list never does: it is read whole every
    time (a row is gone only when two whole reads agree), and its own row cap (``follows_people``) is the bound."""
    p = PLATFORMS[key]
    if p.folders and int(entry.get("folder_count") or 0) > len(entry.get("folder_whole") or ()):
        return False   # folders not read to their end yet: each may take several calls
    return p.kind != "accounts" and (_is_whole(key, entry) or p.bounded)


def pass_open(memory_path: Path, key: str, now: datetime | None = None) -> bool:
    """Is a pass of ``key``'s list open — a read whose first call was counted, whose last was within
    :data:`PASS_WINDOW`, with calls to spare? Only such a pass can be continued (G245)."""
    entry = last(memory_path, key)
    return _pass_open(entry.get("pass"), _now(now), _few_calls(key, entry))


def _pass_open(held, moment: datetime, is_whole: bool = True) -> bool:
    if not isinstance(held, dict):
        return False
    at = _parse(held.get("at"))
    calls = PASS_CALLS if is_whole else WHOLE_PASS_CALLS
    return at is not None and moment - at < PASS_WINDOW and int(held.get("calls") or 0) < calls


#: How many saves one pass remembers it was shown (:func:`note`'s ``shown``). A longer pass is marked cut, and
#: nothing is then inferred from what it did not show.
PASS_SHOWN_MAX = 5000


def pass_seen(memory_path: Path, key: str) -> dict:
    """The open pass's own record (ruling 87): ``shown`` (the ids of the saves its calls showed, in order),
    ``started``, ``from_top`` (its first call began at the top of the list) and ``shown_cut``. ``{}`` with none."""
    held = last(memory_path, key).get("pass")
    return dict(held) if isinstance(held, dict) else {}


def note(memory_path: Path, key: str, outcome: str, *, items: int = 0, handle: str | None = None,
         profile_url: str | None = None, continues: bool = False, reached_end: bool = False,
         new: int | None = None, now: datetime | None = None, shown: list[str] | None = None,
         from_top: bool = False, account: str | None = None) -> bool:
    """Record an outcome. A read counts toward the day and clears that site's pause (the agent was signed in);
    ``needs_login``/``blocked`` start one. ``handle`` and ``profile_url`` (already cleaned) are kept beside it, in this
    machine state and never a bank; one not given leaves the last one standing.

    ``continues`` (G245): this read carries on an open pass of the same list (:func:`pass_open`) — it adds to the pass's
    items and is **not** counted again. With no open pass it is a new read, counted like any. Returns whether the call
    was counted against the day.

    ``reached_end``: this read got to the end of the list (the page stopped growing), so the whole list is in memory
    from now on (:func:`whole`); kept until the list's entry is gone, unless the end is held (:func:`hold_end`). For a list with a screens bound
    (:attr:`Platform.bounded`) it says the read went as deep as the bound, which is as far as that list is ever read.

    ``new`` (a ``read``): how many things this call kept that were not in memory (a new post, a post that gained this
    list, a person). A pass that kept none is an empty read; :data:`BACKOFF` counts empty reads in a row, per list.
    ``None`` leaves the count alone.

    ``failed``: the second in a row on one site pauses it (:data:`FAILED_PAUSE`), the way a login wall does; any read of
    the site, or the person's turning a list on, ends the count.

    ``shown`` (ruling 87, a ``read``): the ids of the saves this call's rows are, kept on the pass so its last call
    can tell which saves the list no longer shows (``unsaved_lists``); ``from_top`` says a new pass began at the top
    of the list. Ids only, in this machine state, gone with the pass."""
    moment = _now(now)
    counted = False
    with _locked() as data:
        bank = _bank_key(memory_path)
        banks = data.setdefault("banks", {}).setdefault(bank, {})
        entry = banks.setdefault(key, {})
        entry.update(at=moment.isoformat(), outcome=outcome)
        entry.pop("check_requested_at", None)   # an attempt, whatever its outcome, answers a requested check
        if handle:
            entry["handle"] = handle
        if profile_url:
            entry["profile_url"] = profile_url
        base = pause_key(key)
        pauses = data.setdefault("paused_until", {})
        failures = data.setdefault("failed_streak", {})
        if outcome == "read":
            held_pass = entry.get("pass")
            roomy = _few_calls(key, entry)
            if continues and _pass_open(held_pass, moment, roomy):
                entry["pass"] = {**held_pass, "at": moment.isoformat(), "calls": int(held_pass.get("calls") or 0) + 1}
                items = int(entry.get("items") or 0) + int(items)
            else:
                entry["pass"] = {"at": moment.isoformat(), "calls": 1, "empty_before": int(entry.get("empty_reads") or 0),
                                 "started": moment.isoformat(), "from_top": bool(from_top),
                                 # G262: this pass was asked for the whole list, so what it does not show counts
                                 "full": not _is_whole(key, entry),
                                 "asked": _again(entry),
                                 "id": secrets.token_hex(6)}
                _count(data, bank, moment)
                counted = True
            if account:
                entry["pass"]["account"] = account   # G291: the read's later calls are the same page's
            if shown is not None:
                ids = list(dict.fromkeys([*(entry["pass"].get("shown") or []), *(str(i) for i in shown if i)]))
                if len(ids) > PASS_SHOWN_MAX:
                    ids, entry["pass"]["shown_cut"] = ids[-PASS_SHOWN_MAX:], True
                entry["pass"]["shown"] = ids
            if new is not None:
                entry["pass"]["new"] = int(entry["pass"].get("new") or 0) + max(0, int(new))
                entry["empty_reads"] = 0 if entry["pass"]["new"] else int(entry["pass"].get("empty_before") or 0) + 1
            entry.update(read_at=moment.isoformat(), items=int(items))
            if reached_end:
                entry["whole"] = True
                entry.pop("whole_asked_at", None)
                if base_of(key) in TILE_SITES:
                    entry["tiles"] = True   # G260 S1: this whole read was asked for its tiles too
            pauses.pop(base, None)
            failures.pop(base, None)
        elif outcome in PAUSING:
            pauses[base] = (moment + PAUSE).isoformat()
            entry.pop("pass", None)
            failures.pop(base, None)
        elif outcome == "failed":
            failures[base] = int(failures.get(base) or 0) + 1
            if failures[base] >= FAILED_PAUSE_AFTER:
                pauses[base] = (moment + FAILED_PAUSE).isoformat()
                entry.pop("pass", None)
                failures.pop(base, None)
        if not pauses:
            data.pop("paused_until", None)
        if not failures:
            data.pop("failed_streak", None)
    return counted


def pending_gone(memory_path: Path, key: str) -> dict:
    """G262: the held end of ``key``'s list (:func:`hold_end`): ``{ids, at, shown, pass}``, or ``{}``."""
    held = last(memory_path, key).get("pending_gone")
    return dict(held) if isinstance(held, dict) else {}


def hold_end(memory_path: Path, key: str, ids: list[str], *, shown: int, before: dict, pass_id: str | None,
             now: datetime | None = None) -> None:
    """G262: a read said it reached the end of ``key``'s list, and memory holds too many saves it did not show for that
    to be one read's news (``unsaved_lists.cap``): most likely the page stopped loading (a tab in the background), so
    the end is held. The list's ``whole`` and ``tiles`` go back to what they were before the read (``before``: the
    entry as it was), and the saves are kept as a pending check, ids only, for the next whole read to settle
    (``unsaved_lists.look``)."""
    moment = _now(now)
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        for name in ("whole", "tiles", "whole_asked_at"):
            if before.get(name) is None:
                entry.pop(name, None)
            else:
                entry[name] = before[name]
        entry["pending_gone"] = {"ids": [str(i) for i in ids][-PASS_SHOWN_MAX:], "at": moment.isoformat(),
                                 "shown": int(shown), "pass": pass_id}


def hold_tail(memory_path: Path, key: str, ids: list[str], *, shown: int, pass_id: str | None,
              now: datetime | None = None) -> None:
    """A read reached the end of ``key``'s list and a few saves from the very bottom were not shown: the list is whole, and
    those wait as a pending check for another whole read (``unsaved_lists.look``)."""
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        entry["pending_gone"] = {"ids": [str(i) for i in ids], "at": _now(now).isoformat(), "shown": int(shown), "pass": pass_id}


def strange_since(memory_path: Path, key: str) -> str | None:
    """When the first read that did not show the list Cicada holds began (``unsaved_lists.same_list``), or None. While it
    stands nothing leaves the list or its folders."""
    return last(memory_path, key).get("strange_since") or None


def note_strange(memory_path: Path, key: str, strange: bool, before: dict | None = None) -> None:
    """This pass showed another list than the one Cicada holds (``strange``: the account ``before`` it stays the list's own),
    or the list itself: the doubt goes."""
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        if not strange:
            entry.pop("strange_since", None)
        else:
            entry.setdefault("strange_since", (entry.get("pass") or {}).get("started") or _now(None).isoformat())
            for who in ("handle", "profile_url"):
                if (before or {}).get(who):
                    entry[who] = before[who]
                else:
                    entry.pop(who, None)   # the page's account is not known to be this list's
            entry.pop("folder_counts", None)   # an older list's numbers say nothing about the folders this one opens


def clear_pending(memory_path: Path, key: str) -> None:
    """G262: a later whole read settled the held end."""
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).get(key)
        if isinstance(entry, dict):
            entry.pop("pending_gone", None)


def note_folders(memory_path: Path, key: str, listed: folder_pass.Named) -> tuple[bool, dict[str, str]]:
    """The folders the site listed on the All page (none for a site or account with none): how many there are, a hash of
    each name and, where the site gave them, its number of saves and a hash of its own id. Never a name. Returns
    ``(changed, renamed)`` as :func:`folder_pass.note_listed` answers."""
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        return folder_pass.note_listed(entry, listed)


def folder_count(memory_path: Path, key: str) -> int:
    """How many folders the site last listed for this list; 0 when it showed none or was never asked."""
    return int(last(memory_path, key).get("folder_count") or 0)


def next_folders(memory_path: Path, names: list[str], key: str) -> list[str]:
    """The folders to open after the All page: at most :data:`FOLDERS_PER_PASS` of ``names``, the ones never read to their
    end first, then the least recently read. All of those not read to their end when the person asked for the whole list
    once more (:func:`ask_whole`): that is their word for this one read."""
    entry = last(memory_path, key)
    if (entry.get("pass") or {}).get("asked"):
        return [n for n in folder_pass.order(names, entry.get("folder_reads"), entry.get("folder_whole"), None)
                if folder_pass.folder_hash(n) not in (entry.get("folder_whole") or ())]
    return folder_pass.order(names, entry.get("folder_reads"), entry.get("folder_whole"))


def folders_gone(memory_path: Path, key: str, names) -> list[str]:
    """Of the folders Cicada holds saves in that this read's list left out (``names``), those the read before left out too
    (:func:`folder_pass.missing_twice`)."""
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        return folder_pass.missing_twice(entry, list(names), (entry.get("pass") or {}).get("id"))


def read_folders_again(memory_path: Path, key: str, names) -> None:
    """These folders changed on the site since they were read (their count differs, or the folders themselves did): the
    next read of each goes to its end again, so a save moved deep inside one is not missed."""
    stale = {folder_pass.folder_hash(n) for n in names}
    if not stale:
        return
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        entry["folder_whole"] = [h for h in entry.get("folder_whole") or [] if h not in stale]


def folder_read(memory_path: Path, key: str, name: str, shown: list[str], *, opens: bool) -> dict:
    """One call of a folder's own page: its saves join what this pass has shown of that folder. ``opens``: this call
    started the pass itself, so nothing says it began at the folder's top. Returns ``{shown, top, count, pending, pass}``
    for ``folder_pass.leaving``: hashes, ids and numbers, never a name."""
    h = folder_pass.folder_hash(name)
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        held = entry.setdefault("pass", {})
        mine = held.get("folder") if isinstance(held.get("folder"), dict) and held["folder"].get("h") == h else None
        mine = mine or {"h": h, "top": not opens, "shown": []}
        mine["shown"] = list(dict.fromkeys([*mine["shown"], *(str(i) for i in shown if i)]))
        held["folder"] = mine
        return {"shown": list(mine["shown"]), "top": bool(mine["top"]), "pass": held.get("id"),
                "count": (entry.get("folder_counts") or {}).get(h),
                "pending": (entry.get("folder_doubt") or {}).get(h)}


def folder_settled(memory_path: Path, key: str, name: str, *, held: list[str], shown: int, pass_id: str | None) -> None:
    """What a folder's read to its end left open (``held``: ids not shown, too many for one read to take out), kept for
    the next one; or nothing, and an older doubt goes."""
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        folder_pass.note_settled(entry, name, held=held, shown=shown, pass_id=pass_id)


def folder_whole(memory_path: Path, key: str, name: str) -> bool:
    """Has this folder's own page been read to its end once? Until then a read of it goes all the way (G245)."""
    return folder_pass.folder_hash(name) in (last(memory_path, key).get("folder_whole") or ())


def stamp_folder(memory_path: Path, key: str, name: str, now: datetime | None = None, *, whole: bool = False) -> None:
    """One folder's own page was read now (the order :func:`next_folders` rotates by); ``whole``: to its end. Only a hash
    is kept."""
    with _locked() as data:
        entry = data.setdefault("banks", {}).setdefault(_bank_key(memory_path), {}).setdefault(key, {})
        entry["folder_reads"] = folder_pass.stamped(entry.get("folder_reads"), name, _now(now).isoformat())
        if whole:
            held = [h for h in entry.get("folder_whole") or [] if h != folder_pass.folder_hash(name)]
            entry["folder_whole"] = [*held, folder_pass.folder_hash(name)][-folder_pass.STAMPS_KEPT:]


#: A harness name as the tools carry it (``claude-code``, ``codex``, ``cursor``): short, one word, never a path or a person.
_HARNESS = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")


def note_reader(memory_path: Path, harness, now: datetime | None = None) -> None:
    """A harness recorded a read of one of the person's lists in a browser (G245, track C1): keep its name and when, in
    this machine state beside the lists' status, never a bank. It is the only thing Cicada can know about whether a
    harness can drive a browser — it has no table of each harness's tools, and ruling 14 says it cannot see them — so the
    hook's "your list is due" line goes only to a harness that has done it before (``readers``)."""
    name = str(harness or "").strip().lower()
    if not _HARNESS.fullmatch(name):
        return
    with _locked() as data:
        readers = data.setdefault("readers", {}).setdefault(_bank_key(memory_path), {})
        readers[name] = _now(now).isoformat()


def readers(memory_path: Path) -> frozenset[str]:
    """The harnesses that have recorded a list read on this bank (:func:`note_reader`)."""
    found = ((_load().get("readers") or {}).get(_bank_key(memory_path)) or {})
    return frozenset(k for k in found if isinstance(k, str)) if isinstance(found, dict) else frozenset()


def _count(data: dict, bank: str, moment: datetime) -> None:
    today = moment.date().isoformat()
    # Only today's count is kept: the bound is a day's, and older days are never read.
    days = data.setdefault("days", {})
    days[bank] = {today: int((days.get(bank) or {}).get(today) or 0) + 1}


def count_read(memory_path: Path, now: datetime | None = None) -> None:
    """A saved list kept elsewhere was read (Substack's, ``substack_lists``, G89): it spends the same day's bound —
    :data:`DAILY_READS` across every walled site's list, one site at a time."""
    with _locked() as data:
        _count(data, _bank_key(memory_path), _now(now))


def resume(keys) -> None:
    """The person turned a list on again: lift its pause (their Try again)."""
    if not path().exists():
        return
    with _locked() as data:
        pauses = data.get("paused_until") or {}
        failures = data.get("failed_streak") or {}
        for key in keys:
            pauses.pop(pause_key(key), None)
            failures.pop(pause_key(key), None)
        if not pauses:
            data.pop("paused_until", None)
        if not failures:
            data.pop("failed_streak", None)


def resume_site(site: str) -> None:
    """The person tapped "I signed in" on an agent request for one of these sites (G205): lift that list's pause."""
    resume([k for k, p in PLATFORMS.items() if p.site == str(site or "").lower().removeprefix("www.")])


# --- one saved item ---------------------------------------------------------------------------------

_X_HOSTS = ("x.com", "twitter.com")
_X_STATUS = re.compile(r"^/(?:(?P<user>[A-Za-z0-9_]{1,15})|i(?:/web)?)/status/(?P<id>\d{1,25})(?:/|$)")
_X_RESERVED = frozenset({"i", "home", "search", "explore", "settings", "messages", "notifications"})
_IG_POST = re.compile(r"^/(?:[A-Za-z0-9._]{1,30}/)?(?P<kind>p|reel|tv)/(?P<code>[A-Za-z0-9_-]{5,64})(?:/|$)")
#: A saved article is listed with the other saved posts, as ``urn:li:article`` (measured 2026-11-24: one in 76).
_LI_POST = re.compile(r"^/(?:feed/update/urn:li:(?:activity|share|ugcPost|article):\d{5,25}|posts/[^/?#\s]{3,2700})(?:/|$)")
#: A post or a comment on Reddit: ``/r/<sub>/comments/<id>[/<slug>[/<comment id>]]``.
_REDDIT_POST = re.compile(r"^/r/(?P<sub>[A-Za-z0-9_]{2,21})/comments/(?P<id>[a-z0-9]{3,12})"
                          r"(?:/(?P<slug>[^/?#\s]{1,1100})(?:/(?P<comment>[a-z0-9]{3,12}))?)?/?$")
#: A Pin: ``/pin/<id>/`` on pinterest.com or one of its country hosts.
_PIN = re.compile(r"^/pin/(?P<id>[A-Za-z0-9_-]{5,40})/?$")
_PIN_HOST = re.compile(r"(?:(?:www|[a-z]{2})\.)?pinterest\.(?:com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})")
#: A Spotify item: ``/<kind>/<id>`` on open.spotify.com (a locale prefix such as ``/intl-es`` is dropped).
_SPOTIFY = re.compile(r"^(?:/intl-[a-z]{2}(?:-[A-Za-z]{2})?)?/(?P<kind>track|album|show|episode|playlist|artist)/"
                      r"(?P<id>[A-Za-z0-9]{8,40})/?$")
#: A video or photo post on TikTok: ``/@<user>/video/<id>``.
_TIKTOK_POST = re.compile(r"^/@(?P<user>[A-Za-z0-9._]{2,24})/(?P<kind>video|photo)/(?P<id>\d{8,25})/?$")


def _host_in(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def canonical(key: str, url) -> tuple[str, tuple[str, ...]] | None:
    """``(url, aliases)`` for one saved item of ``key``'s list, or ``None`` when the link is not a post of that site
    (a profile, a search, another site). The aliases are the other spellings the same post is saved under by another
    door (an archive, a connector, a pasted link), so it is one row in ``url_index``, never two."""
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    key = base_of(key)   # a second list of a site (X likes) holds the site's own posts: one address rule
    host = (parsed.hostname or "").lower()
    path_ = parsed.path or "/"
    if key == "x":
        found = _X_STATUS.match(path_) if _host_in(host, _X_HOSTS) else None
        if found is None:
            return None
        user, sid = found.group("user"), found.group("id")
        generic = f"https://x.com/i/web/status/{sid}"
        if not user or user.lower() in _X_RESERVED:
            return generic, (f"https://twitter.com/i/web/status/{sid}",)
        return (f"https://x.com/{user}/status/{sid}",
                (generic, f"https://twitter.com/{user}/status/{sid}", f"https://twitter.com/i/web/status/{sid}"))
    if key == "instagram":
        found = _IG_POST.match(path_) if _host_in(host, ("instagram.com",)) else None
        if found is None:
            return None
        kind, code = found.group("kind"), found.group("code")
        tail = f"/{kind}/{code}/"
        # One post answers at ``/p/``, ``/reel/`` and ``/tv/``: a save noticed in the browser (G221) names it by the
        # first, a list read by whichever the list shows, and they are one row.
        others = tuple(f"https://{host}/{other}/{code}/" for other in ("p", "reel", "tv") if other != kind
                       for host in ("www.instagram.com", "instagram.com"))
        return f"https://www.instagram.com{tail}", (f"https://instagram.com{tail}", *others)
    if key == "linkedin":
        found = _LI_POST.match(path_) if _host_in(host, ("linkedin.com",)) else None
        if found is None:
            return None
        tail = found.group(0).rstrip("/") + "/"
        return f"https://www.linkedin.com{tail}", (f"https://linkedin.com{tail}",)
    if key == "reddit":
        found = _REDDIT_POST.match(path_) if _host_in(host, ("reddit.com",)) else None
        if found is None:
            return None
        tail = "/" + "/".join(p for p in (f"r/{found.group('sub')}", "comments", found.group("id"), found.group("slug"),
                                          found.group("comment")) if p) + "/"
        # The export's permalink is ``www.reddit.com``; old Reddit and the bare host are the same post.
        return f"https://www.reddit.com{tail}", (f"https://old.reddit.com{tail}", f"https://reddit.com{tail}")
    if key == "pinterest":
        found = _PIN.match(path_) if _PIN_HOST.fullmatch(host) else None
        if found is None:
            return None
        pin = found.group("id")
        return f"https://www.pinterest.com/pin/{pin}/", (f"https://pinterest.com/pin/{pin}/",)
    if key == "tiktok":
        found = _TIKTOK_POST.match(path_) if _host_in(host, ("tiktok.com",)) else None
        if found is None:
            return None
        user, kind, vid = found.group("user"), found.group("kind"), found.group("id")
        # The export lists a favourite as ``tiktokv.com/share/video/<id>/``: the same video, one row.
        return f"https://www.tiktok.com/@{user}/{kind}/{vid}", (f"https://www.tiktokv.com/share/video/{vid}/",
                                                                 f"https://tiktok.com/@{user}/{kind}/{vid}")
    if key == "spotify":
        found = _SPOTIFY.match(path_) if host == "open.spotify.com" else None
        if found is None:
            return None
        return f"https://open.spotify.com/{found.group('kind')}/{found.group('id')}", ()
    return None


def is_own_post(url: str, author: str, handle: str) -> bool:
    """Is this X row one the person wrote themselves — the link's own user, or failing that the row's author, is their
    ``handle`` (compared as the page shows it, any case, without ``@``)? ``url`` is :func:`canonical`'s: an X status link
    names its author unless it is the generic ``/i/web/status/`` form, for which only the row's author can tell."""
    me = str(handle or "").strip().lstrip("@").lower()
    if not me:
        return False
    found = _X_STATUS.match(urlparse(url).path or "")
    user = (found.group("user") if found else None) or str(author or "").strip().lstrip("@")
    return user.lower() == me


# --- the offer ------------------------------------------------------------------------------------


#: G260 S1: the picture each post's tile already shows becomes that save's picture. The agent keeps the bytes the page
#: loaded (or a capture of the tile), never opens a post or another page for one, never a video; the CLI sends them.
TILES_WORDS = ("If a post's tile shows a picture, keep it as that save's picture: write the image the page already "
               "loaded for the tile (or a capture of just the tile) to a file, never opening the post or any other page "
               "for it and never a video, and list it in a JSON file of `[{url, file}]` (the post's link). After "
               "recording, send them with `cicada saved tiles <that file>`, then delete the files. The same file takes the "
               "signed-in account's own picture, the one the page already loaded beside its name: "
               "`{platform, account, file}`.")

#: G291 (owner 2026-12-22: "at least know from what account it came"): said on every read of posts.
ACCOUNT_WORDS = ("Say whose list it is: send `handle`, the name of the account signed in on that page as the page shows it, and "
                 "`profile_url` on the first call. The person may have several accounts there, and each one's list is kept "
                 "apart. Read the one that is open and never switch it; if the page does not show the name, leave it out, "
                 "never guess it.")


def screens_words(memory_path: Path, key: str) -> str:
    """How far this read goes, in the words the agent gets (G245): the first read of a list catches up; a later one stops
    where the list reaches what is already kept. A list with a screens bound (a timeline has no end) is never asked to
    reach one: its first read stops at the bound."""
    p = PLATFORMS[key]
    if p.bounded and not whole(memory_path, key):
        return (f"This is a timeline: it has no end, so never look for one. Scroll at most {p.max_screens} screens, "
                "recording as you go in calls of up to 200 posts, newest first, and stop there even if posts keep coming. "
                f"On the last call set `reached_end=true`: here it only says you went {p.max_screens} screens deep (or the "
                "page really ran out sooner), and the reply never calls the list complete.")
    if _again(last(memory_path, key)):
        return ("The person asked for all of this list once more, because the posts already in memory were kept without "
                "their account, their words or their folder: keep scrolling until the list stops growing, recording as "
                "you go in calls of up to 200 posts, newest first, each with its author and words. Posts already in "
                "memory are no reason to stop this time; they gain what they lack and are never saved twice. On the last "
                "call set `reached_end=true`; if you have to stop before the end, leave it out and the next read "
                "carries on.")
    if tiles_pending(memory_path, key):
        return ("Cicada now keeps the picture each post's tile shows, and the posts already in memory have none yet, so "
                "read all of this list once more: keep scrolling until the list stops growing, recording as you go in "
                "calls of up to 200 posts, newest first, with their tiles. Posts already in memory are no reason to stop "
                "this time. On the last call set `reached_end=true`; if you have to stop before the end, leave it out "
                "and the next read carries on.")
    if not whole(memory_path, key):
        return ("This list has not been read to its end yet, so read all of it this time: keep scrolling until the list "
                "stops growing (a few more tries bring no new post), however long it is, recording as you go in calls "
                "of up to 200 posts, newest first. Posts already in memory are no reason to stop this time. On the last "
                "call set `reached_end=true`; if you have to stop before the end, leave it out and the next read "
                "carries on.")
    return (f"Scroll only until you reach posts already in memory, and at most {LATER_READ_SCREENS} screens: the reply to "
            "each call says when you have reached them. Record as you go, newest first.")


#: G262 (7 Dec): a list read in a browser tab that is not in front stopped loading after a few rows, so lists of
#: hundreds "ended" early. What every list read is told, beside its own lines.
FOCUS_WORDS = ("A tab that is not in front can stop loading more rows, which looks like the end of the list: if you "
               "drive the browser yourself, keep the list's tab treated as focused while you read it (over Chrome's "
               "DevTools protocol, `Emulation.setFocusEmulationEnabled`, turned off again when you are done), and "
               "before you set `reached_end=true` scroll a few more times to see the list has really stopped growing.")


def queue_lines(memory_path: Path, *, can_record: bool, now: datetime | None = None,
                unattended: bool = False) -> list[str]:
    """The reading queue's lines for the list that is due — empty when none is (or agent reading is off).
    ``unattended``: the list :func:`due` offers a read nobody watches. Every list read also gets :data:`FOCUS_WORDS`."""
    lines = _queue_lines(memory_path, can_record=can_record, now=now, unattended=unattended)
    return [*lines, FOCUS_WORDS] if lines else lines


def _queue_lines(memory_path: Path, *, can_record: bool, now: datetime | None = None,
                 unattended: bool = False) -> list[str]:
    keys = due(memory_path, now, unattended=unattended)
    if not keys:
        return []
    p = PLATFORMS[keys[0]]
    if p.kind == "books":
        return _goodreads_lines(p, can_record)
    if p.kind == "people":
        return _connections_lines(memory_path, p, can_record)
    if p.kind == "accounts":
        return _accounts_lines(memory_path, p, can_record)
    if p.bounded:
        return _timeline_lines(memory_path, p, can_record)
    lines = [f"- The person's {p.name} {p.label}: {p.url}{p.how}. Read each post's link, {p.reads}."]
    lines.append(f"If {p.name} has moved this list (the address redirects, the page has another name, or the list is a tab "
                 "of a bigger page), follow it to the list that holds exactly these posts. If you cannot find that list, "
                 + ("record `failed` and stop" if can_record else "stop and tell the person")
                 + ": never read another page in its place.")
    lines.append(f"{screens_words(memory_path, p.key)} Add `posted` (YYYY-MM-DD) to a row only when the page shows the "
                 "post's own date as a day; leave it out for \"3 days ago\" or nothing.")
    if p.folders:
        lines.append(
            f"If {p.name} lets the person keep these posts in folders ({p.folder_words}), "
            f"each folder is its own page: after the All page, send every folder's name as `folder_names`, all of them, as "
            "`{name, count, id}` where the site gives how many it holds and its own number or link for it, which stays when the "
            "name changes (a folder left out is taken as gone; an empty list "
            f"when there are none, which is common), and the reply names the {FOLDERS_PER_PASS} at most to open next. "
            "Open each and record it with `folder=\"<its name>\"` and `continues=true` (its posts need no `folders`). "
            "The reply says which folders have not been read to their end: scroll those until they stop growing, and any "
            f"other at most {FOLDER_SCREENS} screens. One read of this list, all its calls together, "
            "counts once.")
    if can_record:
        lines += [ACCOUNT_WORDS, TILES_WORDS]
    tail = ("Record it with `cicada_record_saved_list(platform, outcome, items=[{url, author, text, posted}], handle, "
            "profile_url, via)` "
            f"(platform `{p.key}`); when a read takes more than one call, set `continues=true` on every call after the "
            f"first. If {p.name} asks you to sign in, do not sign in or type credentials: record "
            "`needs_login` and stop."
            if can_record else
            f"If {p.name} asks you to sign in, do not sign in or type credentials: stop and tell the person.")
    return [f"The person asked their agent to keep their {p.name} {_what(p)} current in Cicada. Open this list in "
            "their own signed-in browser session; read only the list, never their "
            "feed, timeline or messages, and never click anything that changes the list (no unsave, like, follow or "
            "reply)."] + lines + [tail]


def _timeline_lines(memory_path: Path, p: Platform, can_record: bool) -> list[str]:
    """A list that is rows of the person's own profile timeline (X reposts), never a list page of its own. The one page and
    the one kind of row a read may take from a timeline: only what the page marks as the person's own repost, and nothing
    of their own posts, replies, quotes, anyone else's profile, their feed or messages (ruling 79)."""
    profile = last(memory_path, p.key).get("profile_url")
    # The table's words say which tab (X's own Reposts tab since 2026-11-26), so no address or tab name lives here.
    where = f"{profile}{p.how}" if profile else f"{p.url}{p.how}"
    tail = (f"Record it with `cicada_record_saved_list(platform, outcome, items=[{{url, author, text}}], handle, "
            f"profile_url, via)` (platform `{p.key}`); always send the person's own `handle` (one word, as the page shows "
            "it) and `profile_url`: without their handle Cicada cannot tell a repost from their own post and keeps "
            f"nothing. If {p.name} asks you to sign in, do not sign in or type credentials: record `needs_login` and stop."
            if can_record else
            f"If {p.name} asks you to sign in, do not sign in or type credentials: stop and tell the person.")
    return [f"The person asked their agent to keep their {p.name} {p.label.lower()} current in Cicada. Open their own "
            "profile in their own signed-in browser session. This is the one page where a timeline may be read, and only "
            "for the rows the page marks as the person's own repost (\"You reposted\", or \"<name> reposted\"): never their own posts, "
            "replies, quotes or pinned post, never anyone else's profile, their feed or messages, and never click "
            "anything that changes anything (no unrepost, like, follow or reply).",
            f"- The person's {p.name} {p.label}: {where}. For each reposted row, its link (the ORIGINAL post's, not "
            f"the repost's), {p.reads}. Leave out a row whose author is the person.",
            screens_words(memory_path, p.key) + " Add nothing to a row you cannot see on the page.", tail]


def _what(p: Platform) -> str:
    """What the list is called in a sentence: the saved posts of a site's first list, the list's own name for a second."""
    return f"{p.label.lower()}" if p.base else "saved posts"


def _connections_lines(memory_path: Path, p: Platform, can_record: bool) -> list[str]:
    """LinkedIn's connections page: who the person connected with, and when (G245, ruling 78 (c)). People, not posts —
    kept outside every bank in the people directory, never read by a model."""
    tail = ("Record it with `cicada_record_saved_list(platform=\"linkedin-connections\", outcome, items=[{name, "
            "profile_url, headline, connected}], via)`: `profile_url` is the member's own `/in/` link (a row with none is "
            "left out), `headline` the line under the name as shown, `connected` the date the page shows for that row; "
            "give an exact day as YYYY-MM-DD, otherwise the page's own words (\"3 weeks ago\"), never a guess. When a read "
            "takes more than one call, set `continues=true` on every call after the first. If LinkedIn asks you to sign "
            "in, do not sign in or type credentials: record `needs_login` and stop."
            if can_record else
            "If LinkedIn asks you to sign in, do not sign in or type credentials: stop and tell the person.")
    return ["The person asked their agent to keep who they are connected with current in Cicada. Open this page in their "
            "own signed-in browser session: read only the connections list, never a profile, the contact info overlay, "
            "their feed or messages, and never click anything that changes a connection (no message, remove or follow).",
            f"- The person's LinkedIn connections: {p.url}{p.how}. Per row: the person's name, their profile link, the "
            "headline under the name, and when you connected as the page shows it.",
            screens_words(memory_path, p.key) + " Rows already kept are no reason to stop on a first read.", tail]


def _accounts_lines(memory_path: Path, p: Platform, can_record: bool) -> list[str]:
    """The accounts the person follows (G245, ruling 79 (b)): who, not what they posted. Kept outside every bank in a
    directory (``follows_people``), never a page, never read by a model. Every site-specific number comes from
    ``follows_people.SITES``; none is written here. UNMEASURED on the live page (see that table)."""
    from api.services import follows_people

    site = follows_people.site_of_platform(p.key)
    entry = last(memory_path, p.key)
    profile = entry.get("profile_url")
    where = (f"{site.following_url(profile)}" if profile else f"{p.url}{p.how}")
    tail = (f"Record it with `cicada_record_saved_list(platform=\"{p.key}\", outcome, items=[{{name, url}}], via)`: `name` is "
            f"the display name as shown, `url` the account's own profile link (https://{site.host}/<handle>, never a post). "
            "Send at most 200 accounts a call; on every call after the first set `continues=true`. If "
            f"{p.name} asks you to sign in, do not sign in or type credentials: record `needs_login` and stop."
            if can_record else
            f"If {p.name} asks you to sign in, do not sign in or type credentials: stop and tell the person.")
    return [f"The person asked their agent to keep the accounts they follow on {p.name} current in Cicada. Open this list in "
            "their own signed-in browser session: read only the accounts listed, never an account's profile, bio, "
            "numbers or picture, their feed or messages, and never click anything that changes anything (no follow, "
            "unfollow, mute, block, remove, notifications or message; leave suggestions such as \"Who to follow\" alone).",
            f"- The accounts the person follows on {p.name}: {where}. Per row: its display name and its profile link. "
            "Nothing else is kept: no bio, no counts, no picture.",
            f"Read ALL of it, every time (a week has passed): keep scrolling until the list stops growing (a few more "
            f"tries bring no new account), at most {site.max_screens} screens and {site.max_rows:,} accounts; if the list is "
            f"longer, stop at {site.max_rows:,} and say so. On the last call set `reached_end=true` only if the list really "
            "stopped growing; if you had to stop before that, leave it out: nothing is marked as no longer followed from "
            "a read that stopped early.", tail]


def _goodreads_lines(p: Platform, can_record: bool) -> list[str]:
    """Goodreads' shelves are books, not posts: what to read per book, and where it goes (held for the person's pick)."""
    tail = ("Record it with `cicada_record_saved_list(platform=\"goodreads\", outcome, items=[{id, title, author, shelf, "
            "rating, date_read, date_added, review}], via)`: `id` is the number in the book's link "
            "(`/book/show/<id>`), `shelf` is `read`, `currently-reading` or `to-read`, dates are YYYY-MM-DD. Nothing "
            "enters memory until the person chooses which books to add. If Goodreads asks you to sign in, do not sign "
            "in or type credentials: record `needs_login` and stop."
            if can_record else
            "If Goodreads asks you to sign in, do not sign in or type credentials: stop and tell the person.")
    return ["The person asked their agent to keep their Goodreads shelves current in Cicada. Open this page in their "
            "own signed-in browser session; read only their shelves Read, Currently Reading and Want to Read (scroll "
            "at most a few screens), never their feed, friends or messages, and never click anything that changes a "
            "shelf (no rating, review, shelving or follow).",
            f"- The person's Goodreads shelves: {p.url}. Per book: its id, title, author, which shelf, the person's "
            "own star rating, the dates read and added, and the person's own review if they wrote one.", tail]
