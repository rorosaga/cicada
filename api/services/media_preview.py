"""A saved link's, video's or paper's own picture — fetched once, stored outside every bank, served from then on.

Before this module the backend never held a thumbnail: ``entity_picture.resolve`` handed the provider's URL to the
app, which fetched it itself (so a relative ``og:image`` showed nothing, a dead link blanked the card, and a web
client would have had to reach every provider). Now one place decides a media page's preview, one place fetches it,
and ``GET /entities/{id}/preview`` serves the stored copy.

**Where a preview comes from** (:func:`source_for`, pure — the wire's ``?v=`` is derived from it):

1. the page's own stored image — ``media.thumbnail``: the saved page's ``og:image`` / ``twitter:image`` (made
   absolute against the page's URL, so a relative tag finally counts) or a provider's oEmbed ``thumbnail_url``;
2. a YouTube video with none stored (oEmbed refuses a video whose embedding is off): the video's standard still,
   ``i.ytimg.com/vi/<id>/hqdefault.jpg``, built from the id ``video_urls.resolve`` already validated. It is a still
   image on Cicada's own pin, not the video and not a stream (the G162 rail: never download a video, never derive a
   stream), and nothing a provider returned is used to build it;
3. a GitHub repository with none stored: GitHub's own social preview for that owner/name (``GITHUB_PREVIEW``, G260 S1),
   built on Cicada's pin from the validated path, never from anything a provider returned;
4. a PDF the person saved as a direct link (not an arXiv or DOI paper — G133 never fetches one — and not a walled
   host): page 1, rendered in the backend (``pdf_page``); a saved direct image link is its own picture.

A ``person`` page never has one (it is not a ``media`` page), and a paper keyed by arXiv/DOI has none of these:
its picture is the person's own PDF (``POST /entities/{id}/picture/pdf``, rung 1) or its monogram.

**A book** (ruling 61, :func:`_book_source`) has its own ladder: the cover of the person's own copy, read by the app from
Apple Books' cache (``book_covers``, no network and no gate); else Open Library's, asked by the catalogue's cover id or
an ISBN, never a title, and only under the picture gate. Neither: no picture, and nothing drawn in its place.

**The cache** is ``$CICADA_HOME/previews/<bank>/<id>.<ext>`` with a ``<id>.json`` sidecar — machine-global, never
inside a bank, like logos (a preview is a derived artifact of the outside world). One file per page, so no shared
index and no cross-process merge. A hit is kept for good while the page's source is unchanged: it is never re-fetched,
and a source that changes but cannot be fetched keeps the stored copy, so **a dead original link never breaks the
card**. A miss is remembered per source: a definite one (a 404, a wall, not an image, too big) for ``MISS_TTL``, a
transient one (a timeout, a 5xx) for ``RETRY_TTL``.

**The fetch** is the ToS rail's: ``net_guard`` on the first request and every redirect hop (at most
``MAX_REDIRECTS``), ``TIMEOUT_S``, at most ``MAX_BYTES`` read, no cookies, one fixed User-Agent, and a wall
(401/403/407/451, or a redirect onto a login host) is a miss never retried with different headers. Raster only:
PNG, JPEG, GIF or WebP by their magic bytes, whatever the header says; an SVG is refused (``logo_service``'s reason).

**The gates.** ``GET /entities/{id}/preview`` is the app asking to draw a card, exactly like ``GET /logo``: it
fetches only while ``CICADA_ALLOW_LOGO_FETCH`` is on (the picture-fetch gate; the suite runs with it off). A caller
that runs unattended (``unattended=True``: the warm-up below) also needs
``CICADA_ALLOW_CONNECTOR_FETCH``. A gated-off request is never recorded as a miss. The person's own PDF upload
fetches nothing and is not gated.

**The warm-up** (G260 S1, owner 2026-12-05): :func:`warm_previews` is that unattended caller. Sleep's engine-independent
tail asks it for at most ``WARM_LIMIT`` saves a night, newest first, so a save's own named picture is on this Mac (and in
the local picture index) before anyone draws its card. It asks only what a card would ask (the same :func:`source_for`,
the same :func:`ensure_preview` rail), under both gates, four at a time and two per host, and never the covers host
(Open Library's terms: no bulk download, nothing warms a cover). A stored copy or a remembered miss is skipped.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import quote, urljoin, urlparse

from loguru import logger

from api.services import logo_service, markdown_parser, net_guard

CACHE_DIR_NAME = "previews"
MISS_TTL = timedelta(days=7)
RETRY_TTL = timedelta(hours=1)
MAX_BYTES = 512 * 1024
TIMEOUT_S = 4.0
MAX_REDIRECTS = 3
MIN_PIXELS = 16
USER_AGENT = logo_service.USER_AGENT
MAX_URL = 2048
#: YouTube's standard still for a video id: present for every public video, embeddable or not.
YOUTUBE_STILL = "https://i.ytimg.com/vi/{id}/hqdefault.jpg"
_YOUTUBE_ID_RE = re.compile(r"[A-Za-z0-9_-]{6,20}")
#: `papers.KIND` (spelled here so this module stays light for the graph builder; a test pins the two equal).
PAPER_KIND = "paper"
#: `books.KIND`, spelled here for the same reason; a test pins the two equal.
BOOK_KIND = "book"
#: Open Library's covers (read 2026-11-04, openlibrary.org/dev/docs/api/covers): `default=false` answers 404 where the
#: default is a 43-byte blank image; "M" is what a details page asks for. Asked only when the person's view draws the
#: book, once, then served from the store — their terms: for showing covers, not bulk download, don't crawl.
COVERS_HOST = "covers.openlibrary.org"
COVER_BY_ID = "https://" + COVERS_HOST + "/b/id/{id}-M.jpg?default=false"
COVER_BY_ISBN = "https://" + COVERS_HOST + "/b/isbn/{isbn}-M.jpg?default=false"
_ISBN_RE = re.compile(r"97[89]\d{10}")
#: GitHub's public social preview for a repository (G260 S1): the card GitHub itself shows when a repo link is shared,
#: built on our own pin from the validated owner/name. A private repository answers 404: a miss, nothing else.
GITHUB_PREVIEW = "https://opengraph.githubassets.com/1/{owner}/{repo}"
_GITHUB_REPO_RE = re.compile(r"/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})/?")
_LOCAL_COVER_RE = re.compile(r"[0-9a-f]{12}")
#: Their limit is 100 lookups by ISBN per IP per 5 minutes, a 403 past it. We stay under it with room for anything else
#: on the same address; over this budget a cover is simply not asked yet, never recorded as a miss.
COVER_BUDGET = 90
COVER_WINDOW_S = 300.0
WALL_STATUSES = frozenset({401, 403, 407, 451})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
EXTS = tuple(MEDIA_TYPES)
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp")


@dataclass(frozen=True)
class Source:
    """Where one page's preview comes from: ``image`` (fetched as is) or ``pdf`` (fetched, then page 1 rendered)."""

    kind: str
    url: str

    @property
    def key(self) -> str:
        """sha256[:12] of the source — the wire's ``?v=``: a new source is a new key, so no cache is ever stale."""
        return hashlib.sha256(f"{self.kind}:{self.url}".encode()).hexdigest()[:12]


@dataclass
class Fetched:
    """One HTTP answer, as much of it as the rail lets through."""

    status: int
    body: bytes
    content_type: str = ""
    location: str | None = None
    retry_after: str | None = None


Fetcher = Callable[[str], Awaitable[Fetched]]
Renderer = Callable[[bytes], "bytes | None"]


# --- the source (pure) --------------------------------------------------------------------------------------------


def _usable(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return (parsed.scheme in ("http", "https") and bool(parsed.hostname) and len(url) <= MAX_URL
            and not any(ch.isspace() for ch in url))


def _walled(url: str) -> bool:
    from api.services import reading_hosts   # light, but keep the graph builder's import path minimal

    return reading_hosts.is_walled(url)


def _youtube_id(url: str) -> str | None:
    from api.services import video_urls

    ref = video_urls.resolve(url)
    if ref is None or ref.provider != "youtube" or not ref.video_id:
        return None
    return ref.video_id if _YOUTUBE_ID_RE.fullmatch(ref.video_id) else None


def _github_repo(url: str) -> tuple[str, str] | None:
    """``(owner, name)`` of a ``https://github.com/<owner>/<name>`` page, or None (anything deeper or odder)."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ("github.com", "www.github.com"):
        return None
    m = _GITHUB_REPO_RE.fullmatch(parsed.path or "")
    if not m or m.group(2) in (".", "..") or m.group(2).endswith(".git"):
        return None
    return m.group(1), m.group(2)


def youtube_video_id(url: str) -> str | None:
    """The YouTube video id a page's URL names (the pin `YOUTUBE_STILL` is built from), else None."""
    return _youtube_id(url or "")


def _never_scraped(url: str) -> bool:
    from api.services.papers import never_scraped   # lazy: papers imports the graph builder

    return never_scraped(url)


def _book_network_source(book: dict) -> Source | None:
    """Open Library's cover, by the cover id its catalogue gave (no rate limit) or the page's first ISBN — never a
    title (ruling 61): ``default=false`` so a book with no cover is a 404, never their blank image."""
    cover_id = book.get("cover_id")
    if isinstance(cover_id, int) and not isinstance(cover_id, bool) and cover_id > 0:
        return Source("image", COVER_BY_ID.format(id=cover_id))
    for isbn in book.get("isbns") or []:
        if isinstance(isbn, str) and _ISBN_RE.fullmatch(isbn):
            return Source("image", COVER_BY_ISBN.format(isbn=isbn))
    return None


def _book_source(fm: dict) -> Source | None:
    """A book's picture: the cover of the person's own copy when Apple Books gave one (``book_covers``, no network),
    else Open Library's. A book with neither has none, and draws nothing (owner 2026-10-28)."""
    book = fm.get("book") if isinstance(fm.get("book"), dict) else {}
    local = book.get("local_cover")
    if isinstance(local, str) and _LOCAL_COVER_RE.fullmatch(local):
        return Source("local", local)
    return _book_network_source(book)


def source_for(fm: dict) -> Source | None:
    """A ``media`` page's preview source, from its frontmatter alone (no I/O). None for every other page."""
    fm = fm or {}
    if str(fm.get("type") or "").strip().lower() != "media":
        return None
    media = fm.get("media")
    if not isinstance(media, dict) or media.get("kind") == PAPER_KIND:
        return None
    if media.get("kind") == BOOK_KIND:
        return _book_source(fm)
    page_url = media.get("url") if isinstance(media.get("url"), str) else ""
    page_url = page_url.strip()
    thumb = media.get("thumbnail")
    if isinstance(thumb, str) and thumb.strip():
        try:
            absolute = urljoin(page_url, thumb.strip()) if page_url else thumb.strip()
        except ValueError:
            absolute = ""
        if _usable(absolute) and not _walled(absolute):
            return Source("image", absolute)
    if not page_url:
        return None
    vid = _youtube_id(page_url)
    if vid:
        return Source("image", YOUTUBE_STILL.format(id=vid))
    repo = _github_repo(page_url) if media.get("kind") == "repository" else None
    if repo:
        return Source("image", GITHUB_PREVIEW.format(owner=repo[0], repo=repo[1]))
    try:
        path = urlparse(page_url).path.lower()
    except ValueError:
        return None
    if not _usable(page_url) or _walled(page_url) or _never_scraped(page_url):
        return None
    if path.endswith(".pdf"):
        return Source("pdf", page_url)
    if path.endswith(_IMAGE_SUFFIXES):
        return Source("image", page_url)   # a saved image is its own picture
    return None


def missing_reason(fm: dict) -> str | None:
    """Why :func:`source_for` has nothing for a ``media`` page — ``paper``, ``no_url``, ``walled`` or
    ``no_preview_declared`` (an ordinary page with no thumbnail on record) — or None when it has a source or the page
    is not media. The same branches, in the same order, so the coverage report and the precedence cannot disagree."""
    fm = fm or {}
    if str(fm.get("type") or "").strip().lower() != "media" or source_for(fm) is not None:
        return None
    media = fm.get("media")
    if not isinstance(media, dict):
        return "no_url"
    page_url = media.get("url").strip() if isinstance(media.get("url"), str) else ""
    if media.get("kind") == PAPER_KIND or (page_url and _never_scraped(page_url)):
        return "paper"
    if not page_url or not _usable(page_url):
        return "no_url"
    if _walled(page_url):
        return "walled"
    return "no_preview_declared"


def key_for(fm: dict) -> str | None:
    source = source_for(fm)
    return source.key if source else None


def preview_path(entity_id: str, fm: dict) -> str | None:
    """The API path the app loads the stored copy from (``/entities/<id>/preview?v=<key>``), or None."""
    key = key_for(fm)
    return f"/entities/{quote(entity_id, safe='')}/preview?v={key}" if key else None


# --- the cache -----------------------------------------------------------------------------------------------------


def _root(bank: str) -> Path:
    """``$CICADA_HOME/previews/<bank>/`` without creating anything (a read must not conjure a folder)."""
    raw = os.environ.get("CICADA_HOME") or str(Path.home() / ".cicada")
    return Path(raw).expanduser() / CACHE_DIR_NAME / (bank or "default")


def _inside(base: Path, name: str) -> Path | None:
    path = (base / name).resolve()
    return path if path.parent == base.resolve() else None


def _meta_path(bank: str, entity_id: str) -> Path | None:
    return _inside(_root(bank), f"{entity_id}.json")


def meta_file(memory_path, entity_id: str) -> Path | None:
    """The file that says which picture is stored for a page: what a page's change check stats."""
    return _meta_path(logo_service.bank_name(Path(memory_path)), entity_id)


def read_meta(bank: str, entity_id: str) -> dict:
    path = _meta_path(bank, entity_id)
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _write_meta(bank: str, entity_id: str, meta: dict) -> None:
    path = _meta_path(bank, entity_id)
    if path is None:
        return
    try:
        _write_atomic(path, (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode())
    except OSError as exc:
        logger.warning(f"preview meta not written: {type(exc).__name__}")


def stored_file(bank: str, entity_id: str) -> Path | None:
    """The stored copy, whatever source it came from — what the endpoint serves, so a dead link keeps its card."""
    hit = read_meta(bank, entity_id).get("hit")
    if not isinstance(hit, dict) or hit.get("ext") not in EXTS:
        return None
    path = _inside(_root(bank), f"{entity_id}.{hit['ext']}")
    return path if path is not None and path.is_file() else None


def _stamp(raw) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def fresh_miss(meta: dict, key: str, *, now: datetime | None = None) -> bool:
    """True while a remembered miss for THIS source still holds (``MISS_TTL``, or ``RETRY_TTL`` when transient)."""
    miss = (meta or {}).get("miss")
    if not isinstance(miss, dict) or miss.get("key") != key:
        return False
    at = _stamp(miss.get("at"))
    if at is None:
        return False
    ttl = RETRY_TTL if miss.get("transient") else MISS_TTL
    wait = miss.get("wait_s")
    if isinstance(wait, int):   # the covers host said how long: never sooner than our hour, never past a week
        ttl = min(max(ttl, timedelta(seconds=wait)), MISS_TTL)
    return (now or datetime.now(timezone.utc)) - at < ttl


# --- the fetch -----------------------------------------------------------------------------------------------------


def sniff(data: bytes) -> str | None:
    """The raster format from the magic bytes — the only thing trusted, never the Content-Type."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def accept_image(data: bytes) -> str | None:
    """The extension to store ``data`` under, or None: raster only, within the bound, not a tracking pixel."""
    if not data or len(data) > MAX_BYTES or logo_service.looks_like_svg(data):
        return None
    ext = sniff(data)
    if ext is None:
        return None
    smallest = logo_service.min_dimension(data)
    if smallest is not None and smallest < MIN_PIXELS:
        return None
    return ext


async def _http_get(url: str) -> Fetched:
    """One hop, bounded, keyless: no redirects followed (the caller checks each hop), no cookie jar, the body read
    only up to the bound."""
    import httpx

    async with httpx.AsyncClient(follow_redirects=False, timeout=TIMEOUT_S, cookies=None) as client:
        async with client.stream("GET", url, headers={"User-Agent": USER_AGENT}) as resp:
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_BYTES:
                    break
            return Fetched(status=resp.status_code, body=bytes(body),
                           content_type=resp.headers.get("content-type", ""), location=resp.headers.get("location"),
                           retry_after=resp.headers.get("retry-after"))


class _Miss(Exception):
    def __init__(self, reason: str, *, transient: bool = False, wait_s: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.transient = transient
        self.wait_s = wait_s


def _retry_after_s(raw: str | None) -> int | None:
    """A ``Retry-After`` as seconds from now (a number or an HTTP date), or None."""
    value = (raw or "").strip()
    if value.isdigit():
        return int(value)
    try:
        return max(0, int((parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError):
        return None


async def _get(url: str, fetcher: Fetcher) -> Fetched:
    """The rail's one GET: ``net_guard`` before every hop, a wall stops it, nothing is retried."""
    from api.services import link_enrichment   # lazy: it imports media_ingestor's neighbours

    current = url
    for _ in range(MAX_REDIRECTS + 1):
        if _walled(current):
            raise _Miss("walled")
        if not await net_guard.is_fetchable_url_async(current):
            raise _Miss("unsafe")
        try:
            got = await fetcher(current)
        except Exception as exc:  # noqa: BLE001 — a dead host is a miss, never an error
            raise _Miss(type(exc).__name__, transient=True) from exc
        if got.status in REDIRECT_STATUSES and got.location:
            nxt = urljoin(current, got.location)
            if link_enrichment._redirected_to_wall(url, nxt):
                raise _Miss("walled")
            current = nxt
            continue
        if got.status in WALL_STATUSES:
            # On the covers host a 403 is their rate limit, not a wall: asked again later as it was, never another way.
            covers = urlparse(current).hostname == COVERS_HOST
            raise _Miss("blocked", transient=covers, wait_s=_retry_after_s(got.retry_after) if covers else None)
        if got.status == 429 or got.status >= 500:
            covers = urlparse(current).hostname == COVERS_HOST
            raise _Miss(f"http {got.status}", transient=True,
                        wait_s=_retry_after_s(got.retry_after) if covers else None)
        if got.status != 200:
            raise _Miss(f"http {got.status}")
        if len(got.body) > MAX_BYTES:
            raise _Miss("too large")
        return got
    raise _Miss("redirects")


async def _produce(source: Source, fetcher: Fetcher, renderer: Renderer) -> tuple[bytes, str]:
    got = await _get(source.url, fetcher)
    if source.kind == "pdf":
        from api.services import pdf_page

        if not pdf_page.looks_like_pdf(got.body):
            raise _Miss("not a pdf")
        png = await asyncio.to_thread(renderer, got.body)
        if not png or accept_image(png) != "png":
            raise _Miss("render")
        return png, "png"
    ext = accept_image(got.body)
    if ext is None:
        raise _Miss("not an image")
    return got.body, ext


# --- ensure --------------------------------------------------------------------------------------------------------

_locks: dict[str, asyncio.Lock] = {}
_lock_loop: asyncio.AbstractEventLoop | None = None


def _lock(name: str) -> asyncio.Lock:
    """One fetch per page at a time (the card and the Feed row ask together); per running loop, like logos."""
    global _lock_loop
    loop = asyncio.get_running_loop()
    if loop is not _lock_loop:
        _lock_loop = loop
        _locks.clear()
    return _locks.setdefault(name, asyncio.Lock())


_cover_asks: list[float] = []


def _take_cover_budget(*, clock: Callable[[], float] = time.monotonic) -> bool:
    """One covers-host request, if this process has asked fewer than :data:`COVER_BUDGET` in the last
    :data:`COVER_WINDOW_S` seconds. Runs on the event loop, between awaits: no lock needed."""
    now = clock()
    _cover_asks[:] = [at for at in _cover_asks if now - at < COVER_WINDOW_S]
    if len(_cover_asks) >= COVER_BUDGET:
        return False
    _cover_asks.append(now)
    return True


def fetch_allowed(*, unattended: bool = False) -> bool:
    if not logo_service.fetch_allowed():
        return False
    if unattended:
        from api.services.connectors.base import network_allowed

        return network_allowed()
    return True


def _default_renderer(data: bytes) -> bytes | None:
    from api.services import pdf_page

    return pdf_page.render_first_page(data)


async def ensure_preview(memory_path, entity_id: str, *, fetcher: Fetcher | None = None,
                         renderer: Renderer | None = None, unattended: bool = False,
                         now: datetime | None = None) -> Path | None:
    """Resolve → stored copy → fetch once → store. Returns the file to serve, or None for "no preview".

    An injected ``fetcher`` always runs (the caller chose the mechanism); the default one obeys the gates."""
    memory_path = Path(memory_path)
    bank = logo_service.bank_name(memory_path)
    async with _lock(f"{bank}/{entity_id}"):
        page = memory_path / "entities" / f"{entity_id}.md"
        if _meta_path(bank, entity_id) is None or not page.is_file():
            return None
        try:
            fm = markdown_parser.parse(page).frontmatter or {}
        except Exception:  # noqa: BLE001 — an unreadable page keeps whatever is stored
            return stored_file(bank, entity_id)
        source = source_for(fm)
        if source is None:
            return posted_file(bank, entity_id)   # a walled list's tile, as the person's agent sent it (G260 S1)
        if source.kind == "local":
            # The person's own copy's cover: kept outside the bank, served as it is, no network and no gate.
            from api.services import book_covers

            kept = book_covers.stored(bank, source.url)
            if kept is not None:
                return kept
            # Not on this computer (a bank moved here): the catalogue's, on the usual terms.
            source = _book_network_source(fm.get("book") or {})
            if source is None:
                return None
        meta = read_meta(bank, entity_id)
        stored = stored_file(bank, entity_id)
        hit = meta.get("hit") if isinstance(meta.get("hit"), dict) else None
        if stored is not None and hit and hit.get("key") == source.key:
            return stored
        if fresh_miss(meta, source.key, now=now):
            return stored
        if fetcher is None:
            if not fetch_allowed(unattended=unattended):
                return stored   # never asked: not a miss
            if urlparse(source.url).hostname == COVERS_HOST and not _take_cover_budget():
                return stored   # not asked yet: not a miss
            fetcher = _http_get
        at = (now or datetime.now(timezone.utc)).isoformat()
        try:
            body, ext = await _produce(source, fetcher, renderer or _default_renderer)
        except _Miss as miss:
            logger.debug(f"preview miss for a {source.kind} source: {miss.reason}")
            meta["miss"] = {"key": source.key, "at": at, "reason": miss.reason, "transient": miss.transient,
                            **({"wait_s": miss.wait_s} if miss.wait_s is not None else {})}
            await asyncio.to_thread(_write_meta, bank, entity_id, meta)
            return stored   # a dead link keeps the copy already stored
        target = _inside(_root(bank), f"{entity_id}.{ext}")
        if target is None:
            return stored
        try:
            await asyncio.to_thread(_write_atomic, target, body)
        except OSError as exc:
            logger.warning(f"preview not stored: {type(exc).__name__}")
            return stored
        for other in EXTS:
            if other != ext and (old := _inside(_root(bank), f"{entity_id}.{other}")) is not None:
                try:
                    old.unlink()
                except OSError:
                    pass
        await asyncio.to_thread(_write_meta, bank, entity_id,
                                {"hit": {"key": source.key, "ext": ext, "at": at, "kind": source.kind}})
        _picture_stored(memory_path)
        return target


# --- a walled list's tile (G260 S1) ----------------------------------------------------------------------------
#
# A post saved on X, Instagram, TikTok, LinkedIn, Reddit or Pinterest has no picture Cicada may fetch: the site is
# walled and the backend never browses it. The list the person's own agent reads already shows each post's tile, so
# the agent sends that picture's bytes (the image the page loaded, or a capture of the tile) and they are kept here like
# any preview, under ``kind: posted``. Only for a save with no source of its own: one precedence, the page's own
# picture first. Raster only, within the same bound, by magic bytes; a newer tile replaces an older one.

POSTED = "posted"


def served_path(memory_path, entity_id: str, fm: dict) -> str | None:
    """The API path a save's picture is served at: its own (:func:`preview_path`), else the tile its list's agent sent
    (``kind: posted``, keyed by the tile's own digest so a newer tile is a new path), else None. G260 S2's grid."""
    if path := preview_path(entity_id, fm):
        return path
    hit = read_meta(logo_service.bank_name(Path(memory_path)), entity_id).get("hit")
    if isinstance(hit, dict) and hit.get("kind") == POSTED and hit.get("key"):
        return f"/entities/{quote(entity_id, safe='')}/preview?v={quote(str(hit['key']), safe='')}"
    return None


def posted_file(bank: str, entity_id: str) -> Path | None:
    """The stored tile for a save whose picture came from its list, or None."""
    hit = read_meta(bank, entity_id).get("hit")
    if not isinstance(hit, dict) or hit.get("kind") != POSTED:
        return None
    return stored_file(bank, entity_id)


def store_posted(memory_path, entity_id: str, data: bytes, *, now: datetime | None = None) -> str:
    """Keep a tile the person's agent sent for ``entity_id``. Returns ``stored``, ``same``, ``not_a_save``,
    ``has_own_picture`` or ``not_an_image``. Writes nothing in the bank."""
    memory_path = Path(memory_path)
    bank = logo_service.bank_name(memory_path)
    page = memory_path / "entities" / f"{entity_id}.md"
    if _meta_path(bank, entity_id) is None or not page.is_file():
        return "not_a_save"
    try:
        fm = markdown_parser.parse(page).frontmatter or {}
    except Exception:  # noqa: BLE001
        return "not_a_save"
    if str(fm.get("type") or "").strip().lower() != "media":
        return "not_a_save"
    if source_for(fm) is not None:
        return "has_own_picture"
    ext = accept_image(data)
    if ext is None:
        return "not_an_image"
    key = f"{POSTED}:{hashlib.sha256(data).hexdigest()[:12]}"
    hit = read_meta(bank, entity_id).get("hit")
    if isinstance(hit, dict) and hit.get("key") == key and stored_file(bank, entity_id) is not None:
        return "same"
    target = _inside(_root(bank), f"{entity_id}.{ext}")
    if target is None:
        return "not_a_save"
    _write_atomic(target, data)
    for other in EXTS:
        if other != ext and (old := _inside(_root(bank), f"{entity_id}.{other}")) is not None:
            old.unlink(missing_ok=True)
    at = (now or datetime.now(timezone.utc)).isoformat()
    _write_meta(bank, entity_id, {"hit": {"key": key, "ext": ext, "at": at, "kind": POSTED}})
    return "stored"


def entity_for_url(memory_path, url: str) -> str | None:
    """The save a post's link names (``url_index``, the list's own spellings too), or None."""
    from api.services import media_ingestor, saved_lists

    idx = media_ingestor.load_url_index(Path(memory_path))
    if not idx or not isinstance(url, str) or not url.strip():
        return None
    spellings = [url.strip()]
    for key in saved_lists.PLATFORMS:
        found = saved_lists.canonical(key, url)
        if found:
            spellings += [found[0], *found[1]]
    for spelling in spellings:
        entry = idx.get(media_ingestor._primary(idx, media_ingestor.url_hash(spelling)))
        if isinstance(entry, dict) and isinstance(entry.get("media_entity_id"), str):
            return entry["media_entity_id"]
    return None


# --- the warm-up (G260 S1) ---------------------------------------------------------------------------------------

WARM_LIMIT = 600
WARM_CONCURRENCY = 4
WARM_PER_HOST = 2


@dataclass(frozen=True)
class WarmItem:
    """One save the warm-up would ask for: its page, its origin (an enum), the source's host and kind. No title."""

    entity_id: str
    origin: str
    host: str
    kind: str
    saved: float = 0.0   # `save_dates.When.sort`: bigger is newer


def warm_plan(memory_path, *, now: datetime | None = None) -> list[WarmItem]:
    """Every save whose own picture a card would fetch and that has neither a stored copy for its source nor a fresh
    miss: newest saved first, the id breaking ties. Pure reads (no network, nothing created)."""
    from api.services import bank_index, save_dates

    memory_path = Path(memory_path)
    bank = logo_service.bank_name(memory_path)
    out: list[WarmItem] = []
    dates = save_dates.every(memory_path)
    for f in bank_index.files(memory_path, "entities"):
        fm = f.frontmatter or {}
        if fm.get("type") != "media" or fm.get("status") == "dropped" or fm.get("removed_at"):
            continue
        source = source_for(fm)
        if source is None or source.kind == "local":
            continue
        host = (urlparse(source.url).hostname or "").lower()
        if not host or host == COVERS_HOST:
            continue
        meta = read_meta(bank, f.stem)
        hit = meta.get("hit") if isinstance(meta.get("hit"), dict) else None
        if hit and hit.get("key") == source.key and stored_file(bank, f.stem) is not None:
            continue
        if fresh_miss(meta, source.key, now=now):
            continue
        out.append(WarmItem(f.stem, str(fm.get("origin") or ""), host, source.kind, dates[f.stem].sort if f.stem in dates else save_dates.UNDATED))
    out.sort(key=lambda item: item.entity_id)
    out.sort(key=lambda item: item.saved, reverse=True)
    return out


async def warm_previews(memory_path, *, limit: int = WARM_LIMIT, fetcher: Fetcher | None = None,
                        now: datetime | None = None) -> dict:
    """Ask for at most ``limit`` saves' own pictures (:func:`warm_plan` order), unattended: both gates, or nothing.
    Returns counts only: ``{"asked", "stored", "missed"}``. Never raises for one page."""
    counts = {"asked": 0, "stored": 0, "missed": 0}
    if fetcher is None and not fetch_allowed(unattended=True):
        return counts
    memory_path = Path(memory_path)
    items = (await asyncio.to_thread(warm_plan, memory_path, now=now))[:max(0, limit)]
    overall = asyncio.Semaphore(WARM_CONCURRENCY)
    per_host: dict[str, asyncio.Semaphore] = {}

    async def one(item: WarmItem) -> None:
        host_gate = per_host.setdefault(item.host, asyncio.Semaphore(WARM_PER_HOST))
        async with overall, host_gate:
            counts["asked"] += 1
            try:
                got = await ensure_preview(memory_path, item.entity_id, fetcher=fetcher, unattended=True, now=now)
            except Exception as exc:  # noqa: BLE001 — one page never stops the warm-up
                logger.debug(f"preview warm: {type(exc).__name__}")
                got = None
            counts["stored" if got is not None else "missed"] += 1

    await asyncio.gather(*(one(item) for item in items))
    return counts


# --- a watched video's still (Sources v4, owner 2026-10-19) --------------------------------------------------------
#
# "For YouTube … why don't you render the thumbnail of the video?" Owner direction, recorded in `storage.md` beside the
# site-icon ruling: a watched or saved YouTube video may show its still, asked of YouTube's own thumbnail host for THAT
# video id only (`YOUTUBE_STILL`, the same pin rung 2 above uses), only when the person opens that day or list, behind
# `CICADA_ALLOW_LOGO_FETCH`, through `_get` (net_guard on every hop, 4 s, ≤ 512 KB, no cookies, a wall never retried),
# cached here outside every bank (`previews/<bank>/watched/<id>.<ext>`, misses remembered like a page's); any failure
# draws no picture. It is a picture, not a read: no model ever sees watch history (ruling 30). The caller has already
# checked the id is one the opened day records (`channel_items.day_has_video`) — never an id a request merely names.

WATCHED_DIR = "watched"


def youtube_id_ok(video_id: str) -> bool:
    """The shape of a YouTube video id this store keys by (the pin `_youtube_id` accepts)."""
    return bool(video_id) and _YOUTUBE_ID_RE.fullmatch(str(video_id)) is not None


def _watched_root(bank: str) -> Path:
    return _root(bank) / WATCHED_DIR


def stored_still(bank: str, video_id: str) -> Path | None:
    """The stored still for ``video_id``, or None."""
    if not youtube_id_ok(video_id):
        return None
    base = _watched_root(bank)
    meta_path = _inside(base, f"{video_id}.json")
    if meta_path is None:
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    hit = meta.get("hit") if isinstance(meta, dict) else None
    if not isinstance(hit, dict) or hit.get("ext") not in EXTS:
        return None
    path = _inside(base, f"{video_id}.{hit['ext']}")
    return path if path is not None and path.is_file() else None


async def ensure_video_still(memory_path, video_id: str, *, fetcher: Fetcher | None = None,
                             now: datetime | None = None) -> Path | None:
    """Stored still → fetch once → store, for one validated YouTube id. None = no picture (gate off, a miss)."""
    if not youtube_id_ok(video_id):
        return None
    bank = logo_service.bank_name(Path(memory_path))
    base = _watched_root(bank)
    meta_path = _inside(base, f"{video_id}.json")
    if meta_path is None:
        return None
    async with _lock(f"{bank}/{WATCHED_DIR}/{video_id}"):
        stored = stored_still(bank, video_id)
        if stored is not None:
            return stored
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        except (OSError, ValueError):
            meta = {}
        source = Source("image", YOUTUBE_STILL.format(id=video_id))
        if fresh_miss(meta, source.key, now=now):
            return None
        if fetcher is None:
            if not fetch_allowed():
                return None   # never asked: not a miss
            fetcher = _http_get
        at = (now or datetime.now(timezone.utc)).isoformat()
        try:
            body, ext = await _produce(source, fetcher, _default_renderer)
        except _Miss as miss:
            meta = {"miss": {"key": source.key, "at": at, "reason": miss.reason, "transient": miss.transient}}
            await asyncio.to_thread(_write_atomic, meta_path, (json.dumps(meta, sort_keys=True) + "\n").encode())
            return None
        target = _inside(base, f"{video_id}.{ext}")
        if target is None:
            return None
        try:
            await asyncio.to_thread(_write_atomic, target, body)
            await asyncio.to_thread(_write_atomic, meta_path, (json.dumps(
                {"hit": {"key": source.key, "ext": ext, "at": at}}, sort_keys=True) + "\n").encode())
        except OSError as exc:
            logger.warning(f"watched still not stored: {type(exc).__name__}")
            return None
        _picture_stored(Path(memory_path))
        return target


def _picture_stored(memory_path: Path) -> None:
    """A new picture is on this Mac: the meaning index picks it up a little later, in the background
    (``image_index.start_refresh`` folds a burst of these into one run and does nothing without the image encoder)."""
    try:
        from api.services import image_index

        image_index.start_refresh(memory_path, delay_s=image_index.SETTLE_S)
    except Exception as exc:  # noqa: BLE001 — never a reason for a picture not to be served
        logger.debug(f"preview: no picture refresh ({type(exc).__name__})")
