"""When a save was saved, as far as anything says (G245, owner 2026-12-21: "looks like newest saved is just a bunch of
hella old saved instagram posts").

A list read in bulk (a site's saved list, a browser's bookmarks, a file) says which posts are on it and in what order,
and rarely when each was saved. The moment Cicada read the list was standing in for that, so a first read of a list put
years-old saves at the top of "Newest" and wrote its own day under each. This module is the one answer every reader
that orders or dates saves asks, and it never answers with the read:

* **The source's own date** (an export's, a browser's, the instant of the person's own click) is the day.
* **A save made singly** outside a list (a link pasted, sent or shared) was saved when Cicada took it in.
* **A save a later read of a list found**, on top of what was held, came since the read before: it is ordered by that
  read, and no day is claimed for it.
* **Everything else was on the list before Cicada first read it.** No day is claimed. Its place in the list orders it
  (:data:`FILE`), and dates bound it: a post is saved no earlier than it was published, and no earlier than anything
  below it on a list shown newest saved first. With no such date anywhere it goes after every save that has one, in the
  order the list had it.

**The day a post was published** is its own number on X, Instagram, TikTok and LinkedIn: their post ids hold the
moment they were made (:func:`posted_instant`), so it needs no page and no request. Checked 2026-12-21 against the days
X's own pages had shown: the same day, up to the reader's time zone. Reddit's and Pinterest's ids hold none, and none
is given.

**The order file**, ``sources/list_order.json``: ``{"version": 1, "lists": {<list key>: {"caught_up_at", "ids"}}}``, the
episode ids of each list newest saved first, written by a read of the list's own page (:func:`note_order`, inside the
record tool's write admission and its commit). Ids alone: no title, no link. A save no such read has placed keeps the
order it was written in, which is the order its list was read in.

Pure reads but for that one writer; no model, nothing fetched. Kept in memory until a page, an episode or either file moves.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from api.services import bank_index, episode_ids, episode_time, saved_at

FILE = "sources/list_order.json"
#: Below every date a save can carry: what "no date at all" sorts as.
UNDATED = datetime.min.replace(tzinfo=timezone.utc).timestamp()
#: One place in a list, as seconds: enough to part two saves of one moment, never enough to pass a day.
_STEP = 0.001
#: Saves of one origin taken in this close together came in one read. A list read is many calls with a scroll between
#: them; anything else in bulk is a file, written as fast as the disk takes it.
_LIST_GAP = timedelta(minutes=30)
_FILE_GAP = timedelta(seconds=60)


@dataclass(frozen=True)
class When:
    """``sort``: seconds, bigger is newer, for ordering alone (:func:`undated` says it stands for no date). ``day``: the
    day it was saved, only when that is known. ``posted``: the day the post itself was published, when known."""
    sort: float
    day: str | None = None
    posted: str | None = None


def undated(sort: float) -> bool:
    return sort < UNDATED + 86_400


# --------------------------------------------------------------------------- the moment inside a post's own id

_IG = re.compile(r"^/(?:[A-Za-z0-9._]{1,30}/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{11})(?:[A-Za-z0-9_-]{28})?(?:/|$)")
_X = re.compile(r"^/[^/]+(?:/web)?/status(?:es)?/(\d{15,20})(?:/|$)")
_TIKTOK = re.compile(r"/(?:video|photo)/(\d{18,20})(?:/|$)")
_LINKEDIN = re.compile(r"(?:urn:li:(?:activity|share|ugcPost):|-(?:activity|share|ugcPost)-)(\d{19})(?:\D|$)")
_IG_ALPHABET = {c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")}
_X_EPOCH_MS = 1_288_834_974_657
_IG_EPOCH_MS = 1_314_220_021_721


def _on(host: str, *domains: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def posted_instant(url) -> datetime | None:
    """When the post at ``url`` was published, read from the id in its link; ``None`` for a site whose ids do not say,
    a link that names no post, or a moment that cannot be (before 2006, or still to come)."""
    try:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None
    path = unquote(parsed.path or "")
    ms: int | None = None
    if _on(host, "instagram.com") and (m := _IG.match(path)):
        number = 0
        for c in m.group(1):
            number = number * 64 + _IG_ALPHABET[c]
        ms = (number >> 23) + _IG_EPOCH_MS
    elif _on(host, "x.com", "twitter.com") and (m := _X.match(path)):
        ms = (int(m.group(1)) >> 22) + _X_EPOCH_MS
    elif _on(host, "tiktok.com", "tiktokv.com") and (m := _TIKTOK.search(path)):
        ms = (int(m.group(1)) >> 32) * 1000
    elif _on(host, "linkedin.com") and (m := _LINKEDIN.search(path)):
        ms = int(m.group(1)) >> 22
    if ms is None:
        return None
    try:
        at = datetime.fromtimestamp(ms / 1000, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return at if at.year >= 2006 and at <= datetime.now(timezone.utc) + timedelta(days=1) else None


def posted_day(url) -> str | None:
    """:func:`posted_instant` as the person's local day, the way a page shows it."""
    at = posted_instant(url)
    return at.astimezone().date().isoformat() if at else None


# --------------------------------------------------------------------------- the order file

_LOCK = threading.Lock()
_ORDER: dict[str, tuple[tuple, dict]] = {}


def _stamp(path: Path) -> tuple:
    try:
        st = path.stat()
        return st.st_mtime_ns, st.st_size, st.st_ino
    except OSError:
        return ()


def orders(memory_path: Path) -> dict[str, dict]:
    """``{list key: {"caught_up_at": iso | None, "ids": [...]}}``; read-only. ``{}`` for none or an unreadable file."""
    path = Path(memory_path) / FILE
    stamp = _stamp(path)
    if not stamp:
        return {}
    hit = _ORDER.get(str(path))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    held = raw.get("lists") if isinstance(raw, dict) else None
    out = {str(k): {"caught_up_at": v.get("caught_up_at"), "ids": [str(i) for i in v.get("ids") or []]}
           for k, v in (held or {}).items() if isinstance(v, dict)}
    _ORDER[str(path)] = (stamp, out)
    return out


def note_order(memory_path: Path, key: str, shown: list[str], *, reached_end: bool = False,
               caught_up_at: str | None = None) -> bool:
    """One pass of ``key``'s own page has shown these saves (episode ids, newest saved first, every call of the pass so
    far): they lead the list's order, and what an earlier read placed follows. A read that reached the end is the whole
    order. ``caught_up_at`` is when the list was first held whole; the first one given stays, because a save taken in
    after it is new and one taken in by it is not. The caller holds the bank's write admission and commits
    :data:`FILE`. Returns whether the file changed."""
    memory_path = Path(memory_path)
    ids = list(dict.fromkeys(str(i) for i in shown if i))
    if not ids:
        return False
    with _LOCK:
        table = {k: dict(v) for k, v in orders(memory_path).items()}
        before = table.get(key) or {}
        have = set(ids)
        rest = [] if reached_end else [i for i in before.get("ids") or [] if i not in have]
        entry = {"caught_up_at": before.get("caught_up_at") or caught_up_at, "ids": ids + rest}
        if entry == {"caught_up_at": before.get("caught_up_at"), "ids": before.get("ids")}:
            return False
        table[key] = entry
        target = memory_path / FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".list_order.", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"version": 1, "lists": table}, indent=1, sort_keys=True) + "\n")
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return True


# --------------------------------------------------------------------------- every save's When

@dataclass
class _Save:
    page: str
    episode: str
    origin: str
    folder: str
    dated: datetime | None       # the source's own moment, or a feed item's published one
    day: str | None              # the day of ``dated``
    received: datetime | None
    posted: datetime | None
    posted_day: str | None
    number: int                  # the episode's number in its day: the order of two saves of one second


def _bare(raw) -> str | None:
    text = str(raw or "").strip()
    return text if len(text) == 10 and saved_at.sort_instant(text).year > 1 else None


def _moment(raw) -> datetime | None:
    at = saved_at.sort_instant(str(raw)) if raw else None
    return at if at is not None and at.year > 1 else None


def _utc_day(raw) -> str | None:
    """A bare day stays that day; an instant is its UTC day (the Sources page's rule, ``channel_items._day``)."""
    at = _moment(raw)
    return _bare(raw) or (at.astimezone(timezone.utc).date().isoformat() if at else None)


def listed(origin: str) -> bool:
    """Does a list bring this origin's saves in, whichever door read it?"""
    from api.services import history_index

    return (origin in history_index.LIST_ORIGINS or origin in history_index.LIST_FOLDERS
            or origin in history_index.RECORD_ORIGINS or origin.endswith(history_index.SAVE_SUFFIXES))


def _facts(entities, episodes) -> tuple[dict[str, dict], dict[str, dict], dict[str, str]]:
    pages = {f.stem: f.frontmatter or {} for f in entities if (f.frontmatter or {}).get("type") == "media"}
    eps: dict[str, dict] = {}
    of_page: dict[str, str] = {}
    for f in episodes:
        fm = f.frontmatter or {}
        page = str(fm.get("media_entity_id") or "")
        if page in pages:
            eps[f.stem] = fm
            of_page.setdefault(page, f.stem)
    return pages, eps, of_page


def _saves(memory_path: Path, pages: dict, eps: dict, of_page: dict) -> list[_Save]:
    from api.services import channel_items

    by_entity = channel_items._url_index(memory_path)[1]
    out = []
    for page, fm in pages.items():
        entry = by_entity.get(page) or {}
        episode = str(entry.get("episode_id") or "")
        episode = episode if episode in eps else of_page.get(page, "")
        ep = eps.get(episode) or {}
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        own = ep.get("added_at") or entry.get("content_saved_at") or ep.get("saved_at") or fm.get("saved_at") \
            or entry.get(episode_time.PUBLISHED_KEY) or ep.get(episode_time.PUBLISHED_KEY)
        shown = entry.get("content_saved_at") or own
        said = saved_at.posted_day(ep.get("posted")) or saved_at.posted_day(str(media.get("posted") or "")) \
            or _utc_day(entry.get("posted_at"))
        inside = posted_instant(entry.get("url") or media.get("url") or ep.get("url"))
        parsed = episode_ids.parse_episode_id(episode)
        out.append(_Save(
            page=page, episode=episode, origin=str(fm.get("origin") or ep.get("origin") or "").strip(),
            folder=str(ep.get("folder") or fm.get("folder") or ""), dated=_moment(own), day=_utc_day(shown),
            received=_moment(entry.get("saved_at") or ep.get(episode_ids.RECEIVED_KEY) or media.get("saved_at")
                             or fm.get("created")),
            posted=inside or _moment(said),
            posted_day=said or (inside.astimezone().date().isoformat() if inside else None),
            number=parsed[1] if parsed else 0))
    return out


@dataclass(frozen=True)
class _Read:
    """The read a save came in: its place among all its origin's (the newest read first, and inside one the order it was
    written in, which is the list's, newest saved first), how many came with it, and when it stands as taken in: the
    read's last moment less its place there, so a later read's finds keep the list's order too."""
    place: int
    size: int
    at: float


def _reads(saves: list[_Save]) -> dict[str, _Read]:
    """The :class:`_Read` of every save with no moment of its own, by page."""
    by_origin: dict[str, list[_Save]] = {}
    for s in saves:
        if s.dated is None and s.received is not None:
            by_origin.setdefault(s.origin, []).append(s)
    out: dict[str, _Read] = {}
    for origin, rows in by_origin.items():
        rows.sort(key=lambda s: (s.received, s.number, s.page))
        gap = _LIST_GAP if listed(origin) else _FILE_GAP
        reads = [[rows[0]]]
        for before, s in zip(rows, rows[1:]):
            if s.received - before.received > gap:
                reads.append([])
            reads[-1].append(s)
        place = 0
        for read in reversed(reads):
            last = read[-1].received.timestamp()
            for i, s in enumerate(read):
                out[s.page] = _Read(place, len(read), last - i * _STEP if listed(origin) else s.received.timestamp())
                place += 1
    return out


def _build(memory_path: Path, pages: dict, eps: dict, of_page: dict, lists: dict[str, dict]) -> dict[str, When]:
    from api.services import history_index, saved_lists

    saves = _saves(memory_path, pages, eps, of_page)
    reads = _reads(saves)
    key_of = {(p.origin, p.folder): k for k, p in saved_lists.PLATFORMS.items() if p.origin}
    caught = {k: _moment(v.get("caught_up_at")) for k, v in lists.items()}

    def backlog(s: _Save) -> bool:
        """Was it on its list before Cicada read that list for the first time?"""
        came = reads.get(s.page)
        if s.dated is not None or came is None or came.size <= history_index.BULK_ITEMS:
            return False
        since = caught.get(key_of.get((s.origin, s.folder), ""))
        return since is None or s.received <= since + timedelta(seconds=1)   # the read's stamp holds no fraction

    old = {s.page for s in saves if backlog(s)}
    placed: dict[str, float] = {}      # what a list's own order says: no earlier than this, less its place
    by_episode = {s.episode: s for s in saves if s.episode}
    for entry in lists.values():
        rows = [by_episode[i] for i in entry["ids"] if i in by_episode]
        first = next((i for i, s in enumerate(rows) if s.page in old), len(rows))
        floor: float | None = None
        for i in range(len(rows) - 1, -1, -1):
            s = rows[i]
            known = s.dated or s.posted     # never the read: it says "by then", not "since"
            if known is not None:
                floor = max(known.timestamp(), floor) if floor is not None else known.timestamp()
            if s.dated is None and i > first:
                old.add(s.page)           # below a save that was already there, so it was there too
            if s.dated is None:
                at = (floor if floor is not None else UNDATED) - i * _STEP
                placed[s.page] = max(at, placed.get(s.page, at))
    out: dict[str, When] = {}
    for s in saves:
        came = reads.get(s.page)
        day = None
        if s.dated is not None:
            sort, day = s.dated.timestamp(), s.day
        elif s.page in old:
            sort = placed.get(s.page, (s.posted.timestamp() if s.posted else UNDATED)
                              - (came.place if came else 0) * _STEP)
        elif came is not None:
            sort = came.at
            day = None if listed(s.origin) else s.received.astimezone(timezone.utc).date().isoformat()
        else:
            sort = s.posted.timestamp() if s.posted else UNDATED
        out[s.page] = When(sort=sort, day=day, posted=s.posted_day)
    return out


_MEMO: dict[str, tuple[tuple, tuple]] = {}


def every(memory_path: Path) -> dict[str, When]:
    """Every saved page's :class:`When`, by page id; read-only."""
    memory_path = Path(memory_path)
    facts = bank_index.derived_over(memory_path, ("entities", "episodes"), "save_dates.facts", _facts)
    lists = orders(memory_path)
    # The zone too: a post's day is the reader's own.
    key = (_stamp(memory_path / "sources" / "url_index.json"), _stamp(memory_path / FILE),
           time.timezone, time.altzone)
    with _LOCK:
        hit = _MEMO.get(str(memory_path))
    if hit is not None and hit[0] == key and hit[1][0] is facts:
        return hit[1][1]
    value = _build(memory_path, *facts, lists)
    with _LOCK:
        if len(_MEMO) > 16:
            _MEMO.clear()
        _MEMO[str(memory_path)] = (key, (facts, value))
    return value


def rank(memory_path: Path, fm: dict | None, episode_id: str) -> tuple[float, str]:
    """A save's episode as Sleep orders them, bigger first (``history_index``'s pile, ``saved_order``): by its page's
    :class:`When`, else (a save with no page) by the day its own record gives. Ties by id. For one save; a loop over
    many takes :func:`ranker`."""
    return ranker(memory_path)(fm, episode_id)


def ranker(memory_path: Path):
    """:func:`rank` for many saves: ``rank(fm, episode_id)`` over one reading of the pages. Asked one at a time, each save
    walked both folders again (2026-12-22, on a copy: 422 s for a list of 4,150, holding the bank's writes)."""
    from api.services import history_index

    pages = every(memory_path)

    def ranked(fm: dict | None, episode_id: str) -> tuple[float, str]:
        held = pages.get(str((fm or {}).get("media_entity_id") or ""))
        if held is not None:
            return held.sort, episode_id
        at = _moment(history_index._saved_day(fm or {}))
        return (at.timestamp() if at else UNDATED), episode_id

    return ranked


def page_day(fm: dict | None) -> str | None:
    """The day a saved page's own header can say it was saved, as stored (a bare day or an instant), for a reader that
    may not walk the bank (search, the hook, a link's facts): the source's own date, or when Cicada took in a save no
    list brings. ``None`` for a save from a list with no date: its ``media.saved_at`` is when the list was read."""
    fm = fm or {}
    media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
    own = fm.get("saved_at") or (None if listed(str(fm.get("origin") or "")) else media.get("saved_at") or fm.get("created"))
    return str(own) if own else None


def said_stamp(origin, stored) -> str | None:
    """A stored ``saved_at`` as it may be shown: an instant on a list's save is the read's own (a list's real date is
    stored as a bare day), so it is left out. For the words index, whose rows were written before :func:`page_day`."""
    text = str(stored or "")
    return text if text and (len(text) == 10 or not listed(str(origin or ""))) else None


def of(memory_path: Path, page_id: str) -> When:
    """One saved page's :class:`When`; an empty one, sorting last, for a page this bank does not hold."""
    return every(memory_path).get(page_id) or When(sort=UNDATED)


__all__ = ["FILE", "UNDATED", "When", "every", "listed", "note_order", "of", "orders", "page_day", "posted_day", "posted_instant",
           "rank", "said_stamp", "undated"]
