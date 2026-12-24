"""Media / bookmark ingestion (sources pipeline).

A saved URL (a bookmark, a YouTube video, a pasted link) is a deliberate
signal, so it skips the promotion gate and is written to two places at once:

1. an episode in ``memory/episodes/`` (``source: bookmark|youtube|instagram|url``)
   that the Sleep cycle extracts other entities from, unchanged;
2. a first-class ``media`` entity in ``memory/entities/`` that is a graph node
   from the moment it is saved.

Network enrichment (Open Graph tags via httpx+bs4, YouTube via the keyless
oEmbed endpoint) is best-effort: any failure degrades to URL-only metadata and
never raises to the caller.
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from loguru import logger

from api.services import (
    bank_index, decay_policy, episode_ids, episode_scrub, episode_time, evidence, history_index, markdown_parser,
    net_guard, saved_at, saved_reading, video_chapters, video_urls,
)
from api.services.id_utils import folder_tags, page_lists, sanitize_id
from api.services import private_store, save_accounts

USER_AGENT = "Mozilla/5.0 (CicadaBot)"
_TIMEOUT = 5.0
_MAX_READ = 1_500_000  # 1.5 MB cap on a fetched page body
# oEmbed calls take the ToS rail's own numbers, not `_TIMEOUT`'s looser 5.0 s
# (R-V4: 4 s / <=512 KB / no cookies). The cap is applied to the DECODED body
# (``resp.text``), i.e. characters, not wire bytes: ``enrich`` takes an
# INJECTED client (see below) and a byte-exact streaming contract would force
# every existing fake to grow one. An oEmbed response is ASCII-ish JSON of a
# few hundred bytes, so the two numbers coincide in practice — this is a
# runaway guard, not accounting.
_OEMBED_TIMEOUT = 4.0
_OEMBED_MAX_BYTES = 512_000
DESCRIPTION_LIMIT = 5000  # G140 Q-R12: a description is kept, cut here — a field, not a document
MAX_BATCH = 2000
#: The most items one upload may hold (a whole platform archive of likes runs
#: past one batch). Imported ``MAX_BATCH`` at a time by :func:`ingest_chunked`.
MAX_UPLOAD_ITEMS = 50_000
_INLINE_ENRICH_LIMIT = 10  # small batches enrich inline so saves feel instant

# Tracking params stripped during URL normalization.
_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "igshid", "si", "ref", "ref_src",
}


# --- Data shapes ---


@dataclass
class RawItem:
    url: str
    title: str | None = None
    tags: list[str] = field(default_factory=list)
    channel: str | None = None
    # G99d: the user's actual save/bookmark/like date, ALREADY NORMALIZED to
    # an ISO ``YYYY-MM-DD`` string by the parser that sets it (see
    # ``api/services/saved_at.py`` — each of the five source-specific formats
    # is converted at parse time, never carried raw). ``None`` means unknown
    # — a source that provides no date, or one that failed to parse — and
    # must never be guessed at downstream. Owner decision B (2026-10-22): a
    # NEW save's episode takes this day (or ``added_at``'s instant) as its
    # ``timestamp`` and id day, as a calendar event takes its start; with no
    # date, and on episodes written before, ``timestamp`` is when Cicada took
    # it in (ids are never renamed, ruling 34). The media entity's ``created``
    # is still the ingest day.
    added: str | None = None
    # G191: the same save as an exact instant (aware UTC ISO, seconds), only from a
    # source that records one — Chrome's ``date_added``, Safari's Reading List
    # ``DateAdded`` (``saved_at.instant_from_*``). Written to the episode as
    # ``added_at`` so the record says WHEN the page was saved, not only the day.
    added_at: str | None = None
    # Ruling 39 (owner 2026-10-24): a feed item's own published moment (RSS ``pubDate``, Atom ``published`` /
    # ``updated``, ``dc:date``) as aware UTC seconds, set only by ``parse_rss``. A new episode takes it as its
    # ``timestamp`` and id day when no save date is known, records it as ``published_at``, and is no time signal
    # (``episode_time.is_feed_item``): when Cicada received it is ``received_at``, as on every episode.
    published_at: str | None = None
    note: str | None = None
    # Human-readable source folder/category path, e.g. "Bookmarks Bar/AI/Papers"
    # (Chrome/Safari folder tree) or a single enclosing folder name (Netscape
    # HTML export). Provenance only — never part of dedup identity.
    folder: str | None = None
    # G291: the person's own account this save came from, when the export or the sign-in named it (`save_accounts`).
    # Provenance only; None is unknown and never guessed.
    account: str | None = None
    # Explicit capture-provenance tag (G9 ``origin``), set by the caller when
    # known — e.g. ``bookmark_sync._tag_origin`` sets ``"chrome-bookmark"`` /
    # ``"safari-bookmark"``. Threaded straight through to the episode + media
    # entity frontmatter by ``write_media_episode``/``write_media_entity``
    # rather than derived from ``tags`` (which also carries arbitrary bookmark
    # folder names and must not be mistaken for provenance). ``None`` when the
    # caller has no origin to report — those writes simply omit the field, same
    # as before this was added.
    origin: str | None = None
    # G48 conversation provenance, threaded from a live MCP client through
    # `POST /sources/save`. Same contract as `origin` above: written to the
    # episode ONLY when the caller supplies it, so every non-MCP capture path
    # (bookmarks, RSS, the app's paste field) produces byte-identical
    # frontmatter to before.
    session_id: str | None = None
    harness: str | None = None
    project_dir: str | None = None
    # G71 §1 — why the user saved this, in their own words (the text around the
    # URL in a Telegram `/save`). Rendered verbatim on the episode body as a
    # `## Saved because` section so Stage 1 extraction can pull concepts out of
    # it exactly as it would from conversation text, and written separately as a
    # `saved-because` claim by the caller that has one.
    reason: str | None = None
    # Round 4 (R-SR13): the page excerpt Safari cached for a Reading List entry
    # (`ReadingList.PreviewText`), scrubbed and cut at parse time. It is Safari's
    # words about the page, not the person's — so it is never a `note` — and it
    # stands in as the description only when enrichment found none.
    preview: str | None = None
    # G166 (a subset of the reading spec's S3 change, same name): skip the
    # network read and build the page from the URL alone — the URL-derived
    # fallback title and provider. The person's "Ask an agent" on a link that
    # is not saved yet mints its page this way, so asking never fetches (a
    # walled host is never requested by the backend, and even a public one
    # should not be read just because the person asked an agent to).
    defer_enrich: bool = False
    # Other URLs that name this same saved thing (a Reddit link post's
    # permalink beside its outbound link). Indexed as ``alias_of`` rows of the
    # page this item becomes — the shape ``papers.index_aliases`` already uses,
    # which every ``url_index`` reader skips — so the platform's export (which
    # only knows the permalink) and its API connector (which saves the outbound
    # link) dedupe against each other in either order.
    aliases: list[str] = field(default_factory=list)
    # G32: a listening play from Spotify's own export (``listening_history.play_item``) — what was played, its
    # creator, album, kind, milliseconds and URI. A row carrying it has origin ``spotify-history`` and every door
    # takes it off the save path (``listening_history.split``); it never becomes a saved link.
    play: dict | None = None
    # G245: the post's OWN day, when a saved list showed one beside it (the person's agent reads it off the page); the
    # save's own day stays ``added``. Written to the episode as ``posted`` (a bare ``YYYY-MM-DD``), never guessed.
    posted: str | None = None
    # Ruling 80 (G246): the door a save came through when it is one that says so — ``file``: a bookmarks, export or archive
    # FILE the person gave (``parse_upload`` stamps it on every item it returns). Written to the episode as ``arrived_by``
    # and read by one reader (``light_reads``: old bulk material is read on the engine's lightest model); a sync, a list
    # read by the person's agent, a connector and a single save carry none.
    arrived_by: str | None = None


@dataclass
class MediaMeta:
    title: str
    description: str = ""
    site: str | None = None
    channel: str | None = None
    thumbnail: str | None = None
    media_type: str = "url"  # bookmark | youtube | instagram | url | video
    # Track V (R-V2). `provider` is URL-DERIVED (``video_urls.resolve``), so it
    # is set even when every fetch fails — that is deliberate: a key that only
    # appeared on the failure path would come to mean "the fetch broke". It is
    # redundant with what the app derives at read time and is recorded so a
    # non-Swift reader of the page can see which provider a URL belongs to.
    # `duration_s` is the opposite: the one thing a URL cannot tell you, so it
    # is only ever what a provider's oEmbed reported (R17 — never estimated,
    # never computed; absent means absent).
    provider: str | None = None
    duration_s: int | None = None
    # G140 Q-R12 — chapters parsed from the provider's own description
    # (`video_chapters.parse`), never inferred; `None` when there is no list.
    chapters: list[dict] | None = None
    # G166 (ruling 14 amended): what the one save-time page request returned when
    # it was a WALL — ``blocked`` (401/403/407/451, or a redirect onto a login or
    # consent host) or ``interstitial`` (a consent page). Recorded in the page's
    # own ``fetch_status`` beside ``fetch_attempted_at``, the backfill's
    # vocabulary, so the site surfaces at once and the backfill's 30-day backoff
    # does not re-request it. A failure (a 500, a timeout) is deliberately NOT
    # stamped here: the backfill retries those sooner than a wall.
    fetch_status: str | None = None


@dataclass
class IngestResult:
    status: str  # created | duplicate
    media_entity_id: str
    episode_id: str
    title: str
    media_type: str
    thumbnail: str | None = None
    url: str = ""
    # A duplicate saved from a list its page did not hold yet: the list was added to its `collections:`.
    collection_added: bool = False


# --- URL normalization & hashing ---


def _youtube_video_id(parsed) -> str | None:
    host = (parsed.hostname or "").lower()
    if host.endswith("youtu.be"):
        seg = parsed.path.strip("/").split("/")[0]
        return seg or None
    if "youtube.com" in host:
        if parsed.path == "/watch":
            vid = parse_qs(parsed.query).get("v", [None])[0]
            return vid
        # /shorts/<id>, /embed/<id>, /v/<id>
        m = re.match(r"^/(shorts|embed|v)/([^/?&]+)", parsed.path)
        if m:
            return m.group(2)
    return None


_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
#: What a browser writes as an escape in a path: a space, a control or non-ASCII character, and ``"<>`{}``.
_UNWRITABLE = re.compile(r'''[^\x21-\x7e]|["<>`{}]''')
#: A link that has, or may take, more than one spelling (an ASCII link with none of these has one).
_SPELLED = re.compile(r'''[%\s"<>`{}]''')


#: A run of escapes that may hold non-ASCII text.
_ESCAPED_TEXT = re.compile(r"(?:%[89A-F][0-9A-F])+")


def _composed(escaped: str) -> str:
    """An escaped path with its non-ASCII text composed (NFC), so an accent written as its own character and the letter
    that holds it are one link. The letter before a combining accent is ASCII and unescaped, so the whole text is read
    back, composed and escaped again; escapes that are no UTF-8 text stay as they are."""
    if not _ESCAPED_TEXT.search(escaped):
        return escaped

    def read(found) -> str:
        try:
            return bytes.fromhex(found[0].replace("%", "")).decode("utf-8")
        except UnicodeDecodeError:
            return found[0]

    text = unicodedata.normalize("NFC", _ESCAPED_TEXT.sub(read, escaped))
    return "".join(c if c.isascii() else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in text)


def _one_path(path: str) -> str:
    """One spelling of a path (RFC 3986 §6.2.2): an escape's hex in capitals, a needless escape read back, and what
    cannot be written raw escaped as UTF-8, so a page's ``/café`` and a stored ``/caf%c3%a9`` are one link."""
    def escape(found) -> str:
        char = chr(int(found[1], 16))
        return char if char in _UNRESERVED else "%" + found[1].upper()

    return _UNWRITABLE.sub(lambda c: "".join(f"%{b:02X}" for b in c[0].encode("utf-8", "surrogatepass")),
                           _ESCAPE.sub(escape, path))


def _spelled(url: str) -> bool:
    """Whether this link has, or may take, a second spelling."""
    return not url.isascii() or bool(_SPELLED.search(url))


def _one_host(host: str) -> str:
    """An international host in its ASCII (punycode) form, the one a browser stores."""
    if "%" in host:
        host = unquote(host).lower()
    if host.isascii():
        return host
    # Label by label with ``punycode``: the stdlib's ``idna`` codec is the 2003 table (it reads ``ß`` as ``ss``).
    return ".".join(label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii")
                    for label in unicodedata.normalize("NFC", host).split("."))


def normalize_url(url: str, *, as_written: bool = False, composed: bool = True) -> str:
    """Lowercase scheme+host, strip fragment + tracking params, collapse trailing slash, and give the host and path
    their one spelling (:func:`_one_host`, :func:`_one_path`; the query is decoded already), composed and decomposed
    Unicode being one (:func:`_composed`). This is a link's identity, decided here and nowhere else: what "already saved",
    "still on the list" and "remove it" all compare. ``as_written`` skips the spelling step (the identity before
    2026-12-08) and ``composed=False`` the last one (before 2026-12-21), only for matching a hash stored then
    (:func:`earlier_hashes`).

    YouTube links canonicalize to ``https://www.youtube.com/watch?v=<id>`` so
    ``youtu.be/<id>``, ``/shorts/<id>`` and ``&t=``/``&list=`` variants dedup
    against each other.
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parsed = urlparse(raw)
    except Exception:
        return raw.lower()

    host = (parsed.hostname or "").lower()

    vid = _youtube_video_id(parsed)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"

    # Strip tracking params, keep the rest sorted for stable hashing.
    kept = []
    for k, v in parse_qs(parsed.query, keep_blank_values=True).items():
        if k.lower() in _TRACKING_PARAMS:
            continue
        for value in v:
            kept.append((k, value))
    kept.sort()
    query = "&".join(f"{k}={v}" if v else k for k, v in kept)

    path = parsed.path.rstrip("/") or ""
    if not as_written:
        host, path = _one_host(host), _one_path(path)
        if composed:
            path, query = _composed(path), unicodedata.normalize("NFC", query)
    scheme = (parsed.scheme or "https").lower()
    out = f"{scheme}://{host}{path}"
    if query:
        out += f"?{query}"
    return out


def url_hash(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode()).hexdigest()[:12]


def legacy_url_hash(url: str) -> str:
    """:func:`url_hash` as it was for the link's own spelling, for a hash a file stored before there was one identity."""
    return hashlib.sha256(normalize_url(url, as_written=True).encode("utf-8", "surrogatepass")).hexdigest()[:12]


def earlier_hashes(url: str) -> set[str]:
    """The hashes this link's own spelling was filed under before today's identity, today's left out: for a set of hashes
    stored then (a browser's seen-set), which holds no link to read again."""
    before = hashlib.sha256(normalize_url(url, composed=False).encode("utf-8", "surrogatepass")).hexdigest()[:12]
    return {legacy_url_hash(url), before} - {url_hash(url)}


def _classify(url: str, from_bookmark_file: bool = False) -> str:
    """``youtube | instagram | linkedin | video | bookmark | url`` (R14 order).

    ``video`` is Track V's one new value, and only ever for a direct/local
    FILE. A Vimeo/TikTok/Loom URL keeps ``url``/``bookmark`` and carries
    ``media.provider`` instead: every ``media_type`` value lands in the page's
    tags (``write_media_entity``) and in the ``/sources`` wire shape, so each
    one costs. ``video`` earns its place because
    ``link_enrichment._excluded_media`` already accepts it
    (link_enrichment.py:194) — classifying a direct file as ``video`` stops the
    nightly enrichment backfill fetching a binary with **no edit to that
    module**.

    The file check asks ``video_urls`` — the same resolver ``enrich`` calls —
    rather than re-deriving the extension here, so the classification and the
    short-circuit that skips the network can never disagree about what a file
    is.
    """
    host = (urlparse(url if "://" in url else "https://" + url).hostname or "").lower()
    if "youtube.com" in host or host.endswith("youtu.be"):
        return "youtube"
    if "instagram.com" in host:
        return "instagram"
    if "linkedin.com" in host:
        return "linkedin"
    if video_urls.is_direct_file(url):
        return "video"
    if from_bookmark_file:
        return "bookmark"
    return "url"


def _site_of(url: str) -> str | None:
    host = (urlparse(url if "://" in url else "https://" + url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else (host or None)


def _fallback_title(url: str) -> str:
    parsed = urlparse(url if "://" in url else "https://" + url)
    # A ``/watch?v=<id>`` URL carries its identity in the query string, not
    # the path (``parsed.path`` is just ``"/watch"`` for every video) — fall
    # back to the video id so two different unenriched videos never collide
    # on the same fallback title (and, downstream, the same entity filename).
    vid = _youtube_video_id(parsed)
    if vid:
        return vid
    post = _walled_post_title(parsed)
    if post:
        return post
    return _segment_title(parsed, url)


def _segment_title(parsed, url: str) -> str:
    seg = parsed.path.strip("/").split("/")[-1] if parsed.path.strip("/") else ""
    seg = seg.replace("-", " ").replace("_", " ").strip()
    return seg or (parsed.hostname or url)


_X_POST_PATH = re.compile(r"^/(?P<user>[A-Za-z0-9_]{1,15})/status/\d+(?:/|$)")
_IG_POST_PATH = re.compile(r"^/(?:[A-Za-z0-9._]{1,30}/)?(?P<kind>p|reel|tv)/[A-Za-z0-9_-]+(?:/|$)")
_LI_UPDATE_PATH = re.compile(r"^/feed/update/urn:li:[A-Za-z]+:\d+(?:/|$)")


def _walled_post_title(parsed) -> str | None:
    """A post on a walled site, titled from its URL alone (the backend never fetches the page, R-RW4): a saved X post
    was titled by its numeric status id (2026-10-22). It reads "Post by @<user>" until an agent reads the post."""
    host = (parsed.hostname or "").lower()

    def on(*domains: str) -> bool:
        return any(host == d or host.endswith("." + d) for d in domains)

    path = parsed.path or ""
    if on("x.com", "twitter.com"):
        found = _X_POST_PATH.match(path)
        if found and found.group("user").lower() != "i":
            return f"Post by @{found.group('user')}"
        if re.match(r"^/i(?:/web)?/status/\d+(?:/|$)", path):
            return "Post on X"
        return None
    if on("instagram.com"):
        found = _IG_POST_PATH.match(path)
        if found:
            return "Instagram reel" if found.group("kind") == "reel" else "Instagram post"
        return None
    if on("linkedin.com") and _LI_UPDATE_PATH.match(path):
        return "LinkedIn post"
    return None


def is_placeholder_title(url: str, title) -> bool:
    """Is ``title`` only what the URL gave — today's fallback, or the bare last segment pages saved before the walled
    titles carry (an X status id)? A title the person, the reader or a provider gave is never one."""
    title = str(title or "")
    if not title:
        return True
    if title == _fallback_title(url):
        return True
    parsed = urlparse(url if "://" in url else "https://" + url)
    return _walled_post_title(parsed) is not None and title == _segment_title(parsed, url)


# --- Enrichment (async, graceful offline fallback) ---


async def enrich(url: str, client, from_bookmark_file: bool = False) -> MediaMeta:
    """Best-effort metadata. ANY network/parse failure -> URL-only fallback.

    Track V: the URL is resolved ONCE (``video_urls.resolve``) and the result
    drives both the provider stamped on every path and the branch taken. Order
    matters — the file short-circuit comes first, because a direct video file
    has no page to read at all.
    """
    ref = video_urls.resolve(url)
    media_type = _classify(url, from_bookmark_file=from_bookmark_file)
    site = _site_of(url)
    fallback = MediaMeta(
        title=_fallback_title(url), description="", site=site,
        media_type=media_type, provider=(ref.provider if ref else None),
    )

    try:
        if ref is not None and ref.kind == "file":
            # A direct/local video file has no page to read. Fetching it would
            # pull up to 1.5 MB of binary and hand it to BeautifulSoup (the
            # defect ``_enrich_opengraph``'s content-type guard also closes) —
            # so the client is never touched at all, not even to look.
            return fallback
        if media_type == "youtube":
            # R12: ``_enrich_youtube`` is untouched — its endpoint and field
            # mapping are already right and churning it would break every
            # existing fake. ``MediaMeta`` is a plain dataclass, so the
            # URL-derived provider is stamped here instead.
            meta = await _enrich_youtube(url, client, fallback)
            meta.provider = meta.provider or fallback.provider
            return meta
        if media_type == "instagram":
            # Login-walled — never attempt scraping; URL-only by design.
            return fallback
        from api.services.papers import never_scraped  # lazy: papers imports this module

        if never_scraped(url):
            # An arXiv/DOI link or any arxiv.org page (G133 rail, L final review
            # finding 4): the paper's details come from the arXiv and Crossref
            # APIs only, never from a page or PDF fetch.
            return fallback
        if media_type == "linkedin":
            # ToS-walled (G69: §8.2 bans fetching the post body) — never
            # attempt scraping; URL-only by design, same as Instagram above.
            # This is what makes ``parse_linkedin_saved``'s "thin by design"
            # claim actually true once an item is STAGED, not just previewed.
            return fallback
        if ref is not None and ref.provider in video_urls.OEMBED_PROVIDERS:
            # Vimeo / TikTok / Loom. This is what fixes the TikTok EXPORT path
            # too: ``parse_upload`` routes those items with
            # ``from_bookmark_file=False``, so every one of them used to fall
            # to ``_enrich_opengraph`` and land on TikTok's consent wall.
            return await _enrich_oembed(ref.provider, url, client, fallback)
        from api.services import reading_hosts

        if reading_hosts.is_walled(url):
            # R-RW4 (G166): one closed set of login-walled hosts — X, Facebook,
            # Reddit and `t.co` join LinkedIn and Instagram above, so the
            # backend never requests such a page (X was the gap: it fell
            # through to the OpenGraph fetch). A person's own agent may read
            # one, only when asked (`cicada_reading_queue`). TikTok keeps its
            # provider oEmbed branch above, which never loads the page.
            return fallback
        return await _enrich_opengraph(url, client, fallback)
    except Exception as e:
        logger.debug(f"Enrichment failed for {url}: {type(e).__name__}: {e}")
        return fallback


async def _enrich_youtube(url: str, client, fallback: MediaMeta) -> MediaMeta:
    oembed = f"https://www.youtube.com/oembed?url={url}&format=json"
    resp = await client.get(oembed, timeout=_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    return MediaMeta(
        title=data.get("title") or fallback.title,
        description="",
        site="youtube.com",
        channel=data.get("author_name") or None,
        thumbnail=data.get("thumbnail_url") or None,
        media_type="youtube",
    )


_OEMBED_ENDPOINTS = {
    "vimeo": "https://vimeo.com/api/oembed.json?url={url}",
    "tiktok": "https://www.tiktok.com/oembed?url={url}",
    "loom": "https://www.loom.com/v1/oembed?url={url}",
}


async def _enrich_oembed(provider: str, url: str, client, fallback: MediaMeta) -> MediaMeta:
    """One keyless-oEmbed reader for Vimeo / TikTok / Loom (R-V7).

    Modelled on ``_enrich_youtube`` and bound by the same ToS rail (R-V4): it
    reads the response's FIELDS — ``title``, ``author_name``,
    ``thumbnail_url``, ``duration``, ``description`` (G140: Vimeo and Loom
    return one, and it used to be discarded) — and **never its ``html``
    blob**. Chapters are parsed from that description text
    (``video_chapters.parse``), never inferred. The
    player URL is derived from the id ourselves (``video_urls.resolve``), which
    is exactly what the shipped YouTube path already does; parsing or injecting
    a provider's returned markup would be the first time this app executed
    third-party HTML it did not assemble.

    No cookies, no ``Authorization``, 4 s, and an explicit 512 KB refusal — the
    rail's own numbers rather than ``_TIMEOUT``'s looser 5 s. Any failure
    (including a 401/403/407/451, which is **never retried with different
    headers**) raises into ``enrich``'s single ``except`` and degrades to the
    URL-only fallback, which still carries the URL-derived ``provider``.
    """
    from urllib.parse import quote

    endpoint = _OEMBED_ENDPOINTS[provider].format(url=quote(url, safe=""))
    resp = await client.get(endpoint, timeout=_OEMBED_TIMEOUT)
    resp.raise_for_status()
    raw = (resp.text or "")[: _OEMBED_MAX_BYTES + 1]
    if len(raw) > _OEMBED_MAX_BYTES:
        raise ValueError(f"{provider} oembed body over the 512 KB cap")
    data = json.loads(raw)

    duration = data.get("duration")
    # R17: a duration is shown only when a provider GAVE one. A string, a zero
    # or a negative is not a duration — it is a missing one. (``bool`` is an
    # ``int`` subclass, and ``True > 0``; no provider sends one, and if one
    # did, "1 second" is the harmless reading.)
    is_int = isinstance(duration, int) and not isinstance(duration, bool)
    duration_s = duration if is_int and duration > 0 else None
    # G140 Q-R12 (R5 §5.6) — kept, cut at DESCRIPTION_LIMIT: the episode and
    # the page already render `## Description`, so keeping the field is enough.
    description = str(data.get("description") or "").strip()[:DESCRIPTION_LIMIT]

    return MediaMeta(
        title=data.get("title") or fallback.title,
        description=description,
        chapters=video_chapters.parse(description) or None,
        site=fallback.site,
        channel=data.get("author_name") or None,
        thumbnail=data.get("thumbnail_url") or None,
        media_type=fallback.media_type,
        provider=provider,
        duration_s=duration_s,
    )


_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 5


async def _enrich_opengraph(url: str, client, fallback: MediaMeta) -> MediaMeta:
    # G135 R-R10: every hop is checked BEFORE it is requested, so redirects are
    # walked here rather than delegated to the client — the client is injected
    # (tests, `ingest_batch`, the save routes), so an httpx hook cannot be
    # relied on. A fake without `status_code` reads as 200 and never loops.
    current = url
    for _hop in range(_MAX_REDIRECTS + 1):
        if not await net_guard.is_fetchable_url_async(current):
            logger.debug("opengraph fetch refused a non-public address")
            return fallback
        resp = await client.get(
            current,
            timeout=_TIMEOUT,
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT},
        )
        location = (getattr(resp, "headers", {}) or {}).get("location")
        if getattr(resp, "status_code", 200) in _REDIRECT_STATUSES and location:
            current = urljoin(current, location)
            continue
        break
    else:
        return fallback
    from api.services import link_enrichment, page_text  # lazy: it imports this module's neighbours

    if getattr(resp, "status_code", 200) in (401, 403, 407, 451) or "challenge" in str(
            (getattr(resp, "headers", {}) or {}).get("cf-mitigated") or "").lower() or (
            current != url and link_enrichment._redirected_to_wall(url, current)):
        # A wall, recorded rather than swallowed: the one request already made is
        # all that is read (no header change, no retry — the ToS rail).
        return replace(fallback, fetch_status="blocked")
    resp.raise_for_status()

    # R13 / R-V7: mirror ``link_enrichment.default_fetch``'s guard
    # (link_enrichment.py:588-590) — the two fetch paths disagreed, and this
    # one would pull up to 1.5 MB of a binary body and hand it to
    # BeautifulSoup. A response with NO content-type proceeds, exactly as
    # before: a guard that fired on the header's ABSENCE would turn working
    # fetches into fallbacks, a silent regression across every server that
    # omits it.
    ctype = (getattr(resp, "headers", {}) or {}).get("content-type", "").lower()
    if ctype and "html" not in ctype and "text" not in ctype:
        return fallback

    html = resp.text[:_MAX_READ]

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    if link_enrichment.classify_page(link_enrichment._html_title(html), "") == "interstitial":
        return replace(fallback, fetch_status="interstitial")
    if await asyncio.to_thread(page_text.refused, html):
        return replace(fallback, fetch_status="blocked")   # a bot check answered 200: Sleep's reader never asks again

    def meta(*selectors: tuple[str, str]) -> str | None:
        for attr, value in selectors:
            tag = soup.find("meta", attrs={attr: value})
            if tag and tag.get("content"):
                return tag["content"].strip()
        return None

    title = meta(("property", "og:title"), ("name", "twitter:title"))
    if not title and soup.title and soup.title.string:
        title = soup.title.string.strip()
    description = meta(
        ("property", "og:description"), ("name", "description"),
        ("name", "twitter:description"),
    )
    site_name = meta(("property", "og:site_name"))
    thumbnail = meta(("property", "og:image"), ("name", "twitter:image"))

    return MediaMeta(
        title=title or fallback.title,
        description=description or "",
        site=fallback.site or (site_name.lower() if site_name else None),
        channel=None,
        thumbnail=thumbnail,
        media_type=fallback.media_type,
        # URL-derived, so it must survive the SUCCESS path too — a Twitch page
        # or a shortlink carrying ``media.provider`` only when the fetch FAILED
        # would make the key mean "the fetch broke". ``duration_s`` is
        # deliberately not set here: an OG page never states one (R17).
        provider=fallback.provider,
        # What the page says of itself is kept; the stamp says nothing more is behind it for a reader not signed in.
        fetch_status="login_wall" if await asyncio.to_thread(page_text.sign_in, html) else None,
    )


# --- Parsers ---


def parse_netscape_bookmarks(html: str) -> list[RawItem]:
    """Netscape Bookmark File Format (Safari/Chrome/Firefox export)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    items: list[RawItem] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith("javascript:") or href.startswith("place:"):
            continue
        tags = [t.strip() for t in (a.get("tags", "") or "").split(",") if t.strip()]
        # Nearest enclosing folder <H3> name -> ``folder``, provenance only.
        # Netscape's loose/unclosed-tag HTML doesn't expose a clean DL/DT
        # nesting to reconstruct a full folder *path* (that would mean
        # rewriting this parser around real DOM ancestry); we carry the single
        # nearest-enclosing folder name only. It is never a tag: a folder, a
        # playlist or a board is where a save came from, not a topic, and a
        # tag shared by enough pages becomes a hub (owner 2026-10-19).
        folder_tag = a.find_previous("h3")
        folder_name = folder_tag.get_text(strip=True) if folder_tag else None
        items.append(RawItem(
            url=href,
            title=(a.get_text(strip=True) or None),
            tags=tags,
            added=saved_at.from_netscape_epoch(a.get("add_date")),
            folder=folder_name or None,
        ))
    return items


#: Round 4 (R-SR13): the most of Safari's cached Reading List excerpt kept as a
#: stand-in description — enough to say what the page is, never the page itself.
SAFARI_PREVIEW_CAP = 500


def parse_safari_bookmarks(data: bytes) -> list[RawItem]:
    """Safari bookmarks in either shape Safari can hand you.

    (a) ``~/Library/Safari/Bookmarks.plist`` — a binary or XML property list.
        Walked via stdlib ``plistlib.loads`` (auto-detects binary vs XML);
        nested ``Children`` folders (``WebBookmarkTypeList``/``...Proxy``) are
        recursed, and each ``WebBookmarkTypeLeaf`` yields a ``RawItem`` from
        ``URLString`` + ``URIDictionary["title"]``. Folders themselves are
        skipped (never emitted as items); leaves with a non-http(s) URL
        (``javascript:``, ``mailto:``, etc.) are skipped too. Each folder's
        ``Title`` is threaded down as a ``/``-joined path (e.g. ``"Favorites/
        AI/Papers"``) and stamped on every leaf beneath it as ``folder``; the
        root list's own ``Title`` is normally ``""`` and contributes nothing.
    (b) A Safari-exported bookmarks HTML file — Safari exports the same
        Netscape Bookmark File Format Chrome/Firefox do, so on plist-parse
        failure we decode the bytes as text and delegate straight to
        ``parse_netscape_bookmarks``.

    Malformed input of either shape degrades to ``[]`` — never raises.
    """
    import plistlib

    try:
        root = plistlib.loads(data)
    except Exception:
        try:
            text = data.decode("utf-8", errors="replace")
        except Exception:
            return []
        return parse_netscape_bookmarks(text)

    items: list[RawItem] = []

    def walk(node, path: tuple[str, ...]) -> None:
        if not isinstance(node, dict):
            return
        if node.get("WebBookmarkType") == "WebBookmarkTypeLeaf":
            url = node.get("URLString")
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                uri_dict = node.get("URIDictionary")
                title = uri_dict.get("title") if isinstance(uri_dict, dict) else None
                folder = "/".join(path) if path else None
                # Round 4 (R-SR13): a Reading List leaf carries Safari's own
                # `ReadingList` dict — when it was added, and the excerpt Safari
                # cached — which this walk used to drop. `ReadingListNonSync` is
                # offline-cache bookkeeping and stays unread.
                reading = node.get("ReadingList")
                added = added_at = preview = None
                if isinstance(reading, dict):
                    added = saved_at.from_plist_date(reading.get("DateAdded"))
                    added_at = saved_at.instant_from_plist_date(reading.get("DateAdded"))
                    text = reading.get("PreviewText")
                    if isinstance(text, str) and text.strip():
                        cleaned, _ = episode_scrub.scrub(" ".join(text.split()))
                        preview = cleaned[:SAFARI_PREVIEW_CAP] or None
                items.append(RawItem(url=url, title=title or None, folder=folder, added=added, added_at=added_at,
                                     preview=preview))
            return
        title = node.get("Title")
        new_path = path + (title,) if title else path
        for child in node.get("Children", []) or []:
            walk(child, new_path)

    walk(root, ())
    return items


def parse_chrome_bookmarks_json(data: dict) -> list[RawItem]:
    """Chrome ``Bookmarks`` JSON — recurse the roots tree, type=='url'.

    Each root (``bookmark_bar``, ``other``, ``synced``) and every nested
    ``type == "folder"`` node carries a display ``name`` (e.g. "Bookmarks
    bar", "Reading"); that name is threaded down the recursion as a
    ``/``-joined path (e.g. ``"Bookmarks bar/Reading"``) and stamped on every
    ``type == "url"`` leaf beneath it as ``folder``. Folders themselves are
    still never emitted as items — only their name flows onto descendant
    leaves.
    """
    items: list[RawItem] = []

    def walk(node, path: tuple[str, ...]) -> None:
        if not isinstance(node, dict):
            return
        if node.get("type") == "url" and node.get("url"):
            items.append(RawItem(
                url=node["url"],
                title=node.get("name") or None,
                added=saved_at.from_webkit_micros(node.get("date_added")),
                added_at=saved_at.instant_from_webkit_micros(node.get("date_added")),
                folder="/".join(path) if path else None,
            ))
            return
        name = node.get("name")
        new_path = path + (name,) if name else path
        for child in node.get("children", []) or []:
            walk(child, new_path)

    roots = data.get("roots", {})
    if isinstance(roots, dict):
        for root in roots.values():
            walk(root, ())
    return items


#: Takeout's watch-history rows that are not a watch the person chose: an ad YouTube played.
_TAKEOUT_AD_DETAILS = ("From Google Ads",)
#: What every watch-history row from Takeout is filed under, in a preview and in the history episodes.
WATCH_HISTORY_FOLDER = "Watch history"


def _takeout_history_item(url: str, title: str | None, channel: str | None, when: str | None) -> RawItem:
    """One Takeout watch as a history row (G71, 2026-10-16): ``origin`` ``youtube-history`` marks it as experience,
    never a save — ``watch_history.split`` takes it out of the save path at every door — and ``added_at`` keeps
    the instant, so the watch lands on the day it was watched."""
    return RawItem(
        url=url,
        title=title or None,
        channel=channel or None,
        added=saved_at.from_iso8601(when),
        added_at=saved_at.validate_instant(when),
        folder=WATCH_HISTORY_FOLDER,
        origin="youtube-history",
    )


def parse_youtube_takeout(content: bytes, filename: str) -> list[RawItem]:
    """Google Takeout's YouTube watch history — ``watch-history.json`` (or the legacy CSV).

    Every row is a history row (``origin: youtube-history``), never a save: the caller asked for history, and
    ``watch_history`` turns it into one episode per day. An ad YouTube played (``details: From Google Ads``), a
    removed video (no ``titleUrl``) and a row that is not a video page (a post, a survey) are left out."""
    items: list[RawItem] = []
    if filename.endswith(".csv"):
        import csv
        import io

        text = content.decode("utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            vid = (row.get("Video ID") or row.get("Video Id") or "").strip()
            if vid:
                items.append(RawItem(
                    url=f"https://www.youtube.com/watch?v={vid}",
                    folder=WATCH_HISTORY_FOLDER,
                    origin="youtube-history",
                ))
        return items

    data = json.loads(content)
    if not isinstance(data, list):
        return items
    for entry in data:
        if not isinstance(entry, dict):
            continue
        url = entry.get("titleUrl") or entry.get("url")
        if not url or not isinstance(url, str) or _youtube_video_id(urlparse(url)) is None:
            continue
        details = entry.get("details") or []
        if isinstance(details, list) and any(isinstance(d, dict) and str(d.get("name") or "") in _TAKEOUT_AD_DETAILS
                                             for d in details):
            continue
        channel = None
        subs = entry.get("subtitles") or []
        if isinstance(subs, list) and subs and isinstance(subs[0], dict):
            channel = subs[0].get("name")
        items.append(_takeout_history_item(url, entry.get("title"), channel, entry.get("time")))
    return items


#: Takeout's HTML activity date: ``Jan 5, 2024, 9:14:03 PM CET`` (English layout; a narrow no-break space may sit
#: before AM/PM). The zone abbreviation is ambiguous, so the time is read in this machine's own zone — the one
#: Takeout wrote it in for the same person.
_TAKEOUT_HTML_DATE = re.compile(
    r"([A-Z][a-z]{2}) (\d{1,2}), (\d{4}), (\d{1,2}):(\d{2}):(\d{2})\s?([AP]M)", re.ASCII)
_MONTHS = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                                         "Nov", "Dec"), start=1)}


def _takeout_html_instant(text: str) -> str | None:
    m = _TAKEOUT_HTML_DATE.search(text.replace("\u202f", " ").replace("\xa0", " "))
    if not m or m.group(1) not in _MONTHS:
        return None
    hour = int(m.group(4)) % 12 + (12 if m.group(7) == "PM" else 0)
    try:
        local = datetime(int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2)), hour, int(m.group(5)),
                         int(m.group(6))).astimezone()
    except ValueError:
        return None
    return local.isoformat()


_NETSCAPE_DOCTYPE = re.compile(rb"<!DOCTYPE\s+NETSCAPE-Bookmark-file", re.IGNORECASE)
_ACTIVITY_CELL = re.compile(rb"class=\"[^\"]*\b(outer-cell|content-cell)\b")


def is_takeout_activity_html(content: bytes) -> bool:
    """Whether HTML bytes are a Google Takeout My Activity page (its ``outer-cell``/``content-cell`` markup), whatever
    the file is called. A bookmark export always opens with the Netscape doctype and never carries that markup, so it
    stays a bookmark file."""
    head = content[:4096]
    if _NETSCAPE_DOCTYPE.search(head):
        return False
    return len({m.group(1) for m in _ACTIVITY_CELL.finditer(content[:262_144])}) == 2


def parse_youtube_history_html(content: bytes) -> list[RawItem]:
    """Takeout's DEFAULT watch-history format, ``watch-history.html`` (G71, 2026-10-16).

    Takeout writes My Activity as HTML unless the person picks JSON, and before this reader a dropped
    ``watch-history.html`` went to the Netscape bookmark parser — every watched video AND every channel link became a
    saved bookmark. Here each activity cell is read for its first link (the video), its second (the channel) and its
    date; a cell whose first link is not a video page (a post, a survey) or that names an ad is left out. Rows are
    history rows, like the JSON reader's. Unparseable bytes yield ``[]``."""
    from html.parser import HTMLParser

    class _Cells(HTMLParser):
        """Activity entries: each ``outer-cell`` holds a body cell (the links and the date) and a caption cell (the
        products and, for an ad, "From Google Ads"). A page with no outer cells is read cell by cell."""

        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.entries: list[dict] = []
            self._stack: list[str] = []      # each open div's role: "outer", "content" or ""
            self._entry: dict | None = None  # the open outer cell
            self._cell: dict | None = None   # the open content cell
            self._link: dict | None = None

        def handle_starttag(self, tag, attrs):
            if tag == "div":
                cls = dict(attrs).get("class") or ""
                role = "outer" if "outer-cell" in cls else "content" if "content-cell" in cls else ""
                if role == "outer" and self._entry is None:
                    self._entry = {"cells": [], "text": []}
                elif role == "content" and self._cell is None:
                    self._cell = {"links": [], "text": []}
                else:
                    role = ""
                self._stack.append(role)
            elif tag == "a" and self._cell is not None:
                self._link = {"href": dict(attrs).get("href") or "", "text": []}

        def handle_endtag(self, tag):
            if tag == "a" and self._cell is not None and self._link is not None:
                self._cell["links"].append((self._link["href"], "".join(self._link["text"]).strip()))
                self._link = None
            elif tag == "div" and self._stack:
                role = self._stack.pop()
                if role == "content" and self._cell is not None:
                    if self._entry is not None:
                        self._entry["cells"].append(self._cell)
                    else:
                        self.entries.append({"cells": [self._cell], "text": list(self._cell["text"])})
                    self._cell = None
                elif role == "outer" and self._entry is not None:
                    self.entries.append(self._entry)
                    self._entry = None

        def handle_data(self, data):
            if self._entry is not None:
                self._entry["text"].append(data)
            if self._cell is None:
                return
            if self._link is not None:
                self._link["text"].append(data)
            else:
                self._cell["text"].append(data)

    parser = _Cells()
    try:
        parser.feed(content.decode("utf-8", errors="replace"))
        parser.close()
    except Exception:  # noqa: BLE001 — a broken page is no history, never a crash
        return []
    items: list[RawItem] = []
    for entry in parser.entries:
        if any(ad in " ".join(entry["text"]) for ad in _TAKEOUT_AD_DETAILS):
            continue
        body = next((c for c in entry["cells"] if c["links"]), None)
        if body is None:
            continue
        url, title = body["links"][0]
        if _youtube_video_id(urlparse(url)) is None:
            continue
        channel = body["links"][1][1] if len(body["links"]) > 1 else None
        instant = _takeout_html_instant(" ".join(body["text"]))
        items.append(_takeout_history_item(url, title, channel, instant))
    return items


def parse_instagram_saved(data: dict) -> list[RawItem]:
    """Meta "Download your information" — Instagram's saved, collected and liked posts.

    Three files share this parser (``your_instagram_activity/saved/`` and ``/likes/``):

    * ``saved_posts.json`` — ``saved_saved_media``: one record per save,
      ``{"title": "<account>", "string_map_data": {"Saved on": {"href", "timestamp"}}}``.
      Ungrouped saves get folder ``"Saved"``.
    * ``saved_collections.json`` — ``saved_saved_collections``: a flat list in
      which a header record (``"title": "Collection"``, ``Name.value`` with no
      link) opens a collection and the records after it, each
      ``{"Name": {"value": "<account>", "href"}, "Added Time": {"timestamp"}}``,
      belong to it. The collection name becomes ``RawItem.folder`` — the
      person's own grouping (G71).
    * ``liked_posts.json`` — ``likes_media_likes``:
      ``{"title": "<account>", "string_list_data": [{"href", "timestamp"}]}``,
      folder ``"Liked posts"`` (TikTok's likes set the precedent: same origin,
      the folder says it was a like).

    Also tolerated: the older ``{collection_name: [record, ...]}`` dict and a
    record that wraps a collection (``name`` + ``sources``/``media``), and the
    newer ``label_values`` layout (a ``URL`` entry and a record ``timestamp``).
    The save date is the Unix ``timestamp`` beside the link, normalized by
    ``saved_at``; absent when the export has none (never guessed).

    Parses defensively — any unknown/missing key is tolerated, malformed
    input degrades to ``[]`` rather than raising.
    """
    items: list[RawItem] = []
    if not isinstance(data, dict):
        return items

    payloads: list[tuple[object, str | None]] = []
    likes = data.get("likes_media_likes")
    if likes:
        payloads.append((likes, "Liked posts"))
    media = data.get("saved_saved_media")
    if media is None:
        # Tolerate any other "saved_*" top-level key carrying the payload.
        for key, value in data.items():
            if isinstance(key, str) and key.startswith("saved_") and value:
                media = value
                break
    if media is not None:
        payloads.append((media, None))
    if not payloads:
        return items

    def add(record, folder: str | None) -> None:
        href, stamp = _instagram_link(record)
        if not href:
            return
        title = record.get("title")
        if not isinstance(title, str) or not title.strip() or title == "Collection":
            title = _instagram_name(record, with_link=True)
        items.append(RawItem(
            url=href,
            title=title or None,
            added=saved_at.from_unix_seconds(stamp),
            folder=folder or "Saved",
            origin="instagram-saved",
        ))

    for payload, default_folder in payloads:
        if isinstance(payload, list):
            current: str | None = default_folder
            for record in payload:
                if not isinstance(record, dict):
                    continue
                # A collections wrapper nests a "name" + "sources"/"media" list
                # instead of a leaf record's "string_map_data".
                if "string_map_data" not in record and ("sources" in record or "media" in record):
                    coll_name = record.get("name") if isinstance(record.get("name"), str) else None
                    sub_records = record.get("sources") or record.get("media") or []
                    if isinstance(sub_records, list):
                        for sub in sub_records:
                            if isinstance(sub, dict):
                                add(sub, coll_name)
                        continue
                href, _ = _instagram_link(record)
                if href is None:
                    # saved_collections.json: a header opens the collection the
                    # records after it belong to.
                    name = _instagram_name(record, with_link=False)
                    if name:
                        current = name
                    continue
                add(record, current)
        elif isinstance(payload, dict):
            # {collection_name: [record, ...]}
            for coll_name, records in payload.items():
                if isinstance(records, list):
                    for record in records:
                        if isinstance(record, dict):
                            add(record, coll_name if isinstance(coll_name, str) else default_folder)

    return items


def _instagram_link(record: dict) -> tuple[str | None, object]:
    """``(href, timestamp)`` of one Instagram record, across the export's layouts."""
    stamp = record.get("timestamp")
    smd = record.get("string_map_data")
    if isinstance(smd, dict):
        saved_on = smd.get("Saved on")
        if isinstance(saved_on, dict) and isinstance(saved_on.get("href"), str):
            return saved_on["href"], saved_on.get("timestamp", stamp)
        for value in smd.values():
            if isinstance(value, dict) and isinstance(value.get("href"), str) and value["href"]:
                when = value.get("timestamp")
                if not when:
                    for other in smd.values():
                        if isinstance(other, dict) and other.get("timestamp") and not other.get("href"):
                            when = other["timestamp"]
                            break
                return value["href"], when or stamp
    sld = record.get("string_list_data")
    if isinstance(sld, list):
        for value in sld:
            if isinstance(value, dict) and isinstance(value.get("href"), str) and value["href"]:
                return value["href"], value.get("timestamp", stamp)
    lv = record.get("label_values")
    if isinstance(lv, list):
        for value in lv:
            if not isinstance(value, dict):
                continue
            href = value.get("href")
            if not (isinstance(href, str) and href) and str(value.get("label") or "").lower() in ("url", "link"):
                href = value.get("value")
            if isinstance(href, str) and href.startswith(("http://", "https://")):
                return href, value.get("timestamp_value", stamp)
    for key in ("href", "url", "uri"):
        href = record.get(key)
        if isinstance(href, str) and href:
            return href, stamp
    return None, stamp


def _instagram_name(record: dict, *, with_link: bool) -> str | None:
    """The ``Name`` a collections record carries: the collection's name on a header
    (no link), the account's on a saved post (with one)."""
    smd = record.get("string_map_data")
    name = smd.get("Name") if isinstance(smd, dict) else None
    if isinstance(name, dict) and bool(name.get("href")) == with_link:
        value = name.get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    lv = record.get("label_values")
    if not with_link and isinstance(lv, list):
        for value in lv:
            if isinstance(value, dict) and str(value.get("label") or "").lower() == "name":
                text = value.get("value")
                if isinstance(text, str) and text.strip():
                    return text.strip()
    return None


def _is_instagram_saved_json(data) -> bool:
    """Sniff rule: a ``.json`` whose top-level dict has a ``saved_*`` key, or the
    liked-posts list."""
    return isinstance(data, dict) and any(
        isinstance(k, str) and (k.startswith("saved_") or k == "likes_media_likes") for k in data.keys()
    )


# TikTok's "Download your data" JSON, one row per section:
# (activity-section key, the list key inside it, the folder name, is_history).
_TIKTOK_SECTIONS = (
    ("Favorite Videos", "FavoriteVideoList", "Favorites", False),
    # TikTok's own data-types page spells it both ways; an export generation that writes "Favourite" is the same list.
    ("Favourite Videos", "FavoriteVideoList", "Favorites", False),
    ("Like List", "ItemFavoriteList", "Likes", False),
    ("Video Browsing History", "VideoList", "Browsing History", True),
    # The current export (checked 2026-10-26): ``Your Activity`` → ``Watch History`` → ``VideoList``.
    ("Watch History", "VideoList", "Browsing History", True),
)


def _tiktok_activity(data) -> dict | None:
    """Every known section, wherever this export generation keeps it: under ``Activity`` (old), or spread over
    top-level wrappers — today's ``user_data_tiktok.json`` keeps Favorite Videos and Like List under ``Likes and
    Favorites`` and Watch History under ``Your Activity`` (2026-10-26; the old reader returned ``Your Activity``
    alone and so never saw the favourites or likes, and refused the file). A section found at the top level counts
    too; the first place a section name is found wins."""
    if not isinstance(data, dict):
        return None
    found: dict = {}
    wrappers = [data.get("Activity"), data.get("Your Activity")] + list(data.values()) + [data]
    for wrapper in wrappers:
        if isinstance(wrapper, dict):
            for name, _list_key, _folder, _hist in _TIKTOK_SECTIONS:
                if name in wrapper and name not in found and isinstance(wrapper[name], dict):
                    found[name] = wrapper[name]
    return found or None


def _is_tiktok_export_json(data) -> bool:
    """Sniff rule: an activity wrapper holding at least one known section."""
    activity = _tiktok_activity(data)
    return isinstance(activity, dict) and any(
        name in activity for name, _list_key, _folder, _hist in _TIKTOK_SECTIONS
    )


def parse_tiktok_export(data, *, include_history: bool = False) -> list[RawItem]:
    """TikTok "Download your data" ``user_data.json`` (G71 §3).

    Favourites and Likes are intentional saves and are always parsed.
    Browsing History is ambient exhaust (G69: high noise) and is parsed only
    when the caller opts in; even then it keeps a distinct ``tiktok-history``
    origin so ``/origins`` — and anyone reading the graph later — can tell a
    save from a scroll.

    Entry shape is ``{"Date": "...", "Link": "https://..."}``; older exports
    lowercase ``link``. Malformed input degrades to ``[]`` rather than raising.
    """
    activity = _tiktok_activity(data)
    if not isinstance(activity, dict):
        return []

    items: list[RawItem] = []
    seen: set[tuple] = set()
    for section_name, list_key, folder, is_history in _TIKTOK_SECTIONS:
        if is_history and not include_history:
            continue
        section = activity.get(section_name)
        if not isinstance(section, dict):
            continue
        rows = section.get(list_key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = row.get("Link") or row.get("link") or row.get("URL") or row.get("url")
            if not isinstance(url, str) or not url.strip():
                continue
            date = row.get("Date") or row.get("date")
            # One list under two spellings (Favorite/Favourite, the two history names) is one row per entry.
            key = (folder, url.strip(), str(date or ""))
            if key in seen:
                continue
            seen.add(key)
            items.append(RawItem(
                url=url.strip(),
                added=saved_at.from_tiktok(date),
                folder=folder,
                origin="tiktok-history" if is_history else "tiktok-saved",
            ))
    return items


def _playlist_name_from_filename(filename: str) -> str:
    """``"Watch later-videos.csv"`` -> ``"Watch later"``; ``"<Name>-videos.csv"`` -> ``"<Name>"``."""
    stem = Path(filename).stem  # strips ".csv"
    if stem.lower().endswith("-videos"):
        stem = stem[: -len("-videos")]
    stem = stem.strip()
    return stem or "Playlist"


def _sniff_youtube_video_id_column(fieldnames: list[str] | None) -> str | None:
    for name in fieldnames or []:
        if name and name.strip() in ("Video ID", "Video Id"):
            return name
    return None


_YOUTUBE_ADDED_COLUMNS = ("Playlist Video Creation Timestamp", "Playlist video creation timestamp",
                          "Time Added", "Time added")


def _youtube_added(raw: str | None) -> str | None:
    """A playlist row's added time — ISO-8601 in current Takeout, ``YYYY-MM-DD
    HH:MM:SS UTC`` in the older layout."""
    text = (raw or "").strip()
    if text.endswith(" UTC"):
        text = text[:-4]
    return saved_at.from_iso8601(text) or saved_at.from_freeform(text)


def parse_youtube_playlist_csv(content: bytes, filename: str) -> list[RawItem]:
    """A single Google Takeout per-playlist video CSV.

    Takeout ships one CSV per playlist under ``Playlists/``, with the playlist
    name baked into the filename (e.g. ``"Watch later-videos.csv"``,
    ``"<Name>-videos.csv"``). Current Takeout writes two columns, ``Video ID``
    and ``Playlist Video Creation Timestamp`` (ISO-8601); an older layout opens
    with a playlist metadata block and a blank line before a ``Video Id,Time
    Added`` table, so the video table is found by its header line wherever it
    starts. The added time becomes the save date. There is no title column —
    titles are filled in later by the youtube oEmbed enrichment path.

    An unrecognized CSV (no video-id column) yields ``[]`` — never raises.
    """
    import csv
    import io

    try:
        text = content.decode("utf-8-sig", errors="replace")
    except Exception:
        return []

    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines[:50]):
        first = line.split(",", 1)[0].strip().strip('"')
        if first in ("Video ID", "Video Id"):
            start = i
            break
    if start is None:
        return []
    try:
        reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
        vid_col = _sniff_youtube_video_id_column(reader.fieldnames)
    except Exception:
        return []
    if vid_col is None:
        return []
    added_col = next((c for c in reader.fieldnames or [] if c and c.strip() in _YOUTUBE_ADDED_COLUMNS), None)

    playlist_name = _playlist_name_from_filename(filename)
    items: list[RawItem] = []
    for row in reader:
        vid = (row.get(vid_col) or "").strip()
        if not vid:
            continue
        items.append(RawItem(
            url=f"https://www.youtube.com/watch?v={vid}",
            title=None,
            added=_youtube_added(row.get(added_col)) if added_col else None,
            folder=playlist_name,
            origin="youtube-playlist",
        ))
    return items


# --- Shared CSV header sniffing (LinkedIn + Reddit exports) ------------------


def _norm_header(name: str | None) -> str:
    """Lowercased, BOM- and whitespace-stripped column name for comparison."""
    return (name or "").strip().lstrip("﻿").lower()


def _pick_column(fieldnames: list[str] | None, candidates: tuple[str, ...]) -> str | None:
    """The first real column name whose normalized form is in ``candidates``."""
    for name in fieldnames or []:
        if _norm_header(name) in candidates:
            return name
    return None


# LinkedIn has renamed this column across export generations, so match a set
# rather than one string. The SPECIFIC names are safe to match anywhere; the
# GENERIC ones (``url``, ``link``) are only trusted when the filename already
# says LinkedIn, or every plain URL CSV in the world would be claimed here.
_LINKEDIN_SPECIFIC_URL_FIELDS = ("saveditem", "saved item", "saveditemurl", "saved item url")
_LINKEDIN_GENERIC_URL_FIELDS = ("url", "link", "itemurl", "item url")
_LINKEDIN_DATE_FIELDS = (
    "savedat", "saved at", "saveddate", "saved date", "createdtime", "created time", "date",
)


def _is_linkedin_saved_filename(filename: str) -> bool:
    stem = Path(filename or "").stem.lower().replace("_", " ").replace("-", " ")
    return "saved item" in stem


def parse_linkedin_saved(content: bytes, filename: str) -> list[RawItem]:
    """LinkedIn "Get a copy of your data" — the Saved Items file.

    Thin by design (G69): the export carries a URL and a saved date and nothing
    else — no post text, no author. LinkedIn §8.2 bans fetching the post body,
    so these stay thin nodes whose only edges come from the folder tag, and the
    UI says so. Never invents a title.

    An unrecognized CSV yields ``[]`` — never raises.
    """
    import csv
    import io

    try:
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        fieldnames = reader.fieldnames
    except Exception:
        return []

    url_col = _pick_column(fieldnames, _LINKEDIN_SPECIFIC_URL_FIELDS)
    if url_col is None and _is_linkedin_saved_filename(filename):
        url_col = _pick_column(fieldnames, _LINKEDIN_GENERIC_URL_FIELDS)
    if url_col is None:
        return []
    date_col = _pick_column(fieldnames, _LINKEDIN_DATE_FIELDS)

    items: list[RawItem] = []
    for row in reader:
        url = (row.get(url_col) or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        added = None
        if date_col:
            added = saved_at.from_freeform(row.get(date_col))
        items.append(RawItem(
            url=url,
            added=added,
            folder="Saved Items",
            origin="linkedin-saved",
        ))
    return items


_REDDIT_PERMALINK_FIELDS = ("permalink",)
_REDDIT_FALLBACK_URL_FIELDS = ("permalink url", "url", "link")
REDDIT_BASE_URL = "https://www.reddit.com"


def _is_reddit_saved_filename(filename: str) -> bool:
    stem = Path(filename or "").stem.lower().replace("-", "_")
    return stem.startswith("saved_posts") or stem.startswith("saved_comments")


def parse_reddit_saved_csv(content: bytes, filename: str) -> list[RawItem]:
    """Reddit GDPR export ``saved_posts.csv`` / ``saved_comments.csv`` (G71 §2).

    Rows are ``id,permalink`` and nothing else. The export exists to backfill
    past the API's ~1,000-item listing cap (G69) — it is not the primary route.
    No Reddit-specific hydration call is needed: ``ingest_one`` already runs
    every URL through the OpenGraph enrichment path and reddit.com serves OG
    tags, so an online install gets a real title and an offline one degrades to
    the permalink slug, exactly like every other save.

    Permalinks may be relative (``/r/x/comments/...``); they are absolutized
    against ``https://www.reddit.com`` so ``normalize_url``/``url_hash`` dedup
    them against the same items pulled by the API connector.

    An unrecognized CSV yields ``[]`` — never raises.
    """
    import csv
    import io

    try:
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        fieldnames = reader.fieldnames
    except Exception:
        return []

    url_col = _pick_column(fieldnames, _REDDIT_PERMALINK_FIELDS)
    if url_col is None and _is_reddit_saved_filename(filename):
        url_col = _pick_column(fieldnames, _REDDIT_FALLBACK_URL_FIELDS)
    if url_col is None:
        return []

    stem = Path(filename or "").stem.lower()
    folder = "Saved comments" if "comment" in stem else "Saved posts"

    items: list[RawItem] = []
    for row in reader:
        raw = (row.get(url_col) or "").strip()
        if not raw:
            continue
        if raw.startswith("/"):
            raw = REDDIT_BASE_URL + raw
        if not raw.startswith(("http://", "https://")):
            continue
        items.append(RawItem(url=raw, folder=folder, origin="reddit-saved"))
    return items


#: G232: the other two of Reddit's export files that hold what the person kept — their votes on posts and the
#: communities they joined. Every other file of the export (messages, comments, IP logs, chat…) is skipped by name.
REDDIT_VOTES_FILE = "post_votes.csv"
REDDIT_COMMUNITIES_FILE = "subscribed_subreddits.csv"
_REDDIT_COMMUNITY_NAME = re.compile(r"^[A-Za-z0-9_]{2,21}$")


def is_reddit_list_filename(filename: str) -> bool:
    return Path(filename or "").name.lower() in (REDDIT_VOTES_FILE, REDDIT_COMMUNITIES_FILE)


def parse_reddit_list_csv(content: bytes, filename: str) -> list[RawItem]:
    """Reddit's export ``post_votes.csv`` (``id,permalink,direction``: only ``up`` is kept — an upvote is a like,
    folder ``Upvoted``) or ``subscribed_subreddits.csv`` (``subreddit``: a joined community, folder ``Joined
    communities``, its ``https://www.reddit.com/r/<name>/`` link). Both are index-only (ruling 30) and file exactly as
    the connector files them, so the two are one row. No date is in either file, so none is given. Never raises."""
    import csv
    import io

    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig", errors="replace")))
        fields = {(f or "").strip().lower(): f for f in (reader.fieldnames or [])}
    except Exception:  # noqa: BLE001
        return []
    name = Path(filename or "").name.lower()
    items: list[RawItem] = []
    if name == REDDIT_VOTES_FILE:
        link, way = fields.get("permalink"), fields.get("direction")
        if link is None or way is None:
            return []
        for row in reader:
            if (row.get(way) or "").strip().lower() != "up":
                continue
            raw = (row.get(link) or "").strip()
            if raw.startswith("/"):
                raw = REDDIT_BASE_URL + raw
            if raw.startswith(("http://", "https://")):
                items.append(RawItem(url=raw, folder="Upvoted", origin="reddit-saved"))
        return items
    if name == REDDIT_COMMUNITIES_FILE:
        col = fields.get("subreddit")
        if col is None:
            return []
        for row in reader:
            sub = (row.get(col) or "").strip().removeprefix("r/")
            if _REDDIT_COMMUNITY_NAME.match(sub) and not sub.lower().startswith("u_"):
                items.append(RawItem(url=f"{REDDIT_BASE_URL}/r/{sub}/", title=f"r/{sub}",
                                     folder="Joined communities", origin="reddit-saved", defer_enrich=True))
    return items


def parse_url_list(text: str) -> list[RawItem]:
    """``.txt`` one URL per line (skip blanks / ``#`` comments)."""
    items: list[RawItem] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "." not in line and "://" not in line:
            continue
        items.append(RawItem(url=line))
    return items


def parse_csv_url_list(text: str) -> list[RawItem]:
    """``.csv`` with a url/link column header, else first column."""
    import csv
    import io

    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return []
    header = [h.strip().lower() for h in rows[0]]
    url_col = 0
    has_header = False
    for i, h in enumerate(header):
        if h in ("url", "link", "href"):
            url_col = i
            has_header = True
            break
    items: list[RawItem] = []
    body = rows[1:] if has_header else rows
    for row in body:
        if url_col >= len(row):
            continue
        val = row[url_col].strip()
        if val and ("://" in val or "." in val):
            items.append(RawItem(url=val))
    return items


def parse_rss(xml: str) -> list[RawItem]:
    """Parse an RSS 2.0 or Atom feed into ``RawItem``s (stdlib, namespace-tolerant).

    A feed is just another producer of ``RawItem``s; it flows through the exact
    same ``_dedup_items`` -> ``ingest_batch`` -> url_index/episode/entity path as
    bookmarks. No new consolidation code. We deliberately avoid ``feedparser`` to
    stay dependency-free and offline.

    Handles both shapes:
    - RSS:  ``channel/item`` with ``<link>``, ``<title>``, ``<description>`` or
      ``content:encoded`` (-> ``preview``), ``<category>`` (-> ``tags``),
      ``<pubDate>`` / ``dc:date`` (-> ``published_at``).
    - Atom: ``<entry>`` with ``<link href=... rel="alternate">`` (alternate
      preferred, else first link), ``<title>``, ``<summary>``, ``<category term>``,
      ``<published>`` else ``<updated>`` (-> ``published_at``).

    Ruling 39 (owner 2026-10-24): the feed's own text is the publisher's words, never the person's — it rides
    ``preview`` (the description when the page gave none), not ``note``, which the episode files under
    ``## User note`` as the person's own. Before the ruling a feed's summary landed there.

    Tags are namespace-stripped (``{ns}tag`` -> ``tag``). Entries with no usable
    link are skipped. A malformed document yields ``[]`` (never raises) so a bad
    paste degrades gracefully.
    """
    import xml.etree.ElementTree as ET

    text = (xml or "").strip()
    if not text:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []

    def local(tag: str) -> str:
        # Strip a leading ``{namespace}`` from an element/attr tag.
        return tag.rsplit("}", 1)[-1] if "}" in tag else tag

    def first_child_text(node, name: str) -> str | None:
        for child in node:
            if local(child.tag) == name and (child.text or "").strip():
                return child.text.strip()
        return None

    def atom_link(node) -> str | None:
        # Prefer rel="alternate" (or no rel); fall back to the first href.
        fallback = None
        for child in node:
            if local(child.tag) != "link":
                continue
            href = child.get("href")
            if not href:
                continue
            rel = child.get("rel")
            if rel in (None, "", "alternate"):
                return href.strip()
            if fallback is None:
                fallback = href.strip()
        return fallback

    from api.services import substack

    # G89 (i)/(iii): the publication — the RSS channel's (or the Atom feed's) own title — rides each item as its
    # ``channel``, so a post says which publication it came from.
    channel_node = next((el for el in root.iter() if local(el.tag) == "channel"), None)
    publication = first_child_text(channel_node if channel_node is not None else root, "title")
    publication = " ".join(publication.split())[:120] if publication else None

    items: list[RawItem] = []
    # An <item> is RSS, an <entry> is Atom — search the whole tree so a
    # namespaced or nested channel still matches.
    entries = [el for el in root.iter() if local(el.tag) in ("item", "entry")]
    for entry in entries:
        is_atom = local(entry.tag) == "entry"
        link = atom_link(entry) if is_atom else first_child_text(entry, "link")
        if not link:
            continue
        title = first_child_text(entry, "title")
        # The publisher's text: content:encoded (RSS) > description (RSS) > summary (Atom).
        summary = (
            first_child_text(entry, "encoded")
            or first_child_text(entry, "description")
            or first_child_text(entry, "summary")
        )
        # G89 (vii): a paid post's feed body is a stub — a few words and a "Read more" link (Substack, measured
        # 2026-09-01). It is not the post, so it never stands in for its words.
        if substack.is_paywall_stub(summary):
            summary = None
        tags: list[str] = []
        for child in entry:
            if local(child.tag) == "category":
                term = child.get("term") or (child.text or "").strip()
                if term:
                    tags.append(term.strip())
        items.append(RawItem(
            url=link.strip(),
            title=title or None,
            tags=tags,
            channel=publication,
            preview=summary or None,
            published_at=_feed_published(
                first_child_text(entry, "pubDate") or first_child_text(entry, "published")
                or first_child_text(entry, "date") or first_child_text(entry, "updated")),
        ))
    return items


def _feed_published(raw: str | None) -> str | None:
    """A feed entry's own date (ruling 39) — RFC 822 (RSS ``pubDate``) or ISO 8601 (Atom, ``dc:date``) — as aware UTC
    seconds, or ``None`` when absent or unreadable (never guessed). A stamp with no zone is read as UTC, the feed
    formats' own default; one in the future past tomorrow or before the sane floor is refused (``saved_at``)."""
    text = (raw or "").strip()
    if not text:
        return None
    moment: datetime | None = None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        from email.utils import parsedate_to_datetime

        try:
            moment = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            moment = None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return saved_at.validate_instant(moment.isoformat())


async def ingest_feed(
    xml: str,
    memory_path: Path,
    *,
    commit: bool = True,
) -> tuple[int, int]:
    """Parse a feed and push its items through the standard ingest path.

    Thin convenience over ``parse_rss`` + ``ingest_batch``; returns the same
    ``(created, duplicates)`` envelope. ``from_bookmark_file=False`` so the
    ``_classify`` fallback keeps youtube/url media types (no ``rss`` type — that
    would ripple into graph colors).
    """
    items = parse_rss(xml)
    if not items:
        return 0, 0
    for item in items:
        # G9 provenance, stamped here rather than in `parse_rss` so a feed
        # parsed from an uploaded `.xml` file keeps reading as a file import.
        # This is what lets the Sources page attribute a feed's episodes and
        # entities to the RSS row instead of leaving them origin-less.
        item.origin = "rss"
    return await ingest_batch(items, memory_path, from_bookmark_file=False, commit=commit)


def stamp_feed(memory_path: Path, items: list[RawItem], feed_id: str) -> bool:
    """Record on each item's ``url_index`` row which followed feed brought it in (ROR-108), for an item already held
    too: a poll lists what a feed carries, so items saved before the stamp existed gain it on their next poll. The
    first feed keeps an item a second feed also carries, so one item lists once. Returns whether the index changed."""
    idx = load_url_index(memory_path)
    changed = False
    for item in items:
        entry = idx.get(_primary(idx, url_hash(item.url)))
        if isinstance(entry, dict) and not entry.get("feed"):
            entry["feed"] = feed_id
            changed = True
    if changed:
        save_url_index(memory_path, idx)
    return changed


def is_feed_document(xml: str) -> bool:
    """Whether a fetched body is an RSS, RDF or Atom document at all (a consent page answering 200 is not); a feed with
    no entries yet is one."""
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring((xml or "").strip())
    except ET.ParseError:
        return False
    return root.tag.rsplit("}", 1)[-1].casefold() in ("rss", "rdf", "feed")


#: Export files that hold other people, never saves — refused by name even when
#: dropped alone, where the generic URL-list parser would otherwise read them.
_NOT_SAVES = {
    "connections.csv": ("Connections.csv lists the people you are connected to, not things you saved. Add it from "
                        "LinkedIn → Connections instead."),
}


#: ``RawItem.arrived_by`` of a save that came out of a file the person gave (a bookmarks file, an export, an archive).
FILE_DOOR = "file"


def parse_upload(
    content: bytes,
    filename: str,
    *,
    include_history: bool = False,
    warnings: list[str] | None = None,
    stats: dict | None = None,
) -> tuple[list[RawItem], str, bool]:
    """:func:`_parse_upload`, every item stamped as one that arrived by a file (ruling 80, ``light_reads``). A feed's
    items are no saves and are left as they were."""
    items, label, from_bookmark_file = _parse_upload(
        content, filename, include_history=include_history, warnings=warnings, stats=stats)
    if label != "RSS Feed":
        for item in items:
            item.arrived_by = item.arrived_by or FILE_DOOR
    return items, label, from_bookmark_file


def _parse_upload(
    content: bytes,
    filename: str,
    *,
    include_history: bool = False,
    warnings: list[str] | None = None,
    stats: dict | None = None,
) -> tuple[list[RawItem], str, bool]:
    """Route an uploaded file to the right parser by extension + sniff.

    Returns ``(items, source_label, from_bookmark_file)``.

    ``include_history`` (G71 §3) opts watch and browsing history in (YouTube's
    Takeout history, TikTok's Browsing History) — default off, because history
    is not a save. Even when it is in, a history row carries a ``-history``
    origin and every door hands it to ``watch_history`` (one episode per day),
    never to the save path. ``warnings`` is an optional sink a caller (the
    preview endpoint) passes so partial-parse detail reaches the user instead of
    only the debug log; ``stats`` an optional sink for ``history_excluded`` (how
    many history rows were left out), so a preview can offer the switch.
    """
    from api.services import saved_exports

    def excluded(n: int) -> None:
        if n and warnings is not None:
            warnings.append(saved_exports.history_warning(n))
        if n and stats is not None:
            stats["history_excluded"] = stats.get("history_excluded", 0) + n

    if saved_exports.is_member_name(filename):
        # One file of an export folder the app walked, named by its path inside
        # the folder: the zip's allow-list and reader, so a member that is not a
        # save list (a LinkedIn Connections.csv, an archive's viewer page, a
        # message file) is never read as links.
        if not saved_exports.is_save_list(filename):
            raise ValueError("This file in the export folder is not a list of saves.")
        items, platform, left_out = saved_exports.parse_member(filename, content, include_history=include_history)
        if platform is None:
            raise ValueError("This file in the export folder is not a list of saves.")
        excluded(left_out)
        return items, saved_exports.LABEL_BY_PLATFORM[platform], False
    name = (filename or "").lower()
    if Path(name).name in _NOT_SAVES:
        raise ValueError(_NOT_SAVES[Path(name).name])
    if name.endswith(".xml") or name.endswith(".rss") or name.endswith(".atom"):
        return parse_rss(content.decode("utf-8", errors="replace")), "RSS Feed", False
    if Path(name).name in saved_exports.YOUTUBE_HISTORY_FILES:
        # Takeout's watch history, dropped by itself — JSON or the default HTML.
        # Before 2026-10-16 the HTML went to the bookmark parser below and every
        # watched video and channel link became a saved bookmark.
        items, _platform, left_out = saved_exports.parse_member(Path(name).name, content,
                                                                include_history=include_history)
        excluded(left_out)
        return items, "YouTube Takeout", False
    if (name.endswith(".html") or name.endswith(".htm")) and is_takeout_activity_html(content):
        # A Takeout My Activity page under another name — a browser's
        # ``watch-history (1).html``, a localized Takeout's own file name. It is
        # never a bookmark file (review 2026-10-16: the Netscape parser below
        # made every watched video and channel link a saved bookmark): its
        # YouTube watches are history rows, left out unless asked for.
        items, _platform, left_out = saved_exports.parse_member("watch-history.html", content,
                                                                include_history=include_history)
        excluded(left_out)
        if not items and not left_out:
            raise ValueError("This is a Google Takeout activity page with no YouTube watch history, "
                             "not a list of saves.")
        return items, "YouTube Takeout", False
    if name.endswith(".html") or name.endswith(".htm"):
        # parse_safari_bookmarks falls through to parse_netscape_bookmarks for
        # non-plist bytes, so this is byte-for-byte the same output as before
        # for Chrome/Firefox exports too — Safari's HTML export is Netscape
        # format anyway.
        return parse_safari_bookmarks(content), "Bookmarks", True
    if name.endswith(".plist"):
        return parse_safari_bookmarks(content), "Safari Bookmarks", True
    from api.services import spotify_export

    if name.endswith(".json") and spotify_export.is_member(Path(name).name):
        # G32: one file of a Spotify download, dropped by itself (the walker's own reader and allow-list).
        items, _platform, _left_out = saved_exports.parse_member(Path(name).name, content)
        return items, saved_exports.LABEL_BY_PLATFORM["spotify"], False
    if name.endswith(".json"):
        data = json.loads(content)
        if isinstance(data, dict) and "roots" in data:
            return parse_chrome_bookmarks_json(data), "Chrome Bookmarks", True
        # Instagram "Download your information" saved-posts export — sniffed
        # BEFORE the generic-JSON fallback below (and before the Takeout list
        # check, which only ever matches a list, never a dict, so ordering
        # between the two doesn't matter).
        if _is_instagram_saved_json(data):
            return parse_instagram_saved(data), "Instagram Saved", False
        # TikTok's export nests everything under an activity wrapper, so it can
        # never collide with the Instagram (`saved_*`) or Takeout (list) sniffs.
        if _is_tiktok_export_json(data):
            items = parse_tiktok_export(data, include_history=include_history)
            if not include_history and (warnings is not None or stats is not None):
                # Browsing History was intentionally dropped by the
                # ``include_history`` opt-in above — a preview caller must
                # still be told it exists, or "recognized" silently hides
                # data the export actually contains (G71 §3 fix round: the
                # Task 4 brief under-specified this). Re-run with history
                # included just to size the gap; cheap in-memory JSON walk,
                # no I/O.
                excluded(max(0, len(parse_tiktok_export(data, include_history=True)) - len(items)))
            return items, "TikTok Export", False
        # Takeout JSON is a list of watch entries; otherwise a generic URL list.
        if isinstance(data, list) and data and isinstance(data[0], dict) and (
            "titleUrl" in data[0] or "subtitles" in data[0]
        ):
            # Watch history is not a save (G69): read only on request, through
            # every door — a dropped file, a walked folder, a zip.
            history = parse_youtube_takeout(content, name)
            if include_history:
                return history, "YouTube Takeout", False
            excluded(len(history))
            return [], "YouTube Takeout", False
        # Generic JSON URL list: list[str] or list[{url}].
        items: list[RawItem] = []
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, str):
                    items.append(RawItem(url=entry))
                elif isinstance(entry, dict) and entry.get("url"):
                    items.append(RawItem(url=entry["url"], title=entry.get("title")))
        return items, "URL List", False
    if name.endswith(".csv"):
        # A per-playlist Takeout CSV is sniffed by header (a real video-id
        # column), not a fragile "in text" substring check — an unrecognized
        # CSV (no such column) falls through to the plain URL-list parser.
        # Pass the *original* filename (not the lowercased ``name``) so the
        # derived playlist folder keeps its real casing.
        playlist_items = parse_youtube_playlist_csv(content, filename or name)
        if playlist_items:
            return playlist_items, "YouTube Playlist", False
        if is_reddit_list_filename(name):
            # G232: votes and joined communities first — the saved-posts parser would read ``post_votes.csv``'s
            # permalink column as saves, downvotes included.
            return parse_reddit_list_csv(content, filename or name), "Reddit Saved Export", False
        reddit_items = parse_reddit_saved_csv(content, filename or name)
        if reddit_items:
            return reddit_items, "Reddit Saved Export", False
        linkedin_items = parse_linkedin_saved(content, filename or name)
        if linkedin_items:
            return linkedin_items, "LinkedIn Saved", False
        return parse_csv_url_list(content.decode("utf-8", errors="replace")), "URL List", False
    if name.endswith(".zip"):
        # Any platform's whole export (``saved_exports``): only the members
        # whose names are save lists are read, never through the generic
        # URL-list parsers below. L4 (final review) still holds — an archive
        # with nothing recognized keeps the generic "ZIP archive" label rather
        # than naming a platform it is not.
        result = saved_exports.parse_archive(content, include_history=include_history)
        if warnings is not None:
            warnings.extend(result.warnings)
        if stats is not None and result.history_excluded:
            stats["history_excluded"] = stats.get("history_excluded", 0) + result.history_excluded
        return result.items, result.label, False
    if name.endswith(".js"):
        # X's archive keeps every list as ``window.YTD.<name>.part0 = [...]``;
        # only the like and bookmark lists are saves. Its messages, posts and
        # the archive viewer's own scripts are refused unread.
        base = Path(filename or name).name
        if saved_exports.is_save_list(base):
            items, _platform, _excluded = saved_exports.parse_member(base, content)
            return items, saved_exports.LABEL_BY_PLATFORM["x"], False
        raise ValueError("This .js file is not a list of saves. From an X archive, drop like.js or the whole .zip.")
    if name.endswith(".txt"):
        base = Path(filename or name).name
        if saved_exports.is_save_list(base):
            # TikTok's TXT export, one file per list.
            items, _platform, left_out = saved_exports.parse_member(base, content, include_history=include_history)
            excluded(left_out)
            return items, saved_exports.LABEL_BY_PLATFORM["tiktok"], False
        return parse_url_list(content.decode("utf-8", errors="replace")), "URL List", False
    raise ValueError(
        "Unsupported file format. Use .html, .json, .csv, .txt, .js, .plist, .zip, or .xml/.rss/.atom"
    )


# --- Import preview (G71 §4.3) ----------------------------------------------

# `parse_upload` source label -> stable lowercase platform id. The id is never
# user-facing: the companion app owns every display name (Copy.swift). Tasks
# that add a parser add their label here.
PLATFORM_BY_LABEL = {
    "Instagram Saved": "instagram",
    "YouTube Takeout": "youtube",
    "YouTube Takeout (zip)": "youtube",
    "YouTube Playlist": "youtube",
    "Bookmarks": "bookmarks",
    "Safari Bookmarks": "bookmarks",
    "Chrome Bookmarks": "bookmarks",
    "RSS Feed": "rss",
    "URL List": "urls",
    "LinkedIn Saved": "linkedin",
    "TikTok Export": "tiktok",
    "Reddit Saved Export": "reddit",
    "X Archive": "x",
    "Spotify Export": "spotify",
}

# What ONE grouping is called on each platform, so the overlay can say
# "6 collections" / "6 boards" instead of a generic word.
COLLECTION_KIND_BY_PLATFORM = {
    "instagram": "collection",
    "youtube": "playlist",
    "pinterest": "board",
    "bookmarks": "folder",
    "rss": "feed",
    "urls": "list",
    "linkedin": "saved",
    "tiktok": "list",
    "reddit": "saved",
    "x": "list",
    "spotify": "list",
    "unknown": "list",
}

DEFAULT_COLLECTION_NAME = "Ungrouped"
#: G32: the preview's line for a Spotify download's plays — the days of listening they become, never a saved list.
LISTENING_COLLECTION = "Listening history (days)"


@dataclass
class UploadPreview:
    """What a dropped export CONTAINS — computed without staging any of it."""

    recognized: bool
    platform: str
    total: int
    collections: list[dict]  # [{"name": str, "kind": str, "count": int}]
    warnings: list[str]
    #: Watch and browsing history (G71, 2026-10-16): rows left out because the caller did not ask for history, and —
    #: when it did — the videos and days it would become (one episode per day, never saves).
    history_excluded: int = 0
    history_videos: int = 0
    history_days: int = 0


def preview_upload(
    content: bytes, filename: str, *, include_history: bool = False
) -> UploadPreview:
    """Parse an upload WITHOUT staging anything (G71 §4.3).

    Pure and side-effect free: no episode, no entity, no ``url_index`` write,
    no commit, no network — it runs the same sniff/parse ``parse_upload`` does
    and then only *counts*. ``recognized`` is ``total > 0``: a format we can
    name but from which nothing parses is not a usable export, and saying
    "recognized" about it would be a lie the overlay then repeats.
    """
    warnings: list[str] = []
    stats: dict = {}
    try:
        items, label, _ = parse_upload(
            content, filename, include_history=include_history, warnings=warnings, stats=stats
        )
    except ValueError as e:
        # `parse_upload`'s own "Unsupported file format" message already names
        # what's wrong without a filename; every OTHER ValueError bubbling up
        # from a parser (e.g. a `json.JSONDecodeError`, itself a ValueError)
        # needs the filename stitched in or the warning is anonymous.
        msg = str(e)
        if not msg.startswith("Unsupported file format"):
            msg = f"Could not parse {filename or 'this file'}: {msg}"
        return UploadPreview(False, "unknown", 0, [], [msg])
    except Exception as e:
        return UploadPreview(
            False, "unknown", 0, [],
            [f"Could not parse {filename or 'this file'}: {type(e).__name__}: {e}"],
        )

    return describe_items(items, label, warnings, history_excluded=int(stats.get("history_excluded", 0)))


def describe_items(items: list[RawItem], label: str, warnings: list[str] | None = None, *,
                   history_excluded: int = 0) -> UploadPreview:
    """Count parsed items by collection — the preview's body, shared with the
    command line's ``cicada import --preview`` (a folder it walked itself).

    History rows are not saves: they are counted apart (``history_videos`` over
    ``history_days``, the episodes ``watch_history`` would write) and never as a
    collection, and a preview that holds only history is still recognized."""
    from api.services import listening_history, watch_history

    warnings = list(warnings or [])
    platform = PLATFORM_BY_LABEL.get(label, "unknown")
    kind = COLLECTION_KIND_BY_PLATFORM.get(platform, "list")
    items, plays = listening_history.split(items)
    items, history = watch_history.split(items)
    history_videos, history_days = watch_history.describe(history)
    listened, listening_days = listening_history.describe(plays)
    if history_videos:
        warnings.append(
            f"Watch history: {history_videos:,} watched video{'s' if history_videos != 1 else ''} over "
            f"{history_days:,} day{'s' if history_days != 1 else ''}, kept as one entry per day of what you "
            "watched, not as saves.")

    counts: dict[str, int] = {}
    for item in items:
        if not item.url:
            continue
        name = (item.folder or "").strip() or DEFAULT_COLLECTION_NAME
        counts[name] = counts.get(name, 0) + 1
    if listening_days:
        # G32: Spotify's plays are what the person listened to, never saves — one entry per day. Counted as the days
        # they become (what the import writes), said in words beside it.
        counts[LISTENING_COLLECTION] = listening_days
        warnings.append(
            f"Listening history: {listened:,} play{'s' if listened != 1 else ''} over {listening_days:,} "
            f"day{'s' if listening_days != 1 else ''}, kept as one entry per day of what you listened to, not as "
            "saves.")

    total = sum(counts.values())
    if total == 0 and not history_videos and not history_excluded:
        warnings.append(
            f"Read this as {label} but found no saved links in it. If you dropped "
            "an archive, unzip it and drop the individual export file instead."
        )
    # M3 (final review): mirror the SAME check `POST /sources/upload`'s
    # confirm path enforces (`len(items) > MAX_UPLOAD_ITEMS` -> 413), on the
    # SAME basis (`items`, before the URL-filtering `counts` above) — the
    # preview promising an import Confirm then refuses is the bug being fixed,
    # so the two checks must agree exactly. Deliberately a warning only:
    # Confirm still hard-rejects rather than silently importing a truncated
    # first slice, so this preview must not claim partial success either.
    # Below the cap a large upload is imported `MAX_BATCH` at a time.
    if len(items) + len(history) > MAX_UPLOAD_ITEMS:
        warnings.append(
            f"{len(items) + len(history):,} items exceeds the {MAX_UPLOAD_ITEMS:,}-item import cap. "
            "Confirm will reject this import; split the export into smaller "
            "files first."
        )

    collections = [
        {"name": n, "kind": kind, "count": counts[n]}
        for n in sorted(counts, key=lambda n: (-counts[n], n))
    ]
    # An export holding only history the caller left out is still recognized: it is a YouTube or TikTok export,
    # and the switch that brings its history in is the person's to flip.
    return UploadPreview(total > 0 or history_videos > 0 or history_excluded > 0, platform, total, collections,
                         warnings,
                         history_excluded=history_excluded, history_videos=history_videos,
                         history_days=history_days)


# --- Relevance metric (§3.4, feed sorting) ---------------------------------


def compute_relevance(fm: dict, *, now: datetime | None = None) -> float:
    """Compose a [0,1] relevance score for a saved media item from its frontmatter.

    ``relevance = confidence x recency_decay x personal_weight`` then clamped to
    [0,1]. Mirrors the temporal-decay model used elsewhere in the graph:

    - ``confidence`` (default 0.7) — the save-time/Sleep-adjusted confidence;
    - ``recency_decay = exp(-decay_rate * weeks_since_last_referenced)`` — fresh
      items score near 1.0, stale items fade;
    - ``personal_relevance_weight`` (default 1.0) — an optional manual boost
      surfaced by §3.2 (read-if-present, neutral otherwise).

    The rate comes from :func:`decay_policy.resolve`, NOT from a raw
    ``decay_rate:`` read (G66 §1.9). That matters for a page written before the
    class vocabulary existed and not yet touched by the backfill: a legacy
    ``type: media`` page still carrying ``decay_rate: 0.03`` resolves to
    ``evergreen``/0.0, so the Feed agrees with the graph, the entity engine and
    the claim engine instead of being the one consumer that still fades a
    bookmark. An explicit numeric on a decaying class still wins, per the
    resolver's own precedence.

    Pure + side-effect-free so it is directly unit-testable. Any malformed field
    degrades to its default rather than raising.
    """
    import math

    now = now or datetime.now()

    try:
        confidence = float(fm.get("confidence", 0.7))
    except (TypeError, ValueError):
        confidence = 0.7
    confidence = max(0.0, min(1.0, confidence))

    decay_rate = decay_policy.resolve(fm)[1]  # already clamped to >= 0

    # Age in weeks since last reference (or save). Default: treat as fresh.
    weeks = 0.0
    ref = fm.get("last_referenced")
    ref_dt = None
    if isinstance(ref, str) and ref:
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
            try:
                ref_dt = datetime.strptime(ref[: len(fmt) + 2], fmt)
                break
            except ValueError:
                continue
    if ref_dt is not None:
        weeks = max(0.0, (now - ref_dt).total_seconds() / (7 * 86400))

    recency_decay = math.exp(-decay_rate * weeks)

    try:
        weight = float(fm.get("personal_relevance_weight", 1.0))
    except (TypeError, ValueError):
        weight = 1.0
    weight = max(0.0, weight)

    score = confidence * recency_decay * weight
    return max(0.0, min(1.0, score))


# --- Writers ---


def _episode_body(
    meta: MediaMeta,
    url: str,
    saved_date: str | None,
    note: str | None,
    folder: str | None = None,
    reason: str | None = None,
    content_saved_at: str | None = None,
    note_by_agent: bool = False,
) -> str:
    lines = [
        f"# {meta.title}",
        "",
        f"**Source:** {meta.media_type}",
        f"**URL:** {url}",
    ]
    if meta.site:
        lines.append(f"**Site:** {meta.site}")
    if meta.channel:
        lines.append(f"**Channel:** {meta.channel}")
    if folder:
        lines.append(f"**Folder:** {folder}")
    if saved_date:
        lines.append(f"**Saved:** {saved_date}")
    # G99d — the source export's own recovered save date, when it differs
    # from the ingest date above. Never shown when equal/absent so the common
    # case (saved and imported the same day) doesn't grow a redundant line.
    if content_saved_at and content_saved_at != saved_date:
        lines.append(f"**Originally saved:** {content_saved_at}")
    if meta.description:
        # A line of a page's text that reads like a turn marker ("user: ...") is quoted, so it can never read as the
        # person's own words (`evidence.quote_markers`, the attachment rule).
        quoted = evidence.quote_markers(meta.description)
        lines += ["", "## Description", quoted if quoted != "\n".join(meta.description.splitlines()) else meta.description]
    if reason:
        lines += ["", "## Saved because", reason]
    if note:
        # G140 Q-R10: an agent's note is the agent's words. The tool cannot
        # know a note relays the person, so it is written under an
        # `assistant:` marker — never where `evidence.speaker_kind` would read
        # it as theirs (the R-N2/R-F2 rule; G135 R-R12 calls an MCP save the
        # agent's). The person's own note keeps its heading.
        if note_by_agent:
            lines += ["", "## Note", "assistant: " + " ".join(note.split())]
        else:
            lines += ["", "## User note", note]
    return "\n".join(lines)


def _entity_body(meta: MediaMeta, note: str | None, origin: str | None = None, url: str = "") -> str:
    # ROR-138: a feed item (RSS/Atom) was published to the person, never saved by them, so its page never says "Saved".
    # The line says where it came from, never the title again (the heading has it) and never the store's word for its
    # kind (owner 2026-12-01: no "Saved url — <title>").
    host = (urlparse(url).hostname or "").removeprefix("www.") if url else ""
    if (origin or "").strip().lower() in episode_time.FEED_ORIGINS:
        summary = f"From a feed on {host}." if host else "From a feed."
    else:
        summary = f"Saved from {host}." if host else "Saved."
    lines = ["## Summary", summary]
    if meta.description:
        lines += ["", "## Description", meta.description]
    if note:
        lines += ["", "## Notes", note]
    return "\n".join(lines)


def _saved_moment(day: str | None, instant: str | None) -> datetime | None:
    """When the person saved it, as an aware UTC moment no later than now: the recorded instant, else noon UTC of the
    recorded day (the same calendar day in every zone from UTC-11 to UTC+11). ``None`` when neither is readable."""
    now = datetime.now(timezone.utc)
    for value in (instant, f"{day}T12:00:00+00:00" if day else None):
        if not value:
            continue
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            continue
        if moment.tzinfo is not None:
            return min(moment.astimezone(timezone.utc), now)
    return None


def _saved_day(day: str | None, instant: str | None, moment: datetime | None) -> str:
    """The day the episode id carries: a recorded instant's local day (ruling 34), else the recorded day itself — noon
    UTC is the next calendar day above UTC+12, so a day-only save never goes through the moment — never after today;
    with neither, today."""
    today = datetime.now().strftime("%Y-%m-%d")
    if moment is None:
        return today
    if day and _saved_moment(None, instant) is None:  # the moment came from the day alone
        return min(day, today)
    return episode_ids.id_day(moment)


#: Ruling 80 (G246): is the save being written one of a bulk — an import, an export, a first whole read of a list —
#: whose saves each wait their turn in the pile (``history_index.take_turns``) instead of Sleep's queue tonight? Set by
#: the door that holds the batch (:func:`bulk_door`), read by :func:`write_media_episode`; asyncio and ``to_thread``
#: copy it into the tasks they start.
_BULK: "contextvars.ContextVar[bool]" = contextvars.ContextVar("media_bulk", default=False)
#: G245: is the save being written kept with its words and never queued (``history_index.KEPT_BY``)?
_KEEP: "contextvars.ContextVar[bool]" = contextvars.ContextVar("media_keep", default=False)


@contextmanager
def bulk_door(new_items: int):
    """Inside it, every save written is one of a bulk when ``new_items`` (the saves this door is about to write, links
    the index does not hold yet) is more than ``history_index.BULK_ITEMS``; a door nested in a bulk stays one."""
    token = _BULK.set(_BULK.get() or new_items > history_index.BULK_ITEMS)
    try:
        yield
    finally:
        _BULK.reset(token)


def count_new(items: list["RawItem"], idx: dict) -> int:
    """How many of ``items`` the url index does not hold yet (distinct links): what a door counts to know it is a bulk."""
    seen: set[str] = set()
    for item in items:
        if not item.url:
            continue
        h = url_hash(item.url)
        if h in seen or existing_hash(item, idx) is not None:
            continue
        seen.add(h)
    return len(seen)


def is_bulk(rows: list, idx: dict) -> bool:
    """Does a list pass hold more than ``history_index.BULK_ITEMS`` rows whose link the url index does not know yet? The
    rows are an agent's, each ``{url, ...}``; a repeat read of a list the bank already holds is not a bulk."""
    new = {url_hash(str(r["url"])) for r in rows if isinstance(r, dict) and isinstance(r.get("url"), str) and r["url"]}
    return len(new - set(idx)) > history_index.BULK_ITEMS


def _received_late(saved_moment: "datetime | None") -> bool:
    """Is this save being received more than ``history_index.LATE_DAYS`` after the day it was saved?"""
    if saved_moment is None:
        return False
    return (datetime.now(timezone.utc) - saved_moment).days > history_index.LATE_DAYS


def write_media_episode(
    episodes_dir: Path, item: RawItem, meta: MediaMeta, media_entity_id: str
) -> str:
    episodes_dir.mkdir(parents=True, exist_ok=True)
    # G99d seam guard (Devin round 1, PR #26): `RawItem.added` is
    # contractually pre-normalized, but validate here anyway — the one place
    # every write of this value funnels through — so a future producer that
    # forgets to normalize (as Pinterest's `created_at` did) can never leak a
    # raw value into frontmatter or the body.
    validated_added = saved_at.validate(item.added)
    validated_instant = saved_at.validate_instant(item.added_at)
    # Owner decision B (2026-10-22): a NEW save is dated when the person saved it — its id day and its timestamp —
    # when the source records that (the instant, else the day); with no recorded date, when Cicada took it in. Aware
    # UTC (G114 R2). An existing episode is never renamed (ruling 34): this runs only for a new file.
    saved_moment = _saved_moment(validated_added, validated_instant)
    timestamp = saved_moment.isoformat() if saved_moment else episode_ids.utc_now_iso()
    ep_date = _saved_day(validated_added, validated_instant, saved_moment)
    # The body's "Saved" line keeps the day the link came in (a feed item was never saved on its published day).
    saved_date = ep_date
    # Ruling 39 (owner 2026-10-24): a feed item with no save date is dated when it was published — its timestamp and
    # id day, never after now — and says so (`published_at`, which also makes it no time signal, `episode_time`).
    published = saved_at.validate_instant(item.published_at) if saved_moment is None else None
    if published:
        published_moment = _saved_moment(None, published)
        if published_moment is not None:
            timestamp = published_moment.isoformat()
            ep_date = min(episode_ids.id_day(published_moment), datetime.now().strftime("%Y-%m-%d"))
        else:
            published = None
    from api.services import episode_staging, save_dates

    episode_id = episode_ids.next_episode_id(episodes_dir, ep_date)

    body = episode_scrub.scrub_body(_episode_body(
        # G245 (2026-12-21): a post read off a list with no date of its own says no day: today is when the list was read.
        meta, item.url, saved_date if saved_moment or not save_dates.listed(item.origin or "") else None, item.note,
        folder=item.folder, reason=item.reason,
        content_saved_at=validated_added,
        # G140 Q-R10 — a save carrying a session id came from an agent.
        note_by_agent=bool((item.session_id or "").strip()),
    ), writer="media", bank=episodes_dir.parent.name)
    content_hash = episode_staging.content_hash(normalize_url(item.url))

    frontmatter = {
        "id": episode_id,
        "timestamp": timestamp,
        "source": meta.media_type,
        "title": meta.title,
        "processed": False,
        "content_hash": content_hash,
        "url": item.url,
        "media_entity_id": media_entity_id,
        "folder": item.folder or None,
    }
    if validated_added:
        # G99d — when the user actually saved/bookmarked this, recovered from
        # the source export (normalized in api/services/saved_at.py). Absent
        # (never a guess) when the source gave no date or it failed to parse.
        # Since owner decision B (2026-10-22) `timestamp` above is this save's own moment too, for a new save; on an
        # episode written before it, `timestamp` is when Cicada ingested it.
        frontmatter["saved_at"] = validated_added
    if validated_instant:
        # G191 — the instant the browser recorded the save, when it records one.
        frontmatter["added_at"] = validated_instant
    if published:
        frontmatter[episode_time.PUBLISHED_KEY] = published
    if posted := saved_at.posted_day(item.posted) or save_dates.posted_day(item.url):
        frontmatter["posted"] = posted
    if item.origin:
        frontmatter["origin"] = item.origin
        if item.account and (site := save_accounts.site_of_origin(item.origin)):
            save_accounts.put(frontmatter, site, item.account)
    if item.arrived_by:
        frontmatter["arrived_by"] = item.arrived_by
    if item.session_id:
        frontmatter["session_id"] = item.session_id
        if item.harness and item.harness != "unknown":
            frontmatter["harness"] = item.harness
        if item.project_dir:
            frontmatter["project_dir"] = item.project_dir
    # Owner ruling 2026-10-18 (62, 2026-11-04) kept a save from a platform's saved list, a bookmark, a saved link,
    # index-only. Ruling 80 (owner 2026-11-24, G246: "if i save it already has a reason"): Sleep reads a save, so what
    # capture decides is only where it waits. One the person saves singly is written waiting (`processed: false`: Sleep
    # reads it tonight); one of a bulk, or received long after it was saved, waits its turn in the pile (`processed:
    # true, processed_by: index`, a few a day, `history_index.take_turns`); a title and a link on a site no page is read
    # from holds nothing to read (`no-words`); a record another service keeps (his own repository, an open tab) is
    # index-only as before. A save's note or reason is always read: it is marked and queued like any conversation.
    if history_index.save_shaped(frontmatter) is not None and (item.note or item.reason):
        frontmatter[history_index.NOTE_KEY] = True
    else:
        from api.services import link_enrichment

        stamp = history_index.entry_stamp(
            frontmatter, has_words=bool((meta.description or "").strip()),
            walled=link_enrichment._excluded_media(item.url, meta.media_type),
            bulk=_BULK.get(), late=_received_late(saved_moment), keep=_KEEP.get())
        if stamp is not None:
            frontmatter["processed"] = True
            frontmatter["processed_by"] = stamp
    episode_id = episode_ids.create_episode(episodes_dir, frontmatter, body)
    return episode_id


# Byte budget for the slug portion of a media entity id. macOS/APFS (and most
# filesystems) cap a filename at 255 *bytes*, not characters — a long OG title
# heavy on multi-byte emoji/CJK can blow past that in far fewer than 255
# characters. "media-" (6 bytes) + slug + an optional "-<8 hex>" hash suffix
# (9 bytes) + ".md" (3 bytes) must stay comfortably under 255; 120 leaves a
# wide margin.
_MAX_SLUG_BYTES = 120


def _truncate_utf8(s: str, max_bytes: int) -> tuple[str, bool]:
    """Truncate ``s`` to at most ``max_bytes`` UTF-8 bytes without splitting a
    multi-byte character. Returns ``(truncated, was_truncated)``.
    """
    encoded = s.encode("utf-8")
    if len(encoded) <= max_bytes:
        return s, False
    chunk = encoded[:max_bytes]
    # Back off one byte at a time until the tail decodes cleanly (a multi-byte
    # UTF-8 character split mid-sequence raises UnicodeDecodeError).
    while chunk:
        try:
            return chunk.decode("utf-8"), True
        except UnicodeDecodeError:
            chunk = chunk[:-1]
    return "", True


def _page_url_hash(fm: dict) -> str | None:
    """The URL hash a media page was written for: its ``media.url_hash``, else
    the hash of its ``media.url`` (a page from before the key existed). ``None``
    when the page names neither — treated as someone else's page."""
    media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
    stored = str(media.get("url_hash") or "")
    if stored:
        return stored
    url = str(media.get("url") or "")
    return url_hash(url) if url else None


def _media_entity_id(meta: MediaMeta, item: RawItem, entities_dir: Path | None = None) -> str:
    """The page id for a link about to be written: ``media-<title slug>``.

    Two different links can share a title (a site's "Home", a docs page and its
    mirror), and ``write_media_entity`` overwrites, so the second save used to
    replace the first's page and orphan its ``url_index`` row. The URL-hash
    suffix a truncated slug always carried is therefore also added when the page
    the plain id names already exists for a *different* URL. Given
    ``entities_dir`` only: without it the id is a pure function of the title, as
    before.

    Ids are never renamed: a URL already in the index returns ``duplicate``
    before this runs, so an existing page keeps its id, and a page for the same
    URL (index lost) keeps the plain id and is rewritten in place. Only a new
    link that would land on someone else's file moves to the suffixed id — and
    it is deterministic (the URL's hash), so a re-save finds it again.
    """
    slug = sanitize_id(meta.title) if meta.title else ""
    if not slug or slug == "unnamed":
        slug = sanitize_id(_fallback_title(item.url))

    slug, truncated = _truncate_utf8(slug, _MAX_SLUG_BYTES)
    slug = slug.strip("-") or "unnamed"
    suffix = hashlib.sha256(normalize_url(item.url).encode("utf-8")).hexdigest()[:8]
    if truncated:
        # A stable suffix derived from the URL so two different long titles
        # that truncate to the same prefix never collide on the same filename.
        return f"media-{slug}-{suffix}"
    plain = f"media-{slug}"
    if entities_dir is not None and (entities_dir / f"{plain}.md").exists():
        try:
            owner = _page_url_hash(markdown_parser.parse(entities_dir / f"{plain}.md").frontmatter or {})
        except Exception:
            owner = None
        if owner != url_hash(item.url):
            return f"{plain}-{suffix}"
    return plain


def write_media_entity(
    entities_dir: Path,
    entity_id: str,
    item: RawItem,
    meta: MediaMeta,
    episode_id: str,
) -> None:
    entities_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now()
    # The list a save came from — a playlist, a board, a collection, a bookmark
    # folder, a subreddit, a device's tabs — is provenance: the page's
    # ``folder:`` below, never a tag. A slug of it used to land in ``tags``
    # too, and every list with enough saves became a tag hub in the graph
    # (owner 2026-10-19: "this should be just a provenance thing"); a tag the
    # parser derived from the folder is dropped here for the same reason.
    tags = sorted({meta.media_type} | (set(item.tags or []) - folder_tags(item.folder)))

    frontmatter = {
        "name": meta.title,
        "type": "media",
        "status": "active",
        "confidence": 0.7,
        "created": today.strftime("%Y-%m-%d"),
        "last_referenced": today.strftime("%Y-%m-%d"),
        **decay_policy.frontmatter_fields(
            decay_policy.default_class_for("media", source="media")
        ),
        "source_episodes": [episode_id],
        "tags": tags,
        "related": [],
        "version": 1,
        "folder": item.folder or None,
    }
    if (item.folder or "").strip():
        # Every list the page was saved from, `folder:` first (owner 2026-10-19); a later save of the same URL from
        # another list appends (`add_collection`). Written only when set, like `folder:`'s readers expect.
        frontmatter["collections"] = [item.folder.strip()]
    # G99d seam guard (Devin round 1, PR #26): see write_media_episode's same
    # comment — validate before persisting, don't just trust the producer.
    validated_added = saved_at.validate(item.added)
    if validated_added:
        # G99d — the user's actual save/bookmark/like date (top-level, next
        # to `created`/`last_referenced`), recovered from the source export.
        # NOT the same thing as the nested `media.saved_at` below, which —
        # despite its name — has always meant "when Cicada ingested this"
        # (kept as-is for back-compat rather than rewritten under everyone's
        # feet); `created` above is that same ingest moment. Absent when the
        # source gave no date or it didn't parse — never a guess.
        frontmatter["saved_at"] = validated_added
    if item.origin:
        frontmatter["origin"] = item.origin
    frontmatter["media"] = {
        "url": item.url,
        "media_type": meta.media_type,
        "site": meta.site,
        "channel": meta.channel,
        "thumbnail": meta.thumbnail,
        # Ingest moment as aware UTC (G114 R2); `created` above is the same
        # moment as a bare local date.
        "saved_at": episode_ids.utc_now_iso(),
        "url_hash": url_hash(item.url),
    }
    # R15 — written only when set, so a plain bookmark's frontmatter is
    # byte-identical to what it was before Track V. `provider` is URL-derivable
    # and is recorded for a non-Swift reader of the page (the app derives it at
    # read time and never trusts this key); `duration_s` is the one thing a URL
    # cannot tell you, so it is written only when a provider's oEmbed gave one.
    # Neither key goes into `url_index.json` — that would be a second thing to
    # migrate and a second thing to disagree.
    if meta.provider:
        frontmatter["media"]["provider"] = meta.provider
    if meta.duration_s:
        frontmatter["media"]["duration_s"] = meta.duration_s
    # G140 Q-R12 — same R15 rule: written only when the description held a
    # real chapter list, so every other page stays byte-identical.
    if meta.chapters:
        frontmatter["media"]["chapters"] = [dict(c) for c in meta.chapters]
    if meta.fetch_status:
        # G166: the wall the save-time request hit, in the backfill's own keys.
        frontmatter["fetch_status"] = meta.fetch_status
        frontmatter["fetch_attempted_at"] = today.strftime("%Y-%m-%d")
    body = _entity_body(meta, item.note, item.origin, item.url)
    markdown_parser.write(entities_dir / f"{entity_id}.md", frontmatter, body)


# --- Dedup index ---


def load_url_index(memory_path: Path) -> dict:
    idx_file = memory_path / "sources" / "url_index.json"
    if not idx_file.exists():
        return {}
    try:
        idx = json.loads(idx_file.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    _file_by_identity(idx)
    return idx


def _file_by_identity(idx: dict) -> None:
    """A row filed under an older spelling of its link is also found by the link's identity, as an ``alias_of`` row
    (kept by the next save of the index). Nothing is moved or removed."""
    added: dict[str, dict] = {}
    for key, entry in idx.items():
        url = entry.get("url") if isinstance(entry, dict) else None
        if not isinstance(url, str) or not _spelled(url):
            continue
        h = url_hash(url)
        if h not in idx:
            added.setdefault(h, {"media_entity_id": entry.get("media_entity_id", ""), "url": url,
                                 "alias_of": entry.get("alias_of") or key})
    idx.update(added)


def copies(idx: dict, url: str) -> list[dict]:
    """Every page row that is this link: the one a lookup finds, then any other filed under an older spelling. A link saved
    again before its two spellings were one identity has two pages; they stay two, a save finds the newest and makes no
    third, and what the person does to the link (remove it, save it again) reaches each of them."""
    h = url_hash(url)
    found = _primary(idx, h) if h in idx else None
    out = [found] if found else []
    if _spelled(url):
        for key, entry in idx.items():
            link = entry.get("url") if isinstance(entry, dict) and not entry.get("alias_of") else None
            if key not in out and isinstance(link, str) and _spelled(link) and url_hash(link) == h:
                out.append(key)
    return [idx[key] for key in out if isinstance(idx.get(key), dict)]


def index_entry(idx: dict, h: str) -> dict | None:
    """The page row ``h`` names, an ``alias_of`` row followed."""
    entry = idx.get(_primary(idx, h))
    return entry if isinstance(entry, dict) else None


def save_url_index(memory_path: Path, idx: dict) -> None:
    sources_dir = memory_path / "sources"
    sources_dir.mkdir(parents=True, exist_ok=True)
    # Atomic: a reader (the video queue's orphan check among them) must never see a
    # truncated index, so write beside it and rename over it.
    # A unique name per call (two threads of one process share a pid), and the temp file is
    # unlinked on any failure so it can never sit in the bank's tree for a `git add -A` writer.
    target = sources_dir / "url_index.json"
    fd, tmp = tempfile.mkstemp(prefix=".url_index.", suffix=".tmp", dir=str(sources_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(idx, indent=2, ensure_ascii=False))
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_note_episode(memory_path: Path, item: RawItem, existing: IngestResult) -> tuple[str, bool] | None:
    """A note given for a URL that is ALREADY saved (G140 Q-R10, R5 §2 defect 1).

    ``ingest_one`` returns ``duplicate`` before it reads ``item.note`` — right
    for a re-import (a Takeout re-run must not mint a note per bookmark), wrong
    for the one-link saves, where the note IS the point: G22's chain is "save
    a video, watch it later, write back what it covers", and that second
    save's summary vanished. So the two single-save paths (``POST
    /sources/save`` and ``cicada_save_url``'s backend-down path) call this on a
    duplicate; the batch paths never do.

    A NEW episode rather than an appended section (Telegram's ``## Saved
    because`` path): appending prose to an episode that may already be cited
    would turn its spans ``stale`` (G118's ``grown`` needs a turn-boundary
    prefix), and a ``processed: true`` episode is never read by Sleep again.
    A new one is citable at once and consolidated next cycle.

    One episode per (media page, note): its ``content_hash`` is read back
    through ``bank_index``'s frontmatter cache, so a repeat returns the same
    id. An agent's note (the call carries a session id) is written under an
    ``assistant:`` marker, as in ``_episode_body``. Returns ``(episode id,
    newly written)``, or ``None`` for an empty note.
    """
    note = (item.note or "").strip()
    if not note:
        return None
    by_agent = bool((item.session_id or "").strip())
    if by_agent:
        # One line, so no line of the note can pose as a turn marker.
        note = " ".join(note.split())
    # R-N3 / R-LS6: scrubbed before hashing (the Telegram writer's order), so a
    # repeat of the same note still finds its episode and no secret is stored.
    note, scrubbed = episode_scrub.scrub(note)
    from api.services import episode_staging

    content_hash = episode_staging.content_hash(f"{existing.media_entity_id}\x00{note}")
    for f in bank_index.files(memory_path, "episodes"):
        if f.frontmatter.get("content_hash") == content_hash:
            return f.stem, False
    episodes_dir = private_store.folder(Path(memory_path))
    episodes_dir.mkdir(parents=True, exist_ok=True)
    episode_id = episode_ids.next_episode_id(episodes_dir, datetime.now().strftime("%Y-%m-%d"))
    body, more = episode_scrub.scrub("\n".join([f"# Note on {existing.title}", "", f"**URL:** {item.url}", "",
                                                "## Note", f"assistant: {note}" if by_agent else note]))
    episode_scrub.record("media", scrubbed + more, bank=Path(memory_path).name)
    frontmatter = {
        "id": episode_id,
        "timestamp": episode_ids.utc_now_iso(),
        "source": existing.media_type,
        "title": f"Note on {existing.title}"[:120],
        "processed": False,
        "content_hash": content_hash,
        "url": item.url,
        "media_entity_id": existing.media_entity_id,
        # Ruling 62: a note says why the link matters, so this episode is read like any save with a reason.
        history_index.NOTE_KEY: True,
    }
    if item.origin:
        frontmatter["origin"] = item.origin
    if item.session_id:
        frontmatter["session_id"] = item.session_id
        if item.harness and item.harness != "unknown":
            frontmatter["harness"] = item.harness
        if item.project_dir:
            frontmatter["project_dir"] = item.project_dir
    episode_id = episode_ids.create_episode(episodes_dir, frontmatter, body)
    return episode_id, True


# --- Single-item ingest + batch ---


def _primary(idx: dict, h: str) -> str:
    """An ``alias_of`` row's page row (itself for a page row)."""
    entry = idx.get(h)
    target = entry.get("alias_of") if isinstance(entry, dict) else None
    return target if isinstance(target, str) and target in idx else h


def is_pageless(item: RawItem) -> bool:
    """Ruling 62 (owner 2026-11-04): a feed item with no note, reason or agent behind it is indexed — an episode and a
    ``url_index`` row — and never a page. Its Sources row is the episode's; the person's words about it, or saving it
    themselves, give it a page the usual way (:func:`existing_hash`)."""
    return item.origin == "rss" and not _has_reason(item)


def _has_reason(item: RawItem) -> bool:
    """The person's note or reason, or an agent behind the save: the words that make a save worth a page."""
    return bool(item.note or item.reason or item.session_id)


def existing_hash(item: RawItem, idx: dict) -> str | None:
    """The ``url_index`` page row this item already is — by its URL or any of its
    aliases, an ``alias_of`` row followed to its page — or ``None``. A row that holds no page (a feed item,
    :func:`is_pageless`) is not a page: a save that carries a reason makes one."""
    for url in (item.url, *item.aliases):
        if not url:
            continue
        h = url_hash(url)
        if h in idx:
            primary = _primary(idx, h)
            held = idx.get(primary)
            if isinstance(held, dict) and not held.get("media_entity_id") and _has_reason(item):
                return None
            return primary
    return None


def index_aliases(item: RawItem, idx: dict, primary: str) -> bool:
    """Every URL of ``item`` the index does not hold yet, as an ``alias_of`` row
    of ``primary``. Returns whether ``idx`` changed."""
    entry = idx.get(primary) or {}
    changed = False
    for url in (item.url, *item.aliases):
        if not url:
            continue
        h = url_hash(url)
        if h in idx:
            continue
        idx[h] = {"media_entity_id": entry.get("media_entity_id", ""), "url": url, "alias_of": primary}
        changed = True
    return changed


def _backfill_content_saved_at(existing: dict, item: RawItem) -> bool:
    """A duplicate hit is not a pure no-op (Devin round 1, PR #26 finding 1).

    If the existing ``url_index.json`` entry has no recoverable
    ``content_saved_at`` and THIS item's parser/connector did recover one,
    backfill it onto the existing entry in place. A re-import is the
    realistic path to ever recovering a save date for an already-ingested
    item — 0% of the 789 items on the live bank had one at write time — so
    silently discarding a genuine value on every duplicate hit would make
    that path permanently dead.

    Never overwrites an existing value with a different one (only fills a
    genuine gap) and never downgrades — ``content_saved_at`` is always a bare
    date once validated, so there is no "more precise" value to lose here.
    Runs the incoming value through ``saved_at.validate`` (the same
    write-boundary guard every other write site uses) rather than trusting
    the caller. Returns ``True`` iff ``existing`` was mutated.
    """
    if existing.get("content_saved_at"):
        return False
    validated = saved_at.validate(item.added)
    if not validated:
        return False
    existing["content_saved_at"] = validated
    return True


@dataclass
class PreparedItem:
    """What :func:`prepare_one` fetched for one link — everything :func:`write_prepared` needs to write it with no
    network call (G183 round 1: a page writer holds the bank's write admission only for the write)."""
    item: RawItem
    meta: "MediaMeta | None"   # None: the link was already saved when it was prepared
    from_bookmark_file: bool = False


async def prepare_one(item: RawItem, memory_path: Path, client, idx: dict,
                      from_bookmark_file: bool = False) -> PreparedItem:
    """The network half of :func:`ingest_one`: enrich a link the index does not hold yet. Writes nothing."""
    if existing_hash(item, idx) is not None:
        return PreparedItem(item, None, from_bookmark_file)
    if item.defer_enrich:
        ref = video_urls.resolve(item.url)
        meta = MediaMeta(
            title=_fallback_title(item.url), description="", site=_site_of(item.url),
            media_type=_classify(item.url, from_bookmark_file=from_bookmark_file),
            provider=(ref.provider if ref else None),
        )
    else:
        meta = await enrich(item.url, client, from_bookmark_file=from_bookmark_file)
    # Prefer an explicit title from the parser (Takeout/bookmark name) when
    # enrichment fell back to a URL slug.
    if item.title and meta.title == _fallback_title(item.url):
        meta.title = item.title
    if item.channel and not meta.channel:
        meta.channel = item.channel
    # Round 4 (R-SR13): Safari's cached excerpt stands in only when the page gave
    # no description of its own — enrichment's words always win.
    if item.preview and not (meta.description or "").strip():
        meta.description = item.preview
    elif item.preview and (item.origin or "") in saved_reading.CONNECTOR_TEXT_ORIGINS \
            and item.preview.strip() not in meta.description:
        # G245: a connector's post text (a pin's own description) is the post's words, kept beside what the linked page
        # says of itself — never dropped for it, and never the person's note (`saved_reading`).
        meta.description = f"{item.preview.strip()}\n\n{meta.description.strip()}"
    return PreparedItem(item, meta, from_bookmark_file)


def add_collection(memory_path: Path, entity_id: str, folder: str | None) -> bool:
    """A link already saved, saved again from another list (a second playlist, board, collection or folder): append
    that list to its media page's ``collections:`` (and make it the ``folder:`` of a page that had none). Returns
    whether the page changed; a list the page already holds, a missing page or a page that is not ``media`` changes
    nothing. Read from the cached frontmatter first, so a repeat that changes nothing parses nothing.

    It rewrites a page that exists: the caller holds the bank's write admission (Sleep not holding the pages) and
    the page lock through its commit — :func:`append_collections`, or a tool already inside both
    (``write_prepared(..., append_list=True)``)."""
    from api.services import bank_index

    name = (folder or "").strip()
    if not name or not entity_id or "/" in entity_id:
        return False
    entry = bank_index.file(memory_path, "entities", f"{entity_id}.md")
    if entry is None or entry.frontmatter.get("type") != "media" or name in page_lists(entry.frontmatter):
        return False
    path = memory_path / "entities" / f"{entity_id}.md"
    parsed = markdown_parser.parse(path)
    lists = page_lists(parsed.frontmatter)
    if name in lists:
        return False
    fm = {**parsed.frontmatter, "collections": [*lists, name]}
    if not str(fm.get("folder") or "").strip():
        fm["folder"] = name
    markdown_parser.write(path, fm, parsed.body)
    return True


def channel_of(memory_path: Path, entity_id: str | None) -> str | None:
    """Who a saved page says posted it, read from the page itself (a write of this call included)."""
    page = Path(memory_path) / "entities" / f"{entity_id}.md"
    if not entity_id or not page.is_file():
        return None
    media = (markdown_parser.parse(page).frontmatter or {}).get("media")
    return str((media if isinstance(media, dict) else {}).get("channel") or "").strip() or None


def give_channel(memory_path: Path, entity_id: str, channel: str | None) -> bool:
    """A link already saved whose page names no author gains the one its list showed, in place and once
    (``media.channel``, the field a video's channel and a feed's publication already use, which the words index
    reads). A page that names one keeps it; a missing page or one that is not ``media`` changes nothing. The caller
    holds what :func:`add_collection` asks for. Returns whether the page changed."""
    from api.services import bank_index

    name = (channel or "").strip()
    if not name or not entity_id or "/" in entity_id:
        return False
    entry = bank_index.file(memory_path, "entities", f"{entity_id}.md")
    held = entry.frontmatter.get("media") if entry is not None else None
    if entry is None or entry.frontmatter.get("type") != "media" or not isinstance(held, dict) or held.get("channel"):
        return False
    path = memory_path / "entities" / f"{entity_id}.md"
    parsed = markdown_parser.parse(path)
    media = parsed.frontmatter.get("media")
    if not isinstance(media, dict) or media.get("channel"):
        return False
    markdown_parser.write(path, {**parsed.frontmatter, "media": {**media, "channel": name}}, parsed.body)
    return True


def add_collections(memory_path: Path, items: list[RawItem], idx: dict) -> list[str]:
    """:func:`add_collection` for every item of a batch whose link ``idx`` already holds — a link saved before, or
    one this batch saved from an earlier list (the same video in two playlists of one export). Returns the pages
    changed, memory-relative. Call after the batch's new rows are in ``idx``, inside :func:`append_collections`."""
    changed: list[str] = []
    for item in items:
        if not item.url or not (item.folder or "").strip():
            continue
        found = existing_hash(item, idx)
        entity_id = str((idx.get(found) or {}).get("media_entity_id") or "") if found else ""
        if entity_id and add_collection(memory_path, entity_id, item.folder):
            rel = f"entities/{entity_id}.md"
            if rel not in changed:
                changed.append(rel)
    return changed


def add_accounts(memory_path: Path, items: list[RawItem], idx: dict) -> list[str]:
    """G291: a save already held that this export or sign-in shows under an account it names carries that account too.
    Returns the episodes changed, memory-relative. Call where :func:`add_collections` is called."""
    changed: list[str] = []
    for item in items:
        site = save_accounts.site_of_origin(item.origin) if item.account and item.url else None
        found = existing_hash(item, idx) if site else None
        episode_id = str((idx.get(found) or {}).get("episode_id") or "") if found else ""
        if rel := save_accounts.label(memory_path, episode_id, site, item.account) if episode_id else None:
            changed.append(rel)
    return list(dict.fromkeys(changed))


#: Pages per commit: a commit names each path on git's command line (``history_index.COMMIT_STEP``'s reason).
COMMIT_STEP = 500


async def append_collections(memory_path: Path, items: list[RawItem], idx: dict, *, commit: bool = True,
                             author: str = "user", trigger: str = "user/media_save") -> list[str]:
    """Append each repeat's list to its page (:func:`add_collections`) and commit those pages — one admitted
    transaction (G183): the bank's write admission, then the page lock, through the commit, off the event loop.
    When Sleep holds the pages nothing is appended: the next import or sync of the same list derives it again.
    Returns the pages changed."""
    if not any(it.url and ((it.folder or "").strip() or it.account) for it in items):
        return []
    from api.services import git_service, page_lock, write_admission

    def work() -> list[str]:
        with page_lock.page_lock(memory_path):
            changed = add_collections(memory_path, items, idx) + add_accounts(memory_path, items, idx)
            if commit and changed:
                chunks = [changed[i:i + COMMIT_STEP] for i in range(0, len(changed), COMMIT_STEP)]
                for n, chunk in enumerate(chunks, 1):
                    part = f" (part {n} of {len(chunks)})" if len(chunks) > 1 else ""
                    git_service.commit_paths_sync(memory_path, git_service.build_commit_message(
                        f"Sources lists {datetime.now().strftime('%Y-%m-%d')}{part}",
                        [f"{rel}: list added (trigger: {trigger})" for rel in chunk],
                        authors=[author]), chunk)
            return changed

    async def body() -> list[str]:
        return await asyncio.to_thread(work)

    try:
        return await write_admission.run_admitted(memory_path, body, refuse=write_admission.SleepHolding)
    except write_admission.SleepHolding:
        logger.info("saved lists: Sleep holds the pages; the repeats' lists are added on the next import or sync")
        return []


def write_prepared(prepared: PreparedItem, memory_path: Path, idx: dict, *, append_list: bool = False,
                   bulk: bool = False, keep: bool = False) -> IngestResult:
    """The file half of :func:`ingest_one`: no network. ``idx`` is checked again — a link saved since it was
    prepared is a duplicate (and one dropped since gets the offline metadata). ``bulk``: this save is one of a bulk (a
    list pass over more than a few new rows, :func:`is_bulk`), which waits its turn in the pile (ruling 80). ``keep``:
    kept with its words and never queued (``history_index.KEPT_BY``)."""
    item, from_bookmark_file = prepared.item, prepared.from_bookmark_file
    h = url_hash(item.url)
    found = existing_hash(item, idx)
    if found is not None:
        existing = idx[found]
        index_aliases(item, idx, found)
        # Caller is responsible for persisting `idx` afterward — every
        # current caller (`POST /sources/save`, the Telegram `/save` path)
        # already calls `save_url_index` unconditionally right after this
        # returns, so a backfill here is never silently lost.
        _backfill_content_saved_at(existing, item)
        # Saved again from another list: the page keeps every list it came from — only for a caller inside the
        # bank's write admission and page lock, which commits the page when `collection_added`. A batch appends
        # its repeats afterwards, admitted (`append_collections`).
        added = append_list and add_collection(memory_path, str(existing.get("media_entity_id") or ""), item.folder)
        return IngestResult(
            status="duplicate",
            media_entity_id=existing.get("media_entity_id", ""),
            episode_id=existing.get("episode_id", ""),
            title=existing.get("title", item.title or _fallback_title(item.url)),
            media_type=existing.get("media_type", _classify(item.url, from_bookmark_file)),
            thumbnail=existing.get("thumbnail"),
            url=item.url,
            collection_added=added,
        )
    meta = prepared.meta or MediaMeta(
        title=item.title or _fallback_title(item.url), description="", site=_site_of(item.url),
        media_type=_classify(item.url, from_bookmark_file=from_bookmark_file))

    pageless = is_pageless(item)
    entity_id = "" if pageless else _media_entity_id(meta, item, memory_path / "entities")
    token, kept = _BULK.set(_BULK.get() or bulk), _KEEP.set(keep)
    try:
        episode_id = write_media_episode(
            private_store.folder(memory_path), item, meta, entity_id
        )
    finally:
        _BULK.reset(token)
        _KEEP.reset(kept)
    if not pageless:
        write_media_entity(memory_path / "entities", entity_id, item, meta, episode_id)

    idx[h] = {
        "media_entity_id": entity_id,
        "episode_id": episode_id,
        "url": item.url,
        "title": meta.title,
        "media_type": meta.media_type,
        "thumbnail": meta.thumbnail,
        # Kept as-is: despite the name, this has always been the *ingest*
        # timestamp, not the user's save date — `GET /sources` reads it
        # straight into `MediaSourceItem.saved_at`. `content_saved_at` below
        # (G99d) is the genuinely new, distinct, optional field. Aware UTC
        # since G114 R2.
        "saved_at": episode_ids.utc_now_iso(),
    }
    validated_added = saved_at.validate(item.added)
    if validated_added:
        idx[h]["content_saved_at"] = validated_added
    # Ruling 39: a feed item's own published moment beside the ingest stamp, so its row can show both dates.
    if published := saved_at.validate_instant(item.published_at):
        idx[h][episode_time.PUBLISHED_KEY] = published
    index_aliases(item, idx, h)
    return IngestResult(
        status="created",
        media_entity_id=entity_id,
        episode_id=episode_id,
        title=meta.title,
        media_type=meta.media_type,
        thumbnail=meta.thumbnail,
        url=item.url,
    )


async def ingest_one(
    item: RawItem, memory_path: Path, client, idx: dict, from_bookmark_file: bool = False
) -> IngestResult:
    """Fetch and write one link: :func:`prepare_one`, then :func:`write_prepared`."""
    prepared = await prepare_one(item, memory_path, client, idx, from_bookmark_file)
    return write_prepared(prepared, memory_path, idx)


def _dedup_items(items: list[RawItem], idx: dict) -> tuple[list[RawItem], int, bool]:
    """Drop items already in the url_index and collapse in-batch dup URLs.

    A duplicate hit against an existing ``idx`` entry (not an in-batch dup —
    those have no existing entry to backfill into yet) still gets a chance to
    backfill ``content_saved_at`` via ``_backfill_content_saved_at`` (G99d,
    Devin round 1 PR #26 finding 1) — this is THE bulk-reimport path, i.e.
    the realistic way a user ever recovers save dates for items already on
    disk. Returns ``(fresh_items, skipped_count, index_was_mutated)`` — every
    caller MUST persist ``idx`` (``save_url_index``) whenever the third value
    is ``True``, even when ``fresh_items`` ends up empty (a wholly-duplicate
    re-import must not silently discard the backfill).
    """
    seen: set[str] = set()
    fresh: list[RawItem] = []
    skipped = 0
    backfilled = False
    for item in items:
        if not item.url:
            continue
        found = existing_hash(item, idx)
        if found is not None:
            skipped += 1
            if _backfill_content_saved_at(idx[found], item):
                backfilled = True
            # The same thing under another of its URLs (a connector's outbound
            # link for a permalink an export brought in): remembered as an alias
            # so a later save of that URL is a duplicate too.
            if index_aliases(item, idx, found):
                backfilled = True
            continue
        hashes = {url_hash(u) for u in (item.url, *item.aliases) if u}
        if hashes & seen:
            skipped += 1
            continue
        seen |= hashes
        fresh.append(item)
    return fresh, skipped, backfilled


async def ingest_batch(
    items: list[RawItem],
    memory_path: Path,
    from_bookmark_file: bool = False,
    *,
    commit: bool = True,
) -> tuple[int, int]:
    """Enrich + write a batch with bounded concurrency. Returns (created, dup_in_idx).

    Re-checks the on-disk index at call time so a background job is idempotent
    even if the same file is uploaded twice.
    """
    import httpx

    idx = load_url_index(memory_path)
    fresh, _, backfilled = _dedup_items(items, idx)
    if not fresh:
        # G99d (Devin round 1, PR #26 finding 1): a wholly-duplicate batch —
        # e.g. re-importing the SAME bookmarks export to backfill dates —
        # must not silently drop a backfill just because nothing new was
        # created. Persist it before returning.
        if backfilled:
            save_url_index(memory_path, idx)
        # A re-import is also how a video already saved learns its other playlists (owner 2026-10-19).
        try:
            await append_collections(memory_path, items, idx, commit=commit)
        except Exception as e:
            logger.warning(f"Saved lists append failed: {type(e).__name__}: {e}")
        return 0, len(items)

    sem = asyncio.Semaphore(8)
    lock = asyncio.Lock()
    created = 0
    # Devin PR #25 round 1, finding 3: `_commit_media` used to `git add -A`,
    # which absorbs any PRE-EXISTING dirty edit in the bank (a hand-edit in
    # Obsidian, say) into a media/connector commit under false `user`
    # provenance. Track exactly the paths THIS batch wrote — the same
    # `commit_paths` mechanism the decay-watermark/decay-only commits use —
    # so the commit stages only its own outputs regardless of what else is
    # sitting dirty in the working tree.
    created_paths: list[str] = []

    async with httpx.AsyncClient() as client:
        async def worker(item: RawItem) -> None:
            nonlocal created
            async with sem:
                try:
                    result = await ingest_one(
                        item, memory_path, client, idx,
                        from_bookmark_file=from_bookmark_file,
                    )
                except Exception as e:
                    logger.warning(f"ingest_one failed for {item.url}: {type(e).__name__}: {e}")
                    return
            if result.status == "created":
                async with lock:
                    created += 1
                    if result.media_entity_id:   # a feed item is no page (`is_pageless`)
                        created_paths.append(f"entities/{result.media_entity_id}.md")
                    created_paths.append(private_store.rel(result.episode_id))

        with bulk_door(len(fresh)):
            await asyncio.gather(*(worker(it) for it in fresh))

    save_url_index(memory_path, idx)

    if commit and created:
        try:
            await _commit_media(memory_path, created, ["sources/url_index.json", *created_paths])
        except Exception as e:
            logger.warning(f"Media commit failed: {type(e).__name__}: {e}")
    # The batch's repeats — a link saved before, or the same link from a second list in this batch — append their
    # list to the page (owner 2026-10-19), after every new row is in `idx` and the new pages are committed.
    try:
        await append_collections(memory_path, items, idx, commit=commit)
    except Exception as e:
        logger.warning(f"Saved lists append failed: {type(e).__name__}: {e}")

    return created, len(items) - len(fresh)


async def ingest_chunked(
    items: list[RawItem],
    memory_path: Path,
    from_bookmark_file: bool = False,
) -> tuple[int, int]:
    """:func:`ingest_batch` over ``MAX_BATCH``-sized slices, each saving
    ``url_index`` and committing on its own, so an archive larger than one batch is
    imported whole and an interruption keeps every finished slice. The slice in
    progress is not atomic: its pages are written before its ``url_index`` rows are
    saved, so an interruption can leave some of its pages on disk unindexed, and a
    re-import then writes those items again (duplicates, never a loss). Returns
    ``(created, duplicates)``."""
    created = duplicates = 0
    step = max(1, MAX_BATCH)
    # Ruling 80: the whole archive is one bulk, however its slices fall (a last slice of three is no single save).
    with bulk_door(count_new(items, load_url_index(memory_path))):
        for start in range(0, len(items), step):
            c, d = await ingest_batch(items[start:start + step], memory_path, from_bookmark_file=from_bookmark_file)
            created += c
            duplicates += d
    return created, duplicates


async def _commit_media(
    memory_path: Path, count: int, paths: list[str], *, author: str = "user",
    sessions: list[str] | None = None, trigger: str = "user/media_save",
) -> None:
    """Commit scoped to exactly ``paths`` — never ``git add -A`` (finding 3
    above). ``paths`` is memory-relative: ``sources/url_index.json`` plus one
    ``entities/<id>.md`` + ``episodes/<id>.md`` pair per item this batch
    actually created. ``author``/``sessions``/``trigger`` (G135 R-R12) let a
    single save made by an agent say so; the batch importer keeps the defaults.
    """
    from api.services import git_service

    date_str = datetime.now().strftime("%Y-%m-%d")
    # A large batch commits in parts: a commit names each path on git's command line.
    chunks = [paths[i:i + COMMIT_STEP] for i in range(0, len(paths), COMMIT_STEP)]
    for n, chunk in enumerate(chunks, 1):
        part = f" (part {n} of {len(chunks)})" if len(chunks) > 1 else ""
        message = git_service.build_commit_message(
            f"Sources ingest {date_str}{part}",
            [
                f"sources/url_index.json: updated (trigger: {trigger})",
                f"{count} media item(s) saved (trigger: {trigger})",
            ],
            authors=[author],
            sessions=sessions,
        )
        await git_service.commit_paths(memory_path, message, chunk)


# --- Sleep-cycle media edge injection (CRITIC FIX) ---


def _pages_a_save_names(memory_path: Path, episode_id: str, targets: set[str]) -> set[str] | None:
    """Of the pages ``targets``, the ones the saved item ``episode_id``'s own text states in full (an exact title or
    alias, at most five: ``saved_reading.named_in_full``), or ``None`` when the episode is no saved item (a
    conversation, a note), which keeps the rule it always had. An unreadable save names nothing."""
    from api.services import saved_reading

    entry = bank_index.file(memory_path, "episodes", f"{episode_id}.md")
    if entry is None or not saved_reading.applies(entry.frontmatter):
        return None
    try:
        content = entry.body()
    except Exception:  # noqa: BLE001 — a save that cannot be read names no page
        return set()
    pages: dict[str, tuple[str, list[str]]] = {}
    for target in targets:
        page = bank_index.file(memory_path, "entities", f"{target}.md")
        if page is None:
            continue
        aliases = page.frontmatter.get("aliases")
        pages[target] = (str(page.frontmatter.get("name") or ""),
                         [str(a) for a in aliases if a] if isinstance(aliases, list) else [])
    return set(saved_reading.named_in_full(content, pages))


def inject_media_edges(memory_path: Path, changes: list[dict]) -> int:
    """Wire ``media —about→ existing-entity`` edges, bypassing the promotion gate.

    For every ``media`` entity, join its ``source_episodes`` against the entities
    resolved this cycle (``changes``) that map to real entity files, and write an
    ``about`` edge. Reuses ``_write_graph_edges`` (dedup helper) and
    ``resolve_entity_file``/``build_name_index`` — no competing resolution logic.

    Returns the number of new edges submitted.
    """
    from api.services.id_utils import build_name_index, resolve_entity_id
    from api.services.inbox_generator import _write_graph_edges

    entities_dir = memory_path / "entities"
    if not entities_dir.exists():
        return 0

    # episode_id -> set of entity ids resolved (to real files) this cycle.
    name_index = build_name_index(entities_dir)
    episode_to_entities: dict[str, set[str]] = {}
    for change in changes:
        if not isinstance(change, dict):
            continue
        entity_id = change.get("id")
        resolved = resolve_entity_id(entities_dir, entity_id or "", name_index)
        if not resolved:
            continue
        eps = set(change.get("source_episodes") or [])
        single = change.get("source_episode")
        if single:
            eps.add(single)
        for ep in eps:
            if ep:
                episode_to_entities.setdefault(ep, set()).add(resolved)

    if not episode_to_entities:
        return 0

    new_edges: list[dict] = []
    named_by_save: dict[str, set[str] | None] = {}   # a save's episode -> the pages its own text states in full
    # Each page's header once per version of it (`bank_index`), never ~10,000 parses a batch.
    for page in bank_index.files(memory_path, "entities"):
        fm = page.frontmatter or {}
        if fm.get("type") != "media" or not page.stem.startswith("media-"):
            continue
        media_id = page.stem
        for ep in fm.get("source_episodes") or []:
            targets = episode_to_entities.get(ep, set())
            if not targets:
                continue
            # Ruling 80 (e), G245: a save's page links to another page only where the save itself names that page in
            # full, at most five — never to every name Sleep read in a post. Any other episode (a conversation about
            # the link) is as before.
            if ep not in named_by_save:
                named_by_save[ep] = _pages_a_save_names(memory_path, ep, targets)
            named = named_by_save[ep]
            for target_id in sorted(targets if named is None else named):
                if target_id == media_id:
                    continue
                new_edges.append({
                    "source": media_id,
                    "target": target_id,
                    "label": "about",
                })

    if not new_edges:
        return 0

    _write_graph_edges(memory_path, new_edges)
    return len(new_edges)
